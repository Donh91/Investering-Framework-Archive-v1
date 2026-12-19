"""Offline tests: ORACLE staging in the commit step of the (unapplied) wiring patch, run for real.

The step "Commit mature outcomes with remote readback" of the PATCHED workflow runs whole,
with real bash (-eo pipefail, as Actions runs `shell: bash`), a real index and a disposable
local bare `origin`. The stage CLI is the real `custody_receipt_v1.py stage` under the real
interpreter. Nothing here touches this repository, a remote or a workflow file.

Reported on 5dd039cc (#2479, comment 7539150426): the earlier staging block staged planted
evidence with the switch '0', evidence without legs, incomplete and extra legs, and targets
the run never produced. Each case must now stage no ORACLE path (with a typed reason when the
switch is on) and leave the legacy outcome commit intact. Only the exact paths of complete
targets that THIS run attempt listed as created are staged, and a refusal then fails the
receipt step after the push, so the existing incident route opens.

Fixture history is written with `fast-import` into the disposable bare repository.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

import yaml

from scripts.oracle import custody_receipt_v1 as cr
from tests.oracle.test_custody_receipt_v1 import ISSUED, RUN_ID, TARGET, World, make_evidence, PRICES
from tests.oracle.test_custody_wiring_patch_v1 import COMMIT, FLAG, RECEIPT, WIRING, WORKFLOW, run_git_apply

ROOT = Path(__file__).resolve().parents[2]
LEGACY = "04_MARKET_LEARNING/handlekompas/official/outcomes/2026/12/OUTCOME-fixture.json"
SEED = {
    "04_MARKET_LEARNING/handlekompas/official/outcomes/README.md": b"legacy outcomes\n",
    "research/framework_memory/settlement_evidence/README.md": b"legacy parent\n",
    "research/framework_memory/settlement_raw/README.md": b"legacy parent\n",
}
ATTEMPT = 1


def patched_steps():
    tmp = Path(tempfile.mkdtemp(prefix="oracle-staging-wf-"))
    try:
        target = tmp / "tree" / WORKFLOW
        target.parent.mkdir(parents=True)
        target.write_text((ROOT / WORKFLOW).read_text())
        if run_git_apply(tmp / "tree", WIRING, "--check").returncode == 0:
            applied = run_git_apply(tmp / "tree", WIRING)
            assert applied.returncode == 0, applied.stderr
        doc = yaml.safe_load(target.read_text())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    steps = [s for job in doc["jobs"].values() for s in job.get("steps", [])]
    return {s["name"]: s for s in steps if "name" in s}


def history_stream(files):
    out = [b"commit refs/heads/main\n", b"committer Fixture <fixture@example.invalid> 1700000000 +0000\n",
           b"data 4\nseed\n"]
    for path, raw in sorted(files.items()):
        out += [b"M 100644 inline " + path.encode() + b"\n", b"data %d\n" % len(raw), raw, b"\n"]
    out.append(b"done\n")
    return b"".join(out)


def manifest(keys, run_id=RUN_ID, run_attempt=ATTEMPT):
    return json.dumps({"contract": cr.PRODUCED_CONTRACT, "created": sorted(keys), "run_attempt": run_attempt,
                       "run_id": run_id}, sort_keys=True, separators=(",", ":")).encode()


class StagingWorld(unittest.TestCase):
    """A clone of a disposable bare origin, with the patched commit step ready to run."""

    @classmethod
    def setUpClass(cls):
        cls.steps = patched_steps()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="oracle-staging-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        (self.tmp / "home").mkdir()
        self.runner_temp = self.tmp / "runner-temp"
        self.runner_temp.mkdir()
        self.mark = self.tmp / "calls.txt"
        self.env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.tmp / "home"),
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "LC_ALL": "C"}
        self.eth = World("ETHBTC")
        self.btc = World("BTC")

    # ---------------------------------------------------------------------------------- fixture repository
    def vcs(self, cwd, *args, stdin=None):
        proc = subprocess.run(["git", *args], cwd=cwd, env=self.env, input=stdin, capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))
        return proc.stdout.decode().strip()

    def make_repo(self, tracked=None):
        self.bare = self.tmp / "origin-bare"
        self.vcs(self.tmp, "init", "-q", "--bare", "--initial-branch=main", str(self.bare))
        self.vcs(self.bare, "fast-import", "--quiet", "--done", stdin=history_stream({**SEED, **(tracked or {})}))
        self.seed = self.vcs(self.bare, "rev-parse", "main")
        self.repo = self.tmp / "repo"
        self.vcs(self.tmp, "clone", "-q", str(self.bare), str(self.repo))
        os.symlink(ROOT / "scripts", self.repo / "scripts")      # the stage CLI, by the step's relative path
        self.put({LEGACY: b'{"legacy":true}\n'})
        return self.repo

    def put(self, files):
        for relative, raw in files.items():
            path = self.repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)

    def put_manifest(self, raw):
        (self.runner_temp / f"oracle-settlement-produced-{RUN_ID}-{ATTEMPT}.json").write_bytes(raw)

    def fake_bin(self, *fakes):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        python = bin_dir / "python"
        python.write_text(f'#!/bin/sh\necho "python $*" >> "$MARK"\nexec "{sys.executable}" "$@"\n')
        python.chmod(0o755)
        for name in fakes:
            path = bin_dir / name
            path.write_text('#!/bin/sh\necho "' + name + ' $*" >> "$MARK"\nexit 0\n')
            path.chmod(0o755)
        return bin_dir

    def run_step(self, name, flag, **extra):
        step = self.steps[name]
        env = {**self.env, FLAG: flag,
               "PATH": f"{self.fake_bin('gh')}:{self.env['PATH']}", "MARK": str(self.mark),
               "RUNNER_TEMP": str(self.runner_temp), "GITHUB_RUN_ID": str(RUN_ID),
               "GITHUB_RUN_ATTEMPT": str(ATTEMPT),
               # These cases model a producer step that succeeded; a failed producer is its own case.
               "ORACLE_PRODUCER_OUTCOME": "success", **extra}
        proc = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
                              cwd=self.repo, env=env, capture_output=True, text=True, timeout=180)
        calls = self.mark.read_text().splitlines() if self.mark.exists() else []
        if self.mark.exists():
            self.mark.unlink()
        return proc, calls

    def pushed(self):
        tip = self.vcs(self.bare, "rev-parse", "main")
        if tip == self.seed:
            return []
        return sorted(self.vcs(self.bare, "diff", "--name-only", self.seed, tip).splitlines())

    def oracle_index(self):
        return self.vcs(self.repo, "diff", "--cached", "--name-only", "--", cr.EVIDENCE_ROOT, cr.RAW_ROOT)

    def assert_refused(self, proc, code):
        self.assertEqual(proc.returncode, 0, proc.stderr)                 # legacy commit is never blocked
        self.assertEqual(self.pushed(), [LEGACY])                          # legacy only, no ORACLE path
        self.assertEqual(self.oracle_index(), "")
        self.assertIn(code + "\n", proc.stderr)
        self.assertIn("ORACLE_SETTLEMENT_STAGING_REFUSED", proc.stdout)


class CommitStepStagingTests(StagingWorld):
    # ---------------------------------------------------------------- the six reported cases (CP034 follow-up)
    def test_switch_off_stages_no_planted_complete_target_and_runs_no_python(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put_manifest(manifest([self.eth.key]))
        literal = self.steps[COMMIT].get("env", {}).get(FLAG, "0")
        self.assertEqual(literal, "0")
        proc, calls = self.run_step(COMMIT, literal)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.pushed(), [LEGACY])
        self.assertEqual([c for c in calls if c.startswith("python")], [])
        self.assertIn("ORACLE_SETTLEMENT_STAGING_OFF\n", proc.stdout)
        for value in ("", "true", "01", "yes"):                            # only the exact '1' is on
            self.vcs(self.repo, "reset", "-q", "--hard", "origin/main")
            proc, calls = self.run_step(COMMIT, value)
            self.assertEqual((proc.returncode, [c for c in calls if c.startswith("python")]), (0, []), value)
            self.assertEqual(self.oracle_index(), "")

    def test_evidence_without_any_raw_leg_is_refused(self):
        self.make_repo()
        self.put({cr.evidence_path(self.eth.key): self.eth.evidence_raw})
        self.put_manifest(manifest([self.eth.key]))
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_STAGE_LEG_MISSING")

    def test_ethbtc_missing_its_second_leg_is_refused(self):
        self.make_repo()
        self.put({p: b for p, b in self.eth.files.items() if not p.endswith("/ETHUSDT.json")})
        self.put_manifest(manifest([self.eth.key]))
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_STAGE_LEG_MISSING")

    def test_extra_json_in_the_raw_target_is_refused(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put({f"{cr.RAW_ROOT}/{self.eth.key}/ETHBTC.json": b"[]"})
        self.put_manifest(manifest([self.eth.key]))
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_STAGE_UNLISTED_PATH")

    def test_a_complete_target_this_run_did_not_produce_is_refused(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put(self.btc.files)
        self.put_manifest(manifest([self.eth.key]))
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_STAGE_UNLISTED_PATH")

    def test_raw_only_partial_write_stages_nothing(self):
        self.make_repo()
        self.put({p: b for p, b in self.eth.files.items() if p != cr.evidence_path(self.eth.key)})
        self.put_manifest(manifest([]))
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_STAGE_UNLISTED_PATH")

    # ---------------------------------------------------------------------------------- run binding
    def test_manifest_of_another_attempt_or_run_is_refused(self):
        self.make_repo()
        self.put(self.eth.files)
        for raw in (manifest([self.eth.key], run_attempt=2), manifest([self.eth.key], run_id=RUN_ID - 1)):
            self.put_manifest(raw)
            self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_PRODUCED_RUN_MISMATCH")

    def test_missing_manifest_is_refused(self):
        self.make_repo()
        self.put(self.eth.files)
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_STAGE_MANIFEST_MISSING")

    def test_tampered_leg_is_refused(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put({cr.raw_path(self.eth.key, "BTCUSDT"): self.eth.files[cr.raw_path(self.eth.key, "BTCUSDT")] + b" "})
        self.put_manifest(manifest([self.eth.key]))
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_RAW_SHA_MISMATCH")

    def test_evidence_already_on_main_is_not_created_by_this_run(self):
        self.make_repo(tracked=self.eth.files)
        self.put_manifest(manifest([self.eth.key]))
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_STAGE_NOT_CREATED_THIS_RUN")

    def test_a_path_an_earlier_step_staged_is_refused_and_unstaged(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put_manifest(manifest([self.eth.key]))
        self.vcs(self.repo, "add", "--", cr.evidence_path(self.eth.key))
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_STAGE_TREE_NOT_CLEAN")

    # ---------------------------------------------------------------------------------- the accepted case
    def test_listed_complete_target_stages_exactly_its_three_paths(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put_manifest(manifest([self.eth.key]))
        proc, calls = self.run_step(COMMIT, "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.pushed(), sorted([LEGACY, *self.eth.files]))
        self.assertIn("ORACLE_SETTLEMENT_STAGED 3\n", proc.stdout)
        self.assertNotIn("REFUSED", proc.stdout)
        self.assertEqual([c.split()[1:3] for c in calls if c.startswith("python")],
                         [["scripts/oracle/custody_receipt_v1.py", "stage"]])

    def test_a_failed_producer_stages_nothing_and_never_blocks_the_legacy_commit(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put_manifest(manifest([self.eth.key]))
        proc, calls = self.run_step(COMMIT, "1", ORACLE_PRODUCER_OUTCOME="failure")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.pushed(), [LEGACY])
        self.assertEqual(self.oracle_index(), "")
        self.assertIn("ORACLE_SETTLEMENT_STAGING_PRODUCER_FAILED\n", proc.stdout)
        self.assertEqual([c for c in calls if c.startswith("python")], [])

    # ------------------------------------------------------------- a refusal surfaces after the legacy push
    def test_receipt_step_fails_the_job_when_staging_was_refused(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put({f"{cr.RAW_ROOT}/{self.eth.key}/extra.json": b"[]"})
        self.put_manifest(manifest([self.eth.key]))
        self.assert_refused(self.run_step(COMMIT, "1")[0], "ORACLE_CUSTODY_STAGE_UNLISTED_PATH")
        proc, calls = self.run_step(RECEIPT, "1", ORACLE_PRODUCER_OUTCOME="success")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ORACLE_SETTLEMENT_EVIDENCE_NOT_ON_MAIN", proc.stdout)
        self.assertEqual([c for c in calls if not c.startswith("git ")], [])   # no gh, no python


class StageFunctionTests(StagingWorld):
    """The stage function itself: switch, attempt, manifest and clock refusals, typed."""

    def stage(self, flag="1", attempt=ATTEMPT):
        return cr.stage_created_targets(self.repo, flag=flag,
                                        produced=self.runner_temp / f"oracle-settlement-produced-{RUN_ID}-{ATTEMPT}.json",
                                        run_id=RUN_ID, run_attempt=attempt)

    def assertCode(self, code, fn):
        with self.assertRaises(cr.CustodyError) as caught:
            fn()
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.oracle_index(), "")

    def test_switch_not_exactly_one_reads_and_runs_nothing(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put_manifest(manifest([self.eth.key]))
        with mock.patch.object(cr.subprocess, "run", side_effect=AssertionError("git called")):
            for flag in (None, "", "0", "true", " 1", "1\n"):
                self.assertEqual(self.stage(flag=flag), [])
        self.assertEqual(self.oracle_index(), "")

    def test_attempt_beyond_the_policy_is_refused(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put_manifest(manifest([self.eth.key], run_attempt=2))
        self.assertCode("ORACLE_CUSTODY_ATTEMPT_NOT_ALLOWED", lambda: self.stage(attempt=2))

    def test_invalid_or_duplicate_manifest_keys_are_refused(self):
        self.make_repo()
        self.put(self.eth.files)
        for created in (["not-a-key"], [self.eth.key, self.eth.key]):
            self.put_manifest(json.dumps({"contract": cr.PRODUCED_CONTRACT, "created": created,
                                          "run_attempt": ATTEMPT, "run_id": RUN_ID}).encode())
            self.assertCode("ORACLE_CUSTODY_PRODUCED_INVALID", self.stage)
        self.put_manifest(json.dumps({"contract": cr.PRODUCED_CONTRACT, "created": [self.eth.key]}).encode())
        self.assertCode("ORACLE_CUSTODY_PRODUCED_INVALID", self.stage)      # unbound (old) manifest shape

    def test_observation_before_the_target_is_not_due(self):
        self.make_repo()
        early = World("ETHBTC")
        early.set_evidence(*make_evidence(early.binding, early.admission, PRICES["ETHBTC"],
                                          retrieved=TARGET - timedelta(minutes=1)))
        self.put(early.files)
        self.put_manifest(manifest([early.key]))
        self.assertCode("ORACLE_CUSTODY_STAGE_NOT_DUE", self.stage)
        self.assertLess(ISSUED, TARGET)

    def test_accepted_list_is_exactly_the_listed_targets_paths(self):
        self.make_repo()
        self.put(self.eth.files)
        self.put(self.btc.files)
        self.put_manifest(manifest([self.eth.key, self.btc.key]))
        staged = self.stage()
        self.assertEqual(sorted(staged), sorted([*self.eth.files, *self.btc.files]))
        self.assertEqual(sorted(self.oracle_index().splitlines()), sorted(staged))


if __name__ == "__main__":
    unittest.main()
