import copy
import json
import importlib.util
import pathlib
import unittest

PATH = pathlib.Path(__file__).resolve().parents[2] / "scripts/orchestration/s1_chief_handoff_v1.py"
SPEC = importlib.util.spec_from_file_location("s1_chief_handoff_v1", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

HEAD = "a" * 40
CLOCK = "2026-12-18T21:15:00Z"


def entry(pr=5, head=HEAD, risk="HIGH_IMPACT"):
    return {"n": pr, "head": head, "lane": {"risk_floor": "LOW"},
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
        result = MODULE.handoff(d, b, CLOCK)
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
                self.assertEqual(MODULE.handoff(d, dict(b, **{field: value}), CLOCK)["status"],
                                 "UNVERIFIED")
        b["repo"]["identity"] = 1
        self.assertEqual(MODULE.handoff(d, b, CLOCK)["status"], "UNVERIFIED")

    def test_fork_and_missing_detail_preserve_other_high_cases(self):
        d, b = fixture()
        b["prs"] += [{"n": 6, "head": "b" * 40, "skip": "B1:fork_head"},
                     {"n": 7, "head": "c" * 40, "lane": {"risk_floor": "LOW"}},
                     {"n": 8, "skip": "NOT_READ"}]
        r = MODULE.handoff(d, b, CLOCK)
        self.assertEqual(r["status"], "SHADOW_PARTIAL")
        self.assertEqual(r["skipped_entries"], 1)
        self.assertEqual(r["unknown_entries"], 2)
        self.assertEqual([x["pr"] for x in r["cases"]], [5, 7])
        self.assertEqual(r["cases"][1]["observed_risk"], "UNCLEAR")

    def test_duplicate_identity_is_not_selected_or_allowed_to_clear_other_cases(self):
        d, b = fixture()
        b["prs"] += [entry(6), entry(6, "b" * 40)]
        r = MODULE.handoff(d, b, CLOCK)
        self.assertEqual(r["status"], "SHADOW_PARTIAL")
        self.assertEqual(r["unknown_entries"], 2)
        self.assertEqual([x["pr"] for x in r["cases"]], [5])

    def test_item_risk_is_not_silently_discarded(self):
        d, b = fixture()
        b["prs"][0] = dict(entry(risk="LOW"), item={"risk": "HIGH"})
        r = MODULE.handoff(d, b, CLOCK)
        self.assertEqual(r["cases"][0]["item_risk"], "HIGH")

    def test_missing_and_noncanonical_timestamps_fail_closed(self):
        d, b = fixture()
        for now, expected in (("2026-12-18T22:00:00Z", "STALE_OR_FUTURE"),
                              ("2026-12-18T21:14:59Z", "STALE_OR_FUTURE"),
                              ("2026-12-18 21:15:00Z", "UNVERIFIED"),
                              ("2026-12-18T21:15Z", "UNVERIFIED")):
            with self.subTest(now=now):
                self.assertEqual(MODULE.handoff(d, b, now)["status"], expected)

    def test_open_draft_ids_not_guessed_and_head_changes_key(self):
        d, b = fixture()
        b["drafts"] = [999]
        first = MODULE.handoff(d, b, CLOCK)
        updated = copy.deepcopy(b)
        updated["prs"][0]["head"] = "b" * 40
        second = MODULE.handoff(d, updated, CLOCK)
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
        result = MODULE.completion(native(d, b), CLOCK)
        case, = result["cases"]
        self.assertEqual(case["flags"], ["RECHECK_FINDINGS", "INSPECT_DIFF"])
        self.assertEqual(case["gates"], ["C2"])
        self.assertEqual(result["drafts_to_read"], [7, 8])
        self.assertEqual(result["coordination"], "RECHECK_CLAIMS")
        self.assertFalse(result["merge_authorized"])

    def test_skipped_only_no_text_leak_and_clean_medium(self):
        d, b = snapshot()
        b["prs"] = [entry(risk="LOW")]
        d["skipped"] = ["5:C2:judgment:x6:UNTRUSTED_PATH"]
        result = MODULE.completion(native(d, b), CLOCK)
        self.assertEqual(result["cases"][0]["gates"], ["C2"])
        self.assertNotIn("UNTRUSTED_PATH", json.dumps(result))
        d["skipped"] = []
        self.assertEqual(MODULE.completion(native(d, b), CLOCK)["cases"], [])

    def test_held_or_inflight_never_recommends_parallel_work(self):
        d, b = snapshot()
        for change in (dict(action="MERGE"), dict(unverified=["unknown"]),
                       dict(halt="stop"), dict(merge={}), dict(executor="OFF")):
            r = MODULE.completion(native(dict(d, **change), b), CLOCK)
            self.assertEqual(r["coordination"], "RECONCILE_EXECUTOR_FIRST")
        b["open_intents"] = [5]
        self.assertEqual(MODULE.completion(native(d, b), CLOCK)["coordination"],
                         "RECONCILE_EXECUTOR_FIRST")

    def test_ambiguous_brief_and_draft_collisions(self):
        d, b = snapshot()
        body = native(d, b)
        for bad in [body + body, body.replace('"run_id":', '"run_id": 1, "run_id":'),
                    body[:-2], *(native(d, dict(b, drafts=x)) for x in [[5], [7, 7], [True]])]:
            r = MODULE.completion(bad, CLOCK)
            self.assertEqual(r["status"], "UNVERIFIED")
            self.assertNotIn("drafts_to_read", r)

    def test_research_bound_to_both_publications(self):
        body = native(*snapshot())
        q, r = publications()
        result = MODULE.completion(body, CLOCK, q, r)
        self.assertEqual(result["research_to_check"][0]["signature"], "1" * 20)
        self.assertNotIn("sample", json.dumps(result))
        for field in ("candidate_id", "candidate_sha256", "task_contract_sha256", "state"):
            bad = dict(r, tasks=[dict(r["tasks"][0], **{field: "other"})])
            partial = MODULE.completion(body, CLOCK, q, bad)
            self.assertEqual(partial["research_status"], "UNVERIFIED")
            self.assertNotIn("research_to_check", partial)
            self.assertEqual(len(partial["cases"]), 1)

    def test_stale_missing_or_duplicate_tasks_do_not_clear_work(self):
        q, r = publications()
        for bad in [dict(r, generated_at_utc="2026-12-16T21:15:00Z"),
                    dict(r, tasks=[]), dict(r, tasks=r["tasks"] * 2), None]:
            result = MODULE.completion(native(*snapshot()), CLOCK, q, bad)
            self.assertEqual(result["status"], "SHADOW_PARTIAL")
            self.assertNotIn("research_to_check", result)


if __name__ == "__main__":
    unittest.main()
