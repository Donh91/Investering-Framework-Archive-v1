import copy
import json
import importlib.util
import pathlib
import unittest

PATH = pathlib.Path(__file__).resolve().parents[2] / "scripts/orchestration/s1_chief_handoff_v1.py"
SPEC = importlib.util.spec_from_file_location("s1_chief_handoff_v1", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


# Older diagnostic fixtures intentionally lack native classifier evidence.
# Legacy replay is explicit and cannot be mistaken for a full native census.
def legacy_handoff(*args):
    return MODULE.handoff(*args, require_native=False)


def legacy_completion(*args):
    return MODULE.completion(*args, require_native=False)


def legacy_build_checks(*args):
    return MODULE.build_checks(*args, require_native=False)

HEAD = "a" * 40
CLOCK = "2026-12-18T21:15:00Z"


def entry(pr=5, head=HEAD, risk="HIGH_IMPACT"):
    return {"open": [], "n": pr, "head": head, "lane": {"risk_floor": "LOW"},
            "thin": {"risk": risk}, "item": None}


def fixture():
    common = dict(main="f" * 40, run_id=50383416848, run_attempt=1,
                  generated_at=CLOCK)
    decision = dict(common, schema="S1_DECISION_V1", observer="S1_OBSERVER_v10",
                    pins_ok=True, expires_at="2026-12-18T22:00:00Z")
    brief = dict(common, schema="S1_TICK_BRIEF_V1", complete=True, prs=[entry()],
                 repo={"full_name": MODULE.REPO, "id": 1289482022, "identity": True})
    return decision, brief


class HandoffTest(unittest.TestCase):
    def test_exact_native_shape_is_advisory_only(self):
        d, b = fixture()
        result = legacy_handoff(d, b, CLOCK)
        self.assertEqual(result["status"], "SHADOW_ONLY")
        self.assertEqual(result["authority"], "NONE")
        self.assertFalse(result["merge_authorized"])
        self.assertFalse(result["owner_approval_requested"])
        self.assertEqual([x["pr"] for x in result["cases"]], [5])

    def test_four_invalid_snapshot_bindings(self):
        d, b = fixture()
        for field, value in (("run_attempt", True), ("run_attempt", 1.0),
                             ("run_attempt", 2), ("run_id", float(d["run_id"]))):
            with self.subTest(field=field, value=value):
                self.assertEqual(legacy_handoff(d, dict(b, **{field: value}), CLOCK)["status"],
                                 "UNVERIFIED")
        b["repo"]["identity"] = 1
        self.assertEqual(legacy_handoff(d, b, CLOCK)["status"], "UNVERIFIED")

    def test_fork_and_missing_detail_preserve_other_high_cases(self):
        d, b = fixture()
        b["prs"] += [{"n": 6, "head": "b" * 40, "skip": "B1:fork_head"},
                     {"n": 7, "head": "c" * 40, "lane": {"risk_floor": "LOW"}},
                     {"n": 8, "skip": "NOT_READ"}]
        r = legacy_handoff(d, b, CLOCK)
        self.assertEqual(r["status"], "SHADOW_PARTIAL")
        self.assertEqual(r["skipped_entries"], 1)
        self.assertEqual(r["unknown_entries"], 2)
        self.assertEqual([x["pr"] for x in r["cases"]], [5, 7])
        self.assertEqual(r["cases"][1]["observed_risk"], "UNCLEAR")

    def test_duplicate_identity_is_not_selected_or_allowed_to_clear_other_cases(self):
        d, b = fixture()
        b["prs"] += [entry(6), entry(6, "b" * 40)]
        r = legacy_handoff(d, b, CLOCK)
        self.assertEqual(r["status"], "SHADOW_PARTIAL")
        self.assertEqual(r["unknown_entries"], 2)
        self.assertEqual([x["pr"] for x in r["cases"]], [5])

    def test_item_risk_is_not_silently_discarded(self):
        d, b = fixture()
        b["prs"][0] = dict(entry(risk="LOW"), item={"risk": "HIGH"})
        r = legacy_handoff(d, b, CLOCK)
        self.assertEqual(r["cases"][0]["item_risk"], "HIGH")

    def test_missing_and_noncanonical_timestamps_fail_closed(self):
        d, b = fixture()
        for now, expected in (("2026-12-18T22:00:00Z", "STALE_OR_FUTURE"),
                              ("2026-12-18T21:14:59Z", "STALE_OR_FUTURE"),
                              ("2026-12-18 21:15:00Z", "UNVERIFIED"),
                              ("2026-12-18T21:15Z", "UNVERIFIED")):
            with self.subTest(now=now):
                self.assertEqual(legacy_handoff(d, b, now)["status"], expected)

    def test_open_draft_ids_not_guessed_and_head_changes_key(self):
        d, b = fixture()
        b["drafts"] = [999]
        first = legacy_handoff(d, b, CLOCK)
        updated = copy.deepcopy(b)
        updated["prs"][0]["head"] = "b" * 40
        second = legacy_handoff(d, updated, CLOCK)
        self.assertEqual([x["pr"] for x in first["cases"]], [5])
        self.assertNotEqual(first["cases"][0]["key"], second["cases"][0]["key"])



def native(d, b):
    return "\n".join(f"<!-- {x['schema']} BEGIN -->\n```json\n{json.dumps(x)}\n```\n"
                     f"<!-- {x['schema']} END -->" for x in (d, b))


def snapshot():
    d, b = fixture()
    d.update(skipped=["5:C2:judgment:diff:x4"], executor="LIVE", action="NOOP",
             unverified=[], halt=None, merge=None)
    b.update(drafts=[8, 7], open_intents=[], prs=[entry(risk="MEDIUM")])
    b["prs"][0]["thin"].update(claude="VETO", diff_x=["x4", "x5"])
    return d, b


def publications():
    row = dict(signature="1" * 20, candidate_id="sample", state="CODEX_READY",
               candidate_sha256="b" * 64, task_contract_sha256="c" * 64)
    q = dict(contract="REMEDIATION_MATURATION_ENGINE_v1", generated_at_utc=CLOCK,
             research_intake=[row.copy()], items=[row.copy()])
    return q, dict(contract="CODEX_READY_TASKS_v1", generated_at_utc=CLOCK, tasks=[row])


class CompletionTest(unittest.TestCase):
    def test_medium_veto_and_diff_survive_together(self):
        d, b = snapshot()
        result = legacy_completion(native(d, b), CLOCK)
        case, = result["cases"]
        self.assertEqual(case["flags"], ["RECHECK_FINDINGS", "INSPECT_DIFF"])
        self.assertEqual(case["gates"], ["C2"])
        self.assertEqual(result["drafts_to_read"], [7, 8])
        self.assertEqual(result["coordination"], "RECONCILE_EXECUTOR_FIRST")
        self.assertFalse(result["merge_authorized"])

    def test_skipped_only_no_text_leak_and_clean_medium(self):
        d, b = snapshot()
        b["prs"] = [entry(risk="LOW")]
        d["skipped"] = ["5:C2:judgment:x6:UNTRUSTED_PATH"]
        result = legacy_completion(native(d, b), CLOCK)
        self.assertEqual(result["cases"][0]["gates"], ["C2"])
        self.assertNotIn("UNTRUSTED_PATH", json.dumps(result))
        d["skipped"] = []
        self.assertEqual(legacy_completion(native(d, b), CLOCK)["cases"], [])

    def test_held_or_inflight_never_recommends_parallel_work(self):
        d, b = snapshot()
        for change in (dict(action="MERGE"), dict(unverified=["unknown"]),
                       dict(halt="stop"), dict(merge={}), dict(executor="OFF")):
            r = legacy_completion(native(dict(d, **change), b), CLOCK)
            self.assertEqual(r["coordination"], "RECONCILE_EXECUTOR_FIRST")
        b["open_intents"] = [5]
        self.assertEqual(legacy_completion(native(d, b), CLOCK)["coordination"],
                         "RECONCILE_EXECUTOR_FIRST")

    def test_ambiguous_brief_and_draft_collisions(self):
        d, b = snapshot()
        body = native(d, b)
        for bad in [body + body, body.replace('"run_id":', '"run_id": 1, "run_id":'),
                    body[:-2], *(native(d, dict(b, drafts=x)) for x in [[5], [7, 7], [True]])]:
            r = legacy_completion(bad, CLOCK)
            self.assertEqual(r["status"], "UNVERIFIED")
            self.assertNotIn("drafts_to_read", r)

    def test_research_bound_to_both_publications(self):
        body = native(*snapshot())
        q, r = publications()
        result = legacy_completion(body, CLOCK, q, r)
        self.assertEqual(result["research_to_check"][0]["signature"], "1" * 20)
        self.assertNotIn("sample", json.dumps(result))
        for field in ("candidate_id", "candidate_sha256", "task_contract_sha256", "state"):
            bad = dict(r, tasks=[dict(r["tasks"][0], **{field: "other"})])
            partial = legacy_completion(body, CLOCK, q, bad)
            self.assertEqual(partial["research_status"], "UNVERIFIED")
            self.assertNotIn("research_to_check", partial)
            self.assertEqual(len(partial["cases"]), 1)

    def test_stale_missing_or_duplicate_tasks_do_not_clear_work(self):
        q, r = publications()
        for bad in [dict(r, generated_at_utc="2026-12-16T21:15:00Z"),
                    dict(r, tasks=[]), dict(r, tasks=r["tasks"] * 2), None]:
            result = legacy_completion(native(*snapshot()), CLOCK, q, bad)
            self.assertEqual(result["status"], "SHADOW_PARTIAL")
            self.assertNotIn("research_to_check", result)


class BuildChecksTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        d, b = snapshot()
        self.expected = (d["run_id"], d["run_attempt"], d["main"])
        self.body = native(d, b)
        self.q, self.r = publications()
        repo = 1289482022
        self.c = dict(run=d["run_id"], attempt=1, main=d["main"], complete=True,
                      rows=[[n, n != 5, repo, repo, HEAD, "2026-12-17T00:00:00Z", "main"]
                            for n in (5, 7, 8)], mentions=[[7, "1" * 20]])

    def check_build(self):
        return legacy_build_checks(self.body, CLOCK, self.q, self.r,
                                   self.c, self.root, self.expected)

    def test_candidate_canonical_hash_and_existing_draft_reference(self):
        import hashlib
        task = self.r["tasks"][0]
        task["candidate_path"] = "research/codex/intake/2026/12/test.json"
        path = self.root / task["candidate_path"]
        path.parent.mkdir(parents=True)
        data = dict(contract="CODEX_RESEARCH_CANDIDATE_v1", candidate_id="sample")
        path.write_text(json.dumps(data, indent=2))
        digest = hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        for row in (task, self.q["items"][0], self.q["research_intake"][0]):
            row["candidate_sha256"] = digest
        result = self.check_build()
        self.assertEqual(result["status"], "SHADOW_ONLY")
        row, = result["research_to_check"]
        self.assertEqual(row["references"], [dict(pr=7, head=HEAD)])
        self.assertEqual(row["next"], "VERIFY_EXISTING_PR_AND_CLAIM")
        self.assertTrue(row["candidate_verified"])
        path.write_text('{"candidate_id":"sample","candidate_id":"sample","contract":"CODEX_RESEARCH_CANDIDATE_v1"}')
        self.assertFalse(self.check_build()["research_to_check"][0]["candidate_verified"])
        path.write_text("{}")
        self.assertEqual(self.check_build()["research_to_check"][0]["next"], "RECHECK_SOURCE")

    def test_census_rejects_stale_incomplete_or_duplicate(self):
        original = self.c
        for change in (dict(attempt=True), dict(complete=False), dict(main="0"*40),
                       dict(rows=original["rows"][:-1]), dict(rows=original["rows"]*2),
                       dict(mentions=[[7, "not a signature"]])):
            self.c = dict(original, **change)
            result = self.check_build()
            self.assertEqual(result["census_status"], "UNVERIFIED")
            self.assertNotIn("draft_checks", result)
            self.assertFalse(result["merge_authorized"])

    def test_no_claim_inference_from_old_draft_or_fork(self):
        self.c["rows"][1][2] = 123
        result = self.check_build()
        self.assertEqual(result["draft_scope"]["outside_scope"], 1)
        self.assertEqual([x["pr"] for x in result["draft_checks"]], [8])
        self.assertEqual(result["research_to_check"][0]["references"], [])
        self.assertEqual(result["authority"], "NONE")

    def test_change_in_non_draft_case_blocks_join(self):
        self.c["rows"][0][4] = "b" * 40
        self.assertEqual(self.check_build()["census_status"], "UNVERIFIED")

    def test_bounded_rotation_and_no_early_reclaim(self):
        d, b = snapshot()
        b["drafts"] = list(range(7, 17))
        self.c["rows"][1:] = [[n] + self.c["rows"][1][1:] for n in b["drafts"]]
        self.c["rows"][-1][5] = CLOCK
        visited = []
        for hour in (21, 22, 23):
            now = CLOCK.replace("T21", f"T{hour}")
            d["generated_at"] = b["generated_at"] = now
            d["expires_at"] = now.replace(":15:", ":59:")
            result = legacy_build_checks(native(d, b), now, self.q, self.r,
                                         self.c, self.root, self.expected)
            self.assertLessEqual(len(result["draft_checks"]), 4)
            visited.extend(t["pr"] for t in result["draft_checks"])
        self.assertEqual(sorted(visited), list(range(7, 16)))


class BriefGateTests(unittest.TestCase):
    def test_summary_cap_dedup_keys_and_authority(self):
        d, b = fixture()
        d.update(action="NOOP", merge=None, skipped=[f"{n}:C2:owner_gated" for n in range(1, 7)])
        b["prs"] = [dict(entry(n, risk="MEDIUM" if n == 8 else "LOW"),
                         open=["C2:owner_gated", "C2:owner_gated"]) for n in range(1, 9)]
        b["prs"][-1]["open"] = ["C6:threads_unreadable", "C4:ci_failed"]
        before = copy.deepcopy((d, b))
        out = legacy_handoff(d, b, CLOCK)
        self.assertEqual((d, b), before)
        self.assertEqual(out["status"], "SHADOW_ONLY")
        self.assertEqual([x["pr"] for x in out["cases"]], list(range(1, 9)))
        self.assertEqual([x["gates"] for x in out["cases"]], [["C2"]] * 7 + [["C4", "C6"]])
        d["skipped"] = ["8:C4:ci_failed", "7:C2:owner_gated"]
        self.assertEqual(out["cases"], legacy_handoff(d, b, CLOCK)["cases"])
        self.assertEqual(out["authority"], "NONE")
        self.assertIs(out["merge_authorized"], False)
        self.assertIs(out["owner_approval_requested"], False)
        self.assertNotIn("action", out)
        self.assertNotIn("write_authorized", out)

    def test_verified_empty_differs_from_missing_and_invalid(self):
        d, b = fixture()
        row = entry(risk="LOW")
        b["prs"] = [row]
        clean = legacy_handoff(d, b, CLOCK)
        self.assertEqual((clean["status"], clean["cases"]), ("SHADOW_ONLY", []))
        del row["open"]
        for value in ({}, {"open": None}, {"open": "C2:owner_gated"}, {"open": {}}):
            b["prs"] = [dict(row, **value)]
            out = legacy_handoff(d, b, CLOCK)
            self.assertEqual((out["status"], out["unknown_entries"]), ("SHADOW_PARTIAL", 1))
            self.assertEqual(out["cases"][0]["next"], "VERIFY_PR_GATES")

    def test_mixed_evidence_preserves_priorities_and_only_emits_codes(self):
        d, b = fixture()
        d["skipped"] = ["5:C9:attempted_head", "5:C99:PRIVATE", "5:B2:PRIVATE"]
        for primary in ("HOLD", "FINDINGS"):
            row = entry(risk="MEDIUM")
            row["thin"]["hold_labels"] = ["PRIVATE"]
            row["review"] = {"changes_requested": primary == "FINDINGS"}
            row["open"] = ["C3:privacy_line:PRIVATE", "C1:PRIVATE", "C3:gate_drift",
                           None, {}, "C0:x", "C7:x", "B1:x", "C5:", "C6:  ", "C4:x\ny"]
            b["prs"] = [row]
            out = legacy_handoff(d, b, CLOCK)
            case, = out["cases"]
            self.assertEqual(out["status"], "SHADOW_PARTIAL")
            self.assertEqual(case["gates"], ["C1", "C3", "C9"])
            self.assertEqual(case["next"], primary)
            self.assertIn("VERIFY_PR_GATES", case["flags"])
            self.assertNotIn("PRIVATE", json.dumps(out))

    def test_bad_summary_does_not_erase_verified_open(self):
        d, b = fixture()
        d["skipped"] = None
        b["prs"] = [dict(entry(risk="LOW"), open=["C5:changes_requested"])]
        out = legacy_handoff(d, b, CLOCK)
        self.assertEqual(out["status"], "SHADOW_PARTIAL")
        self.assertEqual(out["cases"][0]["gates"], ["C5"])

    def test_unicode_intake_digest_and_changed_candidate(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td).resolve()
            task = dict(candidate_id="sø", candidate_path="research/codex/intake/2026/12/test.json",
                        candidate_sha256="68938bddc84dbef6075596e9c3e1c99fcc3d9b34f71ff64f0ec1a76972d49112")
            path = root / task["candidate_path"]
            path.parent.mkdir(parents=True)
            data = dict(title="Ø 🌍", contract="CODEX_RESEARCH_CANDIDATE_v1", candidate_id="sø")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            self.assertTrue(MODULE._candidate_matches(root, task))
            data["title"] = "Æ 🌍"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            self.assertFalse(MODULE._candidate_matches(root, task))


class NativeGateCensusTest(unittest.TestCase):
    def native_snapshot(self):
        d, b = fixture()
        policy = "CODEX_CLAUDE_OR_OFFLINE_RECALL"
        d.update(review_policy=policy, executor="LIVE", skipped=[])
        b.update(thin={"review_policy": policy, "fallback_route": "OFF", "executor": "LIVE"}, open_intents=[])
        def row(n):
            return dict(entry(n, risk="MEDIUM"), paths=["scripts/example.py"], mergeable="clean",
                        author={"codex": True, "s1": False},
                        review={"codex": {"status": "NONE"}},
                        thin={"risk": "MEDIUM", "x": [], "diff_x": [], "push": [],
                              "claude": "NONE", "hold_labels": []})
        b["prs"] = [row(n) for n in range(1, 8)]
        d["skipped"] = [f"{n}:C5:independent_review_required" for n in range(1, 7)]
        return d, b

    def test_seventh_native_review_gate_is_not_lost(self):
        d, b = self.native_snapshot()
        before = copy.deepcopy((d, b))
        out = MODULE.handoff(d, b, CLOCK)
        self.assertEqual((d, b), before)
        self.assertEqual(out["status"], "SHADOW_ONLY")
        self.assertEqual(out["native_gate_census"], "CLASSIFIED")
        self.assertEqual([x["pr"] for x in out["cases"]], list(range(1, 8)))
        self.assertTrue(all(x["gates"] == ["C5"] and x["next"] == "CHIEF_RECHECK_INDEPENDENT_REVIEW"
                            for x in out["cases"]))
        self.assertEqual(out["authority"], "NONE")
        self.assertFalse(out["merge_authorized"])
        self.assertFalse(out["owner_approval_requested"])

    def test_other_native_gates_veto_and_negative_inputs(self):
        d, b = self.native_snapshot()
        b["prs"][-1]["thin"].update(claude="VETO", diff_x=["x4"])
        last = MODULE.handoff(d, b, CLOCK)["cases"][-1]
        self.assertEqual(last["gates"], ["C2", "C5"])
        self.assertEqual(last["next"], "RECHECK_FINDINGS")
        self.assertNotIn("x4", json.dumps(last))
        d, b = self.native_snapshot()
        for change in ({"thin": None}, {"open_intents": [5]},
                       {"thin": {"review_policy": "NATIVE_GATES", "fallback_route": "OFF"}},
                       {"thin": {"review_policy": d["review_policy"], "fallback_route": "UNKNOWN"}}):
            out = MODULE.handoff(d, dict(b, **change), CLOCK)
            self.assertEqual(out["status"], "SHADOW_PARTIAL")
            self.assertEqual(out["native_gate_census"], "UNVERIFIED")
            self.assertIn("VERIFY_PR_GATES", out["cases"][-1]["flags"])
            self.assertFalse(out["merge_authorized"])
        d, b = self.native_snapshot()
        b["prs"] += [copy.deepcopy(b["prs"][-1])]
        out = MODULE.handoff(d, b, CLOCK)
        self.assertEqual(out["status"], "SHADOW_PARTIAL")
        self.assertNotIn(7, [x["pr"] for x in out["cases"]])
        d, b = fixture()
        out = MODULE.handoff(d, b, CLOCK)
        self.assertEqual(out["status"], "SHADOW_PARTIAL")
        self.assertFalse(out["merge_authorized"])
        legacy = MODULE.handoff(d, b, CLOCK, require_native=False)
        self.assertEqual(legacy["native_gate_census"], "LEGACY_UNCLASSIFIED")

    def test_complete_native_census_only_recommends_claim_recheck(self):
        d, b = self.native_snapshot()
        d.update(action="NOOP", halt=None, merge=None, unverified=[])
        b["drafts"] = []
        out = MODULE.completion(native(d, b), CLOCK)
        self.assertEqual(out["status"], "SHADOW_ONLY")
        self.assertEqual(out["native_gate_census"], "CLASSIFIED")
        self.assertEqual(out["coordination"], "RECHECK_CLAIMS")
        self.assertFalse(out["merge_authorized"])

    def test_classifier_missing_and_unverified_fail_closed(self):
        from unittest.mock import patch
        d, b = self.native_snapshot()
        with patch.object(MODULE, "_native_classifier", side_effect=ImportError("fixture")):
            out = MODULE.handoff(d, b, CLOCK)
        self.assertEqual(out["status"], "SHADOW_PARTIAL")
        self.assertEqual(out["native_gate_census"], "UNVERIFIED")
        b["prs"][-1]["review"]["codex"]["status"] = "NOT_PROVEN"
        out = MODULE.handoff(d, b, CLOCK)
        self.assertEqual(out["status"], "SHADOW_PARTIAL")
        self.assertIn("VERIFY_PR_GATES", out["cases"][-1]["flags"])
        self.assertFalse(out["merge_authorized"])


if __name__ == "__main__":
    unittest.main()
