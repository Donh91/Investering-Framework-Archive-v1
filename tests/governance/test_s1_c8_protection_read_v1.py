"""WO-C8P red-first: separate, bounded admin-read proof; no network or secrets."""
import copy
import io
import json
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch, Mock

import yaml
from scripts.governance import s1_tick_brief_v1 as B
from scripts.governance import s1_decision_v1 as D

ROOT = Path(__file__).resolve().parents[2]
SECRET = "fixture-admin-token-not-real"
JOB = "fixture-job-token-not-real"
CLASSIC = "branches/main/protection"
SUITES = "rulesets/rule-suites"
BRANCH = {"name": "main", "protected": True, "protection": {"enabled": False}, "commit": {"sha": "a" * 40}}
ROW = {"id": 28264162, "target": "branch", "enforcement": "active", "updated_at": "t",
       "source_type": "Repository", "source": B.REPO}
DETAIL = dict(ROW, conditions={"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
              rules=[{"type": "deletion"}, {"type": "non_fast_forward"}], current_user_can_bypass="never")


class C8ProtectionProof(unittest.TestCase):
    def proof(self, code=404, message="Branch not protected", token=SECRET, enabled=False, drift=False):
        branch = copy.deepcopy(BRANCH)
        branch["protection"]["enabled"] = enabled
        regular_paths = []
        client = B.GitHub(JOB, protection_token=token)
        def normal(path, params=None):
            regular_paths.append(path)
            if path == "rulesets/28264162":
                return copy.deepcopy(DETAIL)
            if path == "rules/branches/main":
                return DETAIL["rules"]
            if path == "rulesets":
                return [copy.deepcopy(ROW)] if params["page"] == 1 else []
            if path == "branches/main":
                return dict(branch, protection={"enabled": True}) if drift else branch
            if path == CLASSIC:
                # A fallback is not permitted, even if the ordinary token happened to see an exact 404.
                raise urllib.error.HTTPError(path, 404, "fixture", {}, io.BytesIO(b'{"message":"Branch not protected"}'))
            raise AssertionError(path)
        client.get = normal
        opener = Mock()
        if code == 200:
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            response.read.return_value = b"{}"
            opener.open.return_value = response
        else:
            opener.open.side_effect = urllib.error.HTTPError(CLASSIC, code, SECRET, {},
                io.BytesIO(json.dumps({"message": message, "debug": SECRET}).encode()))
        with patch.object(B.urllib.request, "build_opener", return_value=opener):
            effective = B.effective_main_rules(client, branch, [ROW], [ROW], True)
        gate = D.c8_gate({"rulesets": {"stable": True, "active": 1,
                         "census": [[28264162, "branch", "active", "t"]], "effective": effective},
                         "main_protected": True, "main_classic_protection": enabled})
        self.assertNotIn(CLASSIC, regular_paths)
        self.assertNotIn(SECRET, json.dumps(effective))
        self.assertNotIn(JOB, json.dumps(effective))
        return effective, gate, opener, client, regular_paths

    def test_explicit_absence_continues_and_uses_admin_not_writer(self):
        effective, gate, opener, client, paths = self.proof()
        self.assertEqual(effective["classic"], "EXPLICIT_ABSENCE")
        self.assertIsNone(gate)
        req = opener.open.call_args.args[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.get_header("Authorization"), "Bearer " + SECRET)
        self.assertTrue(req.full_url.endswith("/" + CLASSIC))
        self.assertEqual(paths.count("rulesets/28264162"), 2)
        self.assertEqual(client.calls, 1)
        self.assertEqual(effective["token_bypass"], "never")

    def test_admin_auth_failures_and_ambiguous_404_block(self):
        for code, message in [(401, "Bad credentials"), (403, "Forbidden"), (404, "Not Found"), (200, "")]:
            with self.subTest(code=code):
                effective, gate, *_ = self.proof(code=code, message=message)
                self.assertNotEqual(effective["classic"], "EXPLICIT_ABSENCE")
                self.assertIsNotNone(gate)

    def test_absent_secret_blocks_without_fallback_and_is_rollback(self):
        effective, gate, opener, client, paths = self.proof(token="")
        self.assertEqual(effective["classic"], "HTTP_403")
        self.assertEqual(gate, "C8:classic_unproven")
        opener.open.assert_not_called()
        self.assertEqual(client.calls, 0)
        self.assertNotIn(CLASSIC, paths)

    def test_enabled_and_drift_still_block(self):
        effective, gate, opener, *_ = self.proof(enabled=True)
        self.assertEqual(effective["classic"], "UNPROVEN")
        self.assertIsNotNone(gate)
        opener.open.assert_not_called()
        effective, gate, *_ = self.proof(drift=True)
        self.assertFalse(effective["stable"])
        self.assertEqual(gate, "C8:ruleset_census")

    def test_read_only_and_exact_allowlist(self):
        c = B.ProtectionReadClient(SECRET, lambda: None)
        for attr in ("post", "put", "patch", "delete", "merge", "_request"):
            with self.subTest(attr=attr), self.assertRaises(AttributeError):
                getattr(c, attr)
        for path in ("issues", "branches/main", "rulesets/28264162", "https://example.com", CLASSIC + "?x=y", CLASSIC + "/../issues"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                c.get(path)
        with self.assertRaises(ValueError):
            c.get(CLASSIC, {"url": "https://example.com"})
        with self.assertRaises(ValueError):
            c.get(SUITES, {"ref": "refs/heads/other", "per_page": 5})

    def test_rule_suite_uses_admin_and_is_exact_commit_bound(self):
        gh = B.GitHub(JOB, protection_token=SECRET)
        gh.get = Mock(side_effect=AssertionError("ordinary client must not read suites"))
        opener = Mock()
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps([{"after_sha": "a" * 40, "result": "pass"},
                                                  {"after_sha": "b" * 40, "result": "bypass"}]).encode()
        opener.open.return_value = response
        with patch.object(B.urllib.request, "build_opener", return_value=opener):
            self.assertEqual(B.postmerge_rule_suite(gh, "a" * 40), "pass")
        req = opener.open.call_args.args[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer " + SECRET)
        self.assertEqual(req.get_method(), "GET")
        self.assertIn("/" + SUITES + "?", req.full_url)
        gh.get.assert_not_called()

    def test_error_projection_receipt_and_heartbeat_never_contain_fixture_token(self):
        for code, message in [(404, "Branch not protected"), (401, "Bad credentials"),
                              (403, "Forbidden"), (404, "Not Found"), (200, "")]:
            with self.subTest(code=code, message=message):
                effective, gate, *_ = self.proof(code=code, message=message)
                result = ("NOTHING_ACTIONABLE(skipped=lane:" + gate + ")" if gate else "NOTHING_ACTIONABLE")
                decision = {"id": "fixture", "action": "NOOP", "pins_ok": True, "main": "a" * 40,
                            "contract": "a" * 8, "tick": "S1_TICK NOOP - - " + result,
                            "result": result, "merge": {"review": "CODEX"}, "skipped": ["lane:" + gate] if gate else []}
                brief = {"rulesets": {"stable": True, "active": 1,
                         "census": [[28264162, "branch", "active", "t"]], "effective": effective},
                         "main_protected": True, "main_classic_protection": False,
                         "complete": True, "lane": {"state": "ON"}, "executor_watch": {"state": "OK"}}
                heartbeat = D.native_heartbeat_body(decision, brief, "123")
                self.assertNotIn(SECRET, heartbeat)
                self.assertNotIn(JOB, heartbeat)
                if gate is None:
                    receipt = D.merge_receipt_body(decision, 1, 2,
                        {"pr": 3, "head": "b" * 40, "merge_commit": "c" * 40, "main_after": "c" * 40, "paths": 1},
                        "123", 4, effective_rules=effective, rule_suite="pass")
                    self.assertNotIn(SECRET, receipt)
                    self.assertNotIn(JOB, receipt)
        self.assertNotIn("S1_PROTECTION_READ_TOKEN", B.token_git_env(JOB, {"S1_PROTECTION_READ_TOKEN": SECRET}))

    def test_secret_only_in_two_main_steps_never_run_or_publish(self):
        name = "S1_PROTECTION_READ_TOKEN"
        expected = {"s1-tick-brief.yml": ("build", "Build the brief from native reads"),
                    "s1-executor.yml": ("execute", "Execute the one decided action (re-verified natively; writes only when the switch on main is LIVE)")}
        for fn, (jobname, stepname) in expected.items():
            raw = (ROOT / ".github/workflows" / fn).read_text()
            doc = yaml.safe_load(raw)
            self.assertEqual(raw.count("secrets." + name), 1)
            self.assertNotIn(name, json.dumps({k:v for k,v in doc.items() if k != "jobs"}))
            for job, data in doc["jobs"].items():
                self.assertNotIn(name, json.dumps({k:v for k,v in data.items() if k != "steps"}))
                for step in data["steps"]:
                    if (job, step.get("name")) == (jobname, stepname):
                        reader = ("main/" if job == "build" else "") + "scripts/governance/s1_protection_read_v1.py"
                        self.assertEqual(step["env"][name], "${{ hashFiles('" + reader + "') != '' && secrets.S1_PROTECTION_READ_TOKEN || '' }}")
                        self.assertIn("refs/heads/main", data["if"])
                    else:
                        self.assertNotIn(name, json.dumps(step))
                    self.assertNotIn(name, step.get("run", ""))
            self.assertNotIn("pull_request", doc.get(True, {}))

if __name__ == "__main__":
    unittest.main()
