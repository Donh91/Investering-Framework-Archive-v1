"""Offline tests: the owner-gated ORACLE #722 wiring patches (proposals, not wiring).

The two `.patch.txt` files under research/oracle/custody_transport_a/ are what an
owner would apply to wire the settlement producer and the custody receipt into
`.github/workflows/compass-outcomes.yml`. Nothing in this pull request applies
them. These tests prove, on a temporary copy only, that:

* the workflow patch applies to the current workflow file (or is already applied);
* it adds exactly two steps, one switch literal on the commit step and one staging
  sub-block, in the right order, removes nothing, and changes no trigger, permission,
  job, action or other part of an existing step;
* every site of the switch is the literal '0' or its exact guard line, never a comment;
* with the literal '0' both new steps and the staging sub-block run no command and write nothing;
* the producer, the stage CLI and the receipt step share one run-local produced list,
  bound to the run attempt (the staging itself runs for real in test_custody_staging_v1.py);
* only the producer step is soft, and the receipt step fails the job when it failed;
* the companion switch-pin test patch names exactly those sites.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "research/oracle/custody_transport_a"
WIRING = HERE / "compass-outcomes.custody-wiring.patch.txt"
PINS = HERE / "switch-pins-test.patch.txt"
WORKFLOW = ".github/workflows/compass-outcomes.yml"
PIN_TEST = "tests/cycle_navigator/test_weekly_publication_resilience.py"
FLAG = "CN_ORACLE_RECEIPT_FOLLOWUP"
OFF = f"          {FLAG}: '0'"
GUARD = f'          if [ "${FLAG}" != "1" ]; then'
PRODUCER = "Produce ORACLE settlement evidence"
PRODUCED = 'produced="$RUNNER_TEMP/oracle-settlement-produced-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.json"'
STAGING_START = "# PROJECT ORACLE #722 (owner-gated draft): add ONLY the exact paths"
COMMIT = "Commit mature outcomes with remote readback"
RECEIPT = "Post ORACLE settlement custody receipts"
FOLLOWUP = "Mature eligible outcomes only"
ORACLE_DIRS = ("research/framework_memory/settlement_evidence/oracle",
               "research/framework_memory/settlement_raw/oracle")
# Base blob of the pin patch: the switch-pin test file at #2472's reviewed head.
PIN_BASE_BLOB = "846fdea161eac0a518a6260959450b6aa36f811f"
PIN_TEST_NAME = "test_oracle_native_workflows_pin_both_switches_off_in_their_own_steps"


def git_blob(raw: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def patch_files(patch: Path):
    files, current = {}, None
    for line in patch.read_text().splitlines():
        match = re.match(r"diff --git a/(\S+) b/(\S+)$", line)
        if match:
            assert match[1] == match[2], line
            current = files.setdefault(match[1], {"+": [], "-": [], "index": None})
        elif current is not None and line.startswith("index "):
            current["index"] = line.split()[1]
        elif current is not None and not line.startswith(("+++", "---")):
            if line.startswith("+"):
                current["+"].append(line[1:])
            elif line.startswith("-"):
                current["-"].append(line[1:])
    return files


def run_git_apply(cwd: Path, patch: Path, *extra: str) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(cwd),
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CEILING_DIRECTORIES": str(cwd.parent)}
    return subprocess.run(["git", "apply", *extra, str(patch)], cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=60)


def step_names(workflow_text: str):
    names = []
    for line in workflow_text.splitlines():
        match = re.match(r"      - name: (.+)$", line)
        if match:
            names.append(match[1])
    return names


class WiringPatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="oracle-wiring-"))
        cls.base_text = (ROOT / WORKFLOW).read_text()
        target = cls.tmp / "tree" / WORKFLOW
        target.parent.mkdir(parents=True)
        target.write_text(cls.base_text)
        forward = run_git_apply(cls.tmp / "tree", WIRING, "--check")
        if forward.returncode == 0:
            cls.already_applied = False
            applied = run_git_apply(cls.tmp / "tree", WIRING)
            assert applied.returncode == 0, applied.stderr
            cls.patched_text = target.read_text()
        else:
            reverse = run_git_apply(cls.tmp / "tree", WIRING, "--check", "--reverse")
            assert reverse.returncode == 0, (
                "wiring patch neither applies nor is already applied to the current workflow; "
                "regenerate it: " + forward.stderr)
            cls.already_applied = True
            cls.patched_text = cls.base_text
            reverted = run_git_apply(cls.tmp / "tree", WIRING, "--reverse")
            assert reverted.returncode == 0, reverted.stderr
            cls.base_text = target.read_text()
        cls.base = yaml.safe_load(cls.base_text)
        cls.patched = yaml.safe_load(cls.patched_text)
        cls.files = patch_files(WIRING)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def steps(self, doc):
        jobs = [job for job in doc["jobs"].values() if any(s.get("name") == COMMIT for s in job.get("steps", []))]
        self.assertEqual(len(jobs), 1)
        return jobs[0]["steps"]

    def step(self, doc, name):
        found = [s for s in self.steps(doc) if s.get("name") == name]
        self.assertEqual(len(found), 1, name)
        return found[0]

    def test_patch_touches_only_the_workflow_and_removes_nothing(self):
        self.assertEqual(set(self.files), {WORKFLOW})
        self.assertEqual(self.files[WORKFLOW]["-"], [])
        self.assertEqual([line for line in self.files[WORKFLOW]["+"] if line.startswith("      - ")],
                         [f"      - name: {PRODUCER}", f"      - name: {RECEIPT}"])

    def test_triggers_permissions_jobs_and_existing_steps_are_unchanged(self):
        self.assertEqual(self.base.get(True), self.patched.get(True))          # `on:` parses as True
        self.assertEqual(self.base.get("permissions"), self.patched.get("permissions"))
        self.assertEqual(self.base.get("concurrency"), self.patched.get("concurrency"))
        self.assertEqual(set(self.base["jobs"]), set(self.patched["jobs"]))
        for name, job in self.base["jobs"].items():
            new = self.patched["jobs"][name]
            self.assertEqual({k: v for k, v in job.items() if k != "steps"},
                             {k: v for k, v in new.items() if k != "steps"}, name)
        base_steps = self.steps(self.base)
        new_steps = [s for s in self.steps(self.patched) if s.get("name") not in (PRODUCER, RECEIPT)]
        self.assertEqual(len(base_steps), len(new_steps))
        for old, new in zip(base_steps, new_steps):
            if old.get("name") == COMMIT:
                # The commit step gains only its own switch literal and the ORACLE sub-block.
                self.assertNotIn("env", old)
                self.assertEqual(new["env"], {FLAG: "0", "ORACLE_PRODUCER_OUTCOME": "${{ steps.oracle_producer.outcome }}"})
                self.assertEqual({k: v for k, v in old.items() if k != "run"},
                                 {k: v for k, v in new.items() if k not in ("run", "env")})
                self.assertEqual(new["run"].replace(self.staging_block(), ""), old["run"])
            else:
                self.assertEqual(old, new)

    def test_step_order_producer_before_staging_and_receipt_after_readback(self):
        names = [s.get("name") for s in self.steps(self.patched)]
        self.assertLess(names.index("Verify forecasts were not rewritten"), names.index(PRODUCER))
        self.assertEqual(names.index(PRODUCER) + 1, names.index(COMMIT))
        self.assertEqual(names.index(COMMIT) + 1, names.index(RECEIPT))
        commit = self.step(self.patched, COMMIT)["run"]
        self.assertLess(commit.index(self.staging_block()), commit.index("if git diff --cached --quiet"))
        self.assertTrue(commit.rstrip("\n").endswith("--is-ancestor HEAD origin/main"))

    def test_switch_sites_are_literal_off_or_the_exact_guard_never_a_comment(self):
        sites = []
        current = None
        for line in self.patched_text.splitlines():
            match = re.match(r"      - name: (.+)$", line)
            if match:
                current = match[1]
            if FLAG in line:
                sites.append((current, line))
        expected = [(PRODUCER, OFF), (PRODUCER, GUARD), (COMMIT, OFF), (COMMIT, GUARD), (RECEIPT, OFF), (RECEIPT, GUARD)]
        followup = [site for site in sites if site[0] == FOLLOWUP]
        # Main before #2472 has no followup site; #2472 adds exactly one, also literal '0'.
        self.assertIn(followup, ([], [(FOLLOWUP, OFF)]))
        self.assertEqual([site for site in sites if site[0] != FOLLOWUP], expected)
        for name in (PRODUCER, COMMIT, RECEIPT):
            env = self.step(self.patched, name)["env"]
            self.assertEqual(env[FLAG], "0")
            self.assertIsInstance(env[FLAG], str)

    def test_new_steps_use_no_secret_or_action_and_only_the_producer_is_soft(self):
        producer, receipt = self.step(self.patched, PRODUCER), self.step(self.patched, RECEIPT)
        # The producer may never block original outcome maturation (like the existing optional
        # research steps); the receipt step, after the push, fails the job when it failed.
        self.assertEqual(set(producer), {"name", "id", "continue-on-error", "env", "shell", "run"})
        self.assertIs(producer["continue-on-error"], True)
        self.assertEqual(producer["id"], "oracle_producer")
        self.assertEqual(set(receipt), {"name", "env", "shell", "run"})
        for step in (producer, receipt):
            self.assertEqual(step["shell"], "bash")
            self.assertTrue(step["run"].startswith("set -euo pipefail\n"))
        self.assertEqual(set(producer["env"]), {FLAG})
        self.assertEqual(receipt["env"]["ORACLE_PRODUCER_OUTCOME"], "${{ steps.oracle_producer.outcome }}")
        others = {k: v for k, v in receipt["env"].items() if k not in (FLAG, "ORACLE_PRODUCER_OUTCOME")}
        self.assertEqual(list(others.values()), ["${{ github.token }}"])
        self.assertEqual([line for line in self.files[WORKFLOW]["+"] if "continue-on-error" in line],
                         ["        continue-on-error: true"])
        added = "\n".join(self.files[WORKFLOW]["+"]).lower()
        for forbidden in ("permissions", "pull_request_target", "workflow_run", "schedule:", "cron", "secrets.",
                          "id-token", "attestations", "uses:", "if:"):
            self.assertNotIn(forbidden, added)

    def test_producer_and_receipt_commands_name_the_reviewed_modules(self):
        # One run-local produced list, bound to the run attempt, cleared before production,
        # read by the stage CLI and the receipt plan. Never a fixed global path.
        producer = self.step(self.patched, PRODUCER)["run"]
        self.assertIn("scripts/oracle/settlement_producer_v1.py produce --repo-root .", producer)
        self.assertLess(producer.index(PRODUCED), producer.index('rm -f -- "$produced"'))
        self.assertLess(producer.index('rm -f -- "$produced"'), producer.index("python"))
        self.assertIn('--run-id "$GITHUB_RUN_ID" --run-attempt "$GITHUB_RUN_ATTEMPT" --produced "$produced"', producer)
        staging = self.staging_block()
        self.assertIn("python scripts/oracle/custody_receipt_v1.py stage --repo-root .", staging)
        self.assertIn('--produced "' + PRODUCED.split('"')[1] + '"', staging)
        self.assertIn('--run-id "$GITHUB_RUN_ID" --run-attempt "$GITHUB_RUN_ATTEMPT" || echo', staging)
        receipt = self.step(self.patched, RECEIPT)["run"]
        self.assertIn(PRODUCED, receipt)
        self.assertLess(receipt.index("ORACLE_SETTLEMENT_EVIDENCE_NOT_ON_MAIN"),
                        receipt.index("ORACLE_SETTLEMENT_RECEIPT_NOTHING_PRODUCED"))
        self.assertIn("scripts/oracle/custody_receipt_v1.py plan", receipt)
        self.assertIn("scripts/oracle/custody_receipt_v1.py readback", receipt)
        self.assertIn("issue=722", receipt)
        self.assertIn("--workflow-path .github/workflows/compass-outcomes.yml", receipt)
        self.assertNotIn("/tmp/oracle-settlement-produced", self.patched_text)

    def staging_block(self):
        lines = [line[10:] for line in self.files[WORKFLOW]["+"]
                 if line.startswith("          ") and not line.startswith("          - ")]
        start = next(i for i, line in enumerate(lines) if line.startswith(STAGING_START))
        end = next(i for i in range(start, len(lines)) if lines[i] == "fi")
        return "\n".join(lines[start:end + 1]) + "\n"

    def run_step(self, script: str, flag: str, cwd: Path, bin_dir: Path, **extra: str):
        mark = cwd.parent / "calls.txt"
        runner_temp = cwd.parent / "runner-temp"
        runner_temp.mkdir(exist_ok=True)
        env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}", FLAG: flag, "MARK": str(mark),
               "HOME": str(cwd.parent), "RUNNER_TEMP": str(runner_temp), "GITHUB_RUN_ID": "48500000001",
               "GITHUB_RUN_ATTEMPT": "1", **extra}
        proc = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script], cwd=cwd, env=env,
                              capture_output=True, text=True, timeout=60)
        calls = mark.read_text().splitlines() if mark.exists() else []
        if mark.exists():
            mark.unlink()
        return proc, calls

    def fake_bin(self, root: Path, *names: str) -> Path:
        bin_dir = root / "bin"
        bin_dir.mkdir()
        for name in names:
            path = bin_dir / name
            path.write_text('#!/bin/sh\necho "' + name + ' $*" >> "$MARK"\nexit 0\n')
            path.chmod(0o755)
        return bin_dir

    def test_off_literal_runs_no_command_and_writes_nothing(self):
        root = Path(tempfile.mkdtemp(dir=self.tmp))
        cwd = root / "repo"
        cwd.mkdir()
        bin_dir = self.fake_bin(root, "python", "git", "gh")
        offs = ((self.step(self.patched, PRODUCER)["run"], "ORACLE_SETTLEMENT_PRODUCER_OFF\n"),
                (self.staging_block(), "ORACLE_SETTLEMENT_STAGING_OFF\n"),
                (self.step(self.patched, RECEIPT)["run"], "ORACLE_SETTLEMENT_RECEIPT_OFF\n"))
        for script, off_line in offs:
            proc, calls = self.run_step(script, "0", cwd, bin_dir)
            self.assertEqual((proc.returncode, proc.stdout, proc.stderr, calls), (0, off_line, "", []), off_line)
            self.assertEqual(list(cwd.iterdir()), [], off_line)
        # Control: the guard, not an accident, is what stops each one. With '1' the producer
        # clears the run-local list and calls python; the staging sub-block calls the stage CLI.
        proc, calls = self.run_step(self.step(self.patched, PRODUCER)["run"], "1", cwd, bin_dir)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual([c.split()[0:3] for c in calls],
                         [["python", "-m", "unittest"], ["python", "scripts/oracle/settlement_producer_v1.py", "produce"]])
        proc, calls = self.run_step(self.staging_block(), "1", cwd, bin_dir, ORACLE_PRODUCER_OUTCOME="success")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual([c.split()[0:3] for c in calls], [["python", "scripts/oracle/custody_receipt_v1.py", "stage"]])
        # With '1', a clean ORACLE tree and nothing produced, the receipt step stops before any
        # API call. A failed (soft) producer still fails the job here, after the outcome push.
        receipt = self.step(self.patched, RECEIPT)["run"]
        status = ["git", "status", "--porcelain", "--untracked-files=all", "--ignored=matching", "--", *ORACLE_DIRS]
        proc, calls = self.run_step(receipt, "1", cwd, bin_dir, ORACLE_PRODUCER_OUTCOME="success")
        self.assertEqual((proc.returncode, proc.stdout, [c.split() for c in calls]),
                         (0, "ORACLE_SETTLEMENT_RECEIPT_NOTHING_PRODUCED\n", [status]))
        proc, calls = self.run_step(receipt, "1", cwd, bin_dir, ORACLE_PRODUCER_OUTCOME="failure")
        self.assertEqual((proc.returncode, proc.stdout, [c.split() for c in calls]),
                         (1, "ORACLE_SETTLEMENT_PRODUCER_FAILED\n", []))

    def test_partial_producer_failure_never_stages_or_posts_before_clean_retry(self):
        root = Path(tempfile.mkdtemp(dir=self.tmp))
        cwd = root / "repo"
        cwd.mkdir()
        bin_dir = self.fake_bin(root, "python", "git", "gh")
        runner_temp = root / "runner-temp"
        runner_temp.mkdir()
        partial = runner_temp / "oracle-settlement-produced-48500000001-1.json"
        partial.write_text('{"contract":"ORACLE_SETTLEMENT_PRODUCED_v1","created":["one-target"],"run_id":48500000001,"run_attempt":1}')
        failed = {"ORACLE_PRODUCER_OUTCOME": "failure"}
        proc, calls = self.run_step(self.staging_block(), "1", cwd, bin_dir, **failed)
        self.assertEqual((proc.returncode, proc.stdout, calls),
                         (0, "ORACLE_SETTLEMENT_STAGING_PRODUCER_FAILED\n", []))
        receipt = self.step(self.patched, RECEIPT)["run"]
        proc, calls = self.run_step(receipt, "1", cwd, bin_dir, **failed)
        self.assertEqual((proc.returncode, proc.stdout, calls),
                         (1, "ORACLE_SETTLEMENT_PRODUCER_FAILED\n", []))
        retry = root / "retry"
        retry.mkdir()
        proc, calls = self.run_step(self.staging_block(), "1", retry, bin_dir,
                                    ORACLE_PRODUCER_OUTCOME="success", GITHUB_RUN_ID="48500000002")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual([line.split()[:3] for line in calls],
                         [["python", "scripts/oracle/custody_receipt_v1.py", "stage"]])
        self.assertIn("oracle-settlement-produced-48500000002-1.json", calls[0])


class SwitchPinPatchTests(unittest.TestCase):
    def test_pin_patch_names_exactly_the_wired_sites(self):
        files = patch_files(PINS)
        self.assertEqual(set(files), {PIN_TEST})
        self.assertTrue(PIN_BASE_BLOB.startswith(files[PIN_TEST]["index"].split("..")[0]))
        added = "\n".join(files[PIN_TEST]["+"])
        for name in (FOLLOWUP, PRODUCER, COMMIT, RECEIPT):
            self.assertIn(f'"{name}"', added)
        self.assertEqual(added.count(f'("compass-outcomes.yml", "{PRODUCER}"'), 2)
        self.assertEqual(added.count(f'("compass-outcomes.yml", "{COMMIT}"'), 2)
        self.assertEqual(added.count(f'("compass-outcomes.yml", "{RECEIPT}"'), 2)
        self.assertIn("off(\"CN_EXPERIMENTAL_STRATEGIC_V2\")", added)
        self.assertIn("        assert seen == sites", files[PIN_TEST]["+"])
        wiring = patch_files(WIRING)[WORKFLOW]["+"]
        self.assertIn(f"      - name: {PRODUCER}", wiring)
        self.assertIn(f"      - name: {RECEIPT}", wiring)

    def test_pin_patch_applies_once_the_reviewed_switch_pin_test_is_on_main(self):
        current = (ROOT / PIN_TEST).read_bytes()
        if PIN_TEST_NAME.encode() not in current:
            # #2472 is not on main yet: main still forbids the switch in every workflow.
            # The patch is then a proposal against #2472's reviewed blob, checked in session.
            self.assertIn(b"def test_oracle_native_workflows_do_not_enable_issuer_or_receipt_followup", current)
            return
        tmp = Path(tempfile.mkdtemp(prefix="oracle-pins-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        target = tmp / "tree" / PIN_TEST
        target.parent.mkdir(parents=True)
        target.write_bytes(current)
        forward = run_git_apply(tmp / "tree", PINS, "--check")
        reverse = run_git_apply(tmp / "tree", PINS, "--check", "--reverse")
        self.assertTrue(forward.returncode == 0 or reverse.returncode == 0,
                        f"pin patch stale against {git_blob(current)}: {forward.stderr}")


if __name__ == "__main__":
    unittest.main()
