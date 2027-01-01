"""Detached native CFGI readback boundary. No network, filesystem writes, or provider calls.

Inputs must be fresh authenticated GitHub API/readback responses acquired by the
existing workflow on trusted main. A caller-supplied packet alone is not authority.
"""
from __future__ import annotations

import hashlib
import gzip
import tarfile
import io
import json
import re
import stat
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath

from scripts.health import provider_budget_status as budget

REPO_ID = 1289482022
WORKFLOW_ID = 324942663
WORKFLOW_PATH = ".github/workflows/daily-raw-owner-capture.yml"
REPO_NAME = "Donh91/Investering-Framework-Archive-v1"
LIMIT_ZIP = 16 * 1024 * 1024
LIMIT_UNPACKED = 32 * 1024 * 1024
OWNER_DIR = "cfgi-owner-output/"
SNAPSHOT = OWNER_DIR + "owner_snapshot.json"
RECEIPT = OWNER_DIR + "receipt.json"


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def parse(raw):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            need(k not in result, "DUPLICATE_JSON_KEY")
            result[k] = v
        return result

    def invalid(_):
        raise ValueError("NONFINITE_JSON")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def dt(value):
    need(type(value) is str and value.endswith("Z"), "CLOCK_NOT_UTC")
    clock = datetime.fromisoformat(value.replace("Z", "+00:00"))
    need(clock.tzinfo == timezone.utc and clock.isoformat().replace("+00:00", "Z") == value,
         "CLOCK_NOT_CANONICAL")
    return clock


def check_ancestry(compare, base, head):
    """Require complete exact native compare, never a caller Boolean."""
    need(re.fullmatch(r"[a-f0-9]{40}", base) and re.fullmatch(r"[a-f0-9]{40}", head),
         "ANCESTRY_SHA_INVALID")
    need(compare.get("base_commit", {}).get("sha") == base
         and compare.get("merge_base_commit", {}).get("sha") == base,
         "ANCESTRY_BASE_MISMATCH")
    commits = compare.get("commits")
    n = compare.get("ahead_by")
    need(type(n) is int and n >= 0 and type(commits) is list and len(commits) == n
         and compare.get("total_commits") == n, "ANCESTRY_COMPARE_INCOMPLETE")
    need((base == head and n == 0 and compare.get("status") == "identical")
         or (base != head and n > 0 and compare.get("status") == "ahead"
             and commits[-1].get("sha") == head), "ANCESTRY_HEAD_MISMATCH")


def bind_metadata(*, run, expected_run, expected_attempt, artifacts, capture_raw,
                  capture_path, source_commit, source_compare, main_sha, main_compare):
    """Bind exact native identity, capture file and artifact descriptor.

    This does NOT prove the artifact ZIP bytes were read. materialize() does.
    No successful credit result follows from metadata alone.
    """
    need(type(expected_run) is int and expected_run > 0 and type(expected_attempt) is int
         and expected_attempt > 0 and type(run.get("id")) is int and run["id"] == expected_run
         and type(run.get("run_attempt")) is int and run["run_attempt"] == expected_attempt,
         "RUN_ATTEMPT_MISMATCH")
    need(run.get("workflow_id") == WORKFLOW_ID and run.get("path") == WORKFLOW_PATH
         and run.get("head_branch") == "main" and run.get("status") == "completed"
         and run.get("conclusion") == "success" and run.get("event") in ("schedule", "workflow_dispatch"),
         "SOURCE_WORKFLOW_NOT_ELIGIBLE")
    for kind in ("repository", "head_repository"):
        obj = run.get(kind, {})
        need(type(obj.get("id")) is int and obj["id"] == REPO_ID
             and obj.get("full_name") == REPO_NAME, "SOURCE_REPO_MISMATCH")
    started, ended = dt(run["run_started_at"]), dt(run["updated_at"])
    run_key = f"gh-{expected_run}-{expected_attempt}"
    need(len(capture_raw) <= LIMIT_UNPACKED, "CAPTURE_OVERSIZE")
    capture = parse(capture_raw)
    need(type(capture) is dict and capture.get("contract") == "DAILY_LIVE_ANCHOR_INDEX_v3"
         and capture.get("run_id") == run_key and capture.get("trigger") == run["event"],
         "CAPTURE_IDENTITY_MISMATCH")
    captured = dt(capture["captured_at_utc"])
    expected_path = captured.strftime("03_DAILY_CAPTURE_LOGS/captures/%Y/%m/%d/%H%M%S_") + run_key + ".json"
    need(capture_path == expected_path and started <= captured <= ended, "CAPTURE_PATH_OR_CLOCK_MISMATCH")
    plan = capture.get("execution_plan", {})
    plan_body = {k: v for k, v in plan.items() if k != "plan_sha256"}
    plan_sha = sha256((json.dumps(plan_body, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode())
    need(plan.get("contract") == "DAILY_LIVE_ANCHOR_EXECUTION_PLAN_v2"
         and plan.get("run_id") == run_key and plan.get("trigger") == run["event"]
         and plan.get("frozen_before_owner_execution") is True
         and plan.get("outcome_independent") is True
         and plan.get("intent_basis") == "WORKFLOW_TRIGGER_AND_SLOW_MACRO_DECISION_ONLY"
         and plan.get("expected_owner_statuses", {}).get("cfgi_sentiment") == "PASS"
         and plan.get("plan_sha256") == plan_sha and started <= dt(plan["planned_at_utc"]) <= captured,
         "CAPTURE_PLAN_MISMATCH")

    # The source commit must actually add this immutable original, not only
    # contain an old path or be someone's later reconstruction.
    commit_sha = source_commit.get("sha")
    committed = dt(source_commit["commit"]["committer"]["date"])
    need(captured <= committed <= ended, "SOURCE_COMMIT_CLOCK_MISMATCH")
    need(source_commit["commit"]["committer"].get("email") == "framework-data-bot@users.noreply.github.com",
         "SOURCE_COMMITTER_MISMATCH")
    matches = [f for f in source_commit.get("files", []) if f.get("filename") == capture_path]
    need(len(matches) == 1 and matches[0].get("status") == "added"
         and matches[0].get("sha") == git_blob(capture_raw), "SOURCE_COMMIT_BLOB_MISMATCH")
    check_ancestry(source_compare, run["head_sha"], commit_sha)
    check_ancestry(main_compare, commit_sha, main_sha)

    need(type(artifacts.get("total_count")) is int and type(artifacts.get("artifacts")) is list
         and artifacts["total_count"] == len(artifacts["artifacts"]), "ARTIFACT_LIST_INCOMPLETE")
    matches = [a for a in artifacts["artifacts"] if a.get("name") == f"daily-live-anchor-{expected_run}-{expected_attempt}"]
    need(len(matches) == 1, "ARTIFACT_EXACT_ATTEMPT_NOT_UNIQUE")
    a = matches[0]
    wf = a.get("workflow_run", {})
    need(type(a.get("id")) is int and a["id"] > 0 and a.get("expired") is False
         and type(a.get("size_in_bytes")) is int and 0 < a["size_in_bytes"] <= LIMIT_ZIP
         and re.fullmatch(r"sha256:[a-f0-9]{64}", a.get("digest") or "")
         and wf.get("id") == expected_run and wf.get("repository_id") == REPO_ID
         and wf.get("head_repository_id") == REPO_ID and wf.get("head_branch") == "main"
         and wf.get("head_sha") == run["head_sha"]
         and committed <= dt(a["created_at"]) <= ended, "ARTIFACT_IDENTITY_MISMATCH")
    owners = capture.get("owners")
    need(type(owners) is list, "CAPTURE_OWNERS_INVALID")
    rows = [r for r in owners if type(r) is dict and r.get("owner_id") == "cfgi_sentiment"]
    need(len(rows) == 1 and rows[0].get("owner_class") == "DAILY_CONTEXT", "CFGI_OWNER_NOT_UNIQUE")
    binding = {
        "contract": "CFGI_NATIVE_CAPTURE_BINDING_v1",
        "source_run_id": run_key, "source_head_sha": run["head_sha"],
        "capture_recorded_at_utc": capture["captured_at_utc"], "capture_path": capture_path,
        "capture_git_blob": git_blob(capture_raw), "capture_sha256": sha256(capture_raw),
        "source_commit_sha": commit_sha, "artifact_id": a["id"], "artifact_digest": a["digest"],
        "artifact_size": a["size_in_bytes"],
    }
    return binding, capture, rows[0]


def read_artifact(raw, binding):
    need(len(raw) == binding["artifact_size"] and len(raw) <= LIMIT_ZIP
         and "sha256:" + sha256(raw) == binding["artifact_digest"], "ARTIFACT_BYTES_MISMATCH")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = set()
        total = 0
        allowed = {}
        for info in z.infolist():
            name = info.filename
            p = PurePosixPath(name)
            need(name not in names and name and "\\" not in name and not p.is_absolute()
                 and ".." not in p.parts and name.rstrip("/") == p.as_posix()
                 and not (info.flag_bits & 1)
                 and not stat.S_ISLNK(info.external_attr >> 16),
                 "ARTIFACT_UNSAFE_OR_DUPLICATE_MEMBER")
            names.add(name)
            total += info.file_size
            need(total <= LIMIT_UNPACKED and len(names) <= 1024, "ARTIFACT_EXPANSION_LIMIT")
            if not info.is_dir() and (name == "collector-status.json" or name.startswith(OWNER_DIR)):
                allowed[name] = z.read(info)
        return allowed


def verify_positive_pair(row, cfgi_members, binding, run):
    code = row.get("collector_exit_code")
    files = row.get("files")
    need(code == 0 and type(files) is list and len(files) == 2
         and type(row.get("file_count")) is int and row["file_count"] == 2
         and set(cfgi_members) == {SNAPSHOT, RECEIPT}
         and {f.get("path") for f in files} == {SNAPSHOT, RECEIPT}
         and type(row.get("total_bytes")) is int
         and row["total_bytes"] == sum(map(len, cfgi_members.values())), "POSITIVE_OWNER_FILES_MISMATCH")
    for f in files:
        raw = cfgi_members[f["path"]]
        need(type(f.get("bytes")) is int and f["bytes"] == len(raw)
             and f.get("sha256") == sha256(raw), "OWNER_ORIGINAL_BYTES_MISMATCH")
    r = parse(cfgi_members[RECEIPT])
    s = parse(cfgi_members[SNAPSHOT])
    need(r.get("contract") == "CFGI_OWNER_RECEIPT_v3"
         and s.get("contract") == "CFGI_OWNER_SNAPSHOT_v3"
         and s.get("source") == "CFGI_V3"
         and r.get("sha256") == sha256(cfgi_members[SNAPSHOT])
         and r.get("timeframe") == s.get("timeframe") == "4h"
         and r.get("retrieved_at_utc") == s.get("retrieved_at_utc")
         and dt(run["run_started_at"]) <= dt(r["retrieved_at_utc"])
         <= dt(binding["capture_recorded_at_utc"])
         and type(s.get("rows")) is list and type(r.get("row_count")) is int
         and r["row_count"] == len(s["rows"]) and r["row_count"] > 0
         and r.get("fields") == s.get("fields")
         and budget.canon(r.get("billing")) == budget.canon(s.get("billing")),
         "OWNER_RECEIPT_SNAPSHOT_BINDING_INVALID")
    return r


def diagnose_failed_capture(*, now=None, **metadata):
    """Metadata-bound diagnostic only. Never a LATEST write candidate."""
    binding, _, row = bind_metadata(**metadata)
    need(row.get("status") == "FAIL", "FAILED_OWNER_REQUIRED")
    packet = budget.build_failed_capture(metadata["capture_raw"], binding["source_run_id"],
                                         binding["capture_sha256"], now=now)
    packet["diagnostic_binding"] = dict(binding, artifact_body_attested=False)
    packet["status_sha256"] = sha256(budget.canon({k: v for k, v in packet.items() if k != "status_sha256"}))
    return packet


def qualify_legacy_order(*, previous, manifest_raw, archive_raw, **metadata):
    """Recover exact earlier source ordering from its original Git cold-lane bytes.

    This does NOT prove the Actions ZIP, change old LATEST, or authorize a write.
    Inputs must be authenticated exact original commit/manifest/archive bytes,
    not reconstructed provider payloads or a caller-declared proof.
    """
    binding, _, row = bind_metadata(**metadata)
    need(row.get("status") == "PASS", "LEGACY_ORIGINAL_OWNER_NOT_PASS")
    run_key = binding["source_run_id"]
    legacy_id = f'gh-{metadata["expected_run"]}'
    need(previous.get("source_run_id") == legacy_id and "source_binding" not in previous,
         "LEGACY_LATEST_RUN_MISMATCH")
    # Old LATEST omitted attempt; a single exact known artifact across this run
    # prevents selecting an arbitrary rerun.
    prefix = f'daily-live-anchor-{metadata["expected_run"]}-'
    matches = [a for a in metadata["artifacts"]["artifacts"] if a.get("name", "").startswith(prefix)]
    need(len(matches) == 1, "LEGACY_ATTEMPT_AMBIGUOUS")
    anchor = run_key.replace("gh-", "anchor-", 1)
    capture_dir = dt(binding["capture_recorded_at_utc"]).strftime("03_DAILY_CAPTURE_LOGS/raw/%Y/%m/%d/")
    manifest_path = capture_dir + "RAW_MANIFEST_" + anchor + ".json"
    archive_path = capture_dir + "cfgi-owner-output-" + anchor + ".tar.gz"
    originals = metadata["source_commit"]["files"]
    for path, raw in ((manifest_path, manifest_raw), (archive_path, archive_raw)):
        matches = [f for f in originals if f.get("filename") == path]
        need(len(matches) == 1 and matches[0].get("status") == "added"
             and matches[0].get("sha") == git_blob(raw), "LEGACY_COLD_ORIGINAL_BLOB_MISMATCH")
    need(len(manifest_raw) <= LIMIT_UNPACKED and 0 < len(archive_raw) <= LIMIT_ZIP,
         "LEGACY_COLD_OVERSIZE")
    manifest = parse(manifest_raw)
    need(manifest.get("contract") == "RAW_OWNER_PAYLOAD_MANIFEST_v2"
         and manifest.get("run_id") == anchor and manifest.get("retention") == "PERMANENT_GIT_COLD_LANE",
         "LEGACY_COLD_MANIFEST_MISMATCH")
    archives = manifest.get("archives")
    need(type(archives) is list, "LEGACY_COLD_ARCHIVES_INVALID")
    rows = [a for a in archives if type(a) is dict and a.get("owner_dir") == OWNER_DIR.rstrip("/")]
    need(len(rows) == 1, "LEGACY_COLD_ARCHIVE_NOT_UNIQUE")
    entry = rows[0]
    need(entry.get("archive_path") == archive_path and type(entry.get("archive_bytes")) is int
         and entry["archive_bytes"] == len(archive_raw) and entry.get("archive_sha256") == sha256(archive_raw),
         "LEGACY_COLD_ARCHIVE_DIGEST_MISMATCH")
    with gzip.GzipFile(fileobj=io.BytesIO(archive_raw)) as gz:
        unpacked = gz.read(LIMIT_UNPACKED + 1)
    need(len(unpacked) <= LIMIT_UNPACKED, "LEGACY_COLD_EXPANSION_LIMIT")
    members = {}
    with tarfile.open(fileobj=io.BytesIO(unpacked), mode="r:") as tar:
        for member in tar:
            need(member.isfile() and member.name in {SNAPSHOT, RECEIPT}
                 and member.name not in members and 0 < member.size <= LIMIT_UNPACKED,
                 "LEGACY_COLD_UNSAFE_OR_UNEXPECTED_MEMBER")
            members[member.name] = tar.extractfile(member).read()
    need(set(members) == {SNAPSHOT, RECEIPT}, "LEGACY_COLD_MEMBER_SET_MISMATCH")
    expected = [{k: f[k] for k in ("path", "bytes", "sha256")} for f in row["files"]]
    need(type(entry.get("members")) is list and sorted(entry["members"], key=lambda f: f["path"])
         == sorted(expected, key=lambda f: f["path"])
         and entry.get("source_bytes") == sum(map(len, members.values())),
         "LEGACY_COLD_MEMBER_MANIFEST_MISMATCH")
    rec = verify_positive_pair(row, members, binding, metadata["run"])
    generated = dt(previous["generated_at_utc"])
    need(dt(binding["capture_recorded_at_utc"]) <= generated, "LEGACY_READBACK_BEFORE_CAPTURE")
    reproduced = budget.build(rec, legacy_id, now=generated)
    need(budget.canon(reproduced) == budget.canon(previous), "LEGACY_LATEST_NOT_REPRODUCIBLE")
    return {"contract": "CFGI_LEGACY_ORDER_PROOF_v1", "legacy_status_sha256": previous["status_sha256"],
            "binding": binding, "cold_manifest_git_blob": git_blob(manifest_raw),
            "cold_archive_git_blob": git_blob(archive_raw), "cold_archive_sha256": sha256(archive_raw),
            "receipt_sha256": sha256(members[RECEIPT]), "snapshot_sha256": sha256(members[SNAPSHOT]),
            "actions_zip_body_attested": False}


def qualify_legacy_order_native(*, previous, artifact_raw, **metadata):
    """Same legacy ordering proof from original authenticated Actions ZIP.

    Required for 4h-only scheduled legacy packets without a daily cold tar.
    No publication, no inferred attempt, no provider retry.
    """
    binding, _, row = bind_metadata(**metadata)
    need(row.get("status") == "PASS", "LEGACY_ORIGINAL_OWNER_NOT_PASS")
    legacy_id = f'gh-{metadata["expected_run"]}'
    need(previous.get("source_run_id") == legacy_id and "source_binding" not in previous,
         "LEGACY_LATEST_RUN_MISMATCH")
    prefix = f'daily-live-anchor-{metadata["expected_run"]}-'
    matches = [a for a in metadata["artifacts"]["artifacts"] if a.get("name", "").startswith(prefix)]
    need(len(matches) == 1, "LEGACY_ATTEMPT_AMBIGUOUS")
    members = read_artifact(artifact_raw, binding)
    need("collector-status.json" in members, "COLLECTOR_STATUS_MISSING")
    codes = parse(members["collector-status.json"])
    need(type(codes) is dict and type(codes.get("cfgi_sentiment")) is int
         and codes["cfgi_sentiment"] == row.get("collector_exit_code"), "COLLECTOR_STATUS_MISMATCH")
    cfgi_members = {k: v for k, v in members.items() if k.startswith(OWNER_DIR)}
    rec = verify_positive_pair(row, cfgi_members, binding, metadata["run"])
    generated = dt(previous["generated_at_utc"])
    need(dt(binding["capture_recorded_at_utc"]) <= generated, "LEGACY_READBACK_BEFORE_CAPTURE")
    reproduced = budget.build(rec, legacy_id, now=generated)
    need(budget.canon(reproduced) == budget.canon(previous), "LEGACY_LATEST_NOT_REPRODUCIBLE")
    return {"contract": "CFGI_LEGACY_ORDER_PROOF_v1", "legacy_status_sha256": previous["status_sha256"],
            "binding": binding, "receipt_sha256": sha256(cfgi_members[RECEIPT]),
            "snapshot_sha256": sha256(cfgi_members[SNAPSHOT]), "actions_zip_body_attested": True}


def materialize(*, artifact_raw, now=None, **metadata):
    """Pure route selection and materialization; refuses missing provenance."""
    binding, capture, row = bind_metadata(**metadata)
    members = read_artifact(artifact_raw, binding)
    need("collector-status.json" in members, "COLLECTOR_STATUS_MISSING")
    codes = parse(members["collector-status.json"])
    code = row.get("collector_exit_code")
    need(type(codes) is dict and type(code) is int and type(codes.get("cfgi_sentiment")) is int
         and codes["cfgi_sentiment"] == code, "COLLECTOR_STATUS_MISMATCH")
    cfgi_members = {k: v for k, v in members.items() if k.startswith(OWNER_DIR)}
    run_key = binding["source_run_id"]
    generated = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    need(dt(binding["capture_recorded_at_utc"]) <= generated, "READBACK_BEFORE_CAPTURE")
    if row.get("status") == "FAIL":
        need(not cfgi_members, "FAILED_OWNER_HAS_UNEXPECTED_FILES")
        packet = budget.build_failed_capture(metadata["capture_raw"], run_key,
                                             binding["capture_sha256"], now=generated)
    elif row.get("status") == "PASS":
        r = verify_positive_pair(row, cfgi_members, binding, metadata["run"])
        packet = budget.build(r, run_key, now=generated)
    else:
        raise ValueError("OWNER_NOT_ATTEMPTED_OR_UNSUPPORTED")
    packet["source_binding"] = binding
    packet["status_sha256"] = sha256(budget.canon({k: v for k, v in packet.items() if k != "status_sha256"}))
    return packet


def latest_action(new, previous, *, legacy_source=None):
    """Pure policy. Actual CLI writer must hold existing serialized write lane
    and repeat this check against remote main immediately before each commit/push.
    Never compare old generated-at time as if it were the source observation.
    """
    def verified_binding(packet):
        need(packet.get("status_sha256") == sha256(budget.canon({
            k: v for k, v in packet.items() if k != "status_sha256"})), "LATEST_HASH_INVALID")
        b = packet.get("source_binding")
        if type(b) is not dict:
            return None
        need(b.get("contract") == "CFGI_NATIVE_CAPTURE_BINDING_v1"
             and b.get("source_run_id") == packet.get("source_run_id"), "LATEST_BINDING_INVALID")
        return b

    newer = verified_binding(new)
    need(newer is not None, "NEW_SOURCE_BINDING_ABSENT")
    if previous is None:
        return "WRITE_FIRST_BOUND"
    prior = verified_binding(previous)
    legacy = prior is None
    if legacy:
        if legacy_source is None:
            return "HOLD_LEGACY_ORDER_UNPROVEN"
        # Recompute qualification here from raw bytes and authenticated native
        # input; no persisted/caller-supplied proof object can unlock ordering.
        legacy_proof = (qualify_legacy_order_native(previous=previous, **legacy_source)
                        if 'artifact_raw' in legacy_source else
                        qualify_legacy_order(previous=previous, **legacy_source))
        prior = legacy_proof["binding"]
        need(prior["source_run_id"].rsplit("-", 1)[0] == previous["source_run_id"],
             "LEGACY_PROOF_RUN_MISMATCH")
    if newer["source_run_id"] == prior["source_run_id"] and legacy:
        return "NOOP_LEGACY_SAME_ATTEMPT"
    if newer["source_run_id"] == prior["source_run_id"]:
        need(newer == prior and new.get("providers") == previous.get("providers")
             and new.get("failed_attempt") == previous.get("failed_attempt"),
             "SAME_ATTEMPT_CONFLICT")
        return "NOOP_IDENTICAL_ATTEMPT"
    n, p = dt(newer["capture_recorded_at_utc"]), dt(prior["capture_recorded_at_utc"])
    if n < p:
        return "NOOP_OLDER_CAPTURE"
    if n == p:
        return "HOLD_EQUAL_CLOCK_DIFFERENT_ATTEMPT"
    return "WRITE_NEWER_BOUND"
