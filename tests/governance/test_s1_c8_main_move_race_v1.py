"""C8 main-move regression: protection stability is not commit stability."""
import copy
import io
import inspect
import textwrap
import unittest
from unittest.mock import patch
import urllib.error

from scripts.governance import s1_tick_brief_v1 as B
from scripts.governance import s1_decision_v1 as D

ROW = {"id": 28264162, "target": "branch", "enforcement": "active",
       "updated_at": "2026-11-30T00:00:00Z", "source_type": "Repository", "source": B.REPO}
DETAIL = dict(ROW, conditions={"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
              rules=[{"type": "deletion"}, {"type": "non_fast_forward"}],
              current_user_can_bypass="never")
BRANCH = {"name": "main", "protected": True, "protection": {"enabled": False},
          "commit": {"sha": "a" * 40}}


class Fixture:
    def __init__(self):
        self.latest = copy.deepcopy(BRANCH)
        self.rows = [copy.deepcopy(ROW)]
        self.complete = True

    def get(self, path, params=None):
        if path == "rulesets/28264162":
            return copy.deepcopy(DETAIL)
        if path == "rules/branches/main":
            return copy.deepcopy(DETAIL["rules"])
        if path == "branches/main":
            return copy.deepcopy(self.latest)
        raise AssertionError(path)

    def protection_get(self, path, params=None):
        assert path == "branches/main/protection"
        raise urllib.error.HTTPError(path, 404, "fixture", {},
                                     io.BytesIO(b'{"message":"Branch not protected"}'))

    def pages(self, path, params=None, max_pages=30):
        assert path == "rulesets" and params == {"includes_parents": "true"} and max_pages == 2
        return copy.deepcopy(self.rows), self.complete

    def effective(self):
        return B.effective_main_rules(self, copy.deepcopy(BRANCH), [ROW], [copy.deepcopy(ROW)], True)


class MainMoveRace(unittest.TestCase):
    def test_commit_only_move_preserves_c8(self):
        gh = Fixture()
        gh.latest["commit"]["sha"] = "b" * 40
        result = gh.effective()
        self.assertIs(result["stable"], True)
        self.assertEqual(result["classic"], "EXPLICIT_ABSENCE")
        self.assertIsNone(D.c8_gate({"rulesets": {"stable": True, "active": 1,
            "census": [[ROW["id"], ROW["target"], ROW["enforcement"], ROW["updated_at"]]],
            "effective": result}, "main_protected": True, "main_classic_protection": False}))

    def test_protection_drift_blocks(self):
        for field, value in (("protection", {"enabled": True}), ("protected", False),
                             ("name", "other"), ("protection", None),
                             ("protected", 1), ("protection", {"enabled": 0})):
            with self.subTest(field=field, value=value):
                gh = Fixture()
                gh.latest[field] = value
                self.assertIs(gh.effective()["stable"], False)

    def test_final_census_drift_or_incomplete_blocks(self):
        for rows, complete in (([dict(ROW, updated_at="new")], True),
                               ([ROW, dict(ROW, id=99)], True),
                               ([ROW], False)):
            with self.subTest(rows=rows, complete=complete):
                gh = Fixture()
                gh.rows, gh.complete = rows, complete
                self.assertIs(gh.effective()["stable"], False)


class MainMoveMutations(unittest.TestCase):
    def assert_killed(self, old, new, case):
        function = B.effective_main_rules
        source = textwrap.dedent(inspect.getsource(function))
        self.assertEqual(source.count(old), 1)
        scope = dict(function.__globals__)
        exec(compile(source.replace(old, new, 1), "<c8-main-move-mutant>", "exec"), scope)
        baseline = unittest.TestResult()
        MainMoveRace(case).run(baseline)
        self.assertTrue(baseline.wasSuccessful(), baseline.failures + baseline.errors)
        with patch.object(B, "effective_main_rules", scope[function.__name__]):
            result = unittest.TestResult()
            MainMoveRace(case).run(result)
        self.assertFalse(result.errors, result.errors)
        self.assertTrue(result.failures, "mutant survived")

    def test_protection_projection_mutant_killed(self):
        self.assert_killed('("name", "protected", "protection")',
                           '("name", "protected")', "test_protection_drift_blocks")

    def test_final_census_mutant_killed(self):
        self.assert_killed('if ruleset_census(read1, r3, complete and c3).get("stable") is not True:',
                           'if False:', "test_final_census_drift_or_incomplete_blocks")

    def test_rollback_restores_reproduced_failure(self):
        self.assert_killed('if not isinstance(latest, dict) or protection_view(latest) != protection_view(branch):',
                           'if latest != branch:', "test_commit_only_move_preserves_c8")


if __name__ == "__main__":
    unittest.main()
