"""Separate offline controls for the existing publisher and both document selectors."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import subprocess
import sys
import unittest
from unittest import mock

from scripts.api_agent import adaptive_decision_miss_auditor as audit
from scripts.api_agent import evidence_gap_validation_auditor as evidence
from scripts.research import m6_publication as publish
from scripts.research import m6_verified as m
from tests.research import test_m6_verified as fixture


class Capacity(unittest.TestCase):
    def test_replay_warnings_stay_out_of_the_step_output(self):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            publish.warn_capacity("input bytes", 128 * m.MIB, publish.MAX_INPUT_BYTES)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("::warning title=M6 capacity::input bytes", stderr.getvalue())

    def test_total_input_warns_before_the_hard_stop_without_dropping_files(self):
        body = b"abc"
        blob = m.identity(body)["blob"]
        frame = blob.encode() + b" blob 3\n" + body + b"\n"
        files = {"first": blob, "second": blob}
        for limit in (13, 12, 6, 5):
            with self.subTest(limit=limit), TemporaryDirectory() as tmp, \
                    mock.patch.object(publish, "MAX_INPUT_BYTES", limit), \
                    mock.patch.object(publish, "git", side_effect=[b"3\n3\n", frame * 2]) as read, \
                    mock.patch("builtins.print") as output:
                root = Path(tmp)
                if limit < 6:
                    with self.assertRaisesRegex(m.InvalidGeneration, "incomplete source"):
                        publish.materialize(root, root, files)
                    self.assertEqual(read.call_count, 1)
                    self.assertEqual(list(root.iterdir()), [])
                    continue
                publish.materialize(root, root, files)
                self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()},
                                 {name: body for name in files})
                if limit > 12:
                    output.assert_not_called()
                else:
                    self.assertEqual(output.call_count, 1)
                    self.assertIn(f"::warning title=M6 capacity::input bytes 6/{limit}",
                                  output.call_args.args[0])


class Binding(unittest.TestCase):
    def setUp(self):
        case = fixture.Publication()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.root, self.req, self.report, self.clock = case.root, case.req, case.report, case.clock
        m.stage(self.root, self.report, self.req)
        self.target = self.root/m.TARGET
        self.docs = self.root/"research/framework_memory"
        self.other = self.docs/"other.json"
        self.other.write_bytes(m.canonical({"forecast": "unit"}))
        os.utime(self.target,(1500000000,1500000000))

    def test_page_pressure_preserves_the_verified_pointer_and_aggregate_guard(self):
        source = m.Reader(self.req).source
        pages = [p for p in self.target.parent.iterdir() if p != self.target]
        size = sum(p.stat().st_size for p in pages)
        with mock.patch.object(m, "MAX_FILES", 2 * len(pages)), \
                mock.patch.object(m, "MAX_SOURCE", 2 * size), mock.patch("builtins.print") as output:
            digest = publish.publication_digest(self.report, source)
            self.assertEqual(digest, m.digest(self.target.read_bytes()))
            notices = [call.args[0] for call in output.call_args_list]
            self.assertTrue(any(f"page count {len(pages)}/{2 * len(pages)}" in x for x in notices))
            self.assertTrue(any(f"page bytes {size}/{2 * size}" in x for x in notices))
        with mock.patch.object(m, "MAX_SOURCE", size - 1), self.assertRaises(m.InvalidGeneration):
            publish.publication_digest(self.report, source)

    def test_older_than_both_caps(self):
        for caller in (audit.docs, evidence.recent_docs):
            result = caller([self.docs], 1, m6_request=self.req)
            self.assertEqual([str(self.other)], [r["path"] for r in result])
            with self.assertRaises(m.InvalidGeneration):
                caller([self.docs], 1)

    def test_off_cap_missing_or_mutated_is_fatal(self):
        page = next(self.target.parent.glob("*.jsonl"))
        raw = page.read_bytes()
        for caller in (audit.docs, evidence.recent_docs):
            for b in (b"",raw+raw,raw[:-1]):
                page.write_bytes(b)
                with self.assertRaises(m.InvalidGeneration):
                    caller([self.docs], 1, m6_request=self.req)
            page.unlink()
            with self.assertRaises((m.InvalidGeneration, OSError)):
                caller([self.docs], 1, m6_request=self.req)
            page.write_bytes(raw)

    def test_duplicate_root_or_missing_pointer(self):
        for caller in (audit.docs, evidence.recent_docs):
            with self.assertRaises(m.InvalidGeneration):
                caller([self.docs,self.docs], 2, m6_request=self.req)
        self.target.unlink()
        for caller in (audit.docs, evidence.recent_docs):
            with self.assertRaises(m.InvalidGeneration):
                caller([self.docs], 1, m6_request=self.req)

    def test_recheck_after_actual_document_load(self):
        loader = m.document_loader([self.docs],[self.other,self.target],self.req)
        self.assertEqual(loader(self.other)["forecast"], "unit")
        self.target.write_bytes(self.target.read_bytes()+b" ")
        with self.assertRaises(m.InvalidGeneration):
            loader.finish()

    def test_legacy_command_cannot_rewrite_a_published_roster(self):
        old = self.target.read_bytes()
        result = subprocess.run([sys.executable,"-I","-B",str(Path(fixture.producer.__file__).resolve()),
                                 "--repo-root",str(self.root),"--output",str(self.target)],
                                capture_output=True,env={"PATH":os.environ["PATH"]},timeout=30)
        self.assertNotEqual(result.returncode,0)
        self.assertIn(b"M6_ACTIVE_REQUIRES_STAGING",result.stderr)
        self.assertEqual(self.target.read_bytes(),old)

    def test_locator_is_typed_and_distinct_from_completed_job(self):
        data = m.decode(self.req.proof)["source"]
        ctx = dict(key="operate",attempt=1,workflow_commit=data["source"])
        data["execution"] = ctx
        with self.assertRaises(m.InvalidGeneration):
            m.check_source(data)
        del data["job"]
        m.check_source(data)
        for k,v in (("key","other"),("attempt",False),("attempt",0),("workflow_commit","0"*40)):
            with self.assertRaises(m.InvalidGeneration):
                m.check_source(dict(data,execution={**ctx,k:v}))

    def test_staging_is_single_use_and_does_not_sweep_unknowns(self):
        with TemporaryDirectory() as name:
            folder = Path(name)/"transaction"
            folder.mkdir()
            publish.durable(folder,"plan",{"value":1})
            with self.assertRaises(FileExistsError):
                publish.durable(folder,"plan",{"value":2})
            publish.durable(folder,"consumer",{})
            publish.durable(folder,"extra",{})
            with self.assertRaises(m.InvalidGeneration):
                publish.cleanup(folder)
            self.assertEqual(sorted(p.name for p in folder.iterdir()),["consumer","extra","plan"])

    def test_no_valid_context_for_another_job(self):
        settings = dict(GITHUB_JOB="operate", GITHUB_RUN_ID="1", GITHUB_RUN_ATTEMPT="1",
                        GITHUB_WORKFLOW_SHA="1"*40)
        for key,value in (("GITHUB_JOB","other"),("GITHUB_RUN_ID","0"),("GITHUB_RUN_ATTEMPT","-1"),
                          ("GITHUB_WORKFLOW_SHA","2"*39)):
            with mock.patch.dict(os.environ,{**settings,key:value},clear=True):
                with self.assertRaises(ValueError):
                    m.job()

    def test_original_governor_document_selected_again(self):
        req = m.Request(self.req.proof,self.req.expected_sha256,checkout_id="1"*40)
        r = m.Reader(req)
        old = dict(path=m.TARGET.as_posix(),status="PASS",sha256=r.legacy["sha256"])
        binding = m.governor_binding(r)
        v = {"contract":"EDGE_COMPOUND_GOVERNOR_v1","source_bindings":{"m6_events":binding}}
        seen = m.audit_view(Path(publish.GOV_RESULT),v,req)
        self.assertEqual(seen["source_bindings"]["m6_events"],old)
        self.assertNotEqual(binding["sha256"],old["sha256"])

    def test_governor_annotation_cannot_rename_the_source(self):
        req = m.Request(self.req.proof,self.req.expected_sha256,checkout_id="1"*40)
        binding = m.governor_binding(m.Reader(req))
        v = {"contract":"EDGE_COMPOUND_GOVERNOR_v1","source_bindings":{"m6_events":binding}}
        binding["source_commit"] = "2"*40
        with self.assertRaises(m.InvalidGeneration):
            m.audit_view(Path(publish.GOV_RESULT),v,req)
        del binding["contract"]
        with self.assertRaises(m.InvalidGeneration):
            m.audit_view(Path(publish.GOV_RESULT),v,req)

    def test_bad_freeze_cannot_disappear_in_the_staged_build(self):
        malformed = self.root/fixture.producer.FREEZES/"CMP-malformed.json"
        malformed.write_bytes(b"{")
        self.assertEqual(fixture.producer.build(self.root,self.clock)["event_count"],1)
        with self.assertRaises(ValueError):
            fixture.producer.build(self.root,self.clock,strict=True)

    def test_error_on_an_existing_tape_is_not_absence(self):
        t = self.clock
        tape = self.root/next(fixture.producer.hourly_paths(t,t))
        tape.parent.mkdir(parents=True)
        tape.write_bytes(b"\xff\xfe")
        with self.assertRaises(UnicodeError):
            fixture.producer.load_tape(self.root,t,t,strict=True)

    def test_selector_receipt_depends_on_the_exact_ranked_set(self):
        trace = dict(ranked_sha256="2"*64,total=3,prefix=2)
        req = m.Request(self.req.proof,self.req.expected_sha256,checkout_id="1"*40,trace=trace)
        with mock.patch.object(m,"checkout"), mock.patch.object(m,"read_binding",return_value="3"*64):
            args = ([1,2],[1],"4"*64,"5"*64)
            x = m.selection(req,*args)
            self.assertEqual(set(x),{"m6_selection_sha256"})
            self.assertNotEqual(x,m.selection(req,[2,1],*args[1:]))
            trace["ranked_sha256"]="6"*64
            self.assertNotEqual(x,m.selection(req,*args))

    def test_local_success_is_not_readback(self):
        with mock.patch.object(publish,"rev",side_effect=["1"*40,"2"*40]):
            with self.assertRaises(m.InvalidGeneration):
                publish.readback(self.root,"1"*40)

    def test_derived_reads_must_veto_rebase(self):
        base = "a"*40
        head = "b"*40
        first = (head+" "+base+"\n").encode()
        for path in ("03_DAILY_CAPTURE_LOGS/breadth_rich/2026/observation.json",
                     "04_MARKET_LEARNING/handlekompas/official/outcomes/x.json",
                     "research/framework_memory/m6_warning_events/events-20261227-0000.jsonl",
                     "03_DAILY_CAPTURE_LOGS/hourly/2026/12/2026-12-27.csv",
                     "scripts/research/m6_verified.py"):
            with mock.patch.object(publish,"git",side_effect=[first,path.encode()+b"\0"]):
                with self.assertRaises(m.InvalidGeneration):
                    publish.intervening(self.root,base,head)

    def test_audit_only_dependency_changes_the_race_outcome(self):
        base = "a"*40
        head = "b"*40
        first = (head+" "+base+"\n").encode()
        path = b"03_WEEKLY_OPERATIONS/isolated-unit.json\0"
        with mock.patch.object(publish,"git",side_effect=[first,path]):
            publish.intervening(self.root,base,head)
        with mock.patch.object(publish,"git",side_effect=[first,path]):
            with self.assertRaises(m.InvalidGeneration):
                publish.intervening(self.root,base,head,("03_WEEKLY_OPERATIONS",))

    def test_standalone_format_and_strict_replay_are_lossless(self):
        report = self.root/"outside.json"
        for strict in (False, True):
            cmd = [sys.executable, "-I", "-B", str(Path(fixture.producer.__file__).resolve()),
                   "--repo-root", str(self.root), "--output", str(report),
                   "--now-utc", self.report["generated_at_utc"]]
            subprocess.run(cmd + (["--strict-inputs"] if strict else []), check=True,
                           capture_output=True, env={"PATH":os.environ["PATH"]}, timeout=30)
            self.assertEqual(report.read_bytes(), m.encode(self.report, strict)+b"\n")
            self.assertEqual(m.projection(self.target,self.req), self.report)

    def test_full_inventory_change_alone_is_not_a_publication(self):
        prior = m.decode(self.req.proof)
        prior["source"]["execution"] = {}
        source = dict(prior["source"], membership_sha256=m.digest(b"different unused tape"))
        observed = dict(self.report, generated_at_utc="2026-10-06T17:00:01Z")
        with mock.patch.object(publish, "rev", return_value="3"*40):
            self.assertTrue(publish.unchanged(self.root, observed, source, prior))
            for field in ("producer", "workflow", "receiver"):
                with self.assertRaises(m.InvalidGeneration):
                    publish.unchanged(self.root, observed, dict(source, **{field:"1"*40}), prior)
        for lookups in (["1","2"], ["1","1","2","3"]):
            with mock.patch.object(publish, "rev", side_effect=lookups):
                with self.assertRaises(m.InvalidGeneration):
                    publish.unchanged(self.root, observed, source, prior)

    def test_clock_normalization_does_not_erase_bound_data(self):
        prior = m.decode(self.req.proof)
        event, = self.report["events"]
        for field, value in (("source_hash", "4"*64), ("outcome_tape_bindings", [{"sha256":"3"*64}]),
                             ("horizons", {}), ("independent_family_weight", False)):
            report = dict(self.report, events=[dict(event, **{field:value})])
            self.assertFalse(publish.unchanged(self.root, report, prior["source"], prior))
        other = dict(event, event_id="other")
        report = dict(self.report, events=[event, other], event_count=2)
        prior["logical_sha256"] = m.digest(m.canonical(report))
        report["events"].reverse()
        self.assertFalse(publish.unchanged(self.root, report, prior["source"], prior))

    def test_unchecked_roster_cannot_be_reused_as_a_no_op(self):
        plan = dict(checkout="1"*40, tree="2"*40, run=1, attempt=1, workflow="3"*40,
                    checked_cutoff=self.report["generated_at_utc"], proof_sha256=self.req.expected_sha256)
        with TemporaryDirectory() as name, mock.patch.object(m, "source_members",
                return_value=({}, {"membership_sha256":"5"*64})), mock.patch.object(m, "tree_request") as read:
            for metadata in ({}, {"checked_membership":""}, {"checked_membership":"4"*64}):
                (Path(name)/"plan").write_bytes(m.canonical({**plan, **metadata}))
                with self.assertRaises(m.InvalidGeneration):
                    m.transaction(self.root, plan["checkout"], Path(name))
            read.assert_not_called()

    def test_settled_horizons_survive_successor(self):
        def event(key):
            return dict(event_id=key, knowledge_timestamp="t", compass_id=key, source_path="p",
                        source_hash="s", horizons={k: dict(target_at_utc=k, maturity_state="PENDING")
                                                   for k in m.HORIZONS})
        a, b = event("a"), event("b")
        a["horizons"]["24h"].update(maturity_state="MATURED", value=1)
        partial = a["horizons"]["14d"]
        partial.update(maturity_state="UNKNOWN_INCOMPLETE_ASSET_PATH",
                       BTC={"state": "MATURED", "value": 7}, ETH={"state": "UNKNOWN"})
        prior = {e["event_id"]: publish.occurrence(e) for e in (a, b)}
        partial.update(maturity_state="MATURED", ETH={"state": "MATURED", "value": 9})
        b["horizons"]["72h"].update(maturity_state="MATURED", value=2)
        b["outcome_tape_bindings"] = ["updated"]
        publish.check_successor(prior, [a, b, event("c")])
        for rows in ([a], [b, a], [a, b, b]):
            with self.assertRaises(m.InvalidGeneration):
                publish.check_successor(prior, rows)
        for key, change in (("24h", {"value": 2}), ("24h", {"maturity_state": "PENDING"}),
                            ("7d", {"target_at_utc": "changed"}),
                            ("14d", {"BTC": {"state": "MATURED", "value": 8}})):
            h = a["horizons"]
            bad = dict(a, horizons={**h, key: {**h[key], **change}})
            with self.assertRaises(m.InvalidGeneration):
                publish.check_successor(prior, [bad, b])

    def test_receipt_requires_actual_material_change(self):
        target = self.root / publish.GOV_RESULT
        features = self.root / fixture.governor.PATHS["edge_features"]
        features.parent.mkdir(parents=True)
        features.write_bytes(m.canonical(dict(rows=[])))
        state = fixture.governor.build(self.root, target, target.parent / "history",
                                       self.clock, m6_request=self.req)
        self.assertTrue(state["material_delta"])
        def git(*args):
            return subprocess.check_output(["git", "-c", "user.name=Fixture",
                "-c", "user.email=fixture@example.invalid", *args], cwd=self.root).decode().strip()
        def commit():
            git("commit", "-qm", "fixture", "--allow-empty")
            return git("rev-parse", "HEAD")
        git("init", "-q")
        empty = commit()
        git("add", "--", publish.GOV_RESULT)
        missing = commit()
        git("add", "--", str(target.parent / "history"))
        exact = commit()
        git("add", "--", "research/framework_memory/other.json")
        unrelated = commit()
        git("update-index", "--chmod=+x", "--", publish.GOV_RESULT)
        executable = commit()
        plan = dict(run=1, attempt=1, workflow="3"*40)
        ctx = dict(attempt=1, workflow_commit=plan["workflow"])
        def check(before, commits, material):
            receipt = dict(checkout=before, proof=self.req.expected_sha256, material=material,
                           semantic=state["semantic_fingerprint"] if material else None,
                           output=m.digest(target.read_bytes()), plan=m.digest(m.canonical(plan)))
            with TemporaryDirectory() as td, mock.patch.object(m, "transaction", return_value=(plan, self.req)):
                publish.durable(Path(td), "consumer", receipt)
                publish.validate(self.root, before, Path(td), 1, ctx, committed_at=commits)
        check(empty, (exact,), True)
        check(exact, (), False)
        check(exact, (unrelated,), False)
        for args in ((missing, (), False), (exact, (unrelated,), True),
                     (exact, (executable,), False), (empty, (executable,), True),
                     (executable, (), False)):
            with self.subTest(case=args), self.assertRaises(m.InvalidGeneration):
                check(*args)

    def test_material_receipt_survives_every_tree(self):
        blob = "1" * 40
        commits = ("2"*40, "3"*40, "4"*40)
        saved = dict(material_delta=True, generated_at_utc="2026-12-29T10:08:41Z",
                     prior_false_bootstrap_supersession=None, semantic_fingerprint="a"*64)
        path = b"research/framework_memory/edge_compound_governor/history/2026/12/29/aaaaaaaaaaaaaaaa.json"
        added = b"A\0" + path + b"\0"
        entry = b"100644 blob " + blob.encode() + b"\t" + path + b"\0"
        def run(results, state=saved, revisions=commits):
            with mock.patch.object(publish, "git", side_effect=results) as read:
                publish.check_governor_history(self.root, "5"*40, revisions, state, blob)
                self.assertEqual(read.call_count, len(results))
        run([added, entry] * 3)
        run([b"", entry] * 3)
        run([b""] * 3, None)
        for i in range(3):
            for bad in (b"", entry.replace(b"100644", b"120000"), entry.replace(b"1111", b"2222")):
                with self.assertRaises(m.InvalidGeneration):
                    run([added, entry] * i + [added, bad] + [added, entry] * (2-i))
        with self.assertRaises(m.InvalidGeneration):
            run([added.replace(b"A", b"M", 1), entry] + [added, entry] * 2)
        with self.assertRaises(m.InvalidGeneration):
            run([added, b"", b""], None)
        with self.assertRaises(m.InvalidGeneration):
            run([], saved, ())

    def test_import_requires_the_reviewed_first_parent_transition(self):
        self.assertEqual(m.IMPORT_BOUNDARY, m.V1_PUBLICATION)
        source = {"source":m.IMPORT_SOURCE, "legacy":{"blob":"1"*40}}
        req = m.Request(b"unit", m.IMPORT)
        with mock.patch.object(m,"last_publication",return_value="3"*40), \
                mock.patch.object(m,"rev",return_value="1"*40):
            with self.assertRaisesRegex(m.InvalidGeneration,"unexpected M6 predecessor"):
                m.check_transfer(self.root, "4"*40, req, source)
        with mock.patch.object(m,"last_publication",return_value=m.IMPORT_BOUNDARY), \
                mock.patch.object(m,"rev",return_value="1"*40):
            m.check_transfer(self.root, "4"*40, req, source)
            for other in ({"legacy":source["legacy"]}, dict(source, source=m.HISTORY_SOURCE),
                          dict(source, source="2"*40)):
                with self.assertRaisesRegex(m.InvalidGeneration,"not original V1 transfer"):
                    m.check_transfer(self.root, "4"*40, req, other)

    def test_evidence_checkout_clock_is_only_a_read_observation(self):
        for size in (4, 60000):
            value = {"first_known_utc":"2026-09-11T17:20:00Z","mtime_utc":"source value",
                     "body":"x"*size}
            doc = {"path":"x.json","sha256":evidence.sh(value),"value":value,
                   "mtime_utc":"2026-10-13T13:00:00Z"}
            other = dict(doc,mtime_utc="2026-12-27T19:01:41.123456Z")
            def context(d):
                return evidence.build_context([], [d], 20000, 3000, checkout_times=True)
            a, budget = context(doc)
            self.assertEqual((a, budget), context(other))
            self.assertNotEqual(evidence.sh(doc), evidence.sh(other))
            item, = a["evidence_documents"]
            self.assertNotIn("mtime_utc", item)
            self.assertEqual(item["sha256"], evidence.sh(value))
            if size == 4:
                self.assertEqual(item["value"], value)
            changed = dict(value, first_known_utc="2026-10-18T17:20:00Z")
            self.assertNotEqual(a, context(dict(doc, value=changed,sha256=evidence.sh(changed)))[0])

    def test_checkout_time_removal_does_not_buy_more_context(self):
        docs = []
        for i in range(40):
            value = {"id":i, "body":"x"*800}
            docs.append({"path":str(i)+".json","mtime_utc":"2026-12-27T19:01:41.123456Z",
                         "value":value,"sha256":evidence.sh(value)})
        prior = evidence.build_context([], docs, 20000, 3000)[0]
        current = evidence.build_context([], docs, 20000, 3000, checkout_times=True)[0]
        paths = lambda c:[d["path"] for d in c["evidence_documents"]]
        self.assertEqual(paths(prior), paths(current))
        self.assertLess(len(paths(current)), len(docs))
