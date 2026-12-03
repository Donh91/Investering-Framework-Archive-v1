"""Static, adversarial routing checks for the repository-local S1 skill."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import json
import unittest
from tests.exact_pr_head_support import ensure_exact_pr_head

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / ".agents/skills/s1-pr-repair-learning/SKILL.md"
CASES = ROOT / ".agents/skills/s1-pr-repair-learning/references/verified-casebook.json"


def register_head_restore(cls, root):
    """Record the checked-out commit of the shared working tree and register ONE class cleanup
    that restores it. Registered BEFORE any fetch/checkout: unittest runs class cleanups even when
    setUpClass raises (tearDownClass would not run), so a failed setup cannot leave later test
    modules on the PR-head tree. The cleanup verifies the restored HEAD and fails loudly."""
    original = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, text=True,
                              stdout=subprocess.PIPE, timeout=10).stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40}", original):
        raise AssertionError("S1_HEAD_RESTORE_ORIGINAL_INVALID")

    def restore():
        done = subprocess.run(["git", "checkout", "--detach", original], cwd=root, text=True,
                              capture_output=True, timeout=60, check=False)
        actual = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, text=True,
                                capture_output=True, timeout=10, check=False).stdout.strip()
        if done.returncode or actual != original:
            raise AssertionError("S1_HEAD_RESTORE_FAILED expected=%s actual=%s %s"
                                 % (original, actual, done.stderr[-3000:]))

    cls.addClassCleanup(restore)
    return original

class S1RepairLearningSkillTest(unittest.TestCase):
    def test_installed_skill_and_triggers(self):
        body = SKILL.read_text(encoding="utf-8")
        self.assertTrue(body.startswith("---\nname: s1-pr-repair-learning\n"))
        for marker in ("PROCESS_STALLED", "merge base", "adversarial negatives",
                       "native merge", "postmerge", "CANDIDATE_ONLY", "skill-quality-gate",
                       "Sol MAX", "original PR", "AGENTS.md"):
            self.assertIn(marker.lower(), body.lower())
        self.assertNotIn("AUTO_APPROVE", body)
        self.assertNotIn("AUTO_PAID_DISPATCH", body)

    def test_routing_is_discoverable_but_not_new_authority(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        registry = (ROOT / "00_ARCHIVE_CONTROL/SKILL_REGISTRY.md").read_text(encoding="utf-8")
        self.assertIn(".agents/skills/s1-pr-repair-learning/SKILL.md", agents)
        self.assertIn(".agents/skills/s1-pr-repair-learning/SKILL.md", registry)
        self.assertIn("existing", agents.split("### 0.2b S1", 1)[1].split("### 0.3", 1)[0].lower())
        self.assertIn("no new", registry.lower())

    def test_cases_separate_merge_from_production(self):
        packet = json.loads(CASES.read_text(encoding="utf-8"))
        self.assertEqual(packet["contract"], "S1_PR_REPAIR_LEARNING_CASEBOOK_v1")
        self.assertEqual({x["original_pr"] for x in packet["examples"]}, {176, 1879, 1889, 1900})
        self.assertTrue(all(x["merge_confirmed"] for x in packet["examples"]))
        self.assertTrue(all("not" in x["verified_limit"].lower() or
                            "remain" in x["verified_limit"].lower() or
                            "requires" in x["verified_limit"].lower()
                            for x in packet["examples"]))
        self.assertGreaterEqual(len(packet["negative_controls"]), 6)
        alpha = next(case for case in packet["examples"] if case["id"] == "S1-RECOVERY-ALPHA-176")
        self.assertEqual(alpha["repository"], "Donh91/Meme-Alpha-Lab")
        self.assertEqual(len(alpha["merged_main_sha"]), 40)
        self.assertEqual(len(alpha["conflict_resolution_sha"]), 40)
        self.assertEqual(alpha["original_files_preserved_without_blob_change"], 16)
        self.assertEqual(alpha["workflow_merge_additive_lines"], 19)
        self.assertEqual(alpha["overlapping_changed_paths"], [".github/workflows/v4-gate.yml"])
        self.assertEqual(alpha["exact_head_ci"]["event"], "pull_request")
        self.assertEqual(alpha["exact_head_ci"]["conclusion"], "success")
        self.assertIn("NOT VERIFIED", alpha["verified_limit"])
        self.assertIn("owner-invoked", alpha["verified_limit"])


class S1ReleaseControlHostAcceptance(unittest.TestCase):
    """Actual Node and Chrome acceptance of existing S1 read-only code, no workflow edit."""

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if cls.node is None:
            raise AssertionError("S1_NODE_NOT_INSTALLED")
        found = subprocess.run([cls.node, "--version"], check=True, text=True,
                               stdout=subprocess.PIPE, timeout=10).stdout.strip()
        major = int(found.removeprefix("v").split(".")[0])
        if major < 22:
            alternatives = sorted(Path("/opt/hostedtoolcache/node").glob("22.*/x64/bin/node"))
            if alternatives:
                cls.node = str(alternatives[-1])
                found = subprocess.run([cls.node, "--version"], check=True,
                                       text=True, stdout=subprocess.PIPE, timeout=10).stdout.strip()
                major = int(found.removeprefix("v").split(".")[0])
        if major < 22:
            raise AssertionError("S1_NODE_22_REQUIRED_FOUND_" + found)
        print("S1_CI_NODE_VERSION=" + found, flush=True)
        if os.getenv("GITHUB_EVENT_NAME") == "pull_request":
            event_path = os.getenv("GITHUB_EVENT_PATH")
            if not event_path:
                raise AssertionError("S1_PR_EVENT_PATH_MISSING")
            event = json.loads(Path(event_path).read_text(encoding="utf-8"))
            head = event.get("pull_request", {}).get("head", {}).get("sha", "")
            if not re.fullmatch(r"[0-9a-f]{40}", head):
                raise AssertionError("S1_PR_EVENT_HEAD_INVALID")
            # The full suite shares this working tree: restore the merge-ref checkout after this
            # class, also when setUpClass fails after the checkout (see register_head_restore).
            register_head_restore(cls, ROOT)
            # Never `git fetch --depth=1` into the shared full-history checkout: it turns the
            # whole repository shallow for every later test. The helper fetches only in an
            # already-shallow standalone checkout, and only the merge ref's bound second parent.
            try:
                ensure_exact_pr_head(ROOT, head)
            except (ValueError, subprocess.SubprocessError) as error:
                raise AssertionError("S1_HEAD_CHECKOUT_FAILED " + repr(error)[-3000:]) from error
            completed = subprocess.run(["git", "checkout", "--detach", head], cwd=ROOT, text=True,
                                       capture_output=True, timeout=60, check=False)
            if completed.returncode:
                raise AssertionError("S1_HEAD_CHECKOUT_FAILED " + completed.stderr[-3000:])
            actual = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                    check=True, text=True, stdout=subprocess.PIPE,
                                    timeout=10).stdout.strip()
            if actual != head:
                raise AssertionError("S1_PR_HEAD_MISMATCH")
            print("S1_CI_EXACT_PR_HEAD=" + head, flush=True)
        elif os.getenv("CI") and os.getenv("GITHUB_EVENT_NAME") not in ("push", "workflow_dispatch"):
            raise AssertionError("S1_HOST_EVENT_UNKNOWN")

    def _run(self, argv, *, env=None, timeout=80):
        result = subprocess.run([self.node, *argv], cwd=ROOT, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=timeout, check=False)
        self.assertEqual(result.returncode, 0, result.stdout[-12000:])
        return result.stdout

    def test_node_public_privacy_regressions(self):
        output = self._run([
            "--test-reporter=tap",  # Node 22/24 format-stable, preserves exact TAP assertions
            "--test",
            "tools/s1-release-control/test-discovery-inventory-v1.mjs",
            "tools/s1-release-control/test-agent-work-hub-v1.mjs",
            "tools/s1-release-control/test-history-core-v1.mjs",
            "tools/s1-release-control/test-static.mjs",
        ])
        matches = dict((key, int(count)) for key, count in
                       re.findall(r"(?m)^# (tests|pass|fail) (\d+)$", output))
        self.assertGreaterEqual(matches.get("tests", 0), 37, output[-6000:])
        self.assertEqual(matches.get("pass"), matches["tests"], output[-6000:])
        self.assertEqual(matches.get("fail"), 0, output[-6000:])
        print("S1_CI_HOSTED_NODE_TESTS=" + str(matches["tests"]) + "_PASS_0_FAIL", flush=True)

    def test_chrome_public_and_api_denied(self):
        for mode, expected in (("mock", "MOCK_PUBLIC_SUCCESS"), ("denied", "API_DENIED")):
            with self.subTest(mode=mode):
                env = os.environ.copy()
                env["S1_BROWSER_MODE"] = mode
                output = self._run(["tools/s1-release-control/test-browser.mjs"],
                                   env=env, timeout=100)
                match = re.search(r"S1_CHROME_ACCEPTANCE (\{[^\n]+\})", output)
                self.assertIsNotNone(match, output[-6000:])
                payload = json.loads(match.group(1))
                self.assertEqual(payload.get("mode"), expected)
                self.assertEqual([x["width"] for x in payload.get("reports", [])],
                                 [390, 430, 1440])
                self.assertEqual(payload.get("exceptions"), [])
                print("S1_CI_HOSTED_CHROME_" + expected + "_PASS_390_430_1440", flush=True)

if __name__ == "__main__":
    unittest.main()


class HeadRestoreLifecycleTest(unittest.TestCase):
    """Real unittest lifecycle on a disposable repository; never touches the shared checkout."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                        cwd=self.repo, check=True, capture_output=True, text=True)
        git("init", "-q")
        (self.repo / "f").write_text("a"); git("add", "f"); git("commit", "-qm", "a")
        self.old = git("rev-parse", "HEAD").stdout.strip()
        (self.repo / "f").write_text("b"); git("commit", "-qam", "b")
        self.merge_ref = git("rev-parse", "HEAD").stdout.strip()
        git("checkout", "-q", "--detach", self.merge_ref)

    def head(self):
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, check=True,
                              capture_output=True, text=True).stdout.strip()

    def run_class(self, fail_after_checkout, break_restore=False):
        repo, old = self.repo, self.old

        class Probe(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                register_head_restore(cls, repo)
                subprocess.run(["git", "checkout", "-q", "--detach", old], cwd=repo, check=True)
                if break_restore:
                    (repo / ".git" / "index.lock").write_text("")
                if fail_after_checkout:
                    raise AssertionError("S1_PR_HEAD_MISMATCH")

            def test_on_pr_head(self):
                self.assertEqual(subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True,
                                                capture_output=True, text=True).stdout.strip(), old)

        result = unittest.TestResult()
        unittest.TestLoader().loadTestsFromTestCase(Probe).run(result)
        return result

    def test_restores_after_normal_class_completion(self):
        result = self.run_class(fail_after_checkout=False)
        self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
        self.assertEqual(self.head(), self.merge_ref)

    def test_restores_after_post_checkout_setup_exception(self):
        result = self.run_class(fail_after_checkout=True)
        self.assertEqual(len(result.errors), 1)
        self.assertIn("S1_PR_HEAD_MISMATCH", str(result.errors[0][1]))
        self.assertEqual(self.head(), self.merge_ref)

    def test_failed_restore_is_visible(self):
        result = self.run_class(fail_after_checkout=False, break_restore=True)
        self.assertTrue(any("S1_HEAD_RESTORE_FAILED" in str(e[1]) for e in result.errors),
                        result.errors)
