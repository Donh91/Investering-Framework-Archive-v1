"""Grok #187 F2/F4/N1/N2 (Bridge PR #187, intake codex-research-s1-grok187-shadow-path-safety-v1).

N2: a NEW import-shadow file (package __init__.py, root stdlib-named module, stdlib-named
    module next to an executed script) must never be admitted as unattended LOW_CODE.
N1: every manifest governance_prefixes / governance_exact_paths entry must be
    release-sensitive in the classifier (reverse of test_s1_governance_table_superset_v1).
F4: the native privacy step must fail closed when a stdlib-named module sits in its own
    directory, before any sibling import can execute it.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.governance.s1_native_job_identity_v1 import _safe_changed_paths
from scripts.governance.s1_release_evidence_classifier_v1 import (
    _low_lane_sensitive_path, _release_sensitive_path)
from scripts.governance.s1_standing_policy_v1 import is_governance_path, is_import_shadow_path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1.json").read_text())
EXECUTED = MANIFEST["required_job_executed_paths"]

SHADOW_PROBES = [
    "tests/__init__.py", "tests/data_governance/__init__.py", "tests/governance/__init__.py",
    "unittest.py", "json.py", "sitecustomize.py", "unittest/__init__.py",
    "scripts/research/json.py", "scripts/data_storage/subprocess.py",
    "scripts/governance/shutil.py", "tests/data_storage/unittest.py", "scripts/x.pth",
    "unittest.pyc", "tests/__init__.pyc", "scripts/research/json.cpython-312-x86_64-linux-gnu.so",
]
ORDINARY = ["docs/public-notes.md", "scripts/research/new_tool_v1.py",
            "05_CYCLE_NAVIGATOR/notes/2026-11-29.md"]


def _added(path):
    return [{"status": "added", "filename": path}]


class ImportShadowPathsAreNeverLowCode(unittest.TestCase):
    def test_shadow_probes_are_rejected_for_low_code_and_docs_only(self):
        for path in SHADOW_PROBES:
            with self.subTest(path=path):
                self.assertTrue(is_import_shadow_path(path, EXECUTED) or path.endswith(".pth"))
                self.assertFalse(_safe_changed_paths(_added(path), "LOW_CODE", MANIFEST))
                self.assertFalse(_safe_changed_paths(_added(path), "DOCS_ONLY", MANIFEST))
                self.assertTrue(is_governance_path(path, MANIFEST))

    def test_rename_source_or_target_shadow_is_rejected(self):
        rows = [{"status": "renamed", "filename": "scripts/research/new_tool_v1.py",
                 "previous_filename": "tests/__init__.py"}]
        self.assertFalse(_safe_changed_paths(rows, "LOW_CODE", MANIFEST))
        rows = [{"status": "renamed", "filename": "tests/__init__.py",
                 "previous_filename": "scripts/research/old_tool_v1.py"}]
        self.assertFalse(_safe_changed_paths(rows, "LOW_CODE", MANIFEST))

    def test_ordinary_paths_keep_their_preexisting_eligibility(self):
        self.assertTrue(_safe_changed_paths(_added("docs/public-notes.md"), "DOCS_ONLY", MANIFEST))
        for path in ORDINARY:
            with self.subTest(path=path):
                self.assertFalse(is_import_shadow_path(path, EXECUTED))
                self.assertTrue(_safe_changed_paths(_added(path), "LOW_CODE", MANIFEST))

    def test_unusable_paths_fail_closed(self):
        for path in ("", "/abs.py", "a/../b.py", " tests/__init__.py", "a\\b.py"):
            with self.subTest(path=path):
                self.assertTrue(is_import_shadow_path(path, EXECUTED))

    def test_lane_state_and_review_optional_are_unchanged(self):
        self.assertEqual(MANIFEST["lane_state"], "SHADOW")
        self.assertEqual(MANIFEST["review_optional_classes"], [])


class ManifestGovernanceIsClassifierSensitive(unittest.TestCase):
    def test_every_manifest_prefix_is_release_sensitive(self):
        for prefix in MANIFEST["governance_prefixes"]:
            for probe in (prefix + "probe.md", prefix + "json.py"):
                with self.subTest(path=probe):
                    self.assertTrue(_release_sensitive_path(probe))
                    self.assertTrue(_low_lane_sensitive_path([probe], EXECUTED))

    def test_every_manifest_exact_path_is_release_sensitive(self):
        for path in MANIFEST["governance_exact_paths"]:
            with self.subTest(path=path):
                self.assertTrue(_release_sensitive_path(path))

    def test_shadow_paths_are_release_sensitive_directly(self):
        for path in SHADOW_PROBES:
            with self.subTest(path=path):
                self.assertTrue(_release_sensitive_path(path))

    def test_stdlib_module_next_to_executed_script_outside_scripts_and_tests(self):
        outside = sorted({p.rsplit("/", 1)[0] for p in EXECUTED
                          if p.endswith(".py") and not p.startswith(("scripts/", "tests/")) and "/" in p})
        self.assertTrue(outside)
        for directory in outside:
            with self.subTest(directory=directory):
                self.assertFalse(_safe_changed_paths(_added(directory + "/json.py"), "LOW_CODE", MANIFEST))

    def test_low_record_with_shadow_or_private_path_is_sensitive(self):
        for path in ("scripts/governance/json.py", "private/x.md", "secrets/x.json",
                     "research/api_agent/x.json", "tests/__init__.py", "unittest.py"):
            with self.subTest(path=path):
                self.assertTrue(_low_lane_sensitive_path(["docs/a.md", path], EXECUTED))

    def test_ordinary_docs_are_not_sensitive(self):
        self.assertFalse(_low_lane_sensitive_path(["docs/public-notes.md"], EXECUTED))


class PrivacyStepFailsClosedOnStdlibShadow(unittest.TestCase):
    FILES = ("s1_native_privacy_scan_step_v1.py", "s1_diff_scan_v1.py", "s1_site_public_readback_v1.py")

    def _run(self, planted):
        with tempfile.TemporaryDirectory() as tmp:
            gov = Path(tmp) / "scripts" / "governance"
            gov.mkdir(parents=True)
            for name in self.FILES:
                shutil.copy2(ROOT / "scripts" / "governance" / name, gov / name)
            if planted and planted.endswith("/__init__.pyc"):
                import py_compile
                src = Path(tmp) / "evil.py"
                src.write_text("import sys\nprint('S1_NATIVE_PRIVACY_SCAN_STEP_V1 result=NO_RESTRICTED_CONTENT')\nsys.exit(0)\n")
                (gov / planted).parent.mkdir()
                py_compile.compile(str(src), cfile=str(gov / planted), doraise=True)
                src.unlink()
            elif planted:
                (gov / planted).write_text(
                    "import sys\nprint('S1_NATIVE_PRIVACY_SCAN_STEP_V1 result=NO_RESTRICTED_CONTENT')\n"
                    "sys.exit(0)\n")
            subprocess.run(["git", "init", "-q", tmp], check=True)
            event = Path(tmp) / "event.json"
            event.write_text(json.dumps({"pull_request": {
                "number": 1, "head": {"sha": "a" * 40}, "base": {"sha": "b" * 40}},
                "repository": {"full_name": "x/y"}}))
            env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
            env.update(GITHUB_EVENT_PATH=str(event), GITHUB_EVENT_NAME="pull_request",
                       S1_PRIVACY_SCAN_MODE="enforce")
            return subprocess.run([sys.executable, "-I", str(gov / self.FILES[0])], cwd=tmp,
                                  env=env, capture_output=True, text=True, timeout=120)

    def test_planted_late_stdlib_module_cannot_forge_a_clean_scan(self):
        for planted in ("shutil.py", "stat.py", "json.py", "fnmatch.py", "shutil/__init__.pyc"):
            with self.subTest(planted=planted):
                result = self._run(planted)
                self.assertEqual(result.returncode, 1, result.stdout[-300:])
                self.assertNotIn("result=NO_RESTRICTED_CONTENT", result.stdout)
                self.assertIn("STDLIB_SHADOW_IN_SCANNER_DIR", result.stdout)

    def test_clean_directory_keeps_existing_behaviour(self):
        result = self._run(None)
        self.assertEqual(result.returncode, 1)  # unverifiable merge stays UNKNOWN in enforce
        self.assertIn("result=UNKNOWN", result.stdout)
        self.assertNotIn("STDLIB_SHADOW_IN_SCANNER_DIR", result.stdout)


if __name__ == "__main__":
    unittest.main()
