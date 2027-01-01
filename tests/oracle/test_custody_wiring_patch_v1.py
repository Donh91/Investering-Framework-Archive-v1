"""Offline tests: the owner-gated ORACLE #722 wiring patches (proposals, not wiring).

The two `.patch.txt` files under research/oracle/custody_transport_a/ are what an
owner would apply to wire the settlement producer and the custody receipt into
`.github/workflows/compass-outcomes.yml`. Nothing in this pull request applies
them. These tests prove, on a temporary copy only, that:

* the workflow patch applies to the current workflow file (or is already applied);
* it adds exactly three steps, one switch literal on the commit step and one staging
  sub-block, in the right order, removes nothing, and changes no trigger, permission,
  job, action or other part of an existing step;
* every site of the switch is the literal '0', its exact guard line or the self-test
  command's own '0', never a comment;
* the enabled producer step is bounded by the job time that is left after a fixed reserve
  for the legacy commit, and a refused clock, budget or timeout leaves no produced list;
* with the literal '0' both new steps and the staging sub-block run no command and write nothing;
* the producer, the stage CLI and the receipt step share one run-local produced list,
  bound to the run attempt (the staging itself runs for real in test_custody_staging_v1.py);
* only the producer step and its clock are soft, and the receipt step fails the job when
  the producer failed;
* the companion switch-pin test passes on the patched workflow, both patches applied.
"""
from __future__ import annotations

import ast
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
SELF_TEST = (f"            {FLAG}=0 python -m unittest tests.oracle.test_settlement_producer_v1 "
             "tests.oracle.test_settlement_chain_v1 -v")
BUDGET = "Record monotonic budget origin for optional Oracle work"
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
                         [f"      - name: {BUDGET}", f"      - name: {PRODUCER}", f"      - name: {RECEIPT}"])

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
        new_steps = [s for s in self.steps(self.patched) if s.get("name") not in (BUDGET, PRODUCER, RECEIPT)]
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
        self.assertEqual(names.index(BUDGET), 0)                       # before checkout: whole job counted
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
        expected = [(PRODUCER, OFF), (PRODUCER, GUARD), (PRODUCER, SELF_TEST), (COMMIT, OFF), (COMMIT, GUARD), (RECEIPT, OFF), (RECEIPT, GUARD)]
        followup = [site for site in sites if site[0] == FOLLOWUP]
        # Main before #2472 has no followup site; #2472 adds exactly one, also literal '0'.
        self.assertIn(followup, ([], [(FOLLOWUP, OFF)]))
        self.assertEqual([site for site in sites if site[0] != FOLLOWUP], expected)
        for name in (PRODUCER, COMMIT, RECEIPT):
            env = self.step(self.patched, name)["env"]
            self.assertEqual(env[FLAG], "0")
            self.assertIsInstance(env[FLAG], str)

    def test_new_steps_use_no_secret_or_action_and_only_the_producer_and_its_clock_are_soft(self):
        budget, producer, receipt = (self.step(self.patched, name) for name in (BUDGET, PRODUCER, RECEIPT))
        self.assertEqual(set(budget), {"name", "continue-on-error", "shell", "run"})
        self.assertIs(budget["continue-on-error"], True)
        # The producer may never block original outcome maturation (like the existing optional
        # research steps); the receipt step, after the push, fails the job when it failed.
        self.assertEqual(set(producer), {"name", "id", "continue-on-error", "env", "shell", "run"})
        self.assertIs(producer["continue-on-error"], True)
        self.assertEqual(producer["id"], "oracle_producer")
        self.assertEqual(set(receipt), {"name", "env", "shell", "run"})
        for step in (budget, producer, receipt):
            self.assertEqual(step["shell"], "bash")
            self.assertTrue(step["run"].startswith("set -euo pipefail\n"))
        self.assertEqual(set(producer["env"]), {FLAG})
        self.assertEqual(receipt["env"]["ORACLE_PRODUCER_OUTCOME"], "${{ steps.oracle_producer.outcome }}")
        others = {k: v for k, v in receipt["env"].items() if k not in (FLAG, "ORACLE_PRODUCER_OUTCOME")}
        self.assertEqual(list(others.values()), ["${{ github.token }}"])
        self.assertEqual([line for line in self.files[WORKFLOW]["+"] if "continue-on-error" in line],
                         ["        continue-on-error: true"] * 2)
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
        self.assertIn('--run-id "$GITHUB_RUN_ID" --run-attempt "$GITHUB_RUN_ATTEMPT" --produced "$1"', producer)
        self.assertIn("' _ \"$produced\"; then", producer)              # "$1" is that same run-local list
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
        # Control: the guard, not an accident, is what stops each one. With '1' the staging
        # sub-block calls the stage CLI; the producer's '1' cases are ProducerDeadlineTests.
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


class ProducerDeadlineTests(unittest.TestCase):
    """The enabled producer step, run for real under bash with a fake python and a fixture clock."""

    NOW = 100_000

    @classmethod
    def setUpClass(cls):
        WiringPatchTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        WiringPatchTests.tearDownClass.__func__(cls)

    steps, step, run_step = WiringPatchTests.steps, WiringPatchTests.step, WiringPatchTests.run_step

    def run_producer(self, *, started, producer="printf list > \"$out\"", record_timeout=False):
        root = Path(tempfile.mkdtemp(dir=self.tmp))
        cwd, bin_dir = root / "repo", root / "bin"
        cwd.mkdir()
        bin_dir.mkdir()
        (root / "uptime").write_text(f"{self.NOW}.42 1.00\n")
        fake = bin_dir / "python"
        # Records the switch each process sees; only the producer writes (last argument).
        fake.write_text('#!/bin/bash\necho "$' + FLAG + ' $1 $2" >> "$MARK"\n[ "$1" = "-m" ] && exit "${SELF_TEST_RC:-0}"\n'
                        'out="${@: -1}"\n' + producer + "\n")
        fake.chmod(0o755)
        if record_timeout:
            shim = bin_dir / "timeout"
            shim.write_text('#!/bin/bash\necho "timeout $1 $2" >> "$MARK"\nshift 2\nexec "$@"\n')
            shim.chmod(0o755)
        script = self.step(self.patched, PRODUCER)["run"]
        self.assertEqual(script.count("/proc/uptime"), 1)
        script = script.replace("/proc/uptime", str(root / "uptime"))
        stale = root / "runner-temp" / "oracle-settlement-produced-48500000001-1.json"
        stale.parent.mkdir()
        stale.write_text("stale list of an earlier try")
        extra = {} if started is None else {"ORACLE_JOB_STARTED_UPTIME": str(started)}
        proc, calls = self.run_step(script, "1", cwd, bin_dir, **extra)
        return proc, calls, stale

    def test_the_total_is_the_job_timeout_and_the_reserve_outlives_the_kill_grace(self):
        job = next(j for j in self.patched["jobs"].values() if any(s.get("name") == PRODUCER for s in j["steps"]))
        script = self.step(self.patched, PRODUCER)["run"]
        self.assertIn(f"budget=$(({job['timeout-minutes'] * 60} - elapsed - 210))", script)
        self.assertIn("timeout --kill-after=5s ", script)

    def test_the_clock_step_records_whole_seconds_and_refuses_anything_else(self):
        script = self.step(self.patched, BUDGET)["run"]
        self.assertEqual(script.count("/proc/uptime"), 1)
        for text, code, line in (("4321.09 7.0\n", 0, "ORACLE_JOB_STARTED_UPTIME=4321\n"), ("garbage 7.0\n", 1, "")):
            root = Path(tempfile.mkdtemp(dir=self.tmp))
            (root / "uptime").write_text(text)
            (root / "env").write_text("")
            (root / "repo").mkdir()
            proc, _ = self.run_step(script.replace("/proc/uptime", str(root / "uptime")), "1", root / "repo",
                                    Path("/usr/bin"), GITHUB_ENV=str(root / "env"))
            self.assertEqual((proc.returncode, (root / "env").read_text()), (code, line))

    def test_bounded_success_isolates_the_self_test_from_the_enabled_switch(self):
        proc, calls, produced = self.run_producer(started=self.NOW - 120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(calls, ["0 -m unittest", "1 scripts/oracle/settlement_producer_v1.py produce"])
        self.assertEqual(produced.read_text(), "list")

    def test_a_missing_reversed_or_exhausted_clock_starts_no_process_and_leaves_no_list(self):
        for started, line in ((None, "ORACLE_SETTLEMENT_CLOCK_UNAVAILABLE"), ("12x", "ORACLE_SETTLEMENT_CLOCK_UNAVAILABLE"),
                              (self.NOW + 1, "ORACLE_SETTLEMENT_LEGACY_RESERVE"), (self.NOW - 510, "ORACLE_SETTLEMENT_LEGACY_RESERVE")):
            with self.subTest(started=started):
                proc, calls, produced = self.run_producer(started=started)
                self.assertEqual((proc.returncode, proc.stdout, calls), (1, line + "\n", []))
                self.assertFalse(produced.exists())

    def test_the_deadline_is_the_smaller_of_the_cap_and_the_remaining_job_time(self):
        for elapsed, seconds in ((0, 90), (420, 90), (421, 89), (509, 1)):
            with self.subTest(elapsed=elapsed):
                proc, calls, _ = self.run_producer(started=self.NOW - elapsed, record_timeout=True)
                self.assertEqual((proc.returncode, calls[0]), (0, f"timeout --kill-after=5s {seconds}s"))

    def test_expiry_or_a_failed_self_test_refuses_and_removes_the_partial_list(self):
        proc, calls, produced = self.run_producer(started=self.NOW - 508, producer='printf partial > "$out"; exec sleep 30')
        self.assertEqual((proc.returncode, proc.stdout), (1, "ORACLE_SETTLEMENT_PROCESS_REFUSED\n"))
        self.assertEqual(len(calls), 2)                                    # the producer did start
        self.assertFalse(produced.exists())
        proc, calls, produced = self.run_producer(started=self.NOW, producer="exit 2")
        self.assertEqual((proc.returncode, proc.stdout), (1, "ORACLE_SETTLEMENT_PROCESS_REFUSED\n"))
        self.assertFalse(produced.exists())

    def test_a_producer_that_reports_success_without_a_list_is_a_failure(self):
        proc, _, produced = self.run_producer(started=self.NOW, producer="exit 0")
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(produced.exists())


class SwitchPinPatchTests(unittest.TestCase):
    def test_the_patched_pin_test_passes_on_the_patched_workflow(self):
        # Both proposals applied together, then the real pin test function on that tree.
        tmp = Path(tempfile.mkdtemp(prefix="oracle-both-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        tree = tmp / "tree"
        for name, patch in ((WORKFLOW, WIRING), (PIN_TEST, PINS)):
            (tree / name).parent.mkdir(parents=True)
            shutil.copy(ROOT / name, tree / name)
            if run_git_apply(tree, patch, "--check", "--reverse").returncode != 0:
                self.assertEqual(run_git_apply(tree, patch).returncode, 0, name)
        shutil.copy(ROOT / ".github/workflows/cycle-navigator-weekly-publication.yml", tree / ".github/workflows")
        source = (tree / PIN_TEST).read_text()
        node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == PIN_TEST_NAME)
        scope = {"ROOT": tree}
        exec(ast.get_source_segment(source, node), scope)                  # noqa: S102  repo's own test source
        scope[PIN_TEST_NAME]()

    def test_pin_patch_names_exactly_the_wired_sites(self):
        files = patch_files(PINS)
        self.assertEqual(set(files), {PIN_TEST})
        self.assertTrue(PIN_BASE_BLOB.startswith(files[PIN_TEST]["index"].split("..")[0]))
        added = "\n".join(files[PIN_TEST]["+"])
        for name in (FOLLOWUP, PRODUCER, COMMIT, RECEIPT):
            self.assertIn(f'"{name}"', added)
        self.assertEqual(added.count(f'("compass-outcomes.yml", "{PRODUCER}"'), 3)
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
