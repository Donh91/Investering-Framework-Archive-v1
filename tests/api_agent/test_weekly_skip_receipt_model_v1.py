"""VERITAS WP01 defect A: the zero-cost skip receipt must name the registry model, not a hardcoded one.

The Master Monday weekly calibration writes a receipt even when it skips the paid call. That receipt is the
only runtime evidence of which model the route uses, so a stale literal would report the wrong model.
Offline, stdlib only: the test runs the workflow's inline script in a temporary directory.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/weekly-api-calibration-shadow.yml"
REGISTRY = ROOT / "research/api_agent/API_TASK_REGISTRY_v1.json"
STEP = "name: Write zero-cost no-eligible-input receipt"


def _inline_python() -> str:
    step = WORKFLOW.read_text().split(STEP, 1)[1].split("      - name:", 1)[0]
    body = step.split("python - <<'PY'\n", 1)[1].split("\n          PY", 1)[0]
    return textwrap.dedent(body)


def _run(registry: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "runtime/weekly-calibration").mkdir(parents=True)
        (root / "runtime/weekly-calibration/output").mkdir()
        (root / "runtime/weekly-calibration/context.json").write_text('{"week":"W51"}')
        reg = root / "research/api_agent/API_TASK_REGISTRY_v1.json"
        reg.parent.mkdir(parents=True)
        reg.write_text(json.dumps(registry))
        subprocess.run([sys.executable, "-I", "-c", _inline_python()], cwd=root, check=True)
        return json.loads((root / "runtime/weekly-calibration/output/receipt.json").read_text())


class WeeklySkipReceiptModel(unittest.TestCase):
    def test_no_model_literal_in_the_skip_step(self):
        self.assertIsNone(re.search(r"gpt-[0-9]", _inline_python()))

    def test_receipt_names_the_current_registry_model_and_effort(self):
        task = json.loads(REGISTRY.read_text())["tasks"]["WEEKLY_CALIBRATION_SHADOW"]
        receipt = _run(json.loads(REGISTRY.read_text()))
        self.assertEqual(receipt["model"], task["model"])
        self.assertEqual(receipt["reasoning_effort"], task["reasoning_effort"])
        self.assertEqual(receipt["status"], "SKIPPED_NO_ELIGIBLE_INPUT")
        self.assertEqual(receipt["estimated_cost_usd"], 0.0)

    def test_receipt_follows_a_registry_change(self):
        reg = {"tasks": {"WEEKLY_CALIBRATION_SHADOW": {"model": "probe-model-x", "reasoning_effort": "low"}}}
        receipt = _run(reg)
        self.assertEqual((receipt["model"], receipt["reasoning_effort"]), ("probe-model-x", "low"))

    def test_missing_task_fails_closed(self):
        with self.assertRaises(subprocess.CalledProcessError):
            _run({"tasks": {}})


if __name__ == "__main__":
    unittest.main()
