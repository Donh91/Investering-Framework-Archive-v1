#!/usr/bin/env python3
"""Recover the deterministic Master Monday publication when the calibration job lost its artifact.

Scope: the freeze job succeeded and its freeze is committed on main, but the publish job cannot download this run's
`weekly-calibration-<run_id>` artifact. Resume only on a VERIFIED absence: a successful listing of this exact run that
returns zero artifacts of that name. An access, network or listing error, or an artifact that exists but did not
download (corrupt, expired, partial), is never proof of absence and stops the job as before.

prepare  binds run id, ISO week, the run's own freeze commit and every hash; re-reads freeze, freeze pointer,
         preflight, week publication and write-ahead marker on fresh main; rebuilds the context with the existing
         builder in a detached worktree at the freeze commit (never LATEST from main); writes context, freeze,
         preflight, api_status `artifact_lost` and ARTIFACT_RECOVERY.json. No AI call, no receipt, no zero settlement:
         analysis UNAVAILABLE_ARTIFACT_LOST, prior usage UNKNOWN_UNRECONCILED, an existing marker kept byte for byte.
recheck  fresh-main (before the rebase), pre-push (after the rebase, right before the push) and after-push phases.
         Publishes at most once and never over a newer publication.
Not covered: losing the freeze job itself after its commit (no successful freeze result, no freeze_commit output).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

CONTRACT = "MASTER_MONDAY_ARTIFACT_RECOVERY_v1"
ARTIFACT_PREFIX = "weekly-calibration-"
WEEK_DIR = re.compile(r"^research/master_monday_preflight/frozen/([0-9]{4})/W([0-9]{2})$")
OUTPUT_ROOT = "research/api_agent/outputs/weekly"
FREEZE_NAME = "WEEKLY_EVIDENCE_FREEZE.json"
PREFLIGHT_NAME = "MASTER_MONDAY_GAP_FILL_PACKAGE.json"
FREEZE_POINTER = "research/master_monday_preflight/LATEST_MASTER_MONDAY_FREEZE_POINTER.json"
LATEST_DELIVERY = OUTPUT_ROOT + "/LATEST_MASTER_MONDAY_DELIVERY_POINTER.json"
POINTER_NAME = "MASTER_MONDAY_DELIVERY_POINTER.json"
MACHINE_NAME = "MASTER_MONDAY_MACHINE_PACKAGE.json"
MARKER_NAME = "INFERENCE_WRITE_AHEAD_RECEIPT.json"
BUILDER = "scripts/api_agent/build_weekly_calibration_context.py"
RESUMABLE_CALIBRATION_RESULTS = {"failure", "success"}  # runner loss is a failure; cancelled or skipped is not a loss
PHASES = ("fresh-main", "pre-push", "after-push")


class RecoveryRefused(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"RECOVERY_REFUSED_{code}" + (f": {detail}" if detail else ""))


def canon(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _strict_json(raw: bytes) -> Any:
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError("DUPLICATE_KEY")
            out[key] = value
        return out
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("NON_FINITE")))


# --- Artifact absence -----------------------------------------------------------------------------------------------

def classify_listing(status: int | None, body: bytes | None, run_id: str, name: str) -> dict:
    """VERIFIED_ABSENT only for a clean 200 listing of this run with zero artifacts of this exact name."""
    if status != 200 or body is None:
        return {"state": "UNPROVEN", "reason": f"HTTP_{status}" if status else "NO_RESPONSE", "http_status": status}
    try:
        value = _strict_json(body)
    except (ValueError, UnicodeError, RecursionError):
        return {"state": "UNPROVEN", "reason": "LISTING_NOT_JSON", "http_status": status}
    if not isinstance(value, dict):
        return {"state": "UNPROVEN", "reason": "LISTING_NOT_OBJECT", "http_status": status}
    total, artifacts = value.get("total_count"), value.get("artifacts")
    if type(total) is not int or total < 0 or not isinstance(artifacts, list):
        return {"state": "UNPROVEN", "reason": "LISTING_SHAPE_INVALID", "http_status": status}
    for art in artifacts:
        if not isinstance(art, dict):
            return {"state": "UNPROVEN", "reason": "LISTING_SHAPE_INVALID", "http_status": status}
        run = art.get("workflow_run") if isinstance(art.get("workflow_run"), dict) else {}
        if str(run.get("id")) != str(run_id):
            return {"state": "UNPROVEN", "reason": "LISTING_NOT_BOUND_TO_RUN", "http_status": status}
        if art.get("name") == name:
            reason = "ARTIFACT_EXPIRED" if art.get("expired") is True else "ARTIFACT_PRESENT_DOWNLOAD_FAILED"
            return {"state": "PRESENT", "reason": reason, "http_status": status}
    if total == 0 and artifacts == []:
        return {"state": "VERIFIED_ABSENT", "reason": "LISTED_ZERO_ARTIFACTS_FOR_RUN", "http_status": status}
    return {"state": "UNPROVEN", "reason": "LISTING_INCONSISTENT", "http_status": status}


def _urllib_fetch(url: str, headers: dict) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 (fixed https API host)
            return response.status, response.read(1_000_000)
    except urllib.error.HTTPError as exc:
        return exc.code, b""


def probe_artifact(repository: str, run_id: str, name: str, token: str,
                   fetch: Callable[[str, dict], tuple[int, bytes]] | None = None) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository or "") or not str(run_id).isdigit():
        return {"state": "UNPROVEN", "reason": "PROBE_ARGUMENTS_INVALID", "http_status": None}
    if not token:
        return {"state": "UNPROVEN", "reason": "NO_TOKEN", "http_status": None}
    query = urllib.parse.urlencode({"name": name, "per_page": 100})
    url = f"https://api.github.com/repos/{repository}/actions/runs/{run_id}/artifacts?{query}"
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "Authorization": f"Bearer {token}", "User-Agent": "master-monday-artifact-recovery"}
    try:
        status, body = (fetch or _urllib_fetch)(url, headers)
    except (OSError, ValueError):  # URLError, timeouts and resets are OSError: not proof of absence
        return {"state": "UNPROVEN", "reason": "NETWORK", "http_status": None}
    return classify_listing(status, body, str(run_id), name)


# --- Git reads ------------------------------------------------------------------------------------------------------

def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, check=check)


def _rev(repo: Path, ref: str) -> str:
    out = _git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}", check=False)
    if out.returncode != 0:
        raise RecoveryRefused("REF_UNRESOLVED", ref)
    return out.stdout.decode().strip()


def _blob(repo: Path, rev: str, path: str) -> bytes | None:
    out = _git(repo, "cat-file", "-e", f"{rev}:{path}", check=False)
    if out.returncode != 0:
        return None
    return _git(repo, "cat-file", "blob", f"{rev}:{path}").stdout


def _json_at(repo: Path, rev: str, path: str, code: str) -> Any:
    raw = _blob(repo, rev, path)
    if raw is None:
        raise RecoveryRefused(code, f"missing {path}")
    try:
        return _strict_json(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise RecoveryRefused(code, f"unreadable {path}") from None


def _week(week_dir: str) -> tuple[int, int, str]:
    match = WEEK_DIR.match(week_dir or "")
    if not match:
        raise RecoveryRefused("WEEK_DIR_UNRECOGNIZED", repr(week_dir))
    year, week = match.groups()
    return int(year), int(week), f"{OUTPUT_ROOT}/{year}/W{week}"


def _iso(value: Any) -> tuple[int, int] | None:
    if isinstance(value, dict) and type(value.get("iso_year")) is int and type(value.get("iso_week")) is int:
        return value["iso_year"], value["iso_week"]
    return None


def _freeze_digest(freeze: dict) -> str:
    return sha_bytes(canon({**freeze, "freeze_sha256": None}))


def _record_digest(record: dict) -> str:
    return sha_bytes(canon({k: v for k, v in record.items() if k != "record_sha256"}))


# --- Main-state checks shared by prepare and recheck ----------------------------------------------------------------

def _check_main(repo: Path, ref_sha: str, *, week_dir: str, year: int, week: int, out_dir: str,
                freeze_file_sha256: str, freeze_sha256: str, run_id: str, published_ok: bool = False) -> dict:
    """Freeze, freeze pointer, week publication, newer publication and the write-ahead marker, as main has them now."""
    raw = _blob(repo, ref_sha, f"{week_dir}/{FREEZE_NAME}")
    if raw is None or sha_bytes(raw) != freeze_file_sha256:
        raise RecoveryRefused("FREEZE_CHANGED_ON_MAIN", week_dir)
    pointer = _json_at(repo, ref_sha, FREEZE_POINTER, "FREEZE_POINTER_MISMATCH")
    if (not isinstance(pointer, dict) or pointer.get("freeze_sha256") != freeze_sha256
            or pointer.get("week_dir") != week_dir or _iso(pointer) != (year, week)):
        raise RecoveryRefused("FREEZE_POINTER_MISMATCH")
    if not published_ok and _blob(repo, ref_sha, f"{out_dir}/{POINTER_NAME}") is not None:
        raise RecoveryRefused("WEEK_ALREADY_PUBLISHED", out_dir)
    latest_raw = _blob(repo, ref_sha, LATEST_DELIVERY)
    if latest_raw is not None:
        try:
            latest = _iso(_strict_json(latest_raw))
        except (ValueError, UnicodeError, RecursionError):
            latest = None
        if latest is None:
            raise RecoveryRefused("LATEST_PUBLICATION_UNREADABLE")
        if latest > (year, week) or (latest == (year, week) and not published_ok):
            raise RecoveryRefused("NEWER_PUBLICATION_ON_MAIN", f"{latest[0]}-W{latest[1]:02d}")
    marker_path = f"{out_dir}/{MARKER_NAME}"
    marker_raw = _blob(repo, ref_sha, marker_path)
    if marker_raw is None:
        return {"present": False, "path": marker_path, "sha256": None}
    try:
        marker = _strict_json(marker_raw)
    except (ValueError, UnicodeError, RecursionError):
        raise RecoveryRefused("MARKER_UNREADABLE", marker_path) from None
    ahead = marker.get("durable_write_ahead") if isinstance(marker, dict) else None
    if not isinstance(ahead, dict) or str(ahead.get("run_id")) != run_id or ahead.get("freeze_sha256") != freeze_sha256:
        raise RecoveryRefused("FOREIGN_MARKER", marker_path)
    return {"present": True, "path": marker_path, "sha256": sha_bytes(marker_raw), "run_id": run_id}


# --- Context rebuild with the existing builder ---------------------------------------------------------------------

def default_build_context(worktree: Path, week_dir: str, output: Path) -> None:
    """The calibration job's exact builder invocation, run from the freeze revision's own tree."""
    subprocess.run([
        sys.executable, BUILDER,
        "--weekly-pointer", "03_DAILY_CAPTURE_LOGS/weekly/LATEST_WEEKLY_CALIBRATION.json",
        "--daily-output-root", "research/api_agent/outputs/daily",
        "--freeze-file", f"{week_dir}/{FREEZE_NAME}",
        "--legacy-root", "04_MARKET_LEARNING/legacy_framework_knowledge_bootstrap_v1",
        "--experiment-registry", "research/experiment_lifecycle/LATEST_EXPERIMENT_REGISTRY.json",
        "--experiment-outcome-root", "research/framework_memory/outcome_memory",
        "--output", str(output),
    ], cwd=worktree, check=True, stdout=subprocess.DEVNULL)


def _context_binds(context: Any, freeze: dict) -> bool:
    try:
        return (isinstance(context, dict) and context.get("contract") == "WEEKLY_API_CALIBRATION_CONTEXT_v6"
                and context.get("authority") == "SHADOW_ONLY" and _iso(context) == _iso(freeze)
                and context.get("freeze_sha256") == freeze["freeze_sha256"]
                and sha_bytes(canon({k: v for k, v in context.items() if k != "context_hash"})) == context.get("context_hash"))
    except (TypeError, ValueError, KeyError):
        return False


def _run_builder(tree: Path, freeze_commit: str, week_dir: str, build: Callable[[Path, str, Path], None],
                 output: Path) -> bytes:
    if _rev(tree, "HEAD") != freeze_commit:
        raise RecoveryRefused("CONTEXT_BUILDER_REVISION_MISMATCH")
    try:
        build(tree, week_dir, output)
    except (subprocess.CalledProcessError, OSError) as exc:
        raise RecoveryRefused("CONTEXT_BUILDER_FAILED", type(exc).__name__) from None
    return output.read_bytes() if output.is_file() else b""


def _rebuild(repo: Path, freeze_commit: str, week_dir: str, freeze: dict,
             build: Callable[[Path, str, Path], None], in_place: bool = False) -> bytes:
    """Run the builder from the freeze revision's own tree.

    The builder records absolute forecast paths, so the lost context is reproduced byte for byte only from the path
    the calibration job used: the job workspace itself (in_place). A detached worktree elsewhere binds the same freeze
    but yields a different context_hash. In place, the job's tracked tree must be clean and its checkout is restored.
    """
    holder = Path(tempfile.mkdtemp(prefix="mm-recovery-"))
    output = holder / "context.json"
    try:
        if in_place:
            if _git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip():
                raise RecoveryRefused("WORKSPACE_NOT_CLEAN")
            original = _rev(repo, "HEAD")
            branch = _git(repo, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.decode().strip()
            try:
                _git(repo, "checkout", "--quiet", "--detach", freeze_commit)
                raw = _run_builder(repo, freeze_commit, week_dir, build, output)
            finally:
                _git(repo, "checkout", "--quiet", "--force", branch or original, check=False)
                if _rev(repo, "HEAD") != original:
                    raise RecoveryRefused("WORKSPACE_NOT_RESTORED")
        else:
            worktree = holder / "tree"
            try:
                _git(repo, "worktree", "add", "--detach", str(worktree), freeze_commit)
                raw = _run_builder(worktree, freeze_commit, week_dir, build, output)
            finally:
                _git(repo, "worktree", "remove", "--force", str(worktree), check=False)
                _git(repo, "worktree", "prune", check=False)
    finally:
        shutil.rmtree(holder, ignore_errors=True)
    try:
        context = _strict_json(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise RecoveryRefused("CONTEXT_DOES_NOT_BIND_FREEZE", "unreadable") from None
    if not _context_binds(context, freeze):
        raise RecoveryRefused("CONTEXT_DOES_NOT_BIND_FREEZE")
    return raw


# --- prepare ------------------------------------------------------------------------------------------------------

def prepare(repo_root: Path, *, ref: str, run_id: str, week_dir: str, freeze_commit: str, calibration_result: str,
            probe: dict, output_dir: Path, build_context: Callable[[Path, str, Path], None] | None = None,
            in_place: bool = False) -> dict:
    repo = Path(repo_root)
    output_dir = Path(output_dir)
    if not isinstance(probe, dict) or probe.get("state") != "VERIFIED_ABSENT":
        raise RecoveryRefused("ARTIFACT_NOT_PROVEN_ABSENT", str((probe or {}).get("reason") or "NO_PROBE"))
    if calibration_result not in RESUMABLE_CALIBRATION_RESULTS:
        raise RecoveryRefused(f"CALIBRATION_JOB_{(calibration_result or 'UNKNOWN').upper()}")
    if not str(run_id).isdigit():
        raise RecoveryRefused("RUN_ID_INVALID")
    run_id = str(run_id)
    if output_dir.exists() and any(p.is_file() for p in output_dir.rglob("*")):
        raise RecoveryRefused("PARTIAL_ARTIFACT_ON_DISK", str(output_dir))
    year, week, out_dir = _week(week_dir)
    if not re.fullmatch(r"[0-9a-f]{40}", freeze_commit or ""):
        raise RecoveryRefused("FREEZE_COMMIT_INVALID")
    main_sha = _rev(repo, ref)
    if _git(repo, "merge-base", "--is-ancestor", freeze_commit, main_sha, check=False).returncode != 0:
        raise RecoveryRefused("FREEZE_COMMIT_NOT_ON_MAIN", freeze_commit)
    freeze_path = f"{week_dir}/{FREEZE_NAME}"
    bound = _git(repo, "log", "-1", "--format=%H", f"--grep=^freeze: deterministic weekly evidence {run_id}$",
                 main_sha, "--", freeze_path).stdout.decode().strip()
    if bound != freeze_commit:
        raise RecoveryRefused("FREEZE_COMMIT_NOT_BOUND_TO_RUN", f"run={run_id} bound={bound or None}")
    freeze_raw = _blob(repo, freeze_commit, freeze_path)
    freeze = _json_at(repo, freeze_commit, freeze_path, "FREEZE_UNREADABLE")
    if not isinstance(freeze, dict) or not isinstance(freeze.get("freeze_sha256"), str) \
            or _freeze_digest(freeze) != freeze["freeze_sha256"] or canon(freeze) != freeze_raw:
        raise RecoveryRefused("FREEZE_DIGEST_MISMATCH")
    if _iso(freeze) != (year, week):
        raise RecoveryRefused("FREEZE_WEEK_MISMATCH", f"{_iso(freeze)} != {(year, week)}")
    pre_raw = _blob(repo, freeze_commit, f"{week_dir}/{PREFLIGHT_NAME}")
    bind = freeze.get("master_monday_preflight") if isinstance(freeze.get("master_monday_preflight"), dict) else {}
    try:
        pre = _strict_json(pre_raw) if pre_raw is not None else None
    except (ValueError, UnicodeError, RecursionError):
        pre = None
    if (pre_raw is None or not isinstance(pre, dict) or bind.get("sha256") != sha_bytes(pre_raw)
            or bind.get("package_sha256") != pre.get("package_sha256")):
        raise RecoveryRefused("PREFLIGHT_DIGEST_MISMATCH")
    pointer_at_freeze = _json_at(repo, freeze_commit, FREEZE_POINTER, "FREEZE_POINTER_MISMATCH")
    if (not isinstance(pointer_at_freeze, dict) or pointer_at_freeze.get("freeze_sha256") != freeze["freeze_sha256"]
            or pointer_at_freeze.get("week_dir") != week_dir):
        raise RecoveryRefused("FREEZE_POINTER_MISMATCH")
    marker = _check_main(repo, main_sha, week_dir=week_dir, year=year, week=week, out_dir=out_dir,
                         freeze_file_sha256=sha_bytes(freeze_raw), freeze_sha256=freeze["freeze_sha256"], run_id=run_id)
    context_raw = _rebuild(repo, freeze_commit, week_dir, freeze, build_context or default_build_context, in_place)
    context = _strict_json(context_raw)
    builder_blob = _git(repo, "rev-parse", f"{freeze_commit}:{BUILDER}", check=False).stdout.decode().strip() or None
    record = {
        "contract": CONTRACT,
        "run_id": run_id,
        "iso_year": year,
        "iso_week": week,
        "week_dir": week_dir,
        "output_dir": out_dir,
        "freeze_commit": freeze_commit,
        "freeze_sha256": freeze["freeze_sha256"],
        "freeze_file_sha256": sha_bytes(freeze_raw),
        "preflight_file_sha256": sha_bytes(pre_raw),
        "preflight_package_sha256": pre.get("package_sha256"),
        "context_hash": context["context_hash"],
        "context_file_sha256": sha_bytes(context_raw),
        "context_builder": {"path": BUILDER, "revision": freeze_commit, "blob": builder_blob,
                            "checkout": "IN_PLACE_WORKSPACE" if in_place else "DETACHED_WORKTREE"},
        "main_at_prepare": main_sha,
        "artifact_name": ARTIFACT_PREFIX + run_id,
        "artifact_probe": {k: probe.get(k) for k in ("state", "reason", "http_status")},
        "calibration_job_result": calibration_result,
        "analysis_status": "UNAVAILABLE_ARTIFACT_LOST",
        "write_ahead_marker": marker,
        "prior_usage": {
            "status": "UNKNOWN_UNRECONCILED",
            "estimated_cost_usd": None,
            "held_by": marker["path"] if marker["present"] else None,
            "basis": ("THIS_RUNS_WRITE_AHEAD_MARKER_ON_MAIN_HOLDS_THE_RESERVED_EXPOSURE" if marker["present"]
                      else "NO_WRITE_AHEAD_MARKER_FOR_THIS_RUN_ON_MAIN"),
        },
        "inference_calls_by_recovery": 0,
        "release_marker_called": False,
    }
    record["record_sha256"] = _record_digest(record)
    staging = Path(tempfile.mkdtemp(prefix="mm-recovery-out-"))
    try:
        (staging / "context.json").write_bytes(context_raw)
        (staging / FREEZE_NAME).write_bytes(freeze_raw)
        (staging / PREFLIGHT_NAME).write_bytes(pre_raw)
        (staging / "api_status.txt").write_text("artifact_lost\n")
        (staging / "ARTIFACT_RECOVERY.json").write_bytes(canon(record))
        output_dir.mkdir(parents=True, exist_ok=True)
        for item in staging.iterdir():
            shutil.move(str(item), str(output_dir / item.name))
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return record


# --- recheck --------------------------------------------------------------------------------------------------------

def recheck(repo_root: Path, record: dict, *, ref: str, phase: str, head: str = "HEAD") -> str:
    repo = Path(repo_root)
    if phase not in PHASES:
        raise RecoveryRefused("PHASE_UNKNOWN", phase)
    if not isinstance(record, dict) or record.get("contract") != CONTRACT or record.get("record_sha256") != _record_digest(record):
        raise RecoveryRefused("RECORD_DIGEST_MISMATCH")
    run_id, week_dir, out_dir = str(record["run_id"]), record["week_dir"], record["output_dir"]
    year, week, expected_out = _week(week_dir)
    if out_dir != expected_out:
        raise RecoveryRefused("RECORD_DIGEST_MISMATCH", "output_dir")
    ref_sha = _rev(repo, ref)
    expected = record["write_ahead_marker"]
    marker_raw = _blob(repo, ref_sha, expected["path"]) if isinstance(expected, dict) and expected.get("path") else None
    if not isinstance(expected, dict) or (sha_bytes(marker_raw) if marker_raw is not None else None) != expected.get("sha256"):
        raise RecoveryRefused("MARKER_CHANGED_ON_MAIN", out_dir)
    marker = _check_main(repo, ref_sha, week_dir=week_dir, year=year, week=week, out_dir=out_dir,
                         freeze_file_sha256=record["freeze_file_sha256"], freeze_sha256=record["freeze_sha256"],
                         run_id=run_id, published_ok=phase == "after-push")
    if marker != record["write_ahead_marker"]:
        raise RecoveryRefused("MARKER_CHANGED_ON_MAIN", out_dir)
    if phase == "fresh-main":
        return "RECHECK_FRESH_MAIN_OK"
    head_sha = _rev(repo, head)
    if phase == "pre-push":
        if _rev(repo, f"{head_sha}^") != ref_sha:
            raise RecoveryRefused("PUBLICATION_NOT_ON_FRESH_MAIN")
        subject = _git(repo, "log", "-1", "--format=%s", head_sha).stdout.decode().strip()
        if subject != f"ai: publish weekly calibration {run_id}":
            raise RecoveryRefused("PUBLICATION_COMMIT_NOT_THIS_RUN", subject)
        changed = _git(repo, "diff", "--name-only", "--no-renames", ref_sha, head_sha).stdout.decode().split()
        if record["write_ahead_marker"]["path"] in changed:
            raise RecoveryRefused("MARKER_CHANGED_IN_PUBLICATION")
        allowed = {LATEST_DELIVERY}
        stray = [p for p in changed if p not in allowed and not p.startswith(out_dir + "/")]
        if stray or f"{out_dir}/{POINTER_NAME}" not in changed:
            raise RecoveryRefused("PUBLICATION_TOUCHES_UNEXPECTED_PATH", ",".join(stray) or "pointer missing")
        published = head_sha
    else:
        if _git(repo, "merge-base", "--is-ancestor", head_sha, ref_sha, check=False).returncode != 0:
            raise RecoveryRefused("PUBLICATION_NOT_ON_MAIN")
        published = ref_sha
        if _blob(repo, published, f"{out_dir}/{POINTER_NAME}") is None:
            raise RecoveryRefused("PUBLICATION_NOT_ON_MAIN", "pointer")
    machine = _json_at(repo, published, f"{out_dir}/{MACHINE_NAME}", "PACKAGE_NOT_BOUND_TO_RECORD")
    bound = machine.get("artifact_recovery") if isinstance(machine, dict) else None
    if (not isinstance(bound, dict) or bound.get("record_sha256") != record["record_sha256"]
            or machine.get("api_status") != "artifact_lost" or machine.get("api_receipt") not in ({}, None)):
        raise RecoveryRefused("PACKAGE_NOT_BOUND_TO_RECORD")
    return "RECHECK_PRE_PUSH_OK" if phase == "pre-push" else "RECHECK_AFTER_PUSH_OK"


# --- CLI ------------------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--repo-root", type=Path, default=Path("."))
    p.add_argument("--ref", default="origin/main")
    p.add_argument("--repository", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--week-dir", required=True)
    p.add_argument("--freeze-commit", required=True)
    p.add_argument("--calibration-result", required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--build-in-place", action="store_true",
                   help="rebuild in this checkout at the freeze commit (the calibration job's own path), then restore it")
    r = sub.add_parser("recheck")
    r.add_argument("--repo-root", type=Path, default=Path("."))
    r.add_argument("--record", type=Path, required=True)
    r.add_argument("--ref", required=True)
    r.add_argument("--phase", choices=PHASES, required=True)
    a = ap.parse_args(argv)
    if a.command == "prepare":
        probe = probe_artifact(a.repository, a.run_id, ARTIFACT_PREFIX + str(a.run_id), os.environ.get("GH_TOKEN", ""))
        print(f"artifact_state={probe['state']}")
        print(f"artifact_reason={probe['reason']}")
        record = prepare(a.repo_root, ref=a.ref, run_id=a.run_id, week_dir=a.week_dir, freeze_commit=a.freeze_commit,
                         calibration_result=a.calibration_result, probe=probe, output_dir=a.output_dir,
                         in_place=a.build_in_place)
        print(f"recovery_record_sha256={record['record_sha256']}")
        print(f"prior_usage={record['prior_usage']['status']}")
        print(f"write_ahead_marker_present={'true' if record['write_ahead_marker']['present'] else 'false'}")
        return 0
    record = _strict_json(a.record.read_bytes())
    print(f"recheck={recheck(a.repo_root, record, ref=a.ref, phase=a.phase)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
