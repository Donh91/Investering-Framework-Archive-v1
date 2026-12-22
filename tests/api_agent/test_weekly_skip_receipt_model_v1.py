"""VERITAS WP01 defect A: the zero-cost skip receipt must name the registry model, not a hardcoded one.

The Master Monday weekly calibration writes a receipt even when it skips the paid call. That receipt is the
only runtime evidence of which model the route uses, so a stale literal would report the wrong model.
Offline, stdlib only: the test runs the workflow's inline script in a temporary directory.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/weekly-api-calibration-shadow.yml"
REGISTRY = ROOT / "research/api_agent/API_TASK_REGISTRY_v1.json"
GATEWAY = ROOT / "scripts/api_agent/api_gateway.py"
STEP = "name: Write zero-cost no-eligible-input receipt"


def _inline_python() -> str:
    step = WORKFLOW.read_text().split(STEP, 1)[1].split("      - name:", 1)[0]
    body = step.split("python - <<'PY'\n", 1)[1].split("\n          PY", 1)[0]
    return textwrap.dedent(body)


def _task(**override) -> dict:
    task = dict(json.loads(REGISTRY.read_text())["tasks"]["WEEKLY_CALIBRATION_SHADOW"])
    task.update(override)
    return {"tasks": {"WEEKLY_CALIBRATION_SHADOW": task}}


def _run(registry: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "scripts/api_agent").mkdir(parents=True)
        shutil.copy(GATEWAY, root / "scripts/api_agent/api_gateway.py")
        (root / "runtime/weekly-calibration").mkdir(parents=True)
        (root / "runtime/weekly-calibration/output").mkdir()
        (root / "runtime/weekly-calibration/context.json").write_text('{"week":"W51"}')
        reg = root / "research/api_agent/API_TASK_REGISTRY_v1.json"
        reg.parent.mkdir(parents=True)
        reg.write_text(json.dumps(registry))
        receipt = root / "runtime/weekly-calibration/output/receipt.json"
        try:
            subprocess.run([sys.executable, "-I", "-c", _inline_python()], cwd=root, check=True,
                           capture_output=True, text=True)
        except subprocess.CalledProcessError:
            # Fail closed: an invalid route must not leave a receipt naming it.
            assert not receipt.exists(), "receipt written despite failure"
            raise
        return json.loads(receipt.read_text())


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
        current = json.loads(REGISTRY.read_text())["tasks"]["WEEKLY_CALIBRATION_SHADOW"]
        for model, effort in (("gpt-6.1-sol", "high"), ("gpt-6.2-sol", "high"), ("gpt-6-luna", "low")):
            if (model, effort) == (current["model"], current["reasoning_effort"]):
                continue
            with self.subTest(model=model, effort=effort):
                receipt = _run(_task(model=model, reasoning_effort=effort))
                self.assertEqual((receipt["model"], receipt["reasoning_effort"]), (model, effort))
                self.assertEqual((receipt["input_tokens"], receipt["output_tokens"]), (0, 0))
                self.assertEqual(receipt["estimated_cost_usd"], 0.0)

    def test_missing_task_fails_closed(self):
        with self.assertRaises(subprocess.CalledProcessError):
            _run({"tasks": {}})

    def test_invalid_route_fails_closed_without_receipt(self):
        """NEXUS #2492/7713861857: a null model or an illegal effort must not yield a zero-cost receipt."""
        cases = {
            "null_model": {"model": None},
            "blank_model": {"model": ""},
            "unknown_model": {"model": "probe-model-x"},
            "model_not_string": {"model": ["gpt-6.1-terra"]},
            "null_effort": {"reasoning_effort": None},
            "blank_effort": {"reasoning_effort": ""},
            "illegal_effort": {"reasoning_effort": "ultra"},
            "none_effort_on_62": {"model": "gpt-6.2-sol", "reasoning_effort": "none"},
            "missing_model": {"model": None, "reasoning_effort": None},
        }
        for name, override in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(subprocess.CalledProcessError):
                    _run(_task(**override))


if __name__ == "__main__":
    unittest.main()
