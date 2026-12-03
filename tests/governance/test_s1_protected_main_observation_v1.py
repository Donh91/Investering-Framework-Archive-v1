"""A01 protected-main observation: native read evidence only; never merge authorization."""
import copy
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "governance"))
from s1_tick_brief_v1 import observe_protected_main

REPO = "Donh91/Investering-Framework-Archive-v1"
BRANCH = {"name": "main", "protected": True, "protection": {"enabled": False}, "commit": {"sha": "a" * 40}}
ROW = {"id": 28264162, "target": "branch", "enforcement": "active", "updated_at": "2026-11-30T12:10:50Z",
       "source_type": "Repository", "source": REPO}
DETAIL = dict(ROW, conditions={"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
              rules=[{"type": "deletion"}, {"type": "non_fast_forward"}], bypass_actors=[], current_user_can_bypass="never")

class Fake:
    def __init__(self):
        self.branch = copy.deepcopy(BRANCH)
        self.row = copy.deepcopy(ROW)
        self.details = [copy.deepcopy(DETAIL), copy.deepcopy(DETAIL)]
        self.calls = []
        self.budget = 100
        self.classic = 404
        self.classic_message = "Branch not protected"
        self.suites = []
        self.second_page = []
        self.census_drift = False
    def remaining(self):
        return self.budget - len(self.calls)
    def protection_get(self, path, params=None):
        return self.get(path, params)  # explicit offline proof fixture
    def get(self, path, params=None):
        self.calls.append((path, params))
        if path == "rulesets":
            if params["page"] == 2:
                return self.second_page
            row = copy.deepcopy(self.row)
            if self.census_drift and sum(p == "rulesets" and v["page"] == 1 for p, v in self.calls) > 1:
                row["updated_at"] = "different"
            return [row]
        if path == "rulesets/28264162":
            return self.details.pop(0)
        if path == "branches/main/protection":
            if self.classic == 200:
                return {}
            raise urllib.error.HTTPError(path, self.classic, "error", None, io.BytesIO(json.dumps({"message": self.classic_message}).encode()))
        if path == "rulesets/rule-suites":
            if isinstance(self.suites, int):
                raise urllib.error.HTTPError(path, self.suites, "error", None, io.BytesIO(b"{}"))
            return self.suites
        if path == "branches/main":
            return self.branch
        raise AssertionError(path)

class ProtectedMain(unittest.TestCase):
    def check(self, f, reason, branch=None):
        out = observe_protected_main(f, BRANCH if branch is None else branch)
        self.assertIs(out["merge_authority"], False)
        self.assertEqual(out["reason"], reason)
        return out
    def test_exact_shadow_only(self):
        f = Fake(); out = self.check(f, "POSTMERGE_PROOF_NOT_ADMITTED")
        self.assertEqual(out["state"], "PREFLIGHT_COMPATIBLE_SHADOW")
        self.assertEqual([p[1]["page"] for p in f.calls if p[0] == "rulesets"], [1,2,1,2])
    def test_classic_403(self):
        f=Fake(); f.classic=403; self.check(f,"NATIVE_EVIDENCE_UNAVAILABLE")
    def test_ambiguous_404(self):
        f=Fake(); f.classic_message="Not Found"; self.check(f,"NATIVE_EVIDENCE_UNAVAILABLE")
    def test_classic_200(self):
        f=Fake(); f.classic=200; self.check(f,"NATIVE_EVIDENCE_UNAVAILABLE")
    def test_rule_suite_403(self):
        f=Fake(); f.suites=403; self.check(f,"NATIVE_EVIDENCE_UNAVAILABLE")
    def test_unexpected_suites(self):
        f=Fake(); f.suites={}; self.check(f,"NATIVE_EVIDENCE_UNAVAILABLE")
    def test_nonempty_second_page(self):
        f=Fake(); f.second_page=[dict(ROW,id=123)]; self.check(f,"NATIVE_READ_UNVERIFIED")
    def test_changed_rules(self):
        f=Fake(); f.census_drift=True; self.check(f,"RULESET_DRIFT")
    def test_changed_details(self):
        f=Fake(); f.details[1]["bypass_actors"]=[{"actor_id":1}]; self.check(f,"RULESET_DRIFT")
    def test_unknown_or_bypass_rules(self):
        for k,v in [("rules", [{"type":"required_status_checks"}]),("bypass_actors",None),("bypass_actors",[{}]),("current_user_can_bypass","always"),("conditions",{} )]:
            with self.subTest(k=k,v=v):
                f=Fake()
                for d in f.details: d[k]=v
                self.check(f,"RULESET_SCOPE_OR_BYPASS_UNPROVEN")
    def test_omitted_bypass_actors_is_not_visible_never_no_bypass(self):
        """R5 (WO-01): the job token gets no bypass_actors key (no write access to the ruleset). That is NOT_VISIBLE,
        recorded as such; the token's own current_user_can_bypass == "never" is what the probe can prove."""
        f = Fake()
        for d in f.details:
            del d["bypass_actors"]
        out = self.check(f, "POSTMERGE_PROOF_NOT_ADMITTED")
        self.assertEqual((out["state"], out["others_bypass"], out["token_bypass"]), ("PREFLIGHT_COMPATIBLE_SHADOW", "NOT_VISIBLE", "never"))
        self.assertIs(out["merge_authority"], False)
        # the fingerprint is the same as before R5 (projection unchanged): omitted and explicit null hash alike
        self.assertEqual(out["ruleset_sha256"], self._sha(dict(DETAIL, bypass_actors=None)))
        # the same detail with an explicit null is not the same evidence: unproven, and the two never compare equal
        f = Fake()
        for d in f.details:
            d["bypass_actors"] = None
        out = self.check(f, "RULESET_SCOPE_OR_BYPASS_UNPROVEN")
        self.assertEqual(out["others_bypass"], "PRESENT_OR_MALFORMED")
        f = Fake(); del f.details[1]["bypass_actors"]; f.details[0]["bypass_actors"] = None
        self.check(f, "RULESET_DRIFT")

    def test_token_bypass_must_be_present_and_never(self):
        for v in ("always", "pull_requests_only", "exempt", None, "NEVER", 0):
            with self.subTest(v=v):
                f = Fake()
                for d in f.details:
                    d["current_user_can_bypass"] = v
                self.check(f, "RULESET_SCOPE_OR_BYPASS_UNPROVEN")
        f = Fake()
        for d in f.details:
            del d["current_user_can_bypass"]
        self.assertEqual(self.check(f, "RULESET_SCOPE_OR_BYPASS_UNPROVEN")["token_bypass"], "UNREAD")

    def test_visible_empty_bypass_is_none(self):
        self.assertEqual(self.check(Fake(), "POSTMERGE_PROOF_NOT_ADMITTED")["others_bypass"], "NONE")

    @staticmethod
    def _sha(detail):
        import hashlib
        keys = ("id", "target", "enforcement", "updated_at", "source_type", "source", "conditions", "rules", "bypass_actors", "current_user_can_bypass")
        return hashlib.sha256(json.dumps({k: detail.get(k) for k in keys}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def test_classic_flag(self):
        self.check(Fake(),"CLASSIC_PROTECTION_UNPROVEN",dict(BRANCH,protection={"enabled":True}))
    def test_branch_drift(self):
        f=Fake(); f.branch["commit"]["sha"]="b"*40; self.check(f,"BRANCH_DRIFT")
    def test_budget(self):
        f=Fake(); f.budget=23; self.check(f,"API_BUDGET_RESERVE"); self.assertEqual(f.calls,[])
    def test_unprotected(self):
        f=Fake(); self.check(f,"UNPROTECTED_MAIN",dict(BRANCH,protected=False)); self.assertEqual(f.calls,[])
    def test_wrong_branch_identity(self):
        self.check(Fake(),"BRANCH_UNREADABLE",dict(BRANCH,name="other"))
    def test_unknown_branch(self):
        f=Fake(); self.check(f,"BRANCH_UNREADABLE",{}); self.assertEqual(f.calls,[])
    def test_inherited_or_wrong_source_ruleset(self):
        for key, value in (("source_type", "Organization"), ("source", "other/repo")):
            with self.subTest(key=key):
                f = Fake()
                f.row[key] = value
                for d in f.details:
                    d[key] = value
                self.check(f, "RULESET_SCOPE_OR_BYPASS_UNPROVEN")

    def test_duplicate_census_ids(self):
        f = Fake()
        get = f.get
        def duplicate(path, params=None):
            rows = get(path, params)
            return rows + rows if path == "rulesets" and params["page"] == 1 else rows
        f.get = duplicate
        self.assertEqual(self.check(f, "NATIVE_READ_UNVERIFIED")["error_type"], "ValueError")

    def test_non_list_census_page(self):
        f = Fake()
        get = f.get
        def malformed(path, params=None):
            rows = get(path, params)
            return {} if path == "rulesets" and params["page"] == 1 else rows
        f.get = malformed
        self.assertEqual(self.check(f, "NATIVE_READ_UNVERIFIED")["error_type"], "ValueError")

    def test_detail_identity_must_match_census(self):
        f = Fake()
        for d in f.details:
            d["updated_at"] = "different"
        self.assertEqual(self.check(f, "NATIVE_READ_UNVERIFIED")["error_type"], "ValueError")

    def test_invalid_enforcement_enum(self):
        f = Fake()
        f.row["enforcement"] = "bogus"
        self.assertEqual(self.check(f, "NATIVE_READ_UNVERIFIED")["error_type"], "ValueError")

if __name__ == "__main__": unittest.main()
