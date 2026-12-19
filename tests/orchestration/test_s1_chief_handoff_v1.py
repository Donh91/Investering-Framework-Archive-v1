import copy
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


if __name__ == "__main__":
    unittest.main()
