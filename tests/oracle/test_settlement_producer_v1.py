"""Offline tests: ORACLE #722 settlement-evidence producer (settlement_producer_v1).

SYNTHETIC fixtures only. Every price byte comes from the in-memory
FixtureKlineSource; socket connect and DNS lookups are tripwired; every write
goes to a temporary tree. Passing here is not production evidence.
"""
from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from scripts.governance import s1_tick_brief_v1 as s1
from scripts.learning import forecast_settlement_price_owner as owner
from scripts.learning import strategic_compass_outcomes as scm
from scripts.oracle import custody_receipt_v1 as cr
from scripts.oracle import settlement_producer_v1 as sp
from tests.oracle import synthetic_chain_v1 as syn

ROOT = syn.ROOT
PRODUCER_SOURCE = ROOT / "scripts/oracle/settlement_producer_v1.py"


class ProducerCase(syn.ChainCase):
    def setUp(self):
        super().setUp()
        self.c = self.chain()
        self.cohort = self.c.cohort()
        self.binding = self.c.binding(self.cohort)
        self.admission = self.c.admission(self.binding)

    def binding_for(self, asset, days):
        return scm.oracle_settlement_binding(self.cohort, self.cohort["targets"][asset][str(days)])

    def produce(self, source=None, *, binding=None, publication=None, as_of=None):
        return sp.produce_oracle_settlement(binding or self.binding, publication or self.c.publication,
                                            source or self.c.source, as_of=as_of or self.c.produce_as_of)

    def edited_publication(self, edit):
        publication = json.loads(json.dumps(self.c.publication))
        edit(publication)
        return publication

    def stored(self):
        out = {}
        for root in (cr.EVIDENCE_ROOT, cr.RAW_ROOT):
            base = self.repo / root
            if base.exists():
                for path in sorted(base.rglob("*")):
                    out[path.relative_to(self.repo).as_posix()] = path.read_bytes() if path.is_file() else None
        return out


class ContractTests(ProducerCase):
    def test_constants_are_the_owner_and_custody_constants(self):
        self.assertEqual(sp.EVIDENCE_ROOT, owner._ORACLE_EVIDENCE_ROOT.as_posix())
        self.assertEqual(sp.RAW_ROOT, owner._ORACLE_RAW_ROOT.as_posix())
        self.assertEqual(sp.LEGS, owner._ORACLE_LEGS)
        self.assertEqual((sp.EVIDENCE_LIMIT, sp.RAW_LIMIT), (cr.EVIDENCE_LIMIT, cr.RAW_LIMIT))
        self.assertEqual(sp.PRODUCED_CONTRACT, cr.PRODUCED_CONTRACT)
        self.assertEqual(sp.LEG_KEYS, frozenset(json.loads(self.produce().evidence_bytes)["legs"]["BTCUSDT"]))

    def test_producer_is_deterministic_and_writes_nothing(self):
        first, second = self.produce(), self.produce()
        self.assertEqual(first, second)
        self.assertEqual(self.stored(), {})
        doc = json.loads(first.evidence_bytes)
        self.assertEqual(set(doc), cr.EVIDENCE_KEYS)
        self.assertEqual(owner.canon(doc), first.evidence_bytes)
        self.assertEqual(doc["oracle_binding"], self.binding)
        self.assertEqual(doc["admission"], self.admission)
        self.assertEqual(first.binding_sha256, owner.digest(self.binding))
        self.assertEqual(doc["legs"]["BTCUSDT"]["source_retrieved_at_utc"],
                         self.c.fx["observations"]["BTCUSDT"]["retrieved_at_utc"])

    def test_ethbtc_is_two_legs_never_the_direct_instrument(self):
        produced = self.produce(binding=self.binding_for("ETHBTC", 14))
        self.assertEqual([s for s, _, _ in produced.raw], ["BTCUSDT", "ETHUSDT"])
        self.assertFalse(any("symbol=ETHBTC" in url for url in self.c.source.calls))

    def test_unknown_error_code_collapses_to_failed(self):
        self.assertEqual(sp.ProducerError("NOT_A_CODE").code, "ORACLE_PRODUCER_FAILED")
        self.assertTrue(all(code.startswith("ORACLE_PRODUCER_") for code in sp.ERROR_CODES))


class InputRefusalTests(ProducerCase):
    def response(self, **changes):
        def edit(response):
            return dataclasses.replace(response, **changes)
        return edit

    def source(self, edit):
        return syn.FixtureKlineSource(self.c.fx["observations"], overrides={"BTCUSDT": edit})

    def test_source_failures_are_typed(self):
        class Broken:
            def get(self, url):
                raise OSError("synthetic outage")

        class WrongType:
            def get(self, url):
                return {"raw": b"[]"}
        self.assertCode("ORACLE_PRODUCER_SOURCE_UNAVAILABLE", lambda: self.produce(Broken()))
        self.assertCode("ORACLE_PRODUCER_SOURCE_UNAVAILABLE", lambda: self.produce(WrongType()))

    def test_raw_bytes_and_clock_are_checked(self):
        cases = {
            "ORACLE_PRODUCER_RAW_INVALID": [self.response(raw=b""), self.response(raw="[]"),
                                            self.response(raw=b"[" + b" " * sp.RAW_LIMIT + b"]")],
            "ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID": [self.response(retrieved_at=datetime(2026, 12, 28, 11, 29, 30)),
                                                        self.response(retrieved_at="2026-12-28T11:29:30Z")],
            "ORACLE_PRODUCER_SOURCE_REJECTED": [self.response(raw=b"[]"), self.response(raw=b"not json")],
            "ORACLE_PRODUCER_REQUEST_MISMATCH": [
                lambda r: dataclasses.replace(r, request_url=r.request_url.replace("limit=1", "limit=2"))],
        }
        for code, edits in cases.items():
            for index, edit in enumerate(edits):
                with self.subTest(code=code, case=index):
                    self.assertCode(code, lambda: self.produce(self.source(edit)))

    def test_binding_admission_and_clock_arguments(self):
        naive = self.c.produce_as_of.replace(tzinfo=None)
        self.assertCode("ORACLE_PRODUCER_ARGUMENT_INVALID", lambda: self.produce(as_of=naive))
        self.assertCode("ORACLE_PRODUCER_BINDING_SCHEMA_INVALID",
                        lambda: self.produce(binding={**self.binding, "extra": 1}))
        self.assertCode("ORACLE_PRODUCER_BINDING_INVALID",
                        lambda: self.produce(binding={**self.binding, "receipt_id": 0}))
        # A caller cannot pass an admission: it is recomputed from the comment, and the
        # recomputed value is re-checked against the binding before anything is observed.
        for admission in ({**self.admission, "receipt_id": self.admission["receipt_id"] + 1},
                          {**self.admission, "receipt_sha256": "A" * 64},
                          {**self.admission, "extra": True},
                          {"receipt_id": self.admission["receipt_id"]}):
            with self.subTest(admission=sorted(admission)), \
                 mock.patch.object(sp, "admission_for_publication", return_value=admission):
                self.assertCode("ORACLE_PRODUCER_ADMISSION_INVALID", lambda: self.produce())
        self.assertEqual(self.c.source.calls, [])

    def test_admission_is_recomputed_from_the_publication_comment(self):
        self.assertEqual(self.admission["receipt_id"], self.c.publication["id"])
        edits = [lambda p: p.update(body=p["body"].replace("2026-W51", "2026-W50", 1)),
                 lambda p: p.update(updated_at="2026-12-15T00:00:00Z"),
                 lambda p: p.update(user={"login": "someone", "id": 1, "type": "User"}),
                 lambda p: p.update(html_url=p["html_url"].replace("/issues/1593", "/issues/1592"))]
        for index, edit in enumerate(edits):
            publication = self.edited_publication(edit)
            with self.subTest(case=index):
                self.assertCode("ORACLE_PRODUCER_ADMISSION_INVALID",
                                lambda: sp.admission_for_publication(self.binding, publication))
                self.assertCode("ORACLE_PRODUCER_ADMISSION_INVALID", lambda: self.produce(publication=publication))
        self.assertEqual(self.c.source.calls, [])


class WriterTests(ProducerCase):
    def test_write_once_then_duplicate_noop_leaves_bytes_and_no_temp_files(self):
        produced = self.produce()
        self.assertEqual(sp.write_oracle_settlement(self.repo, produced), "CREATED")
        first = self.stored()
        mtimes = {p: (self.repo / p).stat().st_mtime_ns for p, raw in first.items() if raw is not None}
        self.assertEqual(sp.write_oracle_settlement(self.repo, produced), "DUPLICATE_NOOP")
        self.assertEqual(self.stored(), first)
        self.assertEqual({p: (self.repo / p).stat().st_mtime_ns for p in mtimes}, mtimes)
        self.assertEqual(first[produced.evidence_path], produced.evidence_bytes)
        self.assertFalse([p for p in first if p.endswith(".tmp")])
        self.assertEqual(sorted(p for p, raw in first.items() if raw is not None),
                         sorted([produced.evidence_path, *(path for _, path, _ in produced.raw)]))

    def test_interrupted_earlier_write_is_completed(self):
        produced = self.produce()
        symbol, path, payload = produced.raw[0]
        (self.repo / path).parent.mkdir(parents=True)
        (self.repo / path).write_bytes(payload)
        self.assertEqual(sp.write_oracle_settlement(self.repo, produced), "CREATED")
        self.assertEqual((self.repo / produced.evidence_path).read_bytes(), produced.evidence_bytes)

    def test_missing_legacy_parent_is_refused_and_creates_nothing(self):
        produced = self.produce()
        bare = self.tmp / "bare"
        bare.mkdir()
        self.assertCode("ORACLE_PRODUCER_STORAGE_ROOT_MISSING", lambda: sp.write_oracle_settlement(bare, produced))
        self.assertEqual(list(bare.rglob("*")), [])
        self.assertCode("ORACLE_PRODUCER_STORAGE_ROOT_MISSING",
                        lambda: sp.write_oracle_settlement(self.tmp / "absent", produced))

    def test_symlinks_are_refused_and_nothing_is_written_through_them(self):
        produced = self.produce()
        outside = self.tmp / "outside"
        outside.mkdir()
        (self.repo / cr.EVIDENCE_ROOT).symlink_to(outside, target_is_directory=True)
        self.assertCode("ORACLE_PRODUCER_WRITE_FAILED", lambda: sp.write_oracle_settlement(self.repo, produced))
        self.assertEqual(list(outside.iterdir()), [])
        (self.repo / cr.EVIDENCE_ROOT).unlink()
        (self.repo / cr.EVIDENCE_ROOT).mkdir()
        target = outside / "evidence.json"
        target.write_bytes(produced.evidence_bytes)
        (self.repo / produced.evidence_path).symlink_to(target)
        self.assertCode("ORACLE_PRODUCER_WRITE_FAILED", lambda: sp.write_oracle_settlement(self.repo, produced))
        self.assertFalse((self.repo / cr.RAW_ROOT).exists())

    def test_conflicting_bytes_fail_closed_without_rewriting(self):
        produced = self.produce()
        symbol, path, payload = produced.raw[0]
        (self.repo / path).parent.mkdir(parents=True)
        (self.repo / path).write_bytes(payload + b" ")
        self.assertCode("ORACLE_PRODUCER_WRITE_CONFLICT", lambda: sp.write_oracle_settlement(self.repo, produced))
        self.assertEqual((self.repo / path).read_bytes(), payload + b" ")
        self.assertFalse((self.repo / produced.evidence_path).exists())
        other = self.tmp / "other"
        for parent in ("research/framework_memory/settlement_evidence", "research/framework_memory/settlement_raw"):
            (other / parent).mkdir(parents=True)
        (other / produced.evidence_path).parent.mkdir()
        (other / produced.evidence_path).write_bytes(produced.evidence_bytes.replace(b"}", b" }", 1))
        self.assertCode("ORACLE_PRODUCER_WRITE_CONFLICT", lambda: sp.write_oracle_settlement(other, produced))
        self.assertFalse((other / cr.RAW_ROOT).exists())

    def test_self_consistency_is_checked_before_any_write(self):
        produced = self.produce()
        symbol, path, payload = produced.raw[0]
        doc = json.loads(produced.evidence_bytes)
        stale = json.loads(produced.evidence_bytes)
        stale["legs"]["BTCUSDT"]["source_raw_bytes"] += 1
        tampered = [
            ("raw bytes", "ORACLE_PRODUCER_RAW_HASH_MISMATCH",
             dataclasses.replace(produced, raw=((symbol, path, payload + b" "),))),
            ("evidence path", "ORACLE_PRODUCER_PRODUCED_INVALID", dataclasses.replace(produced, evidence_path=path)),
            ("non-canonical", "ORACLE_PRODUCER_PRODUCED_INVALID",
             dataclasses.replace(produced, evidence_bytes=json.dumps(doc, indent=1).encode())),
            ("stale evidence hash", "ORACLE_PRODUCER_PRODUCED_INVALID",
             dataclasses.replace(produced, evidence_bytes=owner.canon(stale))),
            ("binding hash", "ORACLE_PRODUCER_PRODUCED_INVALID", dataclasses.replace(produced, binding_sha256="0" * 64)),
        ]
        for label, code, bad in tampered:
            with self.subTest(case=label):
                self.assertCode(code, lambda: sp.write_oracle_settlement(self.repo, bad))
                self.assertEqual(self.stored(), {})


class BatchTests(ProducerCase):
    def test_statuses_isolation_and_rerun_without_refetch(self):
        eth = self.binding_for("ETH", 14)
        future = self.binding_for("BTC", 21)
        edited = self.edited_publication(lambda p: p.update(updated_at="2026-12-15T00:00:00Z"))
        pub = self.c.publication
        targets = [(self.binding, pub), (eth, edited), (future, pub)]
        result = sp.produce_due_settlements(self.repo, targets, self.c.source, as_of=self.c.produce_as_of)
        self.assertEqual(result["statuses"], {self.binding["target_key"]: "CREATED", eth["target_key"]: "FAILED",
                                              future["target_key"]: "PENDING_FUTURE_DUE"})
        self.assertEqual(result["errors"], {eth["target_key"]: "ORACLE_PRODUCER_ADMISSION_INVALID"})
        self.assertEqual(result["created"], [self.binding["target_key"]])
        calls = list(self.c.source.calls)
        again = sp.produce_due_settlements(self.repo, targets[:1], self.c.source, as_of=self.c.produce_as_of)
        self.assertEqual(again, {"statuses": {self.binding["target_key"]: "ALREADY_PRESENT"}, "created": [],
                                 "errors": {}})
        self.assertEqual(self.c.source.calls, calls)

    def test_existing_evidence_for_another_binding_or_malformed_fails_closed(self):
        sp.write_oracle_settlement(self.repo, self.produce())
        other = {**self.binding, "manifest_sha256": "f" * 64}
        self.assertCode("ORACLE_PRODUCER_WRITE_CONFLICT", lambda: sp.existing_evidence_matches(self.repo, other))
        result = sp.produce_due_settlements(self.repo, [(other, self.c.publication)], self.c.source,
                                            as_of=self.c.produce_as_of)
        self.assertEqual(result["errors"], {other["target_key"]: "ORACLE_PRODUCER_WRITE_CONFLICT"})
        (self.repo / sp.custody.evidence_path(self.binding["target_key"])).write_bytes(b"{not json")
        self.assertCode("ORACLE_PRODUCER_EXISTING_EVIDENCE_INVALID",
                        lambda: sp.existing_evidence_matches(self.repo, self.binding))

    def test_batch_arguments(self):
        self.assertCode("ORACLE_PRODUCER_TOO_MANY_TARGETS", lambda: sp.produce_due_settlements(
            self.repo, [(self.binding, self.c.publication)] * (sp.MAX_TARGETS + 1), self.c.source,
            as_of=self.c.produce_as_of))
        self.assertCode("ORACLE_PRODUCER_ARGUMENT_INVALID", lambda: sp.produce_due_settlements(
            self.repo, [[self.binding, self.c.publication]], self.c.source, as_of=self.c.produce_as_of))
        self.assertCode("ORACLE_PRODUCER_BINDING_SCHEMA_INVALID", lambda: sp.produce_due_settlements(
            self.repo, [({}, self.c.publication)], self.c.source, as_of=self.c.produce_as_of))
        self.assertEqual(self.stored(), {})


class StoredEvidenceIntegrityTests(ProducerCase):
    """CP037 (#2479/7539357905): stored evidence is ALREADY_PRESENT only when its stored bytes
    verify (contract, authority, admission, canonical digest, exact legs, raw SHA-256 and length,
    regular files). Otherwise the target FAILS typed: no fetch, no rewrite, no created entry, and
    other targets continue. Valid stored bytes still mean present, never settled."""

    def setUp(self):
        super().setUp()
        self.target = self.binding_for("ETHBTC", 14)
        self.key = self.target["target_key"]
        self.evidence = sp.custody.evidence_path(self.key)
        self.btc_leg = sp.custody.raw_path(self.key, "BTCUSDT")

    def redigest(self, edit):
        def apply(repo):
            doc = json.loads((repo / self.evidence).read_bytes())
            edit(doc)
            doc.pop("evidence_sha256")
            doc["evidence_sha256"] = owner.digest(doc)
            (repo / self.evidence).write_bytes(owner.canon(doc))
        return apply

    def symlink_leg(self, repo):
        elsewhere = repo.parent / "elsewhere-leg.json"
        elsewhere.write_bytes((repo / self.btc_leg).read_bytes())
        (repo / self.btc_leg).unlink()
        os.symlink(elsewhere, repo / self.btc_leg)

    def wrong_digest(self, repo):
        doc = json.loads((repo / self.evidence).read_bytes())
        doc["evidence_sha256"] = "0" * 64
        (repo / self.evidence).write_bytes(owner.canon(doc))

    def cases(self):
        leg = lambda repo: repo / self.btc_leg                                   # noqa: E731
        return {
            "missing_leg": lambda repo: leg(repo).unlink(),
            "changed_leg": lambda repo: leg(repo).write_bytes(leg(repo).read_bytes() + b" "),
            "empty_leg": lambda repo: leg(repo).write_bytes(b""),
            "symlink_leg": self.symlink_leg,
            "wrong_evidence_digest": self.wrong_digest,
            "missing_leg_metadata": self.redigest(lambda d: d["legs"]["BTCUSDT"].pop("source_retrieved_at_utc")),
            "wrong_raw_length": self.redigest(
                lambda d: d["legs"]["BTCUSDT"].update(source_raw_bytes=d["legs"]["BTCUSDT"]["source_raw_bytes"] + 1)),
            "extra_leg": self.redigest(lambda d: d["legs"].update(ETHBTC=dict(d["legs"]["BTCUSDT"]))),
            "wrong_authority": self.redigest(lambda d: d["authority"].update(extra=True)),
            "wrong_admission": self.redigest(lambda d: d["admission"].update(receipt_id=d["admission"]["receipt_id"] + 1)),
            "wrong_contract": self.redigest(lambda d: d.update(contract="ANOTHER_EVIDENCE_v1")),
            "noncanonical_bytes": lambda repo: (repo / self.evidence).write_bytes(
                (repo / self.evidence).read_bytes() + b"\n"),
        }

    def reset_storage(self):
        for root in (cr.EVIDENCE_ROOT, cr.RAW_ROOT):
            shutil.rmtree(self.repo / root, ignore_errors=True)
        self.assertEqual(sp.write_oracle_settlement(self.repo, self.produce(binding=self.target)), "CREATED")

    def test_corrupt_stored_target_fails_typed_without_fetch_or_rewrite(self):
        btc_url = owner.binance_request("BTCUSDT", owner.parse_dt(self.binding["target_at_utc"]))[0]
        for name, corrupt in self.cases().items():
            with self.subTest(case=name):
                self.reset_storage()
                corrupt(self.repo)
                before = {p: raw for p, raw in self.stored().items() if self.key in p}
                self.c.source.calls.clear()
                result = sp.produce_due_settlements(
                    self.repo, [(self.target, self.c.publication), (self.binding, self.c.publication)],
                    self.c.source, as_of=self.c.produce_as_of)
                self.assertEqual(result["statuses"], {self.key: "FAILED", self.binding["target_key"]: "CREATED"})
                self.assertEqual(result["errors"], {self.key: "ORACLE_PRODUCER_EXISTING_EVIDENCE_INVALID"})
                self.assertEqual(result["created"], [self.binding["target_key"]])
                self.assertEqual(self.c.source.calls, [btc_url])          # only the other target was fetched
                self.assertEqual({p: raw for p, raw in self.stored().items() if self.key in p}, before)
                shutil.rmtree(self.repo / cr.EVIDENCE_ROOT)
                shutil.rmtree(self.repo / cr.RAW_ROOT)

    def test_valid_stored_target_is_present_without_fetch(self):
        self.reset_storage()
        self.c.source.calls.clear()
        self.assertIs(sp.existing_evidence_matches(self.repo, self.target), True)
        result = sp.produce_due_settlements(self.repo, [(self.target, self.c.publication)], self.c.source,
                                            as_of=self.c.produce_as_of)
        self.assertEqual(result, {"statuses": {self.key: "ALREADY_PRESENT"}, "created": [], "errors": {}})
        self.assertEqual(self.c.source.calls, [])
        other = {**self.target, "manifest_sha256": "f" * 64}                 # binding conflict stays its own code
        self.assertCode("ORACLE_PRODUCER_WRITE_CONFLICT", lambda: sp.existing_evidence_matches(self.repo, other))


class AcquisitionClockTests(ProducerCase):
    """CP036 (#2479/7539288487): a truthful live source stamps its receipt AFTER the fixed due
    cutoff, which `retrieved <= as_of` alone always refuses. An optional trusted batch clock
    bounds each read instead: cutoff <= started <= retrieved <= upper. Replay (no clock) is
    unchanged. The clock is local, not authenticated provenance."""

    def setUp(self):
        super().setUp()
        self.target = self.binding_for("ETHBTC", 14)
        self.cutoff = self.c.produce_as_of
        self.ms = timedelta(milliseconds=1)

    def source(self, btc_delay, eth_delay):
        stamp = lambda delay: (lambda r: dataclasses.replace(r, retrieved_at=self.cutoff + delay))  # noqa: E731
        return syn.FixtureKlineSource(self.c.fx["observations"],
                                      overrides={"BTCUSDT": stamp(btc_delay), "ETHUSDT": stamp(eth_delay)})

    def clock(self, *offsets, cutoff=None):
        values = iter([self.cutoff + offset if isinstance(offset, timedelta) else offset for offset in offsets])
        return sp.AcquisitionClock(cutoff or self.cutoff, lambda: next(values))

    def live(self, source, clock):
        return sp.produce_oracle_settlement(self.target, self.c.publication, source, as_of=self.cutoff,
                                            observation_clock=clock)

    def test_replay_without_a_clock_is_unchanged(self):
        self.assertCode("ORACLE_PRODUCER_OBSERVATION_AFTER_AS_OF",
                        lambda: self.produce(self.source(self.ms, 2 * self.ms), binding=self.target))
        produced = self.produce(self.source(timedelta(0), timedelta(0)), binding=self.target)
        self.assertEqual(produced, self.produce(self.source(timedelta(0), timedelta(0)), binding=self.target))

    def test_live_two_leg_acquisition_after_the_cutoff_is_accepted(self):
        ms = self.ms
        produced = self.live(self.source(ms, 500 * ms), self.clock(0 * ms, 2 * ms, 2 * ms, 600 * ms))
        legs = json.loads(produced.evidence_bytes)["legs"]
        self.assertEqual(legs["BTCUSDT"]["source_retrieved_at_utc"], owner.iso(self.cutoff + ms))
        self.assertEqual(legs["ETHUSDT"]["source_retrieved_at_utc"], owner.iso(self.cutoff + 500 * ms))
        clock = self.clock(0 * ms, 2 * ms, 2 * ms, 600 * ms)
        result = sp.produce_due_settlements(self.repo, [(self.target, self.c.publication)],
                                            self.source(ms, 500 * ms), as_of=self.cutoff, observation_clock=clock)
        self.assertEqual(result["statuses"], {self.target["target_key"]: "CREATED"})

    def test_clock_refusals_are_typed(self):
        ms = self.ms
        naive = (self.cutoff + ms).replace(tzinfo=None)
        cases = {
            "ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID": [
                (self.source(ms, 500 * ms), self.clock(-ms, 2 * ms, 2 * ms, 600 * ms)),       # before the cutoff
                (self.source(ms, 500 * ms), self.clock(naive, 2 * ms, 2 * ms, 600 * ms)),     # naive
                (self.source(ms, 500 * ms), self.clock(2 * ms, 3 * ms, 3 * ms, 600 * ms)),    # cached, before read
                (self.source(ms, 500 * ms), self.clock(0 * ms, 2 * ms, ms, 600 * ms)),        # cross-leg regression
                (self.source(ms, 500 * ms), self.clock(0 * ms)),                              # clock fails
            ],
            "ORACLE_PRODUCER_OBSERVATION_AFTER_AS_OF": [
                (self.source(5 * ms, 500 * ms), self.clock(0 * ms, 2 * ms, 6 * ms, 600 * ms)),  # after upper
            ],
        }
        for code, runs in cases.items():
            for index, (source, clock) in enumerate(runs):
                with self.subTest(code=code, case=index):
                    self.assertCode(code, lambda: self.live(source, clock))
        self.assertCode("ORACLE_PRODUCER_ARGUMENT_INVALID",
                        lambda: sp.AcquisitionClock(self.cutoff.replace(tzinfo=None), lambda: self.cutoff))
        self.assertCode("ORACLE_PRODUCER_ARGUMENT_INVALID",
                        lambda: self.live(self.source(ms, ms), object()))

    def test_not_due_reads_no_clock_and_fetches_nothing(self):
        read = mock.Mock(side_effect=AssertionError("clock read"))
        early = owner.parse_dt(self.target["target_at_utc"]) - self.ms
        source = self.source(self.ms, self.ms)
        self.assertCode("ORACLE_PRODUCER_NOT_DUE", lambda: sp.produce_oracle_settlement(
            self.target, self.c.publication, source, as_of=early, observation_clock=sp.AcquisitionClock(early, read)))
        self.assertEqual((source.calls, read.called), ([], False))


class ManifestAndCliTests(ProducerCase):
    def test_manifest_round_trips_through_the_custody_parser(self):
        keys = [self.binding_for("ETH", 14)["target_key"], self.binding["target_key"]]
        bound = {"run_id": 48500000101, "run_attempt": 1}
        raw = sp.produced_manifest_bytes(keys, **bound)
        self.assertEqual(cr.parse_produced(raw, **bound), sorted(keys))
        self.assertEqual(raw, sp.produced_manifest_bytes(list(reversed(keys)), **bound))
        self.assertEqual(cr.parse_produced(sp.produced_manifest_bytes([], **bound), **bound), [])
        self.assertCode("ORACLE_PRODUCER_PRODUCED_INVALID", lambda: sp.produced_manifest_bytes(["not-a-key"], **bound))
        self.assertCode("ORACLE_PRODUCER_PRODUCED_INVALID", lambda: sp.produced_manifest_bytes(keys, run_id=0, run_attempt=1))
        # The list names its run attempt: another run or attempt reading it is refused.
        for other in ({"run_id": 48500000102, "run_attempt": 1}, {"run_id": 48500000101, "run_attempt": 2}):
            with self.assertRaises(cr.CustodyError) as caught:
                cr.parse_produced(raw, **other)
            self.assertEqual(caught.exception.code, "ORACLE_CUSTODY_PRODUCED_RUN_MISMATCH")

    def test_cli_refuses_until_production_wiring_and_writes_nothing(self):
        produced = self.tmp / "produced.json"
        for now, code in (("2026-12-28T12:00:00Z", "ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED"),
                          ("not-a-time", "ORACLE_PRODUCER_ARGUMENT_INVALID")):
            out, err = io.StringIO(), io.StringIO()
            # The default-off case: independent of a switch the calling process may have on.
            with mock.patch.dict(os.environ), redirect_stdout(out), redirect_stderr(err):
                os.environ.pop("CN_ORACLE_RECEIPT_FOLLOWUP", None)
                status = sp.main(["produce", "--repo-root", str(self.repo), "--now-utc", now,
                                  "--run-id", "48500000101", "--run-attempt", "1", "--produced", str(produced)])
            self.assertEqual((status, out.getvalue(), err.getvalue()), (2, "", code + "\n"))
            self.assertFalse(produced.exists())
        self.assertEqual(self.stored(), {})

    def test_cli_script_entry_point_refuses_in_an_isolated_interpreter(self):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONHASHSEED": "0", "HOME": str(self.tmp)}
        proc = subprocess.run([sys.executable, "-I", str(PRODUCER_SOURCE), "produce", "--repo-root", str(self.repo),
                               "--now-utc", "2026-12-28T12:00:00Z", "--run-id", "48500000101", "--run-attempt", "1",
                               "--produced", str(self.tmp / "p.json")],
                              cwd=self.tmp, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                         (2, "", "ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED\n"))
        self.assertFalse((self.tmp / "p.json").exists())


class StaticBoundaryTests(unittest.TestCase):
    def test_producer_has_no_network_client_or_price_fetch(self):
        source = PRODUCER_SOURCE.read_text()
        for forbidden in ("urlopen", "urllib", "http.client", "requests", "socket", "fetch_bytes",
                          "source_observation", "subprocess", "os.system"):
            self.assertNotIn(forbidden, source)

    def test_oracle_code_and_tests_carry_no_writer_or_forgery_tokens(self):
        # The S1 lane scanner's own patterns. Wiring that needs them lives only in the
        # owner-gated .patch.txt proposals, which this PR does not apply. One custody exception, by
        # design and stated in the README: the REST base constant of the read-only custody
        # client (R4, GET only, no credential), which the scanner counts as a writer token
        # (x10). Match it exactly and account separately for the pre-existing fixture.
        paths = sorted([*(ROOT / "scripts/oracle").glob("*.py"), *(ROOT / "tests/oracle").glob("*.py"),
                        *(ROOT / "tests/oracle/fixtures").glob("*.json"),
                        ROOT / "research/oracle/custody_transport_a/README.md"])
        self.assertTrue(paths)
        hits = []
        sources = {path: path.read_bytes() for path in paths}
        for path in paths:
            for line in sources[path].decode("utf-8").splitlines():
                for pattern in (s1._WRITER_RE, s1._FORGERY_RE):
                    match = pattern.search(line)
                    if match:
                        hits.append((path.relative_to(ROOT).as_posix(), line, match.group(0)))
        allowed = [(path, line, token) for path, line, token in hits
                   if path == "scripts/oracle/custody_readers_v1.py" and line == f'_API_ROOT = "https://{token}/repos/"']
        self.assertEqual(len(allowed), 1, hits)
        # Main #2509 also tests an isolated temporary history. Require its
        # reviewed bytes and both known fixture statements, never a path exemption.
        history = "tests/oracle/test_oracle_historical_binding.py"
        self.assertIn(ROOT / history, paths)
        historical = sources[ROOT / history]
        self.assertEqual(hashlib.sha256(historical).hexdigest(),
                         "8d264f364ace48587060f2b58b91a3f67f437217c8b526a7f0b6744dcdbe4439")
        lines = historical.decode("utf-8").splitlines()
        expected = []
        for number in (37, 51):
            line = lines[number - 1]
            match = s1._WRITER_RE.search(line)
            self.assertIsNotNone(match)
            expected.append((history, line, match.group(0)))
        self.assertEqual([hit for hit in hits if hit not in allowed], expected)


if __name__ == "__main__":
    unittest.main()
