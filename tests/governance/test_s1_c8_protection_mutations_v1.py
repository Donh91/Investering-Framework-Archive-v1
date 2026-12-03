"""Executed offline mutation controls for WO-C8P: mutate one actual function at a time."""
import inspect
import textwrap
import unittest
from unittest.mock import patch

from test_s1_c8_protection_read_v1 import C8ProtectionProof
from scripts.governance import s1_tick_brief_v1 as B


def mutated(function, before, after):
    source = textwrap.dedent(inspect.getsource(function))
    if source.count(before) != 1:
        raise AssertionError("mutation anchor not unique")
    scope = dict(function.__globals__)
    exec(compile(source.replace(before, after, 1), "<wo-c8p-mutant>", "exec"), scope)
    return scope[function.__name__]


class MutationProof(unittest.TestCase):
    def test_five_independent_guards_are_killed(self):
        cases = [
            (B, "effective_main_rules", 'json.loads(exc.read()).get("message") == "Branch not protected"',
             'exc.code == 404', "test_admin_auth_failures_and_ambiguous_404_block"),
            (B, "effective_main_rules", 'gh.protection_get("branches/main/protection")',
             'gh.get("branches/main/protection")', "test_explicit_absence_continues_and_uses_admin_not_writer"),
            (B.GitHub, "protection_get", "return self._protection.get(path, params)",
             "try:\n        return self._protection.get(path, params)\n    except urllib.error.HTTPError:\n        return self.get(path, params)",
             "test_absent_secret_blocks_without_fallback_and_is_rollback"),
            (B, "effective_main_rules", "if not isinstance(latest, dict) or protection_view(latest) != protection_view(branch):", "if False:", "test_enabled_and_drift_still_block"),
            (B, "effective_main_rules", 'if not isinstance(branch.get("protection"), dict) or branch["protection"].get("enabled") is not False:',
             "if False:", "test_enabled_and_drift_still_block"),
        ]
        for owner, name, old, new, test in cases:
            with self.subTest(mutant=old):
                baseline = unittest.TestResult()
                C8ProtectionProof(test).run(baseline)
                self.assertTrue(baseline.wasSuccessful(), baseline.failures + baseline.errors)
                with patch.object(owner, name, mutated(getattr(owner, name), old, new)):
                    result = unittest.TestResult()
                    C8ProtectionProof(test).run(result)
                self.assertFalse(result.errors, result.errors)
                self.assertTrue(result.failures, "mutant survived")


if __name__ == "__main__":
    unittest.main()
