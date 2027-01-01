"""Disposable local Git remotes only. No account data or external requests."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

TOP = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "guard", TOP / "scripts/learning/rolling14_publication_guard.py"
)
g = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(g)
WF = (TOP / ".github/workflows/compass-outcomes.yml").read_text()
CLOCK = "2026-12-20T01:22:44Z"
CORE = Path("04_MARKET_LEARNING/handlekompas/official/outcomes/current.json")


def git(*args, cwd=None):
    return subprocess.check_output(["git", *args], cwd=cwd, stderr=subprocess.PIPE).strip()


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def report(scope="rolling14", **fields):
    obj = dict(contract=g.CONTRACT, scope=scope, generated_at_utc=CLOCK,
               copenhagen_date="2026-12-20", research_only=True, trade_permission="NONE",
               frozen_forecasts_unchanged=True, automatic_model_reweighting=False,
               first_known_publication_verified=False, certified_predictive_skill=None)
    return json.dumps({**obj, **fields}).encode()


class Split(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        loc = Path(tmp.name).resolve()
        self.addCleanup(os.chdir, Path.cwd())
        work = loc / "work"
        work.mkdir()
        os.chdir(work)
        safe = patch.dict(os.environ, {
            "PATH": os.environ["PATH"], "HOME": str(loc), "GIT_ALLOW_PROTOCOL": "file",
            "GIT_CONFIG_NOSYSTEM": "1", "GITHUB_RUN_ID": "3000", "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_EVENT_NAME": "schedule",
        }, clear=True)
        safe.start()
        self.addCleanup(safe.stop)
        self.remote = loc / "origin.git"
        self.other = loc / "other"
        git("init", "--bare", "-q", "-b", "main", self.remote)
        git("init", "-q", "-b", "main")
        git("config", "user.name", "test")
        git("config", "user.email", "test@example.invalid")
        git("commit", "--allow-empty", "-qm", "seed")
        git("remote", "add", "origin", self.remote)
        git("push", "origin", "main")
        self.checkout = g.out("rev-parse", "HEAD")
        os.environ["ROLLING14_SOURCE"] = self.checkout
        self.p, self.q = g.allowed(CLOCK)[1]
        self.manifest = loc / "sealed.json"
        put(CORE, b'{"value":1}')
        put(self.p, report())
        # Exercise the actual official-only step, including the case of leftover files.
        block = WF.split("- name: Commit mature outcomes with remote readback", 1)[1]
        script = textwrap.dedent(block.split("run: |", 1)[1].split("      - name:", 1)[0])
        subprocess.run(["bash", "-eo", "pipefail", "-c", script], check=True, capture_output=True)
        self.base = g.out("rev-parse", "HEAD")
        self.assertEqual(self.base, self.tip())
        self.assertEqual(g.out("diff", "--name-only", self.checkout, self.base), str(CORE))
        git("clone", "-q", self.remote, self.other)
        git("config", "user.name", "other", cwd=self.other)
        git("config", "user.email", "other@example.invalid", cwd=self.other)

    def tearDown(self):
        self.assertEqual(git("show", "main:" + str(CORE), cwd=self.remote), b'{"value":1}')

    def tip(self):
        return git("rev-parse", "main", cwd=self.remote).decode()

    def seal(self, *paths):
        g.seal(self.manifest, CLOCK, list(map(str, paths or [self.p])))

    def publish(self):
        return json.loads(g.publish(self.manifest, "success", self.checkout))

    def competing(self, data, target=None):
        target = target or self.p
        put(self.other / target, data)
        git("add", target, cwd=self.other)
        git("commit", "-qm", "parallel", cwd=self.other)
        git("push", "origin", "main", cwd=self.other)
        return self.tip()

    def test_sunday_publication_and_receipt(self):
        put(self.q, report("all"))
        self.seal(self.p, self.q)
        r = self.publish()
        self.assertEqual(r["state"], "REMOTE_CONFIRMED")
        self.assertEqual(r["original_checkout"], self.checkout)
        self.assertEqual(r["producer_head"], self.base)
        self.assertEqual(r["commit"], self.tip())
        self.assertFalse(r["admitted"])
        self.assertEqual(set(r["blobs"]), {str(self.p), str(self.q)})
        self.assertEqual(git("show", f"main:{self.p}", cwd=self.remote), report())

    def test_no_official_delta(self):
        os.environ["ROLLING14_SOURCE"] = self.checkout = self.base
        self.seal()
        self.assertEqual(self.publish()["parent"], self.base)

    def test_failure_does_not_publish(self):
        self.seal()
        self.assertEqual(g.publish(self.manifest, "failure", self.checkout), "OPTIONAL_REJECTED")
        self.assertEqual(self.tip(), self.base)

    def test_reject_deleted_history(self):
        git("add", self.p)
        git("commit", "-qm", "initial")
        git("rm", "-q", self.p)
        git("commit", "-qm", "delete")
        put(self.p, report())
        with self.assertRaises(ValueError):
            self.seal()

    def test_shallow_refusal(self):
        shallow = self.other.parent / "shallow"
        git("clone", "-q", "--depth=1", self.remote.as_uri(), shallow)
        os.chdir(shallow)
        put(self.p, report())
        with self.assertRaises(ValueError):
            self.seal()

    def test_dirty_tracked_data(self):
        self.seal()
        put(CORE, b"changed")
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish()
        self.assertEqual(self.tip(), self.base)

    def test_false_nested_authority(self):
        put(self.p, report(daily_shadow_calibration={"risk_observations": {"trading": True}}))
        with self.assertRaises(ValueError):
            self.seal()
        self.assertEqual(self.tip(), self.base)

    def test_review_authority_matrix(self):
        clean = {"status": "RESEARCH_ONLY", "trading": False, "promotion": False}
        seven = {"status": "PENDING_MAIN_PROOF", "checkout": self.base}
        for invalid in [
            {"status": "UNKNOWN", "trading": True},
            {**clean, "seven_day_width": {**seven, "trading": True}},
            {**clean, "risk_observations": {"status": "PENDING"}},
            {**clean, "risk_observations": {"status": "DESCRIPTIVE_ONLY", "trading": False}},
            {**clean, "seven_day_width": {**seven, "checkout": self.checkout}},
            {**clean, "seven_day_width": {**seven, "promotion": 0}},
        ]:
            with self.subTest(case=invalid):
                put(self.p, report(daily_shadow_calibration=invalid))
                with self.assertRaises(ValueError):
                    self.seal()
        clean.update(seven_day_width=seven, risk_observations={"status": "UNKNOWN"})
        put(self.p, report(daily_shadow_calibration=clean))
        self.seal()
        self.assertEqual(self.publish()["state"], "REMOTE_CONFIRMED")

    def test_false_authority(self):
        for fields in ({"first_known_publication_verified": True}, {"certified_predictive_skill": 1}):
            put(self.p, report(**fields))
            self.seal()
            with self.assertRaises(ValueError):
                self.publish()
            self.manifest.unlink()
        self.assertEqual(self.tip(), self.base)

    def test_edited_after_seal(self):
        self.seal()
        put(self.p, report(edited=True))
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.tip(), self.base)

    def test_unrelated_staged_change(self):
        self.seal()
        put(Path("other"), b"bad")
        git("add", "other")
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.tip(), self.base)

    def test_same_bytes_not_our_receipt(self):
        self.seal()
        winner = self.competing(report())
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.tip(), winner)

    def test_conflict_after_fetch(self):
        self.seal()
        real = g.git
        pushes = []
        def race(*args, **kwargs):
            if args[0] == "push":
                pushes.append(self.competing(report(other=True)))
            return real(*args, **kwargs)
        with patch.object(g, "git", race), self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(pushes, [self.tip()])
        self.assertEqual(git("show", f"main:{self.p}", cwd=self.remote), report(other=True))

    def test_lost_ack(self):
        self.seal()
        real = g.git
        def lost(*args, **kwargs):
            result = real(*args, **kwargs)
            if args[0] == "push":
                result.returncode = 1
            return result
        with patch.object(g, "git", lost):
            result = self.publish()
        self.assertEqual(result["state"], "REMOTE_PRESENT_NO_ACK")
        self.assertFalse(result["admitted"])
        self.assertEqual(self.tip(), result["commit"])

    def test_later_edit_then_restore_invalidates(self):
        self.seal()
        result = self.publish()
        git("pull", "--ff-only", "origin", "main", cwd=self.other)
        self.competing(report(edited=True))
        self.competing(report())
        with self.assertRaises(ValueError):
            g.confirm(self.base, result["commit"], result["reports"])

    def test_stage_order(self):
        self.assertLess(WF.index("Commit mature outcomes with remote readback"),
                        WF.index("Publish bounded daily rolling"))
        self.assertIn("steps.rolling14_research.outcome == 'success'", WF)
        self.assertNotIn("find 04_MARKET_LEARNING/handlekompas/research/rolling_14d/", WF)


if __name__ == "__main__":
    unittest.main(verbosity=2)
