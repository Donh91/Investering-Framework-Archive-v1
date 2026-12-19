"""One paid Master Monday calibration and one publication per frozen ISO week (Metronome ACTIVE safety)."""
import subprocess
import sys
import tempfile
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "master_monday" / "weekly_publication_idempotency.py"
WORKFLOW = ROOT / ".github" / "workflows" / "weekly-api-calibration-shadow.yml"
sys.path.insert(0, str(SCRIPT.parent))
import weekly_publication_idempotency as I  # noqa: E402

WEEK = "research/master_monday_preflight/frozen/2026/W46"


def publish(root: Path, week: str = "W46") -> None:
    p = root / "research/api_agent/outputs/weekly/2026" / week / "MASTER_MONDAY_DELIVERY_POINTER.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{}")
    # A published week whose receipt is cost-final (reconciled provider usage): the only kind a force may reissue.
    (p.parent / "MASTER_MONDAY_MACHINE_PACKAGE.json").write_text(
        '{"api_receipt": {"status": "PASS", "usage_reconciliation": {"result": "RECONCILED"}}}')


class IdempotencyDecisionTest(unittest.TestCase):
    def test_first_run_for_the_week_proceeds(self):
        with tempfile.TemporaryDirectory() as td:
            publish(Path(td), "W45")  # last week's publication does not block this week
            self.assertEqual(I.decide(Path(td), WEEK, False)["reason"], "FIRST_PUBLICATION_FOR_WEEK")
            self.assertFalse(I.decide(Path(td), WEEK, False)["skip"])

    def test_second_run_for_a_published_week_skips_paid_call_and_republication(self):
        with tempfile.TemporaryDirectory() as td:
            publish(Path(td))
            d = I.decide(Path(td), WEEK + "/", False)
            self.assertEqual((d["skip"], d["reason"]), (True, "WEEK_ALREADY_PUBLISHED"))

    def test_only_an_explicit_owner_reissue_overrides(self):
        with tempfile.TemporaryDirectory() as td:
            publish(Path(td))
            d = I.decide(Path(td), WEEK, True)
            self.assertEqual((d["skip"], d["reason"]), (False, "OWNER_FORCE_REISSUE"))

    def test_unknown_week_layout_fails_closed_and_visibly(self):
        with tempfile.TemporaryDirectory() as td:
            for bad in ("", "research/other/2026/W46", "research/master_monday_preflight/frozen/2026/46",
                        "research/master_monday_preflight/frozen/../2026/W46"):
                with self.assertRaises(ValueError):
                    I.decide(Path(td), bad, False)

    def test_cli_prints_github_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            publish(Path(td))
            out = subprocess.run([sys.executable, str(SCRIPT), "--repo-root", td, "--week-dir", WEEK],
                                 check=True, capture_output=True, text=True).stdout.splitlines()
            self.assertEqual(out, ["skip=true", "reason=WEEK_ALREADY_PUBLISHED"])
            out = subprocess.run([sys.executable, str(SCRIPT), "--repo-root", td, "--week-dir", WEEK, "--force-reissue", "true"],
                                 check=True, capture_output=True, text=True).stdout.splitlines()
            self.assertEqual(out, ["skip=false", "reason=OWNER_FORCE_REISSUE"])


class WorkflowWiringTest(unittest.TestCase):
    """Standard-library text checks (the gate installs no YAML parser)."""

    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_force_reissue_is_an_owner_dispatch_input_defaulting_false(self):
        block = re.search(r"workflow_dispatch:\n    inputs:\n      force_reissue:\n(?:        .*\n)+", self.text)
        self.assertIsNotNone(block)
        self.assertIn("type: boolean", block.group(0))
        self.assertIn("default: false", block.group(0))

    def test_guard_runs_before_the_freeze_commit_and_gates_every_paid_or_publishing_step(self):
        self.assertLess(self.text.index("id: idempotency"), self.text.index("id: commit"))
        self.assertIn("skip: ${{ steps.idempotency.outputs.skip }}", self.text)
        commit = self.text[self.text.index("id: commit"):self.text.index("run:", self.text.index("id: commit"))]
        self.assertIn("if: steps.idempotency.outputs.skip == 'false'", commit)
        for job in ("  calibration:\n", "  publish:\n"):
            head = self.text[self.text.index(job):self.text.index("runs-on:", self.text.index(job))]
            self.assertIn("needs.freeze.outputs.skip == 'false'", head)
        self.assertIn("weekly_publication_idempotency.py", self.text)

    def test_guard_step_fails_closed_and_no_gate_uses_a_negative_skip_check(self):
        step = self.text[self.text.index("id: idempotency"):self.text.index("- name:", self.text.index("id: idempotency"))]
        self.assertIn("shell: bash", step)          # bash -eo pipefail: a guard crash fails the step
        self.assertIn("set -euo pipefail", step)
        self.assertNotIn("${{ inputs.force_reissue", step.split("run:")[1])  # passed via env, never inlined
        self.assertIn("github.actor == github.repository_owner", step)
        self.assertNotIn("skip != 'true'", self.text)  # an empty/missing skip must never mean "proceed"

    def test_crashing_guard_under_the_step_shell_fails_and_writes_no_skip(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            cmd = (f'set -euo pipefail; "{sys.executable}" "{SCRIPT}" --repo-root "{td}" '
                   f'--week-dir research/master_monday_preflight/frozen/2026/46 --force-reissue false | tee -a "{out}"')
            proc = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", cmd],
                                  capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn("skip=", out.read_text() if out.exists() else "")
            with self.assertRaises(ValueError):
                I.decide(Path(td), "research/master_monday_preflight/frozen/\u0662\u0660\u0662\u0666/W46", False)

class InterruptedWeeklyRunTests(unittest.TestCase):
    def test_unpublished_committed_freeze_requires_original_run_reconciliation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            def git(*args):
                subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@local", *args],
                               cwd=root, check=True, capture_output=True)
            git("init")
            git("commit", "--allow-empty", "-m", "fixture")
            freeze = root / WEEK / "WEEKLY_EVIDENCE_FREEZE.json"
            freeze.parent.mkdir(parents=True)
            freeze.write_text("{}")
            I.guard_unpublished_freeze(root, WEEK)
            git("add", WEEK)
            git("commit", "-m", "freeze: deterministic weekly evidence 123")
            with self.assertRaisesRegex(ValueError, "PRIOR_FREEZE_WITHOUT_DELIVERY.*123"):
                I.guard_unpublished_freeze(root, WEEK)

    def test_wrapped_weekly_receipt_counts_once_with_a_standalone_copy(self):
        import json
        import time
        receipt = {"contract": "API_AGENT_RECEIPT_v3", "model": "gpt-5.6-terra",
                   "task": "WEEKLY_CALIBRATION_SHADOW", "response_id": "fixture",
                   "created_unix": int(time.time()), "input_tokens": 500000, "output_tokens": 0,
                   "estimated_cost_usd": 1.0}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "receipt.json").write_text(json.dumps(receipt))
            wrapper = {"contract": "MASTER_MONDAY_MACHINE_PACKAGE_v1", "api_status": "success",
                       "api_receipt": receipt}
            (root / "machine.json").write_text(json.dumps(wrapper))
            for script, flags in [
                ("check_api_lane_budget", ["--task", receipt["task"], "--cap-usd", "0.5"]),
                ("check_monthly_cost_guard", ["--hard-stop-usd", "44"]),
            ]:
                command = [sys.executable, str(ROOT / "scripts/api_agent" / (script + ".py")),
                           "--receipt-root", td, *flags]
                first = json.loads(subprocess.run(command, capture_output=True, text=True).stdout)
                self.assertEqual(first["receipts"], 1)
                self.assertEqual(first["spent_usd"], 1.0)
                (root / "receipt.json").unlink()
                wrapped = json.loads(subprocess.run(command, capture_output=True, text=True).stdout)
                self.assertEqual(wrapped["spent_usd"], first["spent_usd"])
                self.assertEqual(wrapped["receipts"], 1)
                (root / "receipt.json").write_text(json.dumps(receipt))

class WeeklyGatewayAttemptTests(unittest.TestCase):
    def test_invalid_weekly_reply_and_actions_rerun_never_schedule_an_extra_call(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from scripts.api_agent import api_gateway

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            context = root / "context.json"
            prompt = root / "prompt.txt"
            context.write_text("{}")
            prompt.write_text("Offline weekly gateway fixture")
            cmd = ["api_gateway.py", "--task", "WEEKLY_CALIBRATION_SHADOW",
                   "--registry", str(ROOT / "research/api_agent/API_TASK_REGISTRY_v1.json"),
                   "--prompt-file", str(prompt), "--context-file", str(context),
                   "--output-dir", str(root / "out"),
                   "--intended-write-prefix", "research/api_agent/outputs/weekly/"]
            env = {"GITHUB_WORKFLOW": "Weekly API Calibration Shadow", "OPENAI_API_KEY": "mock-key"}
            # As the workflow does: reserve this exact request first, then call with that reservation.
            quote_cmd = [*cmd[:cmd.index("--output-dir")], "--output-dir", str(root / "quote"),
                         *cmd[cmd.index("--intended-write-prefix"):], "--quote-only"]
            reserved = StringIO()
            with patch.object(sys, "argv", quote_cmd), redirect_stdout(reserved):
                api_gateway.main()
            cmd = [*cmd, "--reservation", str(root / "quote/quote.json"), "--reserved-usd", reserved.getvalue().strip()]
            # The model listing is stubbed so the test makes no network call.
            # The exact input-token count (owner option A) is stubbed too: no network in this test.
            with patch.object(sys, "argv", cmd), patch.object(api_gateway, "call_api") as post, \
                    patch.object(api_gateway, "count_input_tokens", return_value=1000) as count, \
                    patch.object(api_gateway, "fetch_available_models", return_value=None) as listing:
                post.return_value = {"id": "mock-response", "status": "incomplete"}
                with patch.dict("os.environ", {**env, "GITHUB_RUN_ATTEMPT": "1"}), redirect_stdout(StringIO()):
                    try:
                        api_gateway.main()
                    except SystemExit:
                        pass
                self.assertEqual(post.call_count, 1)
                with patch.dict("os.environ", {**env, "GITHUB_RUN_ATTEMPT": "2"}):
                    with self.assertRaisesRegex(SystemExit, "WEEKLY_PAID_ATTEMPT_AMBIGUOUS"):
                        api_gateway.main()
                self.assertEqual(post.call_count, 1)
                self.assertEqual(listing.call_count, 1)  # a re-run attempt stops before the model listing too
                self.assertEqual(count.call_count, 1)  # ... and before the token count


if __name__ == "__main__":
    unittest.main()
