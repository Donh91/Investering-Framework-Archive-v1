"""A lost calibration artifact after a verified freeze still yields the deterministic Master Monday report.

The recovery path resumes only on a verified absence of this run's calibration artifact (an access, network or listing
error, or an artifact that exists but did not download, is never proof of absence). It binds run id, ISO week, the
run's own freeze commit and every hash, and rebuilds the context with the existing builder at that exact revision. It
makes no AI call, writes no receipt and never settles at zero: the analysis is UNAVAILABLE, prior usage is
UNKNOWN_UNRECONCILED, and an existing write-ahead marker is preserved byte for byte (release-marker is never called).
It publishes at most once and re-checks freeze, week, marker and publication pointer against fresh main before the
rebase and again after it, right before the push. When the artifact exists the normal path is unchanged.
Offline: git runs in temporary repositories and the artifact listing is injected; any real network call fails.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/weekly-api-calibration-shadow.yml"
for path in (str(ROOT), str(ROOT / "scripts"), str(ROOT / "scripts/master_monday")):
    if path not in sys.path:
        sys.path.insert(0, path)

RUN = "4242"
OTHER_RUN = "4141"
WEEK_DIR = "research/master_monday_preflight/frozen/2026/W50"
OUT_DIR = "research/api_agent/outputs/weekly/2026/W50"
MARKER = OUT_DIR + "/INFERENCE_WRITE_AHEAD_RECEIPT.json"
WEEKLY_POINTER = "03_DAILY_CAPTURE_LOGS/weekly/LATEST_WEEKLY_CALIBRATION.json"
FREEZE_POINTER = "research/master_monday_preflight/LATEST_MASTER_MONDAY_FREEZE_POINTER.json"
LATEST_DELIVERY = "research/api_agent/outputs/weekly/LATEST_MASTER_MONDAY_DELIVERY_POINTER.json"
ARTIFACT = f"weekly-calibration-{RUN}"


def R():
    return importlib.import_module("weekly_artifact_recovery_v1")


def canon(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def absent_probe() -> dict:
    return {"state": "VERIFIED_ABSENT", "reason": "LISTED_ZERO_ARTIFACTS_FOR_RUN", "http_status": 200}


class Repo:
    """A main branch with the run's freeze commit, optional marker and the files the publisher later writes."""

    def __init__(self, tmp: Path):
        self.root = tmp / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.name", "t")
        git(self.root, "config", "user.email", "t@example.invalid")
        self.write(WEEKLY_POINTER, canon({"week": "2026-W50", "version": "at-freeze"}))
        self.write("README.md", b"fixture\n")
        self.commit("seed")
        self.runtime = tmp / "runtime/weekly-calibration"

    def write(self, rel: str, raw: bytes) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def commit(self, message: str) -> str:
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", message)
        return git(self.root, "rev-parse", "HEAD")

    def freeze(self, run_id: str = RUN, *, iso_week: int = 50, tamper: bool = False, preflight_tamper: bool = False,
               pointer_sha: str | None = None) -> str:
        preflight = {"package_sha256": "5" * 64, "packet": {"status": "READY"}, "meta": {"counts_reconciled": True}}
        pre_raw = canon(preflight)
        freeze = {"iso_year": 2026, "iso_week": iso_week, "evidence_timezone": "Europe/Copenhagen",
                  "window_start_utc": "2026-12-06T23:00:00Z", "window_end_utc": "2026-12-13T23:00:00Z",
                  "freeze_sha256": None,
                  "master_monday_preflight": {"sha256": sha_bytes(pre_raw), "package_sha256": preflight["package_sha256"],
                                              "status": "READY"}}
        freeze["freeze_sha256"] = sha_bytes(canon(freeze))
        if tamper:
            freeze["window_end_utc"] = "2026-12-14T23:00:00Z"  # content no longer matches its own digest
        if preflight_tamper:
            pre_raw = canon({**preflight, "packet": {"status": "CHANGED"}})
        self.freeze_sha = freeze["freeze_sha256"]
        self.freeze_raw = canon(freeze)
        self.write(WEEK_DIR + "/WEEKLY_EVIDENCE_FREEZE.json", self.freeze_raw)
        self.write(WEEK_DIR + "/MASTER_MONDAY_GAP_FILL_PACKAGE.json", pre_raw)
        self.write(FREEZE_POINTER, canon({"contract": "MASTER_MONDAY_FREEZE_POINTER_v2", "iso_year": 2026,
                                          "iso_week": iso_week, "week_dir": WEEK_DIR,
                                          "freeze_sha256": pointer_sha or freeze["freeze_sha256"]}))
        return self.commit(f"freeze: deterministic weekly evidence {run_id}")

    def marker(self, run_id: str = RUN, freeze_sha: str | None = None) -> bytes:
        raw = canon({"contract": "API_AGENT_RECEIPT_v3", "task": "WEEKLY_CALIBRATION_SHADOW",
                     "status": "BLOCKED_USAGE_UNRECONCILED", "estimated_cost_usd": 2.5, "created_unix": 1765843200,
                     "usage_reconciliation": {"result": "UNRECONCILED", "held_exposure_usd": 2.5},
                     "durable_write_ahead": {"run_id": run_id, "run_attempt": "1",
                                             "freeze_sha256": freeze_sha or self.freeze_sha,
                                             "decision_sha256": "d" * 64, "reservation_sha256": "e" * 64}})
        self.write(MARKER, raw)
        self.commit(f"cost: weekly inference write-ahead {run_id}")
        return raw

    def later_main_change(self) -> None:
        """Unrelated work lands on main after the freeze, including a newer LATEST weekly pointer."""
        self.write(WEEKLY_POINTER, canon({"week": "2026-W50", "version": "after-freeze"}))
        self.write("unrelated.txt", b"x\n")
        self.commit("data: unrelated refresh")


def fake_builder(calls: list):
    """Stands in for the existing context builder; records the revision and inputs it was run against."""
    def build(worktree: Path, week_dir: str, output: Path) -> None:
        freeze = json.loads((worktree / week_dir / "WEEKLY_EVIDENCE_FREEZE.json").read_text())
        calls.append({"head": git(worktree, "rev-parse", "HEAD"),
                      "weekly_pointer": json.loads((worktree / WEEKLY_POINTER).read_text())})
        context = {"contract": "WEEKLY_API_CALIBRATION_CONTEXT_v6", "authority": "SHADOW_ONLY",
                   "iso_year": freeze["iso_year"], "iso_week": freeze["iso_week"],
                   "freeze_sha256": freeze["freeze_sha256"], "daily_director_count": 3}
        context["context_hash"] = sha_bytes(canon(context))
        output.write_bytes(canon(context))
    return build


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = Repo(self.tmp)
        net = mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network in tests"))
        net.start()
        self.addCleanup(net.stop)
        self.calls: list = []

    def prepare(self, freeze_commit: str, *, probe=None, result="failure", run_id=RUN, builder=None, ref="main"):
        return R().prepare(self.repo.root, ref=ref, run_id=run_id, week_dir=WEEK_DIR, freeze_commit=freeze_commit,
                           calibration_result=result, probe=absent_probe() if probe is None else probe,
                           output_dir=self.repo.runtime, build_context=builder or fake_builder(self.calls))

    def refused(self, code: str, fn, *args, **kwargs):
        with self.assertRaises(ValueError) as caught:
            fn(*args, **kwargs)
        self.assertIn(code, str(caught.exception))
        self.assertFalse((self.repo.runtime / "ARTIFACT_RECOVERY.json").exists(), "a refusal writes no recovery record")


class ArtifactAbsenceTests(unittest.TestCase):
    """Only a successful listing for this exact run with zero artifacts of this name proves absence."""

    def classify(self, status, body):
        return R().classify_listing(status, body if isinstance(body, bytes) or body is None else canon(body), RUN, ARTIFACT)

    def test_a_clean_zero_listing_is_verified_absence(self):
        self.assertEqual(self.classify(200, {"total_count": 0, "artifacts": []})["state"], "VERIFIED_ABSENT")

    def test_an_artifact_that_exists_but_did_not_download_is_never_absence(self):
        art = {"name": ARTIFACT, "expired": False, "workflow_run": {"id": int(RUN)}}
        self.assertEqual(self.classify(200, {"total_count": 1, "artifacts": [art]})["state"], "PRESENT")
        expired = {**art, "expired": True}
        self.assertEqual(self.classify(200, {"total_count": 1, "artifacts": [expired]})["state"], "PRESENT")

    def test_access_network_and_malformed_listings_are_unproven(self):
        cases = [(401, {"message": "x"}), (403, {"message": "Resource not accessible by integration"}),
                 (404, {"message": "Not Found"}), (500, b"oops"), (None, None), (200, b"not json"),
                 (200, {"total_count": True, "artifacts": []}), (200, {"total_count": 0}),
                 (200, {"total_count": 0, "artifacts": [{"name": ARTIFACT}]}),
                 (200, {"total_count": 1, "artifacts": [{"name": "other", "workflow_run": {"id": int(RUN)}}]}),
                 (200, {"total_count": 1, "artifacts": [{"name": ARTIFACT, "workflow_run": {"id": int(OTHER_RUN)}}]}),
                 (200, [])]
        for status, body in cases:
            with self.subTest(status=status, body=body):
                self.assertEqual(self.classify(status, body)["state"], "UNPROVEN")

    def test_the_probe_lists_this_run_by_exact_name_and_maps_errors_to_unproven(self):
        seen = []

        def fetch(url, headers):
            seen.append((url, headers))
            return 200, canon({"total_count": 0, "artifacts": []})
        result = R().probe_artifact("owner/repo", RUN, ARTIFACT, "tok", fetch=fetch)
        self.assertEqual(result["state"], "VERIFIED_ABSENT")
        url, headers = seen[0]
        self.assertIn(f"/repos/owner/repo/actions/runs/{RUN}/artifacts?", url)
        self.assertIn(f"name={ARTIFACT}", url)
        self.assertEqual(headers["Authorization"], "Bearer tok")
        for exc in (OSError("reset"), TimeoutError("slow"), urllib.error.URLError("dns")):
            with self.subTest(exc=type(exc).__name__):
                self.assertEqual(R().probe_artifact("owner/repo", RUN, ARTIFACT, "tok",
                                                    fetch=mock.Mock(side_effect=exc))["state"], "UNPROVEN")
        self.assertEqual(R().probe_artifact("owner/repo", RUN, ARTIFACT, "", fetch=fetch)["state"], "UNPROVEN",
                         "no token: the listing is not attempted and absence is not proven")


class PrepareTests(Base):
    def test_runner_loss_before_a_possible_call_publishes_from_the_exact_freeze_without_inference(self):
        commit = self.repo.freeze()
        self.repo.later_main_change()
        record = self.prepare(commit)
        self.assertEqual(self.calls, [{"head": commit, "weekly_pointer": {"week": "2026-W50", "version": "at-freeze"}}],
                         "the existing builder runs once, at the freeze revision, never on LATEST from main")
        rt = self.repo.runtime
        self.assertEqual((rt / "api_status.txt").read_text().strip(), "artifact_lost")
        self.assertEqual((rt / "WEEKLY_EVIDENCE_FREEZE.json").read_bytes(), self.repo.freeze_raw)
        for absent in ("output/receipt.json", "output/output.json", "offer/OFFER_DECISION.json"):
            self.assertFalse((rt / absent).exists(), f"no fabricated {absent}")
        stored = json.loads((rt / "ARTIFACT_RECOVERY.json").read_text())
        self.assertEqual(stored, record)
        context = json.loads((rt / "context.json").read_text())
        self.assertEqual((record["contract"], record["run_id"], record["iso_year"], record["iso_week"]),
                         ("MASTER_MONDAY_ARTIFACT_RECOVERY_v1", RUN, 2026, 50))
        self.assertEqual((record["week_dir"], record["output_dir"], record["freeze_commit"]), (WEEK_DIR, OUT_DIR, commit))
        self.assertEqual(record["freeze_sha256"], self.repo.freeze_sha)
        self.assertEqual(record["freeze_file_sha256"], sha_bytes(self.repo.freeze_raw))
        self.assertEqual(record["context_hash"], context["context_hash"])
        self.assertEqual(record["context_builder"]["revision"], commit)
        self.assertEqual(record["main_at_prepare"], git(self.repo.root, "rev-parse", "main"))
        self.assertEqual(record["artifact_probe"]["state"], "VERIFIED_ABSENT")
        self.assertEqual(record["calibration_job_result"], "failure")
        self.assertEqual(record["analysis_status"], "UNAVAILABLE_ARTIFACT_LOST")
        self.assertEqual(record["write_ahead_marker"], {"present": False, "path": MARKER, "sha256": None})
        usage = record["prior_usage"]
        self.assertEqual(usage["status"], "UNKNOWN_UNRECONCILED")
        self.assertIsNone(usage["estimated_cost_usd"], "never a zero settlement")
        self.assertEqual((record["inference_calls_by_recovery"], record["release_marker_called"]), (0, False))
        self.assertEqual(record["record_sha256"], sha_bytes(canon({k: v for k, v in record.items() if k != "record_sha256"})))

    def test_runner_loss_after_a_possible_call_keeps_the_marker_byte_for_byte_and_its_held_exposure(self):
        commit = self.repo.freeze()
        raw = self.repo.marker()
        record = self.prepare(commit)
        self.assertEqual(record["write_ahead_marker"], {"present": True, "path": MARKER, "sha256": sha_bytes(raw),
                                                        "run_id": RUN})
        self.assertEqual(record["prior_usage"]["status"], "UNKNOWN_UNRECONCILED")
        self.assertEqual(record["prior_usage"]["held_by"], MARKER)
        self.assertIsNone(record["prior_usage"]["estimated_cost_usd"])
        self.assertEqual((self.repo.root / MARKER).read_bytes(), raw, "prepare never touches the marker")

    def test_only_a_verified_absence_resumes(self):
        commit = self.repo.freeze()
        for probe in ({"state": "PRESENT", "reason": "ARTIFACT_PRESENT"},
                      {"state": "UNPROVEN", "reason": "HTTP_403"}, {"state": "UNPROVEN", "reason": "NETWORK"}, {}):
            with self.subTest(probe=probe):
                self.refused("ARTIFACT_NOT_PROVEN_ABSENT", self.prepare, commit, probe=probe)
        self.assertEqual(self.calls, [], "no context is built without a verified absence")

    def test_a_cancelled_or_skipped_calibration_job_is_not_a_lost_artifact(self):
        commit = self.repo.freeze()
        for result in ("cancelled", "skipped", ""):
            with self.subTest(result=result):
                self.refused("CALIBRATION_JOB", self.prepare, commit, result=result)
        self.assertEqual(self.prepare(commit, result="success")["calibration_job_result"], "success")

    def test_files_from_a_partial_download_contradict_absence(self):
        commit = self.repo.freeze()
        (self.repo.runtime / "output").mkdir(parents=True)
        (self.repo.runtime / "output/receipt.json").write_text("{}")
        self.refused("PARTIAL_ARTIFACT_ON_DISK", self.prepare, commit)

    def test_wrong_freeze_is_refused(self):
        with self.subTest("freeze commit of another run"):
            commit = self.repo.freeze(run_id=OTHER_RUN)
            self.refused("FREEZE_COMMIT_NOT_BOUND_TO_RUN", self.prepare, commit)

    def test_a_freeze_whose_content_does_not_match_its_digest_is_refused(self):
        commit = self.repo.freeze(tamper=True)
        self.refused("FREEZE_DIGEST_MISMATCH", self.prepare, commit)

    def test_a_freeze_for_another_week_than_its_directory_is_refused(self):
        commit = self.repo.freeze(iso_week=49)
        self.refused("FREEZE_WEEK_MISMATCH", self.prepare, commit)

    def test_a_preflight_that_does_not_match_the_freeze_is_refused(self):
        commit = self.repo.freeze(preflight_tamper=True)
        self.refused("PREFLIGHT_DIGEST_MISMATCH", self.prepare, commit)

    def test_a_freeze_pointer_naming_another_freeze_is_refused(self):
        commit = self.repo.freeze(pointer_sha="9" * 64)
        self.refused("FREEZE_POINTER_MISMATCH", self.prepare, commit)

    def test_a_freeze_changed_on_main_after_the_freeze_commit_is_refused(self):
        commit = self.repo.freeze()
        self.repo.write(WEEK_DIR + "/WEEKLY_EVIDENCE_FREEZE.json", b'{"changed":true}\n')
        self.repo.commit("freeze: deterministic weekly evidence 9999")
        self.refused("FREEZE_CHANGED_ON_MAIN", self.prepare, commit)

    def test_a_freeze_commit_that_is_not_on_main_is_refused(self):
        commit = self.repo.freeze()
        git(self.repo.root, "checkout", "-q", "-b", "side", "HEAD~1")
        self.repo.write("side-only.txt", b"never merged into main\n")
        side = self.repo.freeze()
        git(self.repo.root, "checkout", "-q", "main")
        self.refused("FREEZE_COMMIT_NOT_ON_MAIN", self.prepare, side)
        self.assertTrue(self.prepare(commit))

    def test_a_marker_of_another_run_or_another_freeze_is_refused(self):
        commit = self.repo.freeze()
        self.repo.marker(run_id=OTHER_RUN)
        self.refused("FOREIGN_MARKER", self.prepare, commit)
        self.repo.marker(freeze_sha="8" * 64)
        self.refused("FOREIGN_MARKER", self.prepare, commit)
        self.repo.write(MARKER, b"{not json")
        self.repo.commit("cost: corrupt")
        self.refused("MARKER_UNREADABLE", self.prepare, commit)

    def test_a_week_already_published_is_never_published_again(self):
        commit = self.repo.freeze()
        self.repo.write(OUT_DIR + "/MASTER_MONDAY_DELIVERY_POINTER.json", canon({"iso_year": 2026, "iso_week": 50}))
        self.repo.commit(f"ai: publish weekly calibration {RUN}")
        self.refused("WEEK_ALREADY_PUBLISHED", self.prepare, commit)

    def test_a_newer_publication_is_never_overwritten(self):
        commit = self.repo.freeze()
        self.repo.write(LATEST_DELIVERY, canon({"iso_year": 2026, "iso_week": 51}))
        self.repo.commit("ai: publish weekly calibration 5000")
        self.refused("NEWER_PUBLICATION_ON_MAIN", self.prepare, commit)

    def test_a_context_that_does_not_bind_the_freeze_is_refused(self):
        commit = self.repo.freeze()

        def wrong(worktree, week_dir, output):
            context = {"contract": "WEEKLY_API_CALIBRATION_CONTEXT_v6", "authority": "SHADOW_ONLY",
                       "iso_year": 2026, "iso_week": 50, "freeze_sha256": "7" * 64}
            context["context_hash"] = sha_bytes(canon(context))
            output.write_bytes(canon(context))
        self.refused("CONTEXT_DOES_NOT_BIND_FREEZE", self.prepare, commit, builder=wrong)

    def test_in_place_builds_at_the_calibration_jobs_own_path_and_restores_main(self):
        # The builder embeds the absolute checkout path in forecast_path, so only the workspace itself (the path the
        # calibration job used) reproduces the lost context byte for byte. Main is restored afterwards.
        commit = self.repo.freeze()
        self.repo.later_main_change()
        main_sha = git(self.repo.root, "rev-parse", "HEAD")
        seen = []

        def build(worktree, week_dir, output):
            seen.append((worktree.resolve(), git(worktree, "rev-parse", "HEAD")))
            fake_builder(self.calls)(worktree, week_dir, output)
        record = R().prepare(self.repo.root, ref="main", run_id=RUN, week_dir=WEEK_DIR, freeze_commit=commit,
                             calibration_result="failure", probe=absent_probe(), output_dir=self.repo.runtime,
                             build_context=build, in_place=True)
        self.assertEqual(seen, [(self.repo.root.resolve(), commit)])
        self.assertEqual(record["context_builder"]["checkout"], "IN_PLACE_WORKSPACE")
        self.assertEqual((git(self.repo.root, "rev-parse", "HEAD"), git(self.repo.root, "symbolic-ref", "--short", "HEAD")),
                         (main_sha, "main"), "the job's main checkout is restored")
        self.assertEqual(self.calls[0]["weekly_pointer"]["version"], "at-freeze")

    def test_in_place_refuses_a_dirty_tracked_tree_and_restores_main_when_the_builder_fails(self):
        commit = self.repo.freeze()
        main_sha = git(self.repo.root, "rev-parse", "HEAD")
        self.repo.write("README.md", b"uncommitted\n")
        with self.assertRaisesRegex(ValueError, "WORKSPACE_NOT_CLEAN"):
            R().prepare(self.repo.root, ref="main", run_id=RUN, week_dir=WEEK_DIR, freeze_commit=commit,
                        calibration_result="failure", probe=absent_probe(), output_dir=self.repo.runtime,
                        build_context=fake_builder(self.calls), in_place=True)
        git(self.repo.root, "checkout", "-q", "--", "README.md")

        def broken(worktree, week_dir, output):
            raise subprocess.CalledProcessError(1, "builder")
        with self.assertRaisesRegex(ValueError, "CONTEXT_BUILDER_FAILED"):
            R().prepare(self.repo.root, ref="main", run_id=RUN, week_dir=WEEK_DIR, freeze_commit=commit,
                        calibration_result="failure", probe=absent_probe(), output_dir=self.repo.runtime,
                        build_context=broken, in_place=True)
        self.assertEqual((git(self.repo.root, "rev-parse", "HEAD"), git(self.repo.root, "symbolic-ref", "--short", "HEAD")),
                         (main_sha, "main"))
        self.assertFalse((self.repo.runtime / "ARTIFACT_RECOVERY.json").exists())

    def test_the_default_builder_is_the_existing_script_with_the_calibration_jobs_arguments(self):
        source = (ROOT / "scripts/master_monday/weekly_artifact_recovery_v1.py").read_text()
        workflow = WORKFLOW.read_text()
        self.assertIn("scripts/api_agent/build_weekly_calibration_context.py", source)
        for arg in ("--weekly-pointer", "03_DAILY_CAPTURE_LOGS/weekly/LATEST_WEEKLY_CALIBRATION.json",
                    "--daily-output-root", "research/api_agent/outputs/daily", "--freeze-file",
                    "--legacy-root", "04_MARKET_LEARNING/legacy_framework_knowledge_bootstrap_v1",
                    "--experiment-registry", "research/experiment_lifecycle/LATEST_EXPERIMENT_REGISTRY.json",
                    "--experiment-outcome-root", "research/framework_memory/outcome_memory"):
            self.assertIn(arg, source)
            self.assertIn(arg, workflow)


class PublisherTests(Base):
    def pub(self):
        return importlib.import_module("scripts.master_monday.publish_master_monday_outputs")

    def test_the_publisher_marks_the_analysis_unavailable_and_prior_usage_unknown(self):
        commit = self.repo.freeze()
        self.repo.marker()
        record = self.prepare(commit)
        pub = self.pub()
        freeze = json.loads(self.repo.freeze_raw)
        context = json.loads((self.repo.runtime / "context.json").read_text())
        path = self.repo.runtime / "ARTIFACT_RECOVERY.json"
        self.assertEqual(pub.artifact_recovery_record(path, freeze, context, "artifact_lost", {}, {}), record)
        self.assertEqual(pub.status_steps(freeze, "artifact_lost", {}),
                         {"freeze": "FROZEN", "report": "PUBLISHED_DETERMINISTIC",
                          "calibration": "AI_ANALYSIS_UNAVAILABLE_ARTIFACT_LOST"})
        self.assertEqual(pub.analytical_translation(context, freeze, {}, {}, "artifact_lost")["reason"], "ARTIFACT_LOST")
        source = (ROOT / "scripts/master_monday/publish_master_monday_outputs.py").read_text()
        self.assertIn("'UNAVAILABLE_ARTIFACT_LOST' if a.api_status=='artifact_lost'", source)
        self.assertIn("'READY_WITHOUT_AI_ANALYSIS' if a.api_status=='artifact_lost'", source)
        self.assertIn("machine['artifact_recovery']=recovery", source)

    def test_the_publisher_refuses_a_recovery_that_is_not_bound_or_comes_with_a_receipt(self):
        commit = self.repo.freeze()
        self.prepare(commit)
        pub = self.pub()
        freeze = json.loads(self.repo.freeze_raw)
        context = json.loads((self.repo.runtime / "context.json").read_text())
        path = self.repo.runtime / "ARTIFACT_RECOVERY.json"
        cases = {
            "status without record": (None, "artifact_lost", {}, {}),
            "record without status": (path, "failure", {}, {}),
            "receipt alongside": (path, "artifact_lost", {"contract": "API_AGENT_RECEIPT_v3"}, {}),
            "output alongside": (path, "artifact_lost", {}, {"status": "PASS"}),
        }
        for name, (p, status, receipt, api) in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, "ARTIFACT_RECOVERY"):
                    pub.artifact_recovery_record(p, freeze, context, status, receipt, api)
        for field, value in (("freeze_sha256", "1" * 64), ("context_hash", "2" * 64), ("iso_week", 49)):
            with self.subTest(field=field):
                stored = json.loads(path.read_text())
                stored[field] = value
                stored["record_sha256"] = sha_bytes(canon({k: v for k, v in stored.items() if k != "record_sha256"}))
                bad = self.tmp / f"bad-{field}.json"
                bad.write_bytes(canon(stored))
                with self.assertRaisesRegex(ValueError, "ARTIFACT_RECOVERY"):
                    pub.artifact_recovery_record(bad, freeze, context, "artifact_lost", {}, {})
        tampered = json.loads(path.read_text())
        tampered["prior_usage"]["estimated_cost_usd"] = 0.0
        bad = self.tmp / "zero.json"
        bad.write_bytes(canon(tampered))
        with self.assertRaisesRegex(ValueError, "ARTIFACT_RECOVERY"):
            pub.artifact_recovery_record(bad, freeze, context, "artifact_lost", {}, {})

    def test_the_normal_path_is_unchanged_when_the_artifact_exists(self):
        pub = self.pub()
        freeze = {"freeze_sha256": "ab" * 32}
        self.assertIsNone(pub.artifact_recovery_record(None, freeze, {}, "success", {}, {}))
        self.assertIsNone(pub.artifact_recovery_record(None, freeze, {}, "failure", {}, {}))
        self.assertIsNone(pub.artifact_recovery_record(None, freeze, {}, "no_inference", {}, {}))
        self.assertEqual(pub.status_steps(freeze, "success", {})["calibration"], "AI_ANALYSIS_DELIVERED")
        self.assertEqual(pub.status_steps(freeze, "failure", {})["calibration"], "AI_ANALYSIS_UNAVAILABLE_API_FAILURE")
        self.assertEqual(pub.analytical_translation({}, freeze, {}, {}, "failure")["reason"], "API_FAILED")

    def test_budget_accounting_adds_no_zero_receipt_and_the_marker_keeps_holding(self):
        evidence_io = importlib.import_module("lib.evidence_io")
        package = {"contract": "MASTER_MONDAY_MACHINE_PACKAGE_v1", "api_status": "artifact_lost", "api_receipt": {}}
        self.assertIs(evidence_io.budget_receipt(package), package, "no priced receipt is derived from the package")
        self.assertNotIn("estimated_cost_usd", package)
        commit = self.repo.freeze()
        raw = self.repo.marker()
        self.prepare(commit)
        held = json.loads(raw)
        self.assertEqual(evidence_io.held_usage_exposure(held), (True, 2.5, None))


class RecheckTests(Base):
    """Fresh main is re-read before the rebase and again after it, right before the push."""

    def published(self, run_id: str = RUN, *, touch_marker: bool = False, extra: str | None = None) -> None:
        record = json.loads((self.repo.runtime / "ARTIFACT_RECOVERY.json").read_text())
        machine = {"contract": "MASTER_MONDAY_MACHINE_PACKAGE_v1", "api_status": "artifact_lost", "api_receipt": {},
                   "artifact_recovery": record}
        self.repo.write(OUT_DIR + "/MASTER_MONDAY_MACHINE_PACKAGE.json", canon(machine))
        pointer = canon({"iso_year": 2026, "iso_week": 50})
        self.repo.write(OUT_DIR + "/MASTER_MONDAY_DELIVERY_POINTER.json", pointer)
        self.repo.write(LATEST_DELIVERY, pointer)
        if touch_marker:
            (self.repo.root / MARKER).unlink()
        if extra:
            self.repo.write(extra, b"x\n")
        self.repo.commit(f"ai: publish weekly calibration {run_id}")

    def setup_publish(self, *, marker: bool = True) -> dict:
        commit = self.repo.freeze()
        if marker:
            self.repo.marker()
        record = self.prepare(commit)
        git(self.repo.root, "checkout", "-q", "-b", "publish")
        return record

    def recheck(self, record, phase, ref="main"):
        return R().recheck(self.repo.root, record, ref=ref, phase=phase)

    def test_unchanged_or_unrelated_main_passes_before_and_after_the_rebase(self):
        record = self.setup_publish()
        self.recheck(record, "fresh-main")
        self.published()
        self.recheck(record, "pre-push")
        git(self.repo.root, "checkout", "-q", "main")
        self.repo.later_main_change()
        git(self.repo.root, "checkout", "-q", "publish")
        self.recheck(record, "fresh-main")
        git(self.repo.root, "rebase", "-q", "main")
        self.recheck(record, "pre-push")

    def test_main_that_moved_under_the_recovery_refuses(self):
        cases = {
            "freeze changed": (WEEK_DIR + "/WEEKLY_EVIDENCE_FREEZE.json", b'{"other":1}\n', "FREEZE_CHANGED_ON_MAIN"),
            "week published by another run": (OUT_DIR + "/MASTER_MONDAY_DELIVERY_POINTER.json",
                                              canon({"iso_year": 2026, "iso_week": 50}), "WEEK_ALREADY_PUBLISHED"),
            "newer publication": (LATEST_DELIVERY, canon({"iso_year": 2026, "iso_week": 51}),
                                  "NEWER_PUBLICATION_ON_MAIN"),
            "marker changed": (MARKER, b'{"changed":1}\n', "MARKER_CHANGED_ON_MAIN"),
            "freeze pointer moved": (FREEZE_POINTER, canon({"iso_year": 2026, "iso_week": 51, "freeze_sha256": "1" * 64,
                                                           "week_dir": "x"}), "FREEZE_POINTER_MISMATCH"),
        }
        for name, (rel, raw, code) in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.tmp / "repo")
                shutil.rmtree(self.tmp / "runtime", True)
                self.repo = Repo(self.tmp)
                record = self.setup_publish()
                git(self.repo.root, "checkout", "-q", "main")
                self.repo.write(rel, raw)
                self.repo.commit("moved")
                with self.assertRaisesRegex(ValueError, code):
                    self.recheck(record, "fresh-main")

    def test_a_marker_that_appears_or_disappears_after_prepare_refuses(self):
        record = self.setup_publish(marker=False)
        git(self.repo.root, "checkout", "-q", "main")
        self.repo.marker()
        with self.assertRaisesRegex(ValueError, "MARKER_CHANGED_ON_MAIN"):
            self.recheck(record, "fresh-main")
        shutil.rmtree(self.tmp / "repo")
        shutil.rmtree(self.tmp / "runtime", True)
        self.repo = Repo(self.tmp)
        record = self.setup_publish(marker=True)
        git(self.repo.root, "checkout", "-q", "main")
        (self.repo.root / MARKER).unlink()
        self.repo.commit("marker removed elsewhere")
        with self.assertRaisesRegex(ValueError, "MARKER_CHANGED_ON_MAIN"):
            self.recheck(record, "fresh-main")

    def test_the_publication_commit_never_releases_the_marker_or_writes_elsewhere(self):
        record = self.setup_publish()
        self.published(touch_marker=True)
        with self.assertRaisesRegex(ValueError, "MARKER_CHANGED_IN_PUBLICATION"):
            self.recheck(record, "pre-push")
        git(self.repo.root, "reset", "-q", "--hard", "main")
        self.published(extra="research/api_agent/outputs/weekly/2026/W49/MASTER_MONDAY_REPORT.md")
        with self.assertRaisesRegex(ValueError, "PUBLICATION_TOUCHES_UNEXPECTED_PATH"):
            self.recheck(record, "pre-push")

    def test_the_publication_commit_is_this_runs_single_commit_on_top_of_fresh_main(self):
        record = self.setup_publish()
        self.published(run_id=OTHER_RUN)
        with self.assertRaisesRegex(ValueError, "PUBLICATION_COMMIT_NOT_THIS_RUN"):
            self.recheck(record, "pre-push")
        git(self.repo.root, "reset", "-q", "--hard", "main")
        self.published()
        self.repo.write("README.md", b"second commit\n")
        self.repo.commit("extra")
        with self.assertRaisesRegex(ValueError, "PUBLICATION_NOT_ON_FRESH_MAIN"):
            self.recheck(record, "pre-push")

    def test_a_tampered_record_or_a_package_bound_to_another_record_refuses(self):
        record = self.setup_publish()
        self.published()
        with self.assertRaisesRegex(ValueError, "RECORD_DIGEST_MISMATCH"):
            self.recheck({**record, "freeze_commit": "0" * 40}, "pre-push")
        machine_path = self.repo.root / OUT_DIR / "MASTER_MONDAY_MACHINE_PACKAGE.json"
        machine = json.loads(machine_path.read_text())
        machine["artifact_recovery"] = {**machine["artifact_recovery"], "record_sha256": "3" * 64}
        machine_path.write_bytes(canon(machine))
        self.repo.commit("ai: publish weekly calibration " + RUN)
        git(self.repo.root, "reset", "-q", "--soft", "HEAD~2")
        self.repo.commit(f"ai: publish weekly calibration {RUN}")
        with self.assertRaisesRegex(ValueError, "PACKAGE_NOT_BOUND_TO_RECORD"):
            self.recheck(record, "pre-push")

    def test_after_the_push_main_holds_this_publication_and_the_unchanged_marker(self):
        record = self.setup_publish()
        raw = (self.repo.root / MARKER).read_bytes()
        self.published()
        git(self.repo.root, "checkout", "-q", "main")
        git(self.repo.root, "merge", "-q", "--ff-only", "publish")
        self.recheck(record, "after-push")
        self.assertEqual((self.repo.root / MARKER).read_bytes(), raw)
        with self.assertRaisesRegex(ValueError, "WEEK_ALREADY_PUBLISHED"):
            self.recheck(record, "fresh-main")

    def test_a_duplicate_recovery_for_the_same_week_is_refused(self):
        record = self.setup_publish()
        self.published()
        git(self.repo.root, "checkout", "-q", "main")
        git(self.repo.root, "merge", "-q", "--ff-only", "publish")
        shutil.rmtree(self.repo.runtime)
        self.refused("WEEK_ALREADY_PUBLISHED", self.prepare, record["freeze_commit"])


class RecoveryFrozenInputsTests(Base):
    """Archive #2492/7786582610 fix 2 (review #212/7786119141 finding 2): a recovered report is built only from inputs
    bound to the frozen week. The mutable LATEST learning packet and shadow-admission decision are explicitly omitted,
    so two recoveries of the same freeze give identical substantive content however those files change after it.
    Current-time readback (creation time, C5 readback, consumer receipt) stays separate and labelled.

    The two consumer-receipt commands are mocked here, so these tests prove parity of the substantive projections and
    of the report outside its one operational receipt line; they do not claim byte parity of a published report."""

    LEARNING = "research/framework_learning/LATEST_MASTER_MONDAY_LEARNING_PACKET.json"
    SHADOW = "research/api_agent/outputs/shadow_admission/LATEST_SHADOW_ADMISSION_DECISION.json"
    SUBSTANTIVE = ("MASTER_MONDAY_CALIBRATION_SCORECARD.json", "MASTER_MONDAY_OPERATIONAL_TRANSLATION.json",
                   "MASTER_MONDAY_SHADOW_ADMISSION.json", "MASTER_MONDAY_LEARNING_DECISION_IMPACT.json")
    READBACK = ("created_at_utc", "c5_context", "consumer_receipt", "package_sha256")
    RECEIPT_LINE = "Consumer receipt: **"  # the report's one operational line; it reads the consumer receipt
    POINTER_READBACK = ("consumer_receipt_status", "consumer_receipt_state", "machine_package_sha256",
                        "machine_package_path", "report_path")

    def setUp(self):
        super().setUp()
        self.cwd = self.tmp / "publisher-cwd"
        self.cwd.mkdir()
        self.latest(version="at-freeze", status="NOT_YET_DECIDED")

    def latest(self, version: str, status: str) -> None:
        for rel, value in ((self.LEARNING, {"contract": "MASTER_MONDAY_LEARNING_PACKET_v1", "generated_at_utc": "2026-12-01T00:00:00Z",
                                            "contradictions": [f"post-freeze {version}"], "strengthened": [version]}),
                           (self.SHADOW, {"contract": "SHADOW_ADMISSION_AI_DECISION_v1", "overall_status": status,
                                         "candidate_decisions": [{"id": version}], "master_monday_summary": version})):
            path = self.cwd / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(canon(value))

    def publish(self, out: Path, *argv: str, receipt_status: str | None = None) -> dict:
        """Run the publisher with its two consumer-receipt commands mocked. With receipt_status, the mocked receipt
        command writes a consumer receipt of that status into the machine package, as the real one does."""
        pub = importlib.import_module("scripts.master_monday.publish_master_monday_outputs")
        week = self.repo.root / WEEK_DIR
        args = ["publish", "--freeze", str(week / "WEEKLY_EVIDENCE_FREEZE.json"),
                "--preflight", str(week / "MASTER_MONDAY_GAP_FILL_PACKAGE.json"),
                "--context", str(self.repo.runtime / "context.json"), "--output-dir", str(out), *argv]

        def run_local(cmd, **kw):
            if receipt_status is not None and "scripts/orchestration/consumer_receipt.py" in cmd:
                target = Path(cmd[cmd.index("--target") + 1])
                machine = json.loads(target.read_text())
                machine["consumer_receipt"] = {"status": receipt_status, "consumption_state":
                                               "VERIFIED" if receipt_status == "PASS" else "DEGRADED"}
                target.write_bytes(canon(machine))
            return subprocess.CompletedProcess(cmd, 0)

        home = Path.cwd()
        with mock.patch.object(sys, "argv", args), mock.patch.object(pub.subprocess, "run", side_effect=run_local) as run:
            os.chdir(self.cwd)  # the publisher reads its LATEST files relative to the working directory, as in Actions
            try:
                pub.main()
            finally:
                os.chdir(home)
        # Only the two existing local consumer-receipt scripts run; no model call and no further publication.
        self.assertEqual([c.args[0][1] for c in run.call_args_list],
                         ["scripts/orchestration/build_framework_handoff_manifest.py",
                          "scripts/orchestration/consumer_receipt.py"])
        return json.loads((out / "MASTER_MONDAY_MACHINE_PACKAGE.json").read_text())

    def report_parts(self, out: Path) -> tuple[list[str], list[str]]:
        """The report split into its substantive lines and its operational consumer-receipt line."""
        lines = (out / "MASTER_MONDAY_REPORT.md").read_text().splitlines()
        receipt = [line for line in lines if line.startswith(self.RECEIPT_LINE)]
        self.assertEqual(len(receipt), 1)
        return [line for line in lines if not line.startswith(self.RECEIPT_LINE)], receipt

    def recover(self):
        commit = self.repo.freeze()
        self.repo.marker()
        self.prepare(commit)
        return ("--api-status", "artifact_lost", "--artifact-recovery", str(self.repo.runtime / "ARTIFACT_RECOVERY.json"))

    def test_two_recoveries_of_one_freeze_are_identical_after_post_freeze_latest_drift(self):
        argv = self.recover()
        first = self.publish(self.tmp / "out-1", *argv)
        self.latest(version="after-freeze", status="ADMITTED_AFTER_FREEZE")
        second = self.publish(self.tmp / "out-2", *argv)
        for name in self.SUBSTANTIVE:
            with self.subTest(name):
                self.assertEqual((self.tmp / "out-1" / name).read_bytes(), (self.tmp / "out-2" / name).read_bytes())
        self.assertEqual(self.report_parts(self.tmp / "out-1")[0], self.report_parts(self.tmp / "out-2")[0])
        strip = lambda m: {k: v for k, v in m.items() if k not in self.READBACK}
        self.assertEqual(strip(first), strip(second))
        self.assertEqual(first["shadow_admission"]["decision"]["overall_status"], "OMITTED_UNBOUND_TO_FREEZE_IN_RECOVERY")
        self.assertEqual(first["learning_decision_impact"]["assessment_status"], "OMITTED_UNBOUND_TO_FREEZE_IN_RECOVERY")
        self.assertIs(first["learning_decision_impact"]["learning_input_present"], False)
        self.assertNotIn("post-freeze", json.dumps(strip(first)))
        self.assertEqual(sorted(first["readback_not_bound_to_freeze"]), sorted(self.READBACK))
        self.assertEqual(first["analysis"], {"status": "UNAVAILABLE_ARTIFACT_LOST"})
        self.assertEqual(first["api_receipt"], {})

    def test_a_pass_or_partial_consumer_receipt_changes_only_the_separated_receipt_readback(self):
        """Archive #2492/7817284842 (2): the receipt can turn the human report from PASS to PARTIAL; the substantive
        projections, the report outside its receipt line and the freeze identity stay the same, with no model call."""
        argv = self.recover()
        freeze = json.loads((self.repo.root / WEEK_DIR / "WEEKLY_EVIDENCE_FREEZE.json").read_text())
        runs = {}
        for status in ("PASS", "PARTIAL"):
            out = self.tmp / f"out-{status}"
            machine = self.publish(out, *argv, receipt_status=status)
            pointer = json.loads((out / "MASTER_MONDAY_DELIVERY_POINTER.json").read_text())
            body, receipt = self.report_parts(out)
            runs[status] = (out, machine, pointer, body, receipt)
            with self.subTest(status):
                self.assertEqual(machine["consumer_receipt"]["status"], status)
                self.assertEqual(receipt, [f"{self.RECEIPT_LINE}{status}**"])
                self.assertEqual((pointer["consumer_receipt_status"], pointer["status"]), (status, "DEGRADED"))
                self.assertEqual((machine["freeze_sha256"], pointer["freeze_sha256"]),
                                 (freeze["freeze_sha256"], freeze["freeze_sha256"]))
                self.assertEqual((machine["api_receipt"], machine["analysis"]), ({}, {"status": "UNAVAILABLE_ARTIFACT_LOST"}))
                self.assertEqual(sorted(machine["readback_not_bound_to_freeze"]), sorted(self.READBACK))
        (out_a, m_a, p_a, body_a, rc_a), (out_b, m_b, p_b, body_b, rc_b) = runs["PASS"], runs["PARTIAL"]
        self.assertNotEqual(rc_a, rc_b)  # the operational line does vary ...
        self.assertEqual(body_a, body_b)  # ... and nothing else in the report does
        for name in self.SUBSTANTIVE:
            with self.subTest(name):
                self.assertEqual((out_a / name).read_bytes(), (out_b / name).read_bytes())
        strip = lambda m: {k: v for k, v in m.items() if k not in self.READBACK}
        self.assertEqual(strip(m_a), strip(m_b))
        keep = lambda p: {k: v for k, v in p.items() if k not in self.POINTER_READBACK}
        self.assertEqual(keep(p_a), keep(p_b))

    def test_the_normal_path_still_reports_the_current_learning_and_shadow_decision(self):
        argv = self.recover()
        del argv  # a normal publication: the artifact exists (here an API failure), no recovery record
        machine = self.publish(self.tmp / "out-normal", "--api-status", "failure")
        self.assertEqual(machine["shadow_admission"]["decision"]["overall_status"], "NOT_YET_DECIDED")
        self.assertIs(machine["learning_decision_impact"]["learning_input_present"], True)
        self.assertNotIn("readback_not_bound_to_freeze", machine)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        text = WORKFLOW.read_text()
        self.publish = text.split("\n  publish:\n", 1)[1]
        self.steps = {}
        for block in self.publish.split("\n      - ")[1:]:
            first = block.splitlines()[0]
            self.steps[first] = block

    def step(self, prefix: str) -> str:
        found = [body for head, body in self.steps.items() if head.startswith(prefix)]
        self.assertEqual(len(found), 1, prefix)
        return found[0]

    def test_the_download_failure_is_observed_not_fatal_and_only_then_recovery_runs(self):
        download = self.step("uses: actions/download-artifact@v4")
        self.assertIn("id: download", download)
        self.assertIn("continue-on-error: true", download)
        recover = self.step("name: Recover a lost calibration artifact from the verified freeze")
        self.assertIn("id: recover", recover)
        self.assertIn("if: steps.download.outcome == 'failure'", recover)
        for token in ("weekly_artifact_recovery_v1.py prepare", '--run-id "$GITHUB_RUN_ID"', '--week-dir "$WEEK_DIR"',
                      '--freeze-commit "$FREEZE_COMMIT"', '--calibration-result "$CALIBRATION_RESULT"',
                      "needs.freeze.outputs.freeze_commit", "needs.calibration.result", "git fetch origin main",
                      "--ref origin/main", "--build-in-place"):
            self.assertIn(token, recover)

    def test_the_normal_path_is_unchanged_and_runs_only_with_the_artifact(self):
        normal = self.step("name: Publish analysis, translation and API-failure-safe delivery")
        self.assertIn("if: steps.download.outcome == 'success'", normal)
        self.assertIn("release-marker", normal)
        self.assertIn("--inference-decision runtime/weekly-calibration/offer/OFFER_DECISION.json", normal)
        commit = self.step("name: Commit publication")
        self.assertIn("if: steps.download.outcome == 'success'", commit)
        self.assertIn("if git pull --rebase origin main && git push origin HEAD:main; then pushed=true; break; fi", commit)
        guard = self.step("name: One publication per week and per run")
        self.assertNotIn("if:", guard.split("run:")[0], "the publication guard runs on both paths")

    def test_the_recovery_publication_makes_no_call_and_never_releases_the_marker(self):
        publish = self.step("name: Publish the deterministic report from the recovered freeze")
        self.assertIn("if: steps.recover.outcome == 'success'", publish)
        self.assertIn("--api-status artifact_lost", publish)
        self.assertIn("--artifact-recovery runtime/weekly-calibration/ARTIFACT_RECOVERY.json", publish)
        for forbidden in ("release-marker", "api_gateway", "weekly_offer_selector", "OPENAI", "--api-receipt",
                          "--api-output", "--inference-decision"):
            self.assertNotIn(forbidden, publish)
        self.assertIn("marker_release=NOT_CALLED_ARTIFACT_RECOVERY", publish)

    def test_the_recovery_commit_rechecks_fresh_main_before_and_after_the_rebase(self):
        commit = self.step("name: Commit the recovered publication")
        self.assertIn("if: steps.recover.outcome == 'success'", commit)
        body = commit.split("run: |", 1)[1]
        order = [body.index(token) for token in (
            "git fetch origin main", "recheck --record \"$RECORD\" --ref origin/main --phase fresh-main",
            "git rebase origin/main", "recheck --record \"$RECORD\" --ref origin/main --phase pre-push",
            "git push origin HEAD:main", "recheck --record \"$RECORD\" --ref origin/main --phase after-push")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("--force", body)
        self.assertNotIn("release-marker", body)

    def test_the_publish_job_adds_only_a_read_scope_to_list_this_runs_artifacts(self):
        header = self.publish.split("    steps:", 1)[0]
        self.assertIn("    permissions:\n      contents: write\n      actions: read\n", header)

    def test_losing_the_freeze_job_itself_is_outside_this_recovery(self):
        # Documented limitation: a freeze job lost after its commit has no needs.freeze.result == 'success' and no
        # freeze_commit output, so this path never starts; that needs a separate resume route.
        self.assertIn("needs.freeze.result == 'success'", self.publish.splitlines()[1])


if __name__ == "__main__":
    unittest.main()
