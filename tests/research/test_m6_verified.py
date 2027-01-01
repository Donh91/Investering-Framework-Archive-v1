"""Offline format checks only. The generated unit records are not run receipts."""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from scripts.learning import m6_warning_event_outcomes as producer
from scripts.research import m6_verified as m
from scripts.research import edge_compound_governor as governor


def unit_plan(doc):
    # Non-native test identities. Never used to admit an Archive report.
    fields = ("source", "source_tree", "producer", "workflow", "receiver", "freeze_tree",
              "hourly_tree", "prior_blob")
    source = {k:hashlib.sha1(("unit/"+k).encode()).hexdigest() for k in fields}
    source.update(run=1,job=1,events=doc["event_count"],freezes=1,hourly=1,
                  membership_sha256=m.digest(b"unit"),cutoff=doc["generated_at_utc"],
                  legacy=m.identity(m.encode(doc, True)+b"\n"))
    files = dict(m.generate(doc, source))
    pin = m.canonical(dict(source=source,manifest_sha256=m.digest(files["LATEST.json"]),
                           order_sha256=m.digest(m.canonical([e["event_id"] for e in doc["events"]])),
                           logical_sha256=m.digest(m.canonical(doc))))
    return m.Request(pin, m.digest(pin))


class Publication(unittest.TestCase):
    def setUp(self):
        lab = TemporaryDirectory()
        self.addCleanup(lab.cleanup)
        self.root = Path(lab.name)
        self.clock = datetime(2026, 10, 6, 17, tzinfo=timezone.utc)
        src = self.root / producer.FREEZES / "CMP-test.json"
        src.parent.mkdir(parents=True)
        src.write_bytes(m.canonical(dict(
            contract=producer.FREEZE_CONTRACT, data_status="OK", compass_id="CMP-test",
            issued_at_utc="2026-10-06T16:14:15Z",
            market_reference=dict(btc_usdt=100.0, eth_usdt=1.0, observation_open_utc="2026-10-06T15:00:00Z"),
            protection_tracker=dict(contract=producer.PROTECTION_CONTRACT,
                                    data_quality="OK",pullback_risk_state="ELEVATED"))))
        self.report = producer.build(self.root, self.clock)
        self.req = unit_plan(self.report)
        self.path = self.root / m.TARGET

    def test_complete_and_exclusive(self):
        self.assertEqual(self.report["event_count"], 1)
        m.stage(self.root, self.report, self.req)
        self.assertEqual(m.projection(self.path, self.req), self.report)
        with self.assertRaises(FileExistsError):
            m.stage(self.root, self.report, self.req)
        with self.assertRaises(m.InvalidGeneration):
            m.inline(self.path)
        with self.assertRaises(m.InvalidGeneration):
            m.projection(self.path, m.Request(self.req.proof, "0"*64))

    def test_ambiguous_and_unsupported_identity(self):
        for key,value in (("run",True), ("job",0), ("cutoff","2026-01-01"), ("membership_sha256",""),
                          ("source_tree",""), ("prior_blob","0"*40)):
            obj = m.decode(self.req.proof)
            obj["source"][key] = value
            b = m.canonical(obj)
            with self.assertRaises(m.InvalidGeneration):
                m.Reader(m.Request(b,m.digest(b)))

    def test_interruption_never_exposes_manifest(self):
        with mock.patch.object(m.os,"rename",side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                m.stage(self.root, self.report, self.req)
        self.assertFalse(self.path.exists())
        self.assertTrue(list(self.path.parent.glob("*.jsonl")))
        with self.assertRaises((OSError,m.InvalidGeneration)):
            m.projection(self.path, self.req)
        with self.assertRaises(m.InvalidGeneration):
            governor.load(self.root,"m6_events")

    def test_last_page_and_scope_fail_before_any_consumer(self):
        m.stage(self.root,self.report,self.req)
        page = next(self.path.parent.glob("*.jsonl"))
        original = page.read_bytes()
        output = self.root / "out"
        with mock.patch.object(governor,"semantic_snapshot",side_effect=AssertionError("entered")):
            for v in (b"",original[:-1],original+original,original.replace(b"16:14:15",b"16:14:16")):
                page.write_bytes(v)
                with self.assertRaises((ValueError,KeyError)):
                    governor.build(self.root,output,self.root/"history",self.clock,m6_request=self.req)
            page.write_bytes(original)
            with self.assertRaises(m.InvalidGeneration):
                governor.build(self.root,output,self.root/"history",
                               self.clock.replace(hour=15),m6_request=self.req)
        self.assertFalse(output.exists())

    def test_directory_escape_and_unknown_member(self):
        external = self.root / "outside"
        external.mkdir()
        rel = self.root / m.TARGET.parts[0]
        rel.symlink_to(external,target_is_directory=True)
        with self.assertRaises(OSError):
            m.stage(self.root,self.report,self.req)
        self.assertEqual(list(external.iterdir()),[])
        rel.unlink()
        m.stage(self.root,self.report,self.req)
        alias = self.path.parent / "other.json"
        alias.symlink_to(self.path)
        with self.assertRaises(m.InvalidGeneration):
            m.projection(self.path,self.req)

    def test_empty_calendar_and_declared_vintage(self):
        result=producer.build(self.root,self.clock.replace(hour=15))
        req=unit_plan(result)
        m.stage(self.root,result,req)
        self.assertEqual(m.projection(self.path,req),result)
        self.assertEqual(result["events"],[])
        with self.assertRaises(m.InvalidGeneration):
            m.projection(self.path,self.req)

    def test_no_job_can_shrink_or_replace_sealed_history(self):
        source = m.decode(self.req.proof)["source"]
        source.pop("job")
        source["execution"] = dict(key="operate", attempt=1, workflow_commit=source["source"])
        with self.assertRaisesRegex(m.InvalidGeneration, "historical event identity"):
            dict(m.generate(self.report, source))

    def test_no_claimed_import_without_frozen_versions(self):
        source = m.decode(self.req.proof)["source"]
        source["source"] = m.HISTORY_SOURCE
        with self.assertRaisesRegex(m.InvalidGeneration, "historical event identity"):
            dict(m.generate(self.report, source))
        with self.assertRaisesRegex(m.InvalidGeneration, "missing historical boundary"):
            m.unflatten(dict(source=source))

    def test_no_count_only_history(self):
        with self.assertRaisesRegex(m.InvalidGeneration, "historical page identity"):
            m.roles([["events-20260101-0000.jsonl", 1, "0"*64]]*m.CLOSED_PAGES, m.CLOSED_ROWS)
        with self.assertRaisesRegex(m.InvalidGeneration, "historical event identity"):
            m.check_history({str(i): "0"*64 for i in range(m.CLOSED_ROWS)})
