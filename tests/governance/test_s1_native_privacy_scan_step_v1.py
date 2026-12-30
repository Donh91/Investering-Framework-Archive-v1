"""act-free tests for the native S1_DIFF_SCAN_V1 producer step (gate job).

Each case builds a throwaway git repository with a real PR-style merge commit and a
synthetic pull_request event payload, then runs the step script as CI would.
Restricted markers are assembled at runtime so this file itself stays scanner-clean.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.governance import s1_native_privacy_scan_step_v1 as step

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "governance" / "s1_native_privacy_scan_step_v1.py"
WORKFLOW = ROOT / ".github" / "workflows" / "data-architecture-gate.yml"
REPO = "Donh91/Investering-Framework-Archive-v1"
MARKER = "OWNER" + "_" + "ONLY"
STEP_NAME = "S1 native privacy scan of the PR diff (S1_DIFF_SCAN_V1, exact head blobs)"


def git(repo, *args):
    cmd = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
           "-c", "commit.gpgsign=false", "-c", "protocol.file.allow=always", *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


class Fixture:
    """base commit on main, one PR commit, one --no-ff merge commit checked out."""

    def __init__(self, tmp, pr_changes, base_files=None, title="Update public notes",
                 body="Public documentation fix.", main_changes=None):
        self.repo = Path(tmp) / "origin"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "uploadpack.allowAnySHA1InWant", "true")
        base = {"README.md": "Public notes.\n", "docs/old.md": "Old public page.\n" * 20,
                "docs/gone.md": "Public page to delete.\n"}
        for rel in step.SCAN_CODE_PATHS:  # scan code present and identical on base
            base[rel] = (ROOT / rel).read_bytes()
        base.update(base_files or {})
        self._write(base)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "-b", "pr")
        pr_changes(self)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "pr change")
        self.head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "main")
        if main_changes is not None:
            main_changes(self)
            git(self.repo, "add", "-A")
            git(self.repo, "commit", "-q", "-m", "independent main change")
            self.base = git(self.repo, "rev-parse", "HEAD")
        original_base = git(self.repo, "merge-base", self.base, self.head)
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge pr", "pr")
        self.merge = git(self.repo, "rev-parse", "HEAD")
        # GitHub PR changed_files counts original three-dot diff, not merge output.
        files = git(self.repo, "diff", "--name-status", "-M", original_base, self.head).splitlines()
        self.event = {"number": 7, "pull_request": {
            "number": 7, "title": title, "body": body, "changed_files": len(files),
            "head": {"sha": self.head}, "base": {"sha": self.base}}}
        self.event_path = Path(tmp) / "event.json"
        self.write_event()

    def _write(self, files):
        for rel, data in files.items():
            p = self.repo / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def write(self, rel, data):
        self._write({rel: data})

    def write_event(self):
        self.event_path.write_text(json.dumps(self.event), encoding="utf-8")

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "S1_"))}
        env.update({"GITHUB_EVENT_NAME": "pull_request", "GITHUB_EVENT_PATH": str(self.event_path),
                    "GITHUB_REPOSITORY": REPO, "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1"})
        env.update(extra)
        return env

    def cli(self, repo=None, **extra):
        p = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(repo or self.repo)],
                           capture_output=True, text=True, env=self.env(**extra))
        payload = json.loads(p.stdout[:p.stdout.rindex("}") + 1])
        return p.returncode, payload, p.stdout + p.stderr


def clean_change(fx):
    fx.write("README.md", "Public notes, second edition.\n")
    fx.write("docs/new.md", "A new public page.\n")


class NativePrivacyScanStep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="s1scanstep-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _bounded_env(self, fx):
        return {"GITHUB_JOB": "privacy-scan", "GITHUB_SHA": fx.merge,
                "GITHUB_WORKFLOW_REF": REPO + "/.github/workflows/data-architecture-gate.yml@refs/pull/7/merge"}

    def test_large_full_field_requires_native_worker_and_binding(self):
        def huge(fx):
            fx.write("docs/huge.md", "Public harmless notes.\n" * 30000)
        fx = Fixture(self.tmp, huge)
        code, out, _ = fx.cli()
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"))
        code, out, _ = fx.cli(**self._bounded_env(fx))
        self.assertEqual((code, out["result"]), (0, "NO_RESTRICTED_CONTENT"))
        self.assertEqual(out["head_sha"], fx.head)
        self.assertEqual(out["full_field_scan"]["input_sha256"], out["scanner_result"]["input_sha256"])
        self.assertEqual({x["field"] for x in out["full_field_scan"]["fields"]}, {"patch","content"})
        import copy
        for alter in (
                lambda x:x["full_field_scan"].pop("fields"),
                lambda x:x["full_field_scan"].update(input_sha256="0"*64),
                lambda x:x["full_field_scan"]["fields"].append(x["full_field_scan"]["fields"][0]),
                lambda x:x["full_field_scan"]["fields"][0].update(bytes=1),
                lambda x:x["full_field_scan"].update(combined_byte_limit=1)):
            invalid=copy.deepcopy(out)
            alter(invalid)
            self.assertFalse(step._nominal_worker_binding(invalid,fx.env(**self._bounded_env(fx))))
        code, out, _ = fx.cli(**dict(self._bounded_env(fx), GITHUB_SHA="a"*40))
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"))

    def test_worker_failure_timeout_missing_receipt_are_unknown(self):
        from unittest.mock import Mock, patch
        fx = Fixture(self.tmp, clean_change)
        env = fx.env(**self._bounded_env(fx))
        for exit_code, data in ((1,b""),(0,b""),(0,b"{}"),(0,b'{"contract":"S1_NATIVE_PRIVACY_SCAN_STEP_V1","result":"NO_RESTRICTED_CONTENT"}'),(0,b'{"contract":"S1_NATIVE_PRIVACY_SCAN_STEP_V1","result":"HIGH_IMPACT_PATH_ONLY","result":"UNKNOWN"}')):
            process = Mock()
            process.returncode = exit_code
            process.communicate.return_value = (data, None)
            with patch.object(step.subprocess, "Popen", return_value=process):
                self.assertEqual(step._bounded_native_worker(str(fx.repo),env)["result"],"UNKNOWN")
        process = Mock()
        process.communicate.side_effect = [subprocess.TimeoutExpired("worker", 1),(b"",None)]
        with patch.object(step.subprocess,"Popen",return_value=process), patch.object(step.os,"killpg"):
            self.assertEqual(step._bounded_native_worker(str(fx.repo),env)["result"],"UNKNOWN")

    def test_nominal_worker_envelopes_complete_or_unknown(self):
        import copy
        from unittest.mock import Mock, patch
        def worker(fx, value):
            process = Mock(returncode=0)
            process.communicate.return_value = (json.dumps(value).encode(), None)
            with patch.object(step.subprocess, "Popen", return_value=process):
                return step._bounded_native_worker(str(fx.repo),fx.env(**self._bounded_env(fx)))["result"]
        for change, expected in (
                (clean_change,"NO_RESTRICTED_CONTENT"),
                (lambda f:f.write("00_FMOS/NOTE.md","Harmless text.\n"),"HIGH_IMPACT_PATH_ONLY"),
                (lambda f:f.write(".github/workflows/data-architecture-gate.yml", WORKFLOW.read_text()+"\n# harmless comment\n"),"HIGH_IMPACT_PATH_ONLY")):
            with self.subTest(expected=expected):
                with tempfile.TemporaryDirectory() as d:
                    fx=Fixture(d,change)
                    old_code, old, _ = fx.cli()
                    code, real, _=fx.cli(**self._bounded_env(fx))
                    self.assertEqual((old_code,old["result"],code,real["result"]),(0,expected,0,expected))
                    self.assertEqual(worker(fx,real),expected)
                    self.assertEqual(real["wrapper_reasons"],old["wrapper_reasons"])
                    self.assertEqual(real["scanner_result"],old["scanner_result"])
                    self.assertEqual(real["scan_code"],old["scan_code"])
                    for key in ("run","scanner_result","scan_code","files","files_binding_sha256","wrapper_reasons","title_sha256","event_base_sha","pr_number"):
                        invalid=copy.deepcopy(real)
                        invalid.pop(key)
                        self.assertEqual(worker(fx,invalid),"UNKNOWN",key)
                    for mutate in (
                        lambda r:r["run"].update(GITHUB_SHA="a"*40),
                        lambda r:r["scanner_result"].update(findings_count=999),
                        lambda r:r["scanner_result"].update(result="UNKNOWN"),
                        lambda r:r["scan_code"].update(identical_to_base_parent=not real["scan_code"]["identical_to_base_parent"]),
                        lambda r:r["files"][0].update(head_blob_sha="a"*40),
                        lambda r:r.update(wrapper_reasons=["UNRELATED_REASON"]),
                        lambda r:r.update(result="SKIPPED_NOT_PR")):
                        invalid=copy.deepcopy(real)
                        mutate(invalid)
                        self.assertEqual(worker(fx,invalid),"UNKNOWN")
                    if expected=="HIGH_IMPACT_PATH_ONLY":
                        invalid=copy.deepcopy(real)
                        invalid["scanner_result"]["findings"]=[]
                        invalid["scanner_result"]["findings_count"]=0
                        self.assertEqual(worker(fx,invalid),"UNKNOWN")
                        invalid=copy.deepcopy(real)
                        invalid["scanner_result"]["findings"][0]["reason"]="SYNTHETIC_CONTENT_RULE"
                        self.assertEqual(worker(fx,invalid),"UNKNOWN")

    def test_authenticated_worker_does_not_accept_skipped_not_pr(self):
        from unittest.mock import Mock, patch
        fx=Fixture(self.tmp,clean_change)
        p=Mock(returncode=0)
        p.communicate.return_value=(json.dumps({"contract":step.CONTRACT,"result":"SKIPPED_NOT_PR"}).encode(),None)
        with patch.object(step.subprocess,"Popen",return_value=p):
            self.assertEqual(step._bounded_native_worker(str(fx.repo),fx.env(**self._bounded_env(fx)))["result"],"UNKNOWN")
        code,out,_=fx.cli(GITHUB_EVENT_NAME="push")
        self.assertEqual((code,out["result"]),(0,"SKIPPED_NOT_PR"))

    def test_default_record_cannot_self_admit_and_exact_field_keeps_detector(self):
        import hashlib
        import re
        from unittest.mock import patch
        scanner = step.scanner
        # Benign artificial marker, not a credential or production rule.
        head = "a" * 40
        content = "x" * scanner.MAX_TEXT_BYTES + "SYNTHETIC_MARKER"
        row = dict(path="README.md", status="modified", head_sha=head,
                   patch="@@ -1,1 +1,1 @@\n-old\n+Public release notes.\n",
                   patch_complete=True, binary=False, is_symlink=False,
                   content=content, content_head_sha=head)
        record = dict(repo=REPO, head=head, pr_head_sha=head, changed_files_count_head_sha=head,
                      changed_files_count=1, pages_complete=True,
                      title="Update public documentation", body="Public docs typo fix.", files=[row])
        binding = (len(content.encode()), hashlib.sha256(content.encode()).hexdigest())
        record["exact_native_fields"] = {"content": binding}
        with patch.object(scanner, "KNOWN_SECRET_OR_RESTRICTED_DESIGN", (("SYNTHETIC_RULE", re.compile("SYNTHETIC_MARKER")),)):
            self.assertEqual(scanner.scan_pr(record)["result"], "UNKNOWN")
            self.assertEqual(scanner._scan_pr(record,{("README.md","content"):binding})["result"], "RESTRICTED_CONTENT")
            self.assertEqual(scanner._scan_pr(record,{("README.md","content"):(binding[0],"0"*64)})["result"], "UNKNOWN")

    def test_large_source_wrong_hash_missing_or_total_budget_failed(self):
        from unittest.mock import patch
        def huge(fx):fx.write("docs/huge.md", "Public harmless notes.\n" * 30000)
        fx=Fixture(self.tmp,huge)
        g=step.Git(str(fx.repo))
        record,binding,reasons=step.build_record(g,fx.event,REPO,fx.head,fx.base,fx.head)
        self.assertEqual(reasons,[])
        expected=step._complete_large_fields(g,record,binding,fx.base,fx.head)
        self.assertTrue(expected)
        with patch.object(step,"FULL_FIELD_TOTAL_BYTES",100):
            with self.assertRaises(ValueError):step._complete_large_fields(g,record,binding,fx.base,fx.head)
        record["files"][0]["patch"] += "changed"
        with self.assertRaises(ValueError):step._complete_large_fields(g,record,binding,fx.base,fx.head)

    def test_clean_diff_is_no_restricted_content_and_exit_zero(self):
        fx = Fixture(self.tmp, clean_change)
        code, out, _ = fx.cli()
        self.assertEqual((code, out["result"], out["wrapper_reasons"]), (0, "NO_RESTRICTED_CONTENT", []), out)
        self.assertEqual(out["head_sha"], fx.head)
        self.assertEqual(out["merge_sha"], fx.merge)
        self.assertEqual(out["merge_base_parent_sha"], fx.base)
        self.assertEqual(out["files_count"], 2)
        self.assertTrue(out["scan_code"]["identical_to_base_parent"])
        self.assertEqual(out["scanner_result"]["head"], fx.head)

    def test_every_scanned_file_is_bound_to_the_native_head_blob(self):
        fx = Fixture(self.tmp, clean_change)
        _, out, _ = fx.cli()
        want = {step._path_ref(p): git(fx.repo, "rev-parse", f"{fx.head}:{p}")
                for p in ("README.md", "docs/new.md")}
        self.assertEqual({r["path_sha256_16"]: r["head_blob_sha"] for r in out["files"]}, want)
        blob = (fx.repo / "docs/new.md").read_bytes()
        self.assertEqual(step.git_blob_sha(blob), want[step._path_ref("docs/new.md")])
        scanner_blob = git(fx.repo, "rev-parse", f"{fx.merge}:scripts/governance/s1_diff_scan_v1.py")
        self.assertEqual(out["scan_code"]["files"]["scripts/governance/s1_diff_scan_v1.py"]["merge_blob_sha"],
                         scanner_blob)

    def test_restricted_content_fails_and_is_not_echoed(self):
        fx = Fixture(self.tmp, lambda f: f.write("docs/plan_note.md", f"Draft. {MARKER} design.\n"),
                     title="Add note")
        code, out, text = fx.cli()
        self.assertEqual((code, out["result"]), (1, "RESTRICTED_CONTENT"), out)
        self.assertNotIn(MARKER, text)
        self.assertNotIn("plan_note", text)

    def test_restricted_title_or_body_fails_and_is_not_echoed(self):
        fx = Fixture(self.tmp, clean_change, body=f"See the {MARKER} thread.")
        code, out, text = fx.cli()
        self.assertEqual((code, out["result"]), (1, "RESTRICTED_CONTENT"), out)
        self.assertNotIn(MARKER, text)

    def test_blocked_governance_path_alone_is_path_only_and_exit_zero(self):
        fx = Fixture(self.tmp, lambda f: f.write("00_FMOS/NOTE.md", "Harmless text.\n"))
        code, out, text = fx.cli()
        self.assertEqual((code, out["result"]), (0, "HIGH_IMPACT_PATH_ONLY"), out)
        self.assertEqual(out["scanner_result"]["result"], "RESTRICTED_CONTENT", "the scanner itself is unchanged")
        self.assertIn("result=HIGH_IMPACT_PATH_ONLY ", text.splitlines()[-1])

    def test_blocked_path_with_content_still_fails(self):
        fx = Fixture(self.tmp, lambda f: f.write("00_FMOS/NOTE.md", f"Draft. {MARKER} design.\n"))
        code, out, text = fx.cli()
        self.assertEqual((code, out["result"]), (1, "RESTRICTED_CONTENT"), out)
        self.assertNotIn(MARKER, text)

    def test_private_route_alone_still_fails(self):
        for rel in ("private/note.md", "private/AGENTS.md", "vault/sub/AGENTS.md"):
            with self.subTest(rel=rel):
                tmp = tempfile.mkdtemp(prefix="s1scanpriv-", dir=self.tmp)
                fx = Fixture(tmp, lambda f, rel=rel: f.write(rel, "Harmless text.\n"))
                code, out, _ = fx.cli()
                self.assertEqual((code, out["result"]), (1, "RESTRICTED_CONTENT"), out)

    def test_classify_fails_closed(self):
        path = {"reason": "HIGH_IMPACT_OR_PRIVATE_PATH"}
        ren = {"reason": "HIGH_IMPACT_RENAME_SOURCE"}
        rc = {"result": "RESTRICTED_CONTENT"}
        self.assertEqual(step.classify(dict(rc, findings=[path]), []), "HIGH_IMPACT_PATH_ONLY")
        self.assertEqual(step.classify(dict(rc, findings=[path, ren]), []), "RESTRICTED_CONTENT", "a rename out of a blocked path is disclosure")
        self.assertEqual(step.classify(dict(rc, findings=[path]), [], private=True), "RESTRICTED_CONTENT", "private route")
        for p in ("private/x.md", "secrets/a.md", "vault/n.md", "data/private/r.json", "config/private/c.yml", ".env", "keys/id.pem",
                  "private/AGENTS.md", "secrets/AGENTS.md", "vault/sub/AGENTS.md", "docs/AGENTS.md"):
            self.assertTrue(step.private_route(p), p)
        for p in ("00_FMOS/S1/ACTION_LOOP.md", ".github/workflows/x.yml", "AGENTS.md", ".agents/skills/s/SKILL.md", "docs/a.md"):
            self.assertFalse(step.private_route(p), p)
        self.assertEqual(step.classify(dict(rc, findings=[path]), ["SCAN_CODE_CHANGED_BY_PR_OR_ABSENT_ON_BASE"]), "HIGH_IMPACT_PATH_ONLY")
        for name, _ in step.scanner.KNOWN_SECRET_OR_RESTRICTED_DESIGN:
            for reason in (name, name + "_IN_FILENAME", name + "_IN_RENAME_SOURCE"):
                self.assertEqual(step.classify(dict(rc, findings=[path, {"reason": reason}]), []), "RESTRICTED_CONTENT", reason)
                self.assertEqual(step.exit_code("RESTRICTED_CONTENT", "enforce"), 1)
        self.assertEqual(step.classify(dict(rc, findings=[path, {"reason": "FILE_TYPE_NOT_ALLOWLISTED"}]), []), "UNKNOWN")
        self.assertEqual(step.classify(dict(rc, findings=[path]), ["FILE_CENSUS_MISMATCH_WITH_EVENT"]), "UNKNOWN")
        self.assertEqual(step.classify(dict(rc, findings=[]), []), "UNKNOWN")
        self.assertEqual(step.classify({"result": "NO_RESTRICTED_CONTENT", "findings": []}, ["HEAD_BLOB_UNAVAILABLE"]), "UNKNOWN")
        self.assertEqual(step.classify({"result": "UNKNOWN", "findings": []}, []), "UNKNOWN")
        self.assertEqual(step.exit_code("HIGH_IMPACT_PATH_ONLY", "enforce"), 0)
        self.assertEqual(step.exit_code("UNKNOWN", "enforce"), 1)

    def test_scanner_pattern_is_not_weakened(self):
        # The release renamed its own term instead of weakening the scanner (PR #2200 review).
        rule = dict(step.scanner.KNOWN_SECRET_OR_RESTRICTED_DESIGN)["EXPLICIT_PRIVATE_DESIGN"]
        # v3: the marker TOKEN still matches in every form a token takes; narrative prose no longer does
        # (tests/governance/test_s1_diff_scan_marker_precision_v3.py holds the full positive and negative matrix).
        for variant in (MARKER, MARKER.lower(), "OWNER" + "-" + "ONLY", "OWNER" + " " + "ONLY"):
            self.assertTrue(rule.search(f"x {variant} y"), variant)
        self.assertTrue(rule.search("## " + "Owner" + " " + "only"))
        self.assertIsNone(rule.search("the owner" + " " + "only approves this"))

    def test_lane_still_requires_no_restricted_content(self):
        loop = (ROOT / "00_FMOS" / "S1" / "ACTION_LOOP.md").read_text(encoding="utf-8")
        self.assertIn("that line starts S1_NATIVE_PRIVACY_SCAN_STEP_V1 result=NO_RESTRICTED_CONTENT head=H", loop)
        self.assertIn("result=HIGH_IMPACT_PATH_ONLY (path-class findings only, no content finding) keeps the privacy-scan job green", loop)
        self.assertIn("so it never passes C3.", loop)

    def test_shadow_mode_reports_but_does_not_fail(self):
        fx = Fixture(self.tmp, lambda f: f.write("docs/note.md", f"Draft. {MARKER} design.\n"))
        code, out, _ = fx.cli(S1_PRIVACY_SCAN_MODE="shadow")
        self.assertEqual((code, out["result"], out["mode"]), (0, "RESTRICTED_CONTENT", "shadow"), out)
        code, out, _ = fx.cli(S1_PRIVACY_SCAN_MODE="anything-else")
        self.assertEqual((code, out["mode"]), (1, "enforce"), out)

    def test_blob_mismatch_fails_closed(self):
        fx = Fixture(self.tmp, clean_change)

        def tampered(g, head, path):
            data = step.read_head_blob(g, head, path)
            return data + b"x" if path == "docs/new.md" else data

        out = step.run_step(str(fx.repo), fx.env(), reader=tampered)
        self.assertEqual(out["result"], "UNKNOWN", out)
        self.assertIn("SCANNED_TEXT_NOT_BOUND_TO_HEAD_BLOB", out["wrapper_reasons"])
        self.assertEqual(step.exit_code(out["result"], "enforce"), 1)
        row = [r for r in out["files"] if r["path_sha256_16"] == step._path_ref("docs/new.md")][0]
        self.assertIsNone(row["head_blob_sha"])

    def test_non_pull_request_event_skips_cleanly(self):
        fx = Fixture(self.tmp, clean_change)
        for name in ("workflow_dispatch", "push", "schedule"):
            code, out, _ = fx.cli(GITHUB_EVENT_NAME=name)
            self.assertEqual((code, out["result"]), (0, "SKIPPED_NOT_PR"), out)

    def test_pull_request_event_without_payload_fails_closed(self):
        fx = Fixture(self.tmp, clean_change)
        code, out, _ = fx.cli(GITHUB_EVENT_PATH=str(Path(self.tmp) / "absent.json"))
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"), out)
        self.assertEqual(out["wrapper_reasons"], ["PULL_REQUEST_EVENT_PAYLOAD_UNAVAILABLE"])

    def _shallow(self, fx):
        clone = Path(self.tmp) / "runner"
        git(self.tmp, "clone", "-q", "--depth=1", "--no-tags", fx.repo.as_uri(), str(clone))
        self.assertEqual(git(clone, "rev-parse", "HEAD"), fx.merge)
        self.assertNotEqual(subprocess.run(["git", "-C", str(clone), "rev-parse", "-q", "--verify", "HEAD^2"],
                                           capture_output=True).returncode, 0)
        return clone

    def test_depth_one_checkout_is_deepened_to_the_merge_parents(self):
        fx = Fixture(self.tmp, clean_change)
        clone = self._shallow(fx)
        git(clone, "config", "protocol.file.allow", "always")
        code, out, _ = fx.cli(repo=clone)
        self.assertEqual((code, out["result"]), (0, "NO_RESTRICTED_CONTENT"), out)
        self.assertEqual(out["merge_base_parent_sha"], fx.base)

    def test_deeply_diverged_pr_recovers_original_base_not_merge_output(self):
        def advance_main(f):
            for i in range(80):
                git(f.repo, "commit", "--allow-empty", "-q", "-m", f"main data tick {i}")
            f.write("docs/main-only.md", "Independent main data.\n")
        fx = Fixture(self.tmp, clean_change, main_changes=advance_main)
        original_base = git(fx.repo, "merge-base", fx.base, fx.head)
        clone = self._shallow(fx)
        git(clone, "config", "protocol.file.allow", "always")
        code, out, _ = fx.cli(repo=clone)
        self.assertEqual((code, out["result"]), (0, "NO_RESTRICTED_CONTENT"), out)
        self.assertEqual(out["original_pr_merge_base_sha"], original_base)
        self.assertNotEqual(original_base, fx.base)
        self.assertEqual(out["files_count"], 2)

    def test_merge_base_deepening_exhaustion_is_bounded_and_closed(self):
        class FakeGit:
            def __init__(self, success_at=None, shallow=True):
                self.fetches = []
                self.success_at = success_at
                self.shallow = shallow
            def run(self, *args, check=True):
                if args[0] == "merge-base":
                    if self.success_at is not None and len(self.fetches) >= self.success_at:
                        return b"a" * 40 + b"\n"
                    return None
                if args[0] == "rev-parse":
                    return b"true\n" if self.shallow else b"false\n"
                if args[0] == "fetch":
                    self.fetches.append(args)
                    return None  # fetch failure must not fabricate an ancestor
                raise AssertionError(args)
        merge = "b" * 40
        for success_at, expected in ((1, [64]), (2, [64, 256]),
                                     (3, [64, 256, 1024]), (None, [64, 256, 1024])):
            with self.subTest(success_at=success_at):
                fake = FakeGit(success_at)
                result = step.original_pr_base(fake, "c" * 40, "d" * 40, merge)
                self.assertEqual(result, "a" * 40 if success_at is not None else None)
                self.assertEqual(fake.fetches, [
                    ("fetch", "--no-tags", f"--deepen={n}", "origin", merge)
                    for n in expected
                ])
        full = FakeGit(shallow=False)
        self.assertIsNone(step.original_pr_base(full, "c" * 40, "d" * 40, merge))
        self.assertEqual(full.fetches, [])

    def test_unrecoverable_original_base_is_unknown_end_to_end(self):
        def advance_main(f):
            for i in range(80):
                git(f.repo, "commit", "--allow-empty", "-q", "-m", f"main data tick {i}")
            f.write("docs/main-only.md", "Independent main data.\n")
        fx = Fixture(self.tmp, clean_change, main_changes=advance_main)
        clone = Path(self.tmp) / "runner"
        git(self.tmp, "clone", "-q", "--depth=2", "--no-tags", fx.repo.as_uri(), str(clone))
        git(clone, "remote", "remove", "origin")  # every bounded deepen now fails
        code, out, _ = fx.cli(repo=clone)
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"), out)
        self.assertEqual(out["wrapper_reasons"], ["ORIGINAL_PR_MERGE_BASE_UNAVAILABLE"])
        self.assertIsNone(out["original_pr_merge_base_sha"])
        self.assertNotIn("scanner_result", out)

    def test_missing_base_fails_closed(self):
        fx = Fixture(self.tmp, clean_change)
        clone = self._shallow(fx)
        git(clone, "remote", "remove", "origin")
        code, out, _ = fx.cli(repo=clone)
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"), out)
        self.assertEqual(out["wrapper_reasons"], ["MERGE_PARENTS_UNAVAILABLE"])

    def test_event_head_must_be_the_merged_head(self):
        fx = Fixture(self.tmp, clean_change)
        fx.event["pull_request"]["head"]["sha"] = fx.base
        fx.write_event()
        code, out, _ = fx.cli()
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"), out)
        self.assertEqual(out["wrapper_reasons"], ["CHECKOUT_IS_NOT_MERGE_OF_EVENT_HEAD"])

    def test_file_census_must_equal_the_event_count(self):
        fx = Fixture(self.tmp, clean_change)
        fx.event["pull_request"]["changed_files"] += 1
        fx.write_event()
        code, out, _ = fx.cli()
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"), out)
        self.assertIn("FILE_CENSUS_MISMATCH_WITH_EVENT", out["wrapper_reasons"])

    def test_rename_and_delete_are_scanned_with_native_statuses(self):
        def change(f):
            git(f.repo, "mv", "docs/old.md", "docs/renamed.md")
            git(f.repo, "rm", "-q", "docs/gone.md")
        fx = Fixture(self.tmp, change)
        code, out, _ = fx.cli()
        self.assertEqual((code, out["result"]), (0, "NO_RESTRICTED_CONTENT"), out)
        self.assertEqual(sorted(r["status"] for r in out["files"]), ["removed", "renamed"])

    def test_rename_out_of_a_blocked_path_fails(self):
        fx = Fixture(self.tmp, lambda f: git(f.repo, "mv", "00_FMOS/RULE.md", "docs/rule.md"),
                     base_files={"00_FMOS/RULE.md": "A public rule text.\n" * 20})
        code, out, _ = fx.cli()
        self.assertEqual((code, out["result"]), (1, "RESTRICTED_CONTENT"), out)

    def test_literal_git_pathspec_filename_cannot_hide_deleted_private_marker(self):
        magic = ":(exclude)*.md"
        fx = Fixture(
            self.tmp,
            lambda f: git(f.repo, "--literal-pathspecs", "rm", "-q", "--", magic),
            base_files={magic: "Private " + MARKER + " evidence.\n"},
        )
        code, out, details = fx.cli()
        self.assertEqual((code, out["result"]), (1, "RESTRICTED_CONTENT"), details)
        self.assertEqual(out["files_count"], 1)
        self.assertEqual(out["wrapper_reasons"], [])

    def test_original_pr_three_dot_patch_is_scanned_after_parallel_main_edit(self):
        def remove_marker_and_add_public_note(f):
            f.write("README.md", "Header\nFooter\nPublic note\n")

        def main_also_removes_marker(f):
            f.write("README.md", "Header\nFooter\n")

        fx = Fixture(
            self.tmp, remove_marker_and_add_public_note,
            base_files={"README.md": "Header\n" + MARKER + "\nFooter\n"},
            main_changes=main_also_removes_marker,
        )
        self.assertNotEqual(fx.base, git(fx.repo, "merge-base", fx.base, fx.head))
        code, out, details = fx.cli()
        self.assertEqual((code, out["result"]), (1, "RESTRICTED_CONTENT"), details)
        self.assertEqual(out["files_count"], 1)
        self.assertEqual(out["wrapper_reasons"], [])
        self.assertEqual(out["original_pr_merge_base_sha"],
                         git(fx.repo, "merge-base", fx.base, fx.head))

    def test_binary_or_symlink_is_never_green(self):
        fx = Fixture(self.tmp, lambda f: f.write("docs/pic.md", b"\x00\x01\x02\xff binary"))
        code, out, _ = fx.cli()
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"), out)
        tmp2 = tempfile.mkdtemp(prefix="s1scanstep-")
        self.addCleanup(shutil.rmtree, tmp2, ignore_errors=True)
        fx = Fixture(tmp2, lambda f: os.symlink("README.md", f.repo / "docs" / "link.md"))
        code, out, _ = fx.cli()
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"), out)

    def test_a_pr_that_changes_the_scan_code_is_never_green(self):
        rel = "scripts/governance/s1_diff_scan_v1.py"
        fx = Fixture(self.tmp, lambda f: f.write(rel, (ROOT / rel).read_text() + "\n# edited\n"))
        code, out, _ = fx.cli()
        self.assertEqual(code, 1, out)
        self.assertIn("SCAN_CODE_CHANGED_BY_PR_OR_ABSENT_ON_BASE", out["wrapper_reasons"])
        self.assertFalse(out["scan_code"]["identical_to_base_parent"])
        self.assertEqual(out["result"], "UNKNOWN", "a scanner change outside the owner-gated paths is never green")

    def test_wrong_repository_name_is_not_green(self):
        fx = Fixture(self.tmp, clean_change)
        code, out, _ = fx.cli(GITHUB_REPOSITORY="someone/fork")
        self.assertEqual((code, out["result"]), (1, "UNKNOWN"), out)


class GateWorkflowWiring(unittest.TestCase):
    """Text-level checks (no PyYAML in the CI test job)."""

    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()

    def _step_block(self):
        start = [i for i, l in enumerate(self.lines) if l.strip() == f"- name: {STEP_NAME}"]
        self.assertEqual(len(start), 1, "the scan step must exist exactly once")
        block = [self.lines[start[0]]]
        for line in self.lines[start[0] + 1:]:
            if line.startswith("      - "):
                break
            block.append(line)
        return start[0], block

    def test_step_is_alone_in_its_own_first_job(self):
        # S1 v2 (detached review R1 P2-1): the scan runs in its own first job, isolated (python -I), so that no
        # PR-controlled step of the gate job can run before it, overwrite the scanner or print a forged line.
        jobs_at = self.lines.index("jobs:")
        job_ids = [l.strip()[:-1] for l in self.lines[jobs_at + 1:] if re.fullmatch(r"  [A-Za-z0-9_-]+:", l)]
        # Fix 4 (S1_SITE_PUBLIC_READBACK_V1): a third job, site-public-build, runs the PR-controlled Pages build and
        # hands its output over as an artifact. The privacy job still runs no PR-controlled step: it only downloads
        # that artifact (bytes) before the one scan step, and it runs whatever the build job's outcome was.
        self.assertEqual(job_ids, ["privacy-scan", "gate", "site-public-build"])
        at, block = self._step_block()
        start, end = self.lines.index("  privacy-scan:"), self.lines.index("  gate:")
        self.assertTrue(start < at < end)
        job = self.lines[start:end]
        self.assertEqual([l.strip() for l in job if l.startswith("      - ")],
                         ["- uses: actions/checkout@v4", "- uses: actions/setup-python@v5",
                          "- uses: actions/download-artifact@v4",
                          f"- name: {STEP_NAME}"], "nothing else may run in the privacy-scan job")
        self.assertEqual([l for l in job if l.strip().startswith("run:")],
                         ["        run: python -I scripts/governance/s1_native_privacy_scan_step_v1.py"])
        self.assertIn("    needs: site-public-build", job)
        self.assertIn("    if: always() && github.event_name == 'pull_request'", job)
        self.assertNotIn("s1_native_privacy_scan_step_v1", "\n".join(self.lines[end:]), "the gate job must not run the scan")
        self.assertIn("        run: python -I scripts/governance/s1_native_privacy_scan_step_v1.py", block)
        self.assertIn("        if: github.event_name == 'pull_request'", block)
        self.assertIn("          S1_PRIVACY_SCAN_MODE: enforce", block)

    def test_step_uses_no_secret_and_no_inline_expression_in_run(self):
        _, block = self._step_block()
        joined = "\n".join(block)
        self.assertNotIn("secrets.", joined)
        self.assertNotIn("github.token", joined.lower())
        self.assertNotIn("GITHUB_TOKEN", joined)
        self.assertNotIn("continue-on-error", joined)
        run_lines = [l for l in block if l.strip().startswith("run:")]
        self.assertEqual(len(run_lines), 1)
        self.assertNotIn("${{", run_lines[0])

    def test_permissions_and_triggers_did_not_widen(self):
        self.assertEqual(len(re.findall(r"^\s*permissions:", self.text, re.M)), 1)
        at = self.lines.index("permissions:")
        self.assertEqual(self.lines[at + 1], "  contents: read")
        self.assertEqual(self.lines[at + 2], "jobs:")
        self.assertEqual(self.lines[1:4], ["on:", "  pull_request:", "  workflow_dispatch:"])
        self.assertNotIn("pull_request_target", self.text)
        self.assertNotIn("secrets.", self.text)

    def test_only_this_workflow_runs_the_step_script(self):
        users = sorted(p.name for p in WORKFLOW.parent.glob("*.y*ml")
                       if "s1_native_privacy_scan_step_v1" in p.read_text(encoding="utf-8"))
        self.assertEqual(users, ["data-architecture-gate.yml"])


if __name__ == "__main__":
    unittest.main()
