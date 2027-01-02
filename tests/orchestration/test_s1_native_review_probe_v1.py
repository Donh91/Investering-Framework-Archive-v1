"""C5 contracts: independent evidence only, and never an action."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/orchestration/s1_native_review_probe_v1.py"
spec = importlib.util.spec_from_file_location("s1_native_review_probe_v1", SCRIPT)
probe_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe_module)
H = "a" * 40
D = "2026-12-18T08:4{}:00Z"


def fixture():
    return dict(repo_id=42, pr=9, head=H, head_at=D.format(1),
                request={"repo_id": 42, "pr": 9, "head": H, "id": 101,
                         "actor_id": 12, "reviewer_id": 11, "created_at": D.format(2)},
                reviews=[{"id": 102, "user": {"id": 11}, "state": "APPROVED",
                          "commit_id": H, "submitted_at": D.format(3),
                          "performed_via_github_app": {"id": 21}}],
                commits=[{"sha": H, "author": {"id": 10}, "committer": {"id": 10}}],
                authors=[10], author_apps=[20], eligible=[11],
                provenance_verified=True, complete=True, active_veto=False)


class NativeReviewProbeTests(unittest.TestCase):
    def assert_probe(self, evidence, status):
        a = probe_module.probe(**evidence)
        self.assertEqual(a["status"], status)
        self.assertEqual(a["next_action"], "NONE")
        self.assertFalse(a["merge_authorized"])
        self.assertNotIn("principal_id", json.dumps(a))
        return a

    def test_exact_distinct_shadow_match_and_digest_binding(self):
        x = fixture()
        a = self.assert_probe(x, "SHADOW_CONTRACT_MATCH")
        x["reviews"][0]["id"] = 103
        b = self.assert_probe(x, "SHADOW_CONTRACT_MATCH")
        self.assertNotEqual(a["evidence_sha256"], b["evidence_sha256"])

    def test_author_committer_app_and_self_request(self):
        for field in ("author", "committer"):
            with self.subTest(field=field):
                x = fixture()
                x["commits"][0][field]["id"] = 11
                self.assert_probe(x, "INDEPENDENCE_OR_ORDER_UNPROVEN")
        x = fixture()
        x["reviews"][0]["performed_via_github_app"]["id"] = 20
        self.assert_probe(x, "INDEPENDENCE_OR_ORDER_UNPROVEN")
        x = fixture()
        x["request"]["actor_id"] = 11
        self.assert_probe(x, "INDEPENDENCE_OR_ORDER_UNPROVEN")

    def test_missing_native_app_field_is_not_null(self):
        x = fixture()
        del x["reviews"][0]["performed_via_github_app"]
        self.assert_probe(x, "REVIEW_APP_ORIGIN_UNPROVEN")

    def test_missing_head_on_ready_event_and_mismatched_target(self):
        for field, value in (("head", None), ("pr", 8), ("repo_id", 43)):
            with self.subTest(field=field):
                x = fixture()
                x["request"][field] = value
                self.assert_probe(x, "REQUEST_NOT_BOUND_TO_HEAD")

    def test_change_veto_dismissal_or_stale_head(self):
        x = fixture()
        x["reviews"].append(dict(x["reviews"][0], id=103, state="CHANGES_REQUESTED",
                                 submitted_at=D.format(4)))
        self.assert_probe(x, "VETO_OR_VETO_UNKNOWN")
        for field, value in (("state", "DISMISSED"), ("commit_id", "b"*40)):
            with self.subTest(field=field):
                x = fixture()
                x["reviews"].append(dict(x["reviews"][0], id=103, submitted_at=D.format(4),
                                         **{field: value}))
                self.assert_probe(x, "NO_REVIEW_AT_EXACT_HEAD")

    def test_identity_census_and_timing(self):
        for key, value, status in (
            ("eligible", [], "NO_ELIGIBLE_REVIEWER"),
            ("complete", False, "NATIVE_PROVENANCE_UNPROVEN"),
            ("active_veto", None, "VETO_OR_VETO_UNKNOWN"),
            ("provenance_verified", False, "NATIVE_PROVENANCE_UNPROVEN"),
            ("head_at", D.format(2), "INDEPENDENCE_OR_ORDER_UNPROVEN"),
        ):
            with self.subTest(key=key):
                self.assert_probe(dict(fixture(), **{key: value}), status)
        x = fixture()
        x["commits"][0]["author"] = None
        self.assert_probe(x, "COMMIT_CENSUS_UNPROVEN")

    def test_same_second_order_unknown(self):
        x = fixture()
        x["reviews"].append(dict(x["reviews"][0], id=103))
        self.assert_probe(x, "REVIEW_ORDER_UNPROVEN")

    def test_strictly_later_same_reviewer_clears_historical_veto(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                x = fixture()
                previous = dict(x["reviews"][0], id=103, state="CHANGES_REQUESTED",
                                commit_id="b" * 40, submitted_at=D.format(2))
                x["reviews"].append(previous)
                if reverse:
                    x["reviews"].reverse()
                self.assert_probe(x, "SHADOW_CONTRACT_MATCH")

    def test_historical_veto_is_not_cleared_by_other_identity_or_comment(self):
        for state in ("APPROVED", "COMMENTED", "DISMISSED"):
            with self.subTest(state=state):
                x = fixture()
                prev = dict(x["reviews"][0], id=103, state="CHANGES_REQUESTED",
                            user={"id": 13}, submitted_at=D.format(2))
                x["reviews"].append(prev)
                if state != "APPROVED":
                    x["reviews"].append(dict(prev, id=104, state=state,
                                             submitted_at=D.format(4)))
                self.assert_probe(x, "VETO_OR_VETO_UNKNOWN")

    def test_veto_requires_provable_time_order(self):
        for time, status in ((None, "REVIEW_CENSUS_UNPROVEN"),
                             (D.format(3), "REVIEW_ORDER_UNPROVEN")):
            with self.subTest(time=time):
                x = fixture()
                x["reviews"].append(dict(x["reviews"][0], id=103, state="CHANGES_REQUESTED",
                                         submitted_at=time))
                self.assert_probe(x, status)

    def test_stale_approval_does_not_clear_veto(self):
        x = fixture()
        x["reviews"].append(dict(x["reviews"][0], id=103, state="CHANGES_REQUESTED",
                                 submitted_at=D.format(2)))
        x["reviews"][0]["commit_id"] = "b" * 40
        self.assert_probe(x, "VETO_OR_VETO_UNKNOWN")

    def test_cli_makes_replay_non_authoritative(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "evidence.json"
            p.write_text(json.dumps(copy.deepcopy(fixture())), encoding="utf-8")
            got = subprocess.check_output([sys.executable, "-I", "-B", str(SCRIPT), str(p)])
        a = json.loads(got)
        self.assertEqual(a["input_origin"], "LOCAL_REPLAY_NOT_AUTHENTICATED_BY_THIS_TOOL")
        self.assertFalse(a["merge_authorized"])


if __name__ == "__main__":
    unittest.main()
