"""Execute the existing CRE Stage-1 suite in the existing repository test gate.

A passing wrapper is code-test evidence only, not scientific admission.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

CRE = Path(__file__).resolve().parents[2] / "06_RESEARCH_LAB" / "compass_research_engine_v1"
MIN_TESTS = 73
MARKER = "CRE_SUITE_RESULT "


def test_cre_stage1_suite_passes_in_isolation(record_property):
    code = (
        "import json,sys,unittest;"
        "s=unittest.defaultTestLoader.discover('.',pattern='test_*.py');"
        "r=unittest.TextTestRunner(stream=sys.stdout,verbosity=2).run(s);"
        "print('CRE_SUITE_RESULT '+json.dumps(dict(tests=r.testsRun,failures=len(r.failures),"
        "errors=len(r.errors),skipped=len(r.skipped),expected_failures=len(r.expectedFailures),"
        "unexpected_successes=len(r.unexpectedSuccesses)),sort_keys=True));"
        "sys.exit(0 if r.wasSuccessful() else 1)"
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code], cwd=CRE,
        capture_output=True, text=True, timeout=300,
        env={"PATH": os.environ.get("PATH", "")},
    )
    assert proc.returncode == 0, proc.stdout[-4000:] + proc.stderr[-2000:]
    lines = [line for line in proc.stdout.splitlines() if line.startswith(MARKER)]
    assert len(lines) == 1, "CRE suite must emit exactly one result"
    result = json.loads(lines[0][len(MARKER):])
    assert result["tests"] >= MIN_TESTS, f"CRE suite ran {result['tests']} < {MIN_TESTS} tests"
    for key in ("failures", "errors", "skipped", "expected_failures", "unexpected_successes"):
        assert result[key] == 0, f"CRE suite reported {key}={result[key]}"
    record_property("cre_suite_result", json.dumps(result, sort_keys=True))
