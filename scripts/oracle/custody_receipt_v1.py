#!/usr/bin/env python3
"""PROJECT ORACLE #722 custody transport, Option A: a run-bound settlement receipt.

Contract ORACLE_SETTLEMENT_RECEIPT_v1. After the ORACLE settlement evidence is on
main, one owner-gated workflow step (drafted, not applied, under
research/oracle/custody_transport_a/) posts one canonical comment per settled
target. A later reader verifies that comment, fail closed:

  (a) it is the Actions bot's own comment, posted through the Actions app and
      never edited, at the expected issue;
  (b) its body is the exact canonical rendering of a strict schema (duplicate,
      unknown and missing keys are refused);
  (c) GET actions/runs/{run_id}: workflow path/id/name, head, run_attempt,
      event, conclusion success, head_branch main, repository;
  (d) GET actions/runs/{run_id}/attempts/{n}/jobs: the named job and the named
      receipt step succeeded, and the comment was created inside that step;
  (e) the evidence and raw bytes read from a pinned snapshot of main recompute
      to the git blob and SHA-256 the receipt names, and the run head is an
      ancestor of that snapshot;
  (f) admission: the exact unedited CN publication receipt the binding names,
      and GET actions/runs/{pages_run_id} of the forecast issuer's Pages run
      (workflow, head == site_checkout_sha, main, attempt, event, success, the
      publication comment inside that run);
  (g) every observation in the evidence was retrieved inside the settlement
      job, before its receipt step (evidence from another run cannot be
      re-attested by a later run);

and returns the four pins read_verified_oracle_settlement(...) expects.

What this does NOT prove: GitHub does not say which run created a comment, so a
different workflow on main that posts inside the named step's time window would
pass (the same residual the S1 executor_post check documents). Option B
(artifact attestations) closes that and needs a permission change.

Pure code. No network, credential, price request, activation or authority. The
read-only API client and the snapshot reader are injected by the caller; the
`plan` CLI only reads files and writes the receipt bodies it is asked to plan.

The `stage` CLI (owner-gated commit step, drafted, not applied) is the only part
that runs a command: two local index commands in the checked-out tree (status,
add of exact paths), only with the switch exactly '1', and only after every
target the run-bound produced list names has verified complete. A refusal adds
nothing and leaves no ORACLE path in the index.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Mapping, Protocol

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.learning import forecast_settlement_price_owner as owner  # noqa: E402

RECEIPT_CONTRACT = "ORACLE_SETTLEMENT_RECEIPT_v1"
PRODUCED_CONTRACT = "ORACLE_SETTLEMENT_PRODUCED_v1"
PRODUCER_VERSION = "FORECAST_SETTLEMENT_ORACLE_PRODUCER_v1"
RECEIPT_AUTHORITY = "CUSTODY_TRANSPORT_ONLY_NO_SETTLEMENT_SKILL_OR_PORTFOLIO_AUTHORITY"
POSTED_LOG_TOKEN = "ORACLE_SETTLEMENT_RECEIPT_POSTED_v1"
PUBLICATION_MARKER = "<!-- CN_MONDAY_PAGES_DELIVERY_v1:"

ACTIONS_BOT = {"login": "github-actions[bot]", "id": 41898282, "type": "Bot"}
ACTIONS_APP_SLUG = "github-actions"
MAIN = "main"
EVENT_UNIVERSE = frozenset({"schedule", "workflow_dispatch"})
# Events that may run the forecast issuer's publication workflow. Never a pull_request-family event.
ISSUER_EVENT_UNIVERSE = frozenset({"push", "repository_dispatch", "workflow_dispatch", "schedule", "workflow_run"})

# Same paths and legs as the original owner (a test pins the equality).
EVIDENCE_ROOT = "research/framework_memory/settlement_evidence/oracle"
RAW_ROOT = "research/framework_memory/settlement_raw/oracle"
STAGE_ROOTS = (EVIDENCE_ROOT, RAW_ROOT)
# The one followup switch, read as the existing consumer reads it (strategic_compass_outcomes):
# only the exact string '1' is on.
FOLLOWUP_SWITCH = "CN_ORACLE_RECEIPT_FOLLOWUP"
LEGS = {"BTC": ("BTCUSDT",), "ETH": ("ETHUSDT",), "ETHBTC": ("BTCUSDT", "ETHUSDT")}
EVIDENCE_LIMIT = 262144
RAW_LIMIT = 100000
BODY_LIMIT = 16000

RECEIPT_KEYS = frozenset({
    "contract", "repository", "workflow_path", "run_id", "run_attempt", "job", "event", "head_sha",
    "evidence_path", "evidence_git_blob", "evidence_bytes_sha256", "raw_legs", "target_key",
    "target_at_utc", "binding_sha256", "admission", "producer_version", "authority",
})
EVIDENCE_KEYS = frozenset({"contract", "owner_contract", "settlement_contract_version", "oracle_binding",
                           "admission", "legs", "authority", "evidence_sha256"})

ERROR_CODES = frozenset({
    "ORACLE_CUSTODY_ARGUMENT_INVALID",
    "ORACLE_CUSTODY_EXPECTED_INVALID",
    "ORACLE_CUSTODY_API_PATH_INVALID",
    "ORACLE_CUSTODY_API_UNAVAILABLE",
    "ORACLE_CUSTODY_API_RESPONSE_INVALID",
    "ORACLE_CUSTODY_API_BUDGET_EXHAUSTED",
    "ORACLE_CUSTODY_PAGE_INVALID",
    "ORACLE_CUSTODY_PAGE_LIMIT",
    "ORACLE_CUSTODY_RECEIPT_AMBIGUOUS",
    "ORACLE_CUSTODY_COMMENT_INVALID",
    "ORACLE_CUSTODY_COMMENT_AUTHOR_INVALID",
    "ORACLE_CUSTODY_COMMENT_EDITED",
    "ORACLE_CUSTODY_COMMENT_LOCATION_INVALID",
    "ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH",
    "ORACLE_CUSTODY_BODY_FORMAT_INVALID",
    "ORACLE_CUSTODY_BODY_DUPLICATE_KEY",
    "ORACLE_CUSTODY_BODY_UNKNOWN_KEY",
    "ORACLE_CUSTODY_BODY_MISSING_KEY",
    "ORACLE_CUSTODY_BODY_NOT_CANONICAL",
    "ORACLE_CUSTODY_RECEIPT_FIELD_INVALID",
    "ORACLE_CUSTODY_REPOSITORY_MISMATCH",
    "ORACLE_CUSTODY_WORKFLOW_MISMATCH",
    "ORACLE_CUSTODY_JOB_NAME_MISMATCH",
    "ORACLE_CUSTODY_EVENT_NOT_ALLOWED",
    "ORACLE_CUSTODY_ATTEMPT_NOT_ALLOWED",
    "ORACLE_CUSTODY_PRODUCER_NOT_ALLOWED",
    "ORACLE_CUSTODY_BINDING_MISMATCH",
    "ORACLE_CUSTODY_POSTED_BEFORE_TARGET",
    "ORACLE_CUSTODY_POSTED_AFTER_AS_OF",
    "ORACLE_CUSTODY_RESULT_AFTER_AS_OF",
    "ORACLE_CUSTODY_RUN_IDENTITY_MISMATCH",
    "ORACLE_CUSTODY_RUN_WORKFLOW_MISMATCH",
    "ORACLE_CUSTODY_RUN_HEAD_MISMATCH",
    "ORACLE_CUSTODY_RUN_NOT_MAIN",
    "ORACLE_CUSTODY_RUN_ATTEMPT_MISMATCH",
    "ORACLE_CUSTODY_RUN_EVENT_MISMATCH",
    "ORACLE_CUSTODY_RUN_NOT_SUCCESS",
    "ORACLE_CUSTODY_RUN_WINDOW_INVALID",
    "ORACLE_CUSTODY_JOBS_LISTING_INVALID",
    "ORACLE_CUSTODY_JOB_MISSING",
    "ORACLE_CUSTODY_JOB_AMBIGUOUS",
    "ORACLE_CUSTODY_JOB_IDENTITY_MISMATCH",
    "ORACLE_CUSTODY_JOB_NOT_SUCCESS",
    "ORACLE_CUSTODY_JOB_WINDOW_INVALID",
    "ORACLE_CUSTODY_STEP_MISSING",
    "ORACLE_CUSTODY_STEP_AMBIGUOUS",
    "ORACLE_CUSTODY_STEP_NOT_SUCCESS",
    "ORACLE_CUSTODY_STEP_WINDOW_INVALID",
    "ORACLE_CUSTODY_ADMISSION_MISMATCH",
    "ORACLE_CUSTODY_ADMISSION_UNVERIFIED",
    "ORACLE_CUSTODY_ISSUER_RUN_IDENTITY_MISMATCH",
    "ORACLE_CUSTODY_ISSUER_RUN_WORKFLOW_MISMATCH",
    "ORACLE_CUSTODY_ISSUER_RUN_NOT_MAIN",
    "ORACLE_CUSTODY_ISSUER_RUN_HEAD_MISMATCH",
    "ORACLE_CUSTODY_ISSUER_RUN_ATTEMPT_NOT_ALLOWED",
    "ORACLE_CUSTODY_ISSUER_RUN_EVENT_NOT_ALLOWED",
    "ORACLE_CUSTODY_ISSUER_RUN_NOT_SUCCESS",
    "ORACLE_CUSTODY_ISSUER_RUN_WINDOW_INVALID",
    "ORACLE_CUSTODY_EVIDENCE_NOT_FROM_RUN",
    "ORACLE_CUSTODY_SNAPSHOT_INVALID",
    "ORACLE_CUSTODY_SNAPSHOT_PATH_INVALID",
    "ORACLE_CUSTODY_SNAPSHOT_NOT_MAIN",
    "ORACLE_CUSTODY_SNAPSHOT_EVENT_DRIFT",
    "ORACLE_CUSTODY_SNAPSHOT_READ_FAILED",
    "ORACLE_CUSTODY_SNAPSHOT_BLOB_REPORT_MISMATCH",
    "ORACLE_CUSTODY_HEAD_NOT_ON_MAIN",
    "ORACLE_CUSTODY_EVIDENCE_BLOB_MISMATCH",
    "ORACLE_CUSTODY_EVIDENCE_SHA_MISMATCH",
    "ORACLE_CUSTODY_RAW_BLOB_MISMATCH",
    "ORACLE_CUSTODY_RAW_SHA_MISMATCH",
    "ORACLE_CUSTODY_EVIDENCE_CONTENT_INVALID",
    "ORACLE_CUSTODY_EVIDENCE_BINDING_MISMATCH",
    "ORACLE_CUSTODY_EVIDENCE_ADMISSION_MISMATCH",
    "ORACLE_CUSTODY_EVIDENCE_LEG_MISMATCH",
    "ORACLE_CUSTODY_TREE_READ_FAILED",
    "ORACLE_CUSTODY_PRODUCED_INVALID",
    "ORACLE_CUSTODY_PRODUCED_RUN_MISMATCH",
    "ORACLE_CUSTODY_STAGE_MANIFEST_MISSING",
    "ORACLE_CUSTODY_STAGE_TREE_NOT_CLEAN",
    "ORACLE_CUSTODY_STAGE_UNLISTED_PATH",
    "ORACLE_CUSTODY_STAGE_NOT_CREATED_THIS_RUN",
    "ORACLE_CUSTODY_STAGE_EVIDENCE_MISSING",
    "ORACLE_CUSTODY_STAGE_LEG_MISSING",
    "ORACLE_CUSTODY_STAGE_NOT_DUE",
    "ORACLE_CUSTODY_STAGE_GIT_FAILED",
    "ORACLE_CUSTODY_PLAN_CONFLICT",
    "ORACLE_CUSTODY_VERIFIER_FAILED",
})


class CustodyError(ValueError):
    """Typed fail-closed refusal. str(error) is exactly the code, so the
    existing consumer (settle_receipt_target) records it as the pending reason."""

    def __init__(self, code: str):
        if code not in ERROR_CODES:
            code = "ORACLE_CUSTODY_VERIFIER_FAILED"
        super().__init__(code)
        self.code = code


def _require(ok: Any, code: str) -> None:
    if not ok:
        raise CustodyError(code)


_HEX40 = re.compile(r"[0-9a-f]{40}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_TARGET_KEY = re.compile(r"CN([1-9][0-9]*)-([0-9a-f]{64})-(BTC|ETH|ETHBTC)-(14|21|28|30)d")
_API_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_ORACLE_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
_WORKFLOW_PATH = re.compile(r"\.github/workflows/[A-Za-z0-9._-]{1,100}\.ya?ml")
_JOB = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,99}")
_EVENT = re.compile(r"[a-z_]{1,40}")
_VERSION = re.compile(r"[A-Za-z0-9_.-]{1,100}")
_BODY = re.compile(r"<!-- ORACLE_SETTLEMENT_RECEIPT_v1:([^\s>]{1,200}) -->\n\n~~~json\n(\{[^\n]*\})\n~~~\n")
_API_PATHS = (
    re.compile(r"issues/[1-9][0-9]{0,9}/comments\?per_page=100&page=[1-9][0-9]?"),
    re.compile(r"issues/comments/[1-9][0-9]{0,19}"),
    re.compile(r"actions/runs/[1-9][0-9]{0,19}"),
    re.compile(r"actions/runs/[1-9][0-9]{0,19}/attempts/[1-9][0-9]{0,2}/jobs\?per_page=100"),
)


def _hex(value: Any, length: int) -> bool:
    return isinstance(value, str) and (_HEX40 if length == 40 else _HEX64).fullmatch(value) is not None


def _positive(value: Any) -> bool:
    return type(value) is int and value > 0


def _time(value: Any, code: str) -> datetime:
    _require(isinstance(value, str) and _API_TIME.fullmatch(value), code)
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def git_blob_sha1(raw: bytes) -> str:
    """The git object id of a blob with these bytes (what git hash-object prints)."""
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def _legs_for(target_key: str) -> tuple[str, ...]:
    match = _TARGET_KEY.fullmatch(target_key) if isinstance(target_key, str) else None
    _require(match, "ORACLE_CUSTODY_RECEIPT_FIELD_INVALID")
    return LEGS[match[3]]


def evidence_path(target_key: str) -> str:
    _legs_for(target_key)
    return f"{EVIDENCE_ROOT}/{target_key}.json"


_derived_evidence_path = evidence_path   # the builder's `evidence_path` argument shadows the name


def raw_path(target_key: str, symbol: str) -> str:
    _require(symbol in _legs_for(target_key), "ORACLE_CUSTODY_RECEIPT_FIELD_INVALID")
    return f"{RAW_ROOT}/{target_key}/{symbol}.json"


def receipt_marker(target_key: str) -> str:
    return f"<!-- {RECEIPT_CONTRACT}:{target_key} -->"


def _strict_json(raw: str | bytes, duplicate_code: str, invalid_code: str) -> Any:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise CustodyError(duplicate_code)
            result[key] = value
        return result

    def constant(_):
        raise CustodyError(invalid_code)

    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    except CustodyError:
        raise
    except (ValueError, TypeError, RecursionError):
        raise CustodyError(invalid_code) from None


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _render(receipt: Mapping[str, Any]) -> str:
    return f"{receipt_marker(receipt['target_key'])}\n\n~~~json\n{_canonical(receipt)}\n~~~\n"


# ---------------------------------------------------------------------------------------------- receipt contract
def _check_receipt_fields(r: Mapping[str, Any]) -> None:
    bad = "ORACLE_CUSTODY_RECEIPT_FIELD_INVALID"
    _require(r["contract"] == RECEIPT_CONTRACT and r["authority"] == RECEIPT_AUTHORITY, bad)
    _require(isinstance(r["repository"], str) and _REPOSITORY.fullmatch(r["repository"]), bad)
    _require(isinstance(r["workflow_path"], str) and _WORKFLOW_PATH.fullmatch(r["workflow_path"]), bad)
    _require(_positive(r["run_id"]) and _positive(r["run_attempt"]) and r["run_attempt"] <= 100, bad)
    _require(isinstance(r["job"], str) and _JOB.fullmatch(r["job"]), bad)
    _require(isinstance(r["event"], str) and _EVENT.fullmatch(r["event"]), bad)
    _require(_hex(r["head_sha"], 40) and _hex(r["evidence_git_blob"], 40), bad)
    _require(_hex(r["evidence_bytes_sha256"], 64) and _hex(r["binding_sha256"], 64), bad)
    symbols = _legs_for(r["target_key"])
    _require(isinstance(r["target_at_utc"], str) and _ORACLE_TIME.fullmatch(r["target_at_utc"]), bad)
    _require(r["evidence_path"] == evidence_path(r["target_key"]), bad)
    legs = r["raw_legs"]
    _require(isinstance(legs, dict) and set(legs) == set(symbols), bad)
    for symbol in symbols:
        leg = legs[symbol]
        _require(isinstance(leg, dict) and set(leg) == {"path", "git_blob", "sha256"}, bad)
        _require(leg["path"] == raw_path(r["target_key"], symbol), bad)
        _require(_hex(leg["git_blob"], 40) and _hex(leg["sha256"], 64), bad)
    admission = r["admission"]
    _require(isinstance(admission, dict) and set(admission) == {"receipt_id", "receipt_sha256"}, bad)
    _require(_positive(admission["receipt_id"]) and _hex(admission["receipt_sha256"], 64), bad)
    _require(isinstance(r["producer_version"], str) and _VERSION.fullmatch(r["producer_version"]), bad)


def build_settlement_receipt(*, repository: str, workflow_path: str, run_id: int, run_attempt: int, job: str,
                             event: str, head_sha: str, evidence_git_blob: str, evidence_bytes_sha256: str,
                             raw_legs: Mapping[str, Mapping[str, str]], target_key: str, target_at_utc: str,
                             binding_sha256: str, admission: Mapping[str, Any],
                             producer_version: str = PRODUCER_VERSION, evidence_path: str | None = None) -> str:
    """The canonical ORACLE_SETTLEMENT_RECEIPT_v1 comment body. Deterministic:
    the same inputs always give byte-identical output. raw_legs maps each leg
    symbol to {"git_blob", "sha256"}; paths are derived from the target key."""
    bad = "ORACLE_CUSTODY_RECEIPT_FIELD_INVALID"
    _require(isinstance(raw_legs, Mapping) and all(isinstance(v, Mapping) for v in raw_legs.values()), bad)
    _require(isinstance(admission, Mapping), bad)
    derived = _derived_evidence_path(target_key)
    _require(evidence_path is None or evidence_path == derived, bad)
    receipt = {
        "contract": RECEIPT_CONTRACT, "repository": repository, "workflow_path": workflow_path,
        "run_id": run_id, "run_attempt": run_attempt, "job": job, "event": event, "head_sha": head_sha,
        "evidence_path": derived, "evidence_git_blob": evidence_git_blob,
        "evidence_bytes_sha256": evidence_bytes_sha256,
        "raw_legs": {symbol: {"path": raw_path(target_key, symbol) if symbol in _legs_for(target_key) else "",
                              "git_blob": leg.get("git_blob"), "sha256": leg.get("sha256")}
                     for symbol, leg in raw_legs.items()},
        "target_key": target_key, "target_at_utc": target_at_utc, "binding_sha256": binding_sha256,
        "admission": {"receipt_id": admission.get("receipt_id"), "receipt_sha256": admission.get("receipt_sha256")},
        "producer_version": producer_version, "authority": RECEIPT_AUTHORITY,
    }
    _require(set(admission) == {"receipt_id", "receipt_sha256"}, bad)
    _check_receipt_fields(receipt)
    body = _render(receipt)
    _require(len(body) <= BODY_LIMIT, bad)
    return body


def parse_settlement_receipt(body: Any) -> dict[str, Any]:
    """Strictly parse a comment body. The body must be byte-identical to the
    builder's rendering of what it parses to."""
    _require(isinstance(body, str) and 0 < len(body) <= BODY_LIMIT, "ORACLE_CUSTODY_BODY_FORMAT_INVALID")
    match = _BODY.fullmatch(body)
    _require(match, "ORACLE_CUSTODY_BODY_FORMAT_INVALID")
    receipt = _strict_json(match[2], "ORACLE_CUSTODY_BODY_DUPLICATE_KEY", "ORACLE_CUSTODY_BODY_FORMAT_INVALID")
    _require(isinstance(receipt, dict), "ORACLE_CUSTODY_BODY_FORMAT_INVALID")
    _require(not set(receipt) - RECEIPT_KEYS, "ORACLE_CUSTODY_BODY_UNKNOWN_KEY")
    _require(not RECEIPT_KEYS - set(receipt), "ORACLE_CUSTODY_BODY_MISSING_KEY")
    _check_receipt_fields(receipt)
    _require(match[1] == receipt["target_key"], "ORACLE_CUSTODY_BODY_FORMAT_INVALID")
    _require(_render(receipt) == body, "ORACLE_CUSTODY_BODY_NOT_CANONICAL")
    return receipt


# ------------------------------------------------------------------------------------------------- policy
@dataclass(frozen=True)
class ExpectedCustody:
    """Static verifier policy. Strict by default: attempt 1 only, schedule or
    workflow_dispatch only (never a pull_request-family event), head on main.
    The issuer_* fields name the forecast issuer's publication workflow (the
    run whose id the binding carries as pages_run_id); attempt 1 only."""

    repository: str
    receipt_issue: int
    workflow_path: str
    workflow_id: int
    workflow_name: str
    job_name: str
    step_name: str
    admission_issue: int
    issuer_workflow_path: str
    issuer_workflow_id: int
    issuer_workflow_name: str
    allowed_events: frozenset = frozenset({"schedule", "workflow_dispatch"})
    allowed_attempts: frozenset = frozenset({1})
    issuer_events: frozenset = frozenset({"push", "repository_dispatch", "workflow_dispatch"})
    issuer_attempts: frozenset = frozenset({1})
    producer_versions: frozenset = frozenset({PRODUCER_VERSION})
    post_slack_seconds: int = 120
    max_comment_pages: int = 20

    def __post_init__(self) -> None:
        bad = "ORACLE_CUSTODY_EXPECTED_INVALID"
        _require(isinstance(self.repository, str) and _REPOSITORY.fullmatch(self.repository), bad)
        _require(_positive(self.receipt_issue) and _positive(self.admission_issue) and _positive(self.workflow_id), bad)
        _require(isinstance(self.workflow_path, str) and _WORKFLOW_PATH.fullmatch(self.workflow_path), bad)
        _require(isinstance(self.workflow_name, str) and 0 < len(self.workflow_name) <= 200, bad)
        _require(isinstance(self.issuer_workflow_path, str) and _WORKFLOW_PATH.fullmatch(self.issuer_workflow_path)
                 and self.issuer_workflow_path != self.workflow_path, bad)
        _require(_positive(self.issuer_workflow_id) and self.issuer_workflow_id != self.workflow_id, bad)
        _require(isinstance(self.issuer_workflow_name, str) and 0 < len(self.issuer_workflow_name) <= 200, bad)
        _require(isinstance(self.issuer_events, frozenset) and self.issuer_events
                 and self.issuer_events <= ISSUER_EVENT_UNIVERSE, bad)
        _require(isinstance(self.issuer_attempts, frozenset) and self.issuer_attempts
                 and all(_positive(a) and a <= 100 for a in self.issuer_attempts), bad)
        _require(isinstance(self.job_name, str) and _JOB.fullmatch(self.job_name), bad)
        _require(isinstance(self.step_name, str) and 0 < len(self.step_name) <= 200, bad)
        _require(isinstance(self.allowed_events, frozenset) and self.allowed_events
                 and self.allowed_events <= EVENT_UNIVERSE, bad)
        _require(isinstance(self.allowed_attempts, frozenset) and self.allowed_attempts
                 and all(_positive(a) and a <= 100 for a in self.allowed_attempts), bad)
        _require(isinstance(self.producer_versions, frozenset) and self.producer_versions
                 and all(isinstance(v, str) and _VERSION.fullmatch(v) for v in self.producer_versions), bad)
        _require(type(self.post_slack_seconds) is int and 0 <= self.post_slack_seconds <= 600, bad)
        _require(type(self.max_comment_pages) is int and 1 <= self.max_comment_pages <= 50, bad)


# The production policy an integrator would pass. Inert until someone does.
COMPASS_OUTCOMES_RECEIPTS = ExpectedCustody(
    repository="Donh91/Investering-Framework-Archive-v1",
    receipt_issue=722,
    workflow_path=".github/workflows/compass-outcomes.yml",
    workflow_id=359941388,
    workflow_name="Official Compass Outcomes",
    job_name="mature",
    step_name="Post ORACLE settlement custody receipts",
    admission_issue=1593,
    # Read back 2026-12-08: GET actions/workflows/cycle-navigator-pages.yml and run 47801159128 (W50 publication).
    issuer_workflow_path=".github/workflows/cycle-navigator-pages.yml",
    issuer_workflow_id=356736773,
    issuer_workflow_name="Deploy Cycle Navigator to GitHub Pages",
)


# ------------------------------------------------------------------------------------------------ injected readers
class ReadOnlyApi(Protocol):
    """GET-only JSON reader. `path` is relative to repos/{expected.repository}/."""

    def get_json(self, path: str) -> Any: ...


class PinnedSnapshot(Protocol):
    """One immutable commit of main. read_object returns an object with .path,
    .commit_sha, .raw (bytes) and .git_blob_sha, like truth_integrity.GitHubObject."""

    repository: str
    commit_sha: str

    def read_object(self, path: str) -> Any: ...

    def is_ancestor(self, candidate_sha: str) -> bool: ...


@dataclass(frozen=True)
class ReaderSnapshot:
    """Adapter for a truth_integrity-style Reader: reader(path, commit_sha) ->
    GitHubObject. ancestry(candidate_sha, commit_sha) -> bool must answer from
    the same object store. Both are supplied by the trusted caller."""

    repository: str
    commit_sha: str
    reader: Callable[[str, str], Any]
    ancestry: Callable[[str, str], bool]

    def read_object(self, path: str) -> Any:
        return self.reader(path, self.commit_sha)

    def is_ancestor(self, candidate_sha: str) -> bool:
        return self.ancestry(candidate_sha, self.commit_sha)


def api_get(api: ReadOnlyApi, path: str) -> Any:
    """Fixed GET endpoints only; any transport failure is a typed refusal."""
    _require(isinstance(path, str) and any(p.fullmatch(path) for p in _API_PATHS), "ORACLE_CUSTODY_API_PATH_INVALID")
    try:
        return api.get_json(path)
    except CustodyError:
        raise
    except Exception:
        raise CustodyError("ORACLE_CUSTODY_API_UNAVAILABLE") from None


def _is_bot(user: Any) -> bool:
    return isinstance(user, Mapping) and all(user.get(k) == v for k, v in ACTIONS_BOT.items())


def _via_actions_app(comment: Mapping[str, Any]) -> bool:
    app = comment.get("performed_via_github_app")
    return isinstance(app, Mapping) and app.get("slug") == ACTIONS_APP_SLUG


def _comment_url(repository: str, issue: int, comment_id: int) -> str:
    return f"https://github.com/{repository}/issues/{issue}#issuecomment-{comment_id}"


def _full_name(value: Any) -> Any:
    return value.get("full_name") if isinstance(value, Mapping) else None


def _within(moment: datetime, start: datetime, end: datetime, slack: timedelta) -> bool:
    return start - slack <= moment <= end + slack


def list_receipt_comments(api: ReadOnlyApi, expected: ExpectedCustody) -> list:
    rows: list = []
    for page in range(1, expected.max_comment_pages + 1):
        batch = api_get(api, f"issues/{expected.receipt_issue}/comments?per_page=100&page={page}")
        _require(isinstance(batch, list) and len(batch) <= 100, "ORACLE_CUSTODY_PAGE_INVALID")
        rows.extend(batch)
        if len(batch) < 100:
            return rows
    raise CustodyError("ORACLE_CUSTODY_PAGE_LIMIT")


# ------------------------------------------------------------------------------------------------------ result
@dataclass(frozen=True)
class CustodyResult:
    binding_sha256: str
    admission_receipt_id: int
    admission_receipt_sha256: str
    evidence_bytes_sha256: str
    raw_sha256: tuple[tuple[str, str], ...]
    receipt_comment_id: int
    receipt_body_sha256: str
    run_id: int
    run_attempt: int
    job_id: int
    head_sha: str
    snapshot_commit_sha: str
    evidence_path: str
    evidence_git_blob: str

    def as_pins(self) -> dict[str, Any]:
        """Exactly what read_verified_oracle_settlement's authenticated_custody
        callable must return (a fresh dict each call)."""
        return {"binding_sha256": self.binding_sha256,
                "admission": {"receipt_id": self.admission_receipt_id,
                              "receipt_sha256": self.admission_receipt_sha256},
                "evidence_bytes_sha256": self.evidence_bytes_sha256,
                "raw_sha256": dict(self.raw_sha256)}


# ---------------------------------------------------------------------------------------------------- verifier
def verify_settlement_receipt(comment: Any, api: ReadOnlyApi, expected: ExpectedCustody, *,
                              binding: Mapping[str, Any], snapshot: PinnedSnapshot,
                              as_of: datetime) -> CustodyResult:
    """Verify one receipt comment for one exact binding. Raises CustodyError."""
    try:
        return _verify(comment, api, expected, binding, snapshot, as_of)
    except CustodyError:
        raise
    except Exception:
        raise CustodyError("ORACLE_CUSTODY_VERIFIER_FAILED") from None


def _pinned(snapshot: PinnedSnapshot, path: str, blob: str, digest: str, limit: int,
            blob_code: str, sha_code: str) -> bytes:
    try:
        obj = snapshot.read_object(path)
    except CustodyError:
        raise
    except Exception:
        raise CustodyError("ORACLE_CUSTODY_SNAPSHOT_READ_FAILED") from None
    _require(getattr(obj, "path", None) == path and getattr(obj, "commit_sha", None) == snapshot.commit_sha,
             "ORACLE_CUSTODY_SNAPSHOT_INVALID")
    raw = getattr(obj, "raw", None)
    _require(isinstance(raw, bytes) and 0 < len(raw) <= limit, "ORACLE_CUSTODY_SNAPSHOT_INVALID")
    _require(git_blob_sha1(raw) == blob, blob_code)
    _require(_sha256(raw) == digest, sha_code)
    _require(getattr(obj, "git_blob_sha", None) == blob, "ORACLE_CUSTODY_SNAPSHOT_BLOB_REPORT_MISMATCH")
    return raw


def check_publication_admission(publication: Any, expected: ExpectedCustody, binding: Mapping[str, Any]) -> dict:
    """Admission v1: the exact, unedited CN publication receipt comment the
    binding names, posted by the Actions bot through the Actions app on the
    admission issue. Returns {"receipt_id", "receipt_sha256"} (SHA-256 of the
    UTF-8 body). Shared by the producer and the verifier, so both agree."""
    bad = "ORACLE_CUSTODY_ADMISSION_UNVERIFIED"
    rid = binding.get("receipt_id") if isinstance(binding, Mapping) else None
    _require(_positive(rid) and isinstance(binding.get("week"), str), "ORACLE_CUSTODY_ARGUMENT_INVALID")
    _require(isinstance(publication, Mapping) and publication.get("id") == rid, bad)
    _require(_is_bot(publication.get("user")) and _via_actions_app(publication), bad)
    _time(publication.get("created_at"), bad)
    _require(publication.get("updated_at") == publication.get("created_at"), bad)
    _require(publication.get("html_url") == _comment_url(expected.repository, expected.admission_issue, rid), bad)
    body = publication.get("body")
    _require(isinstance(body, str) and body.startswith(f"{PUBLICATION_MARKER}{binding['week']} -->"), bad)
    return {"receipt_id": rid, "receipt_sha256": _sha256(body.encode("utf-8"))}


def _verify_issuer_run(api: ReadOnlyApi, expected: ExpectedCustody, binding: Mapping[str, Any],
                       published: datetime, slack: timedelta) -> None:
    """The forecast issuer's publication run (the binding's pages_run_id)."""
    repo, run_id = expected.repository, binding["pages_run_id"]
    run = api_get(api, f"actions/runs/{run_id}")
    _require(isinstance(run, Mapping) and run.get("id") == run_id, "ORACLE_CUSTODY_ISSUER_RUN_IDENTITY_MISMATCH")
    _require(_full_name(run.get("repository")) == repo and _full_name(run.get("head_repository")) == repo,
             "ORACLE_CUSTODY_ISSUER_RUN_IDENTITY_MISMATCH")
    _require(run.get("path") == expected.issuer_workflow_path and run.get("workflow_id") == expected.issuer_workflow_id
             and run.get("name") == expected.issuer_workflow_name, "ORACLE_CUSTODY_ISSUER_RUN_WORKFLOW_MISMATCH")
    _require(run.get("head_branch") == MAIN, "ORACLE_CUSTODY_ISSUER_RUN_NOT_MAIN")
    _require(run.get("head_sha") == binding["site_checkout_sha"], "ORACLE_CUSTODY_ISSUER_RUN_HEAD_MISMATCH")
    _require(run.get("run_attempt") in expected.issuer_attempts, "ORACLE_CUSTODY_ISSUER_RUN_ATTEMPT_NOT_ALLOWED")
    _require(run.get("event") in expected.issuer_events, "ORACLE_CUSTODY_ISSUER_RUN_EVENT_NOT_ALLOWED")
    _require(run.get("status") == "completed" and run.get("conclusion") == "success",
             "ORACLE_CUSTODY_ISSUER_RUN_NOT_SUCCESS")
    start = _time(run.get("run_started_at"), "ORACLE_CUSTODY_ISSUER_RUN_WINDOW_INVALID")
    end = _time(run.get("updated_at"), "ORACLE_CUSTODY_ISSUER_RUN_WINDOW_INVALID")
    _require(_within(published, start, end, slack), "ORACLE_CUSTODY_ISSUER_RUN_WINDOW_INVALID")


def _verify(comment, api, expected, binding, snapshot, as_of) -> CustodyResult:
    _require(isinstance(expected, ExpectedCustody), "ORACLE_CUSTODY_EXPECTED_INVALID")
    _require(isinstance(binding, Mapping) and isinstance(binding.get("target_key"), str)
             and isinstance(binding.get("target_at_utc"), str) and _positive(binding.get("receipt_id"))
             and isinstance(binding.get("week"), str) and _positive(binding.get("pages_run_id"))
             and _hex(binding.get("site_checkout_sha"), 40), "ORACLE_CUSTODY_ARGUMENT_INVALID")
    _require(isinstance(as_of, datetime) and as_of.utcoffset() is not None, "ORACLE_CUSTODY_ARGUMENT_INVALID")
    repo, slack = expected.repository, timedelta(seconds=expected.post_slack_seconds)

    # (a) comment provenance, from the listing object itself.
    _require(isinstance(comment, Mapping) and _positive(comment.get("id")), "ORACLE_CUSTODY_COMMENT_INVALID")
    cid = comment["id"]
    _require(_is_bot(comment.get("user")), "ORACLE_CUSTODY_COMMENT_AUTHOR_INVALID")
    _require(_via_actions_app(comment), "ORACLE_CUSTODY_COMMENT_AUTHOR_INVALID")
    posted = _time(comment.get("created_at"), "ORACLE_CUSTODY_COMMENT_INVALID")
    _require(comment.get("updated_at") == comment.get("created_at"), "ORACLE_CUSTODY_COMMENT_EDITED")
    _require(comment.get("html_url") == _comment_url(repo, expected.receipt_issue, cid),
             "ORACLE_CUSTODY_COMMENT_LOCATION_INVALID")
    body = comment.get("body")

    # (b) canonical body.
    receipt = parse_settlement_receipt(body)

    # Policy and binding, before any further read.
    _require(receipt["repository"] == repo, "ORACLE_CUSTODY_REPOSITORY_MISMATCH")
    _require(receipt["workflow_path"] == expected.workflow_path, "ORACLE_CUSTODY_WORKFLOW_MISMATCH")
    _require(receipt["job"] == expected.job_name, "ORACLE_CUSTODY_JOB_NAME_MISMATCH")
    _require(receipt["event"] in expected.allowed_events, "ORACLE_CUSTODY_EVENT_NOT_ALLOWED")
    _require(receipt["run_attempt"] in expected.allowed_attempts, "ORACLE_CUSTODY_ATTEMPT_NOT_ALLOWED")
    _require(receipt["producer_version"] in expected.producer_versions, "ORACLE_CUSTODY_PRODUCER_NOT_ALLOWED")
    _require(receipt["target_key"] == binding["target_key"], "ORACLE_CUSTODY_BINDING_MISMATCH")
    _require(receipt["target_at_utc"] == binding["target_at_utc"], "ORACLE_CUSTODY_BINDING_MISMATCH")
    _require(receipt["binding_sha256"] == owner.digest(dict(binding)), "ORACLE_CUSTODY_BINDING_MISMATCH")
    target = owner.parse_dt(receipt["target_at_utc"])
    _require(posted >= target, "ORACLE_CUSTODY_POSTED_BEFORE_TARGET")
    _require(posted <= as_of, "ORACLE_CUSTODY_POSTED_AFTER_AS_OF")
    rid, attempt, head = receipt["run_id"], receipt["run_attempt"], receipt["head_sha"]

    # The listing is not trusted alone: read the same comment back by id.
    again = api_get(api, f"issues/comments/{cid}")
    _require(isinstance(again, Mapping) and _is_bot(again.get("user")) and _via_actions_app(again)
             and all(again.get(k) == comment.get(k) for k in ("id", "body", "created_at", "updated_at", "html_url")),
             "ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH")

    # (c) run readback. This is the run's latest attempt, so any rerun invalidates an earlier receipt.
    run = api_get(api, f"actions/runs/{rid}")
    _require(isinstance(run, Mapping) and run.get("id") == rid, "ORACLE_CUSTODY_RUN_IDENTITY_MISMATCH")
    _require(_full_name(run.get("repository")) == repo, "ORACLE_CUSTODY_RUN_IDENTITY_MISMATCH")
    _require(_full_name(run.get("head_repository")) == repo, "ORACLE_CUSTODY_RUN_IDENTITY_MISMATCH")
    _require(run.get("path") == expected.workflow_path, "ORACLE_CUSTODY_RUN_WORKFLOW_MISMATCH")
    _require(run.get("workflow_id") == expected.workflow_id, "ORACLE_CUSTODY_RUN_WORKFLOW_MISMATCH")
    _require(run.get("name") == expected.workflow_name, "ORACLE_CUSTODY_RUN_WORKFLOW_MISMATCH")
    _require(run.get("head_sha") == head, "ORACLE_CUSTODY_RUN_HEAD_MISMATCH")
    _require(run.get("head_branch") == MAIN, "ORACLE_CUSTODY_RUN_NOT_MAIN")
    _require(run.get("run_attempt") == attempt, "ORACLE_CUSTODY_RUN_ATTEMPT_MISMATCH")
    _require(run.get("event") == receipt["event"], "ORACLE_CUSTODY_RUN_EVENT_MISMATCH")
    _require(run.get("status") == "completed", "ORACLE_CUSTODY_RUN_NOT_SUCCESS")
    _require(run.get("conclusion") == "success", "ORACLE_CUSTODY_RUN_NOT_SUCCESS")
    run_start = _time(run.get("run_started_at"), "ORACLE_CUSTODY_RUN_WINDOW_INVALID")
    run_end = _time(run.get("updated_at"), "ORACLE_CUSTODY_RUN_WINDOW_INVALID")
    _require(_within(posted, run_start, run_end, slack), "ORACLE_CUSTODY_RUN_WINDOW_INVALID")

    # (d) jobs of exactly that attempt: named job and receipt step, comment inside the step.
    page = api_get(api, f"actions/runs/{rid}/attempts/{attempt}/jobs?per_page=100")
    jobs = page.get("jobs") if isinstance(page, Mapping) else None
    _require(isinstance(jobs, list) and len(jobs) <= 100 and page.get("total_count") == len(jobs),
             "ORACLE_CUSTODY_JOBS_LISTING_INVALID")
    named = [j for j in jobs if isinstance(j, Mapping) and j.get("name") == expected.job_name]
    _require(named, "ORACLE_CUSTODY_JOB_MISSING")
    _require(len(named) == 1, "ORACLE_CUSTODY_JOB_AMBIGUOUS")
    job = named[0]
    _require(_positive(job.get("id")) and job.get("run_id") == rid, "ORACLE_CUSTODY_JOB_IDENTITY_MISMATCH")
    _require(job.get("run_attempt") == attempt, "ORACLE_CUSTODY_JOB_IDENTITY_MISMATCH")
    _require(job.get("head_sha") == head and job.get("head_branch") == MAIN, "ORACLE_CUSTODY_JOB_IDENTITY_MISMATCH")
    _require(job.get("status") == "completed", "ORACLE_CUSTODY_JOB_NOT_SUCCESS")
    _require(job.get("conclusion") == "success", "ORACLE_CUSTODY_JOB_NOT_SUCCESS")
    job_start = _time(job.get("started_at"), "ORACLE_CUSTODY_JOB_WINDOW_INVALID")
    job_end = _time(job.get("completed_at"), "ORACLE_CUSTODY_JOB_WINDOW_INVALID")
    _require(_within(posted, job_start, job_end, slack), "ORACLE_CUSTODY_JOB_WINDOW_INVALID")
    steps = job.get("steps")
    _require(isinstance(steps, list), "ORACLE_CUSTODY_STEP_MISSING")
    named_steps = [s for s in steps if isinstance(s, Mapping) and s.get("name") == expected.step_name]
    _require(named_steps, "ORACLE_CUSTODY_STEP_MISSING")
    _require(len(named_steps) == 1, "ORACLE_CUSTODY_STEP_AMBIGUOUS")
    receipt_step = named_steps[0]
    _require(receipt_step.get("status") == "completed", "ORACLE_CUSTODY_STEP_NOT_SUCCESS")
    _require(receipt_step.get("conclusion") == "success", "ORACLE_CUSTODY_STEP_NOT_SUCCESS")
    step_start = _time(receipt_step.get("started_at"), "ORACLE_CUSTODY_STEP_WINDOW_INVALID")
    step_end = _time(receipt_step.get("completed_at"), "ORACLE_CUSTODY_STEP_WINDOW_INVALID")
    _require(_within(posted, step_start, step_end, slack), "ORACLE_CUSTODY_STEP_WINDOW_INVALID")
    # GitHub's currently-successful readback is not evidence known at an earlier cutoff.
    # Run updated_at is a conservative upper bound on when terminal status was observable.
    _require(max(run_end, job_end, step_end) <= as_of, "ORACLE_CUSTODY_RESULT_AFTER_AS_OF")

    # (f) admission v1: the exact CN publication receipt the binding names, then its issuer's Pages run.
    admission = receipt["admission"]
    _require(admission["receipt_id"] == binding["receipt_id"], "ORACLE_CUSTODY_ADMISSION_MISMATCH")
    publication = api_get(api, f"issues/comments/{admission['receipt_id']}")
    authenticated = check_publication_admission(publication, expected, binding)
    _require(authenticated["receipt_sha256"] == admission["receipt_sha256"], "ORACLE_CUSTODY_ADMISSION_MISMATCH")
    _verify_issuer_run(api, expected, binding, _time(publication["created_at"], "ORACLE_CUSTODY_ADMISSION_UNVERIFIED"),
                       slack)

    # (e) pinned snapshot of main: ancestry and exact bytes.
    _require(getattr(snapshot, "repository", None) == repo and _hex(getattr(snapshot, "commit_sha", None), 40),
             "ORACLE_CUSTODY_SNAPSHOT_INVALID")
    try:
        on_main = snapshot.is_ancestor(head)
    except Exception:
        raise CustodyError("ORACLE_CUSTODY_SNAPSHOT_READ_FAILED") from None
    _require(on_main is True, "ORACLE_CUSTODY_HEAD_NOT_ON_MAIN")
    evidence_raw = _pinned(snapshot, receipt["evidence_path"], receipt["evidence_git_blob"],
                           receipt["evidence_bytes_sha256"], EVIDENCE_LIMIT,
                           "ORACLE_CUSTODY_EVIDENCE_BLOB_MISMATCH", "ORACLE_CUSTODY_EVIDENCE_SHA_MISMATCH")
    symbols = _legs_for(receipt["target_key"])
    for symbol in symbols:
        leg = receipt["raw_legs"][symbol]
        _pinned(snapshot, leg["path"], leg["git_blob"], leg["sha256"], RAW_LIMIT,
                "ORACLE_CUSTODY_RAW_BLOB_MISMATCH", "ORACLE_CUSTODY_RAW_SHA_MISMATCH")

    # The authenticated evidence must agree with the receipt it was attested under.
    evidence = _strict_json(evidence_raw, "ORACLE_CUSTODY_EVIDENCE_CONTENT_INVALID",
                            "ORACLE_CUSTODY_EVIDENCE_CONTENT_INVALID")
    _require(isinstance(evidence, dict) and set(evidence) == EVIDENCE_KEYS, "ORACLE_CUSTODY_EVIDENCE_CONTENT_INVALID")
    _require(evidence["contract"] == owner.ORACLE_EVIDENCE_CONTRACT
             and evidence["owner_contract"] == owner.OWNER_CONTRACT, "ORACLE_CUSTODY_EVIDENCE_CONTENT_INVALID")
    _require(isinstance(evidence["oracle_binding"], dict)
             and owner.digest(evidence["oracle_binding"]) == receipt["binding_sha256"],
             "ORACLE_CUSTODY_EVIDENCE_BINDING_MISMATCH")
    _require(owner.digest(evidence["admission"]) == owner.digest(admission), "ORACLE_CUSTODY_EVIDENCE_ADMISSION_MISMATCH")
    legs = evidence["legs"]
    _require(isinstance(legs, dict) and set(legs) == set(symbols)
             and all(isinstance(legs[s], dict) for s in symbols), "ORACLE_CUSTODY_EVIDENCE_CONTENT_INVALID")
    for symbol in symbols:
        _require(legs[symbol].get("source_raw_sha256") == receipt["raw_legs"][symbol]["sha256"],
                 "ORACLE_CUSTODY_EVIDENCE_LEG_MISMATCH")
        # (g) the observation was made inside THIS job, before its receipt step. Evidence retrieved in
        # an earlier run (or attempt) cannot be re-attested by a later run that merely posts a receipt.
        retrieved = legs[symbol].get("source_retrieved_at_utc")
        _require(isinstance(retrieved, str) and _ORACLE_TIME.fullmatch(retrieved), "ORACLE_CUSTODY_EVIDENCE_CONTENT_INVALID")
        _require(_within(owner.parse_dt(retrieved), job_start, step_start, slack), "ORACLE_CUSTODY_EVIDENCE_NOT_FROM_RUN")

    return CustodyResult(
        binding_sha256=receipt["binding_sha256"], admission_receipt_id=admission["receipt_id"],
        admission_receipt_sha256=admission["receipt_sha256"],
        evidence_bytes_sha256=receipt["evidence_bytes_sha256"],
        raw_sha256=tuple((s, receipt["raw_legs"][s]["sha256"]) for s in symbols),
        receipt_comment_id=cid, receipt_body_sha256=_sha256(body.encode("utf-8")), run_id=rid,
        run_attempt=attempt, job_id=job["id"], head_sha=head, snapshot_commit_sha=snapshot.commit_sha,
        evidence_path=receipt["evidence_path"], evidence_git_blob=receipt["evidence_git_blob"])


def make_authenticated_custody(api: ReadOnlyApi, snapshot: PinnedSnapshot, expected: ExpectedCustody):
    """The callable read_verified_oracle_settlement(..., authenticated_custody=)
    expects: custody(repo, binding, *, as_of) -> None | pins.

    None means no receipt comment exists yet for this target (still pending).
    Only Actions-bot comments carrying this target's marker are candidates, so
    a public commenter cannot block a target; two bot candidates fail closed.
    `repo` is the working tree the owner then re-reads against these pins."""
    _require(isinstance(expected, ExpectedCustody), "ORACLE_CUSTODY_EXPECTED_INVALID")
    _require(callable(getattr(api, "get_json", None)), "ORACLE_CUSTODY_ARGUMENT_INVALID")
    _require(callable(getattr(snapshot, "read_object", None)) and callable(getattr(snapshot, "is_ancestor", None)),
             "ORACLE_CUSTODY_ARGUMENT_INVALID")

    def authenticated_custody(repo: Path, binding: Mapping[str, Any], *, as_of: datetime):
        try:
            _require(isinstance(binding, Mapping), "ORACLE_CUSTODY_ARGUMENT_INVALID")
            marker = receipt_marker(binding.get("target_key"))
            _legs_for(binding.get("target_key"))
            candidates = [c for c in list_receipt_comments(api, expected)
                          if isinstance(c, Mapping) and _is_bot(c.get("user"))
                          and isinstance(c.get("body"), str) and c["body"].startswith(marker)]
            if not candidates:
                return None
            _require(len(candidates) == 1, "ORACLE_CUSTODY_RECEIPT_AMBIGUOUS")
            return verify_settlement_receipt(candidates[0], api, expected, binding=binding,
                                             snapshot=snapshot, as_of=as_of).as_pins()
        except CustodyError:
            raise
        except Exception:
            raise CustodyError("ORACLE_CUSTODY_VERIFIER_FAILED") from None

    return authenticated_custody


# ------------------------------------------------------------------------------------- poster helpers (pure, CLI)
def _read_regular(root: Path, relative: str, limit: int) -> bytes:
    # Descriptor-bound walk: no symlinked file or ancestor, regular file only.
    parts = PurePosixPath(relative).parts
    _require(parts and all(p not in ("", ".", "..", "/") for p in parts), "ORACLE_CUSTODY_TREE_READ_FAILED")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        fd = os.open(Path(root).resolve(), flags)
    except OSError:
        raise CustodyError("ORACLE_CUSTODY_TREE_READ_FAILED") from None
    try:
        for part in parts[:-1]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.fdopen(os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as stream:
            info = os.fstat(stream.fileno())
            _require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "ORACLE_CUSTODY_TREE_READ_FAILED")
            raw = stream.read(limit + 1)
    except CustodyError:
        raise
    except OSError:
        raise CustodyError("ORACLE_CUSTODY_TREE_READ_FAILED") from None
    finally:
        os.close(fd)
    _require(0 < len(raw) <= limit, "ORACLE_CUSTODY_TREE_READ_FAILED")
    return raw


def _verified_tree_target(repo_root: Path, target_key: str) -> tuple[bytes, dict, dict]:
    """One complete target read from the checked-out tree: the exact leg set, regular
    files only, strict evidence schema and hash, raw SHA-256 and byte length per leg.
    Returns (evidence bytes, evidence, raw legs {symbol: {git_blob, sha256}})."""
    symbols = _legs_for(target_key)
    evidence_raw = _read_regular(repo_root, evidence_path(target_key), EVIDENCE_LIMIT)
    bad = "ORACLE_CUSTODY_EVIDENCE_CONTENT_INVALID"
    evidence = _strict_json(evidence_raw, bad, bad)
    _require(isinstance(evidence, dict) and set(evidence) == EVIDENCE_KEYS, bad)
    _require(evidence["contract"] == owner.ORACLE_EVIDENCE_CONTRACT and evidence["owner_contract"] == owner.OWNER_CONTRACT
             and evidence["settlement_contract_version"] == owner.ORACLE_SETTLEMENT_CONTRACT, bad)
    _require(evidence["evidence_sha256"] == owner.digest({k: v for k, v in evidence.items() if k != "evidence_sha256"}), bad)
    binding = evidence["oracle_binding"]
    _require(isinstance(binding, dict) and binding.get("target_key") == target_key, bad)
    legs = evidence["legs"]
    _require(isinstance(legs, dict) and set(legs) == set(symbols) and all(isinstance(legs[s], dict) for s in symbols), bad)
    raw_legs = {}
    for symbol in symbols:
        raw = _read_regular(repo_root, raw_path(target_key, symbol), RAW_LIMIT)
        _require(_sha256(raw) == legs[symbol].get("source_raw_sha256")
                 and len(raw) == legs[symbol].get("source_raw_bytes"), "ORACLE_CUSTODY_RAW_SHA_MISMATCH")
        raw_legs[symbol] = {"git_blob": git_blob_sha1(raw), "sha256": _sha256(raw)}
    _require(isinstance(evidence["admission"], dict), bad)
    return evidence_raw, evidence, raw_legs


def build_receipt_from_tree(repo_root: Path, target_key: str, *, repository: str, workflow_path: str, run_id: int,
                            run_attempt: int, job: str, event: str, head_sha: str,
                            producer_version: str = PRODUCER_VERSION) -> str:
    """Receipt for evidence the producer just wrote, read from the checked-out tree."""
    evidence_raw, evidence, raw_legs = _verified_tree_target(repo_root, target_key)
    binding = evidence["oracle_binding"]
    return build_settlement_receipt(
        repository=repository, workflow_path=workflow_path, run_id=run_id, run_attempt=run_attempt, job=job,
        event=event, head_sha=head_sha, evidence_git_blob=git_blob_sha1(evidence_raw),
        evidence_bytes_sha256=_sha256(evidence_raw), raw_legs=raw_legs, target_key=target_key,
        target_at_utc=binding.get("target_at_utc"), binding_sha256=owner.digest(binding),
        admission=evidence["admission"], producer_version=producer_version)


def parse_produced(raw: bytes, *, run_id: int, run_attempt: int) -> list[str]:
    """The producer's list of targets whose evidence it CREATED, bound to one run attempt:
    a list written by another run or attempt is refused (ORACLE_CUSTODY_PRODUCED_RUN_MISMATCH)."""
    bad = "ORACLE_CUSTODY_PRODUCED_INVALID"
    doc = _strict_json(raw, bad, bad)
    _require(isinstance(doc, dict) and set(doc) == {"contract", "created", "run_id", "run_attempt"}
             and doc["contract"] == PRODUCED_CONTRACT, bad)
    _require(_positive(doc["run_id"]) and _positive(doc["run_attempt"]), bad)
    keys = doc["created"]
    _require(isinstance(keys, list) and len(keys) <= 64 and len(set(map(str, keys))) == len(keys), bad)
    _require(all(isinstance(k, str) and _TARGET_KEY.fullmatch(k) for k in keys), bad)
    _require(_positive(run_id) and _positive(run_attempt), "ORACLE_CUSTODY_ARGUMENT_INVALID")
    _require(doc["run_id"] == run_id and doc["run_attempt"] == run_attempt, "ORACLE_CUSTODY_PRODUCED_RUN_MISMATCH")
    return keys


# ------------------------------------------------------------------------------- staging (owner-gated commit step)
def expected_target_paths(target_key: str) -> list[str]:
    """The exact paths of one complete target: its raw legs, then its evidence."""
    return [raw_path(target_key, symbol) for symbol in _legs_for(target_key)] + [evidence_path(target_key)]


def _index_command(repo_root: Path, *args: str) -> bytes:
    try:
        proc = subprocess.run(["git", "--literal-pathspecs", *args], cwd=repo_root, capture_output=True,
                              timeout=120, check=False)
    except (OSError, subprocess.SubprocessError):
        raise CustodyError("ORACLE_CUSTODY_STAGE_GIT_FAILED") from None
    _require(proc.returncode == 0, "ORACLE_CUSTODY_STAGE_GIT_FAILED")
    return proc.stdout


def _oracle_changes(repo_root: Path) -> dict[str, str]:
    """Every changed, staged, untracked or ignored path under the two ORACLE roots, with its
    two-letter porcelain status. Paths are relative to the top of the tree."""
    _require(_index_command(repo_root, "rev-parse", "--show-prefix").strip() == b"", "ORACLE_CUSTODY_STAGE_GIT_FAILED")
    out = _index_command(repo_root, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all",
                         "--ignored=matching", "--", *STAGE_ROOTS)
    changes = {}
    for entry in out.split(b"\0"):
        if entry:
            _require(len(entry) > 3 and entry[2:3] == b" ", "ORACLE_CUSTODY_STAGE_GIT_FAILED")
            try:
                changes[entry[3:].decode("utf-8")] = entry[:2].decode("ascii")
            except UnicodeDecodeError:
                raise CustodyError("ORACLE_CUSTODY_STAGE_UNLISTED_PATH") from None
    return changes


def _check_due(evidence: Mapping[str, Any]) -> None:
    """Due: every leg was observed at or after the binding's target time."""
    try:
        target = owner.parse_dt(evidence["oracle_binding"]["target_at_utc"])
        observed = [owner.parse_dt(leg["source_retrieved_at_utc"]) for leg in evidence["legs"].values()]
    except (KeyError, TypeError, ValueError, AttributeError):
        raise CustodyError("ORACLE_CUSTODY_EVIDENCE_CONTENT_INVALID") from None
    _require(observed and all(moment >= target for moment in observed), "ORACLE_CUSTODY_STAGE_NOT_DUE")


def verify_created_targets(repo_root: Path, keys: list[str], changes: Mapping[str, str]) -> list[str]:
    """All or nothing. The ORACLE part of the tree must be exactly the untracked, complete
    files of the listed targets: no staged, modified, deleted or ignored ORACLE path, no
    unlisted one (planted evidence, a target this run did not produce, an extra or temp
    file), no listed path missing or already tracked. Returns the exact paths to add."""
    _require(all(status == "??" for status in changes.values()), "ORACLE_CUSTODY_STAGE_TREE_NOT_CLEAN")
    expected = [path for key in keys for path in expected_target_paths(key)]
    _require(set(changes) <= set(expected), "ORACLE_CUSTODY_STAGE_UNLISTED_PATH")
    for key in keys:
        for path in expected_target_paths(key):
            if path not in changes:
                _require(not os.path.lexists(Path(repo_root) / path), "ORACLE_CUSTODY_STAGE_NOT_CREATED_THIS_RUN")
                raise CustodyError("ORACLE_CUSTODY_STAGE_EVIDENCE_MISSING" if path == evidence_path(key)
                                   else "ORACLE_CUSTODY_STAGE_LEG_MISSING")
        _check_due(_verified_tree_target(Path(repo_root), key)[1])
    return expected


def stage_created_targets(repo_root: Path, *, flag: str | None, produced: Path, run_id: int, run_attempt: int,
                          max_attempt: int = 1) -> list[str]:
    """Stage exactly the complete targets this run attempt created, or nothing.

    With the switch not exactly '1' nothing is read and no command runs. Otherwise the
    produced list must exist and name this run attempt, and every listed target must
    verify (verify_created_targets) before one `add` of the exact paths. Any refusal
    raises a typed CustodyError, adds nothing, and resets every ORACLE path in the index
    to the checked-out commit, so the outcome commit that follows carries no ORACLE byte."""
    if flag != "1":
        return []
    try:
        _require(_positive(run_attempt) and run_attempt <= max_attempt, "ORACLE_CUSTODY_ATTEMPT_NOT_ALLOWED")
        produced = Path(produced)
        _require(os.path.lexists(produced), "ORACLE_CUSTODY_STAGE_MANIFEST_MISSING")
        keys = parse_produced(_read_regular(produced.parent, produced.name, 65536),
                              run_id=run_id, run_attempt=run_attempt)
        paths = verify_created_targets(Path(repo_root), keys, _oracle_changes(Path(repo_root)))
        if paths:
            _index_command(Path(repo_root), "add", "--", *paths)
        return paths
    except Exception:
        _index_command(Path(repo_root), "reset", "-q", "--", *STAGE_ROOTS)
        raise


def parse_paginated_listing(text: str) -> list:
    """Concatenated JSON arrays, as a paginated CLI listing prints them."""
    decoder, rows, index = json.JSONDecoder(), [], 0
    while True:
        while index < len(text) and text[index].isspace():
            index += 1
        if index == len(text):
            return rows
        try:
            value, index = decoder.raw_decode(text, index)
        except ValueError:
            raise CustodyError("ORACLE_CUSTODY_PAGE_INVALID") from None
        _require(isinstance(value, list), "ORACLE_CUSTODY_PAGE_INVALID")
        rows.extend(value)


def plan_receipt_posts(existing: list, bodies: Mapping[str, str]) -> list[tuple[str, str]]:
    """Idempotent: an identical bot receipt already posted is skipped; a
    different one, or more than one, fails closed. Non-bot comments are ignored."""
    planned = []
    for key, body in sorted(bodies.items()):
        marker = receipt_marker(key)
        same = [c for c in existing if isinstance(c, Mapping) and _is_bot(c.get("user"))
                and isinstance(c.get("body"), str) and c["body"].startswith(marker)]
        _require(len(same) <= 1, "ORACLE_CUSTODY_RECEIPT_AMBIGUOUS")
        if same:
            _require(same[0]["body"] == body, "ORACLE_CUSTODY_PLAN_CONFLICT")
            continue
        planned.append((key, body))
    return planned


def check_post_readback(request_body: str, readback: Any, *, repository: str, issue: int) -> str:
    _require(isinstance(readback, Mapping) and readback.get("body") == request_body,
             "ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH")
    _require(_is_bot(readback.get("user")) and _via_actions_app(readback), "ORACLE_CUSTODY_COMMENT_AUTHOR_INVALID")
    cid = readback.get("id")
    _require(_positive(cid), "ORACLE_CUSTODY_COMMENT_INVALID")
    _time(readback.get("created_at"), "ORACLE_CUSTODY_COMMENT_INVALID")
    _require(readback.get("updated_at") == readback.get("created_at"), "ORACLE_CUSTODY_COMMENT_EDITED")
    _require(readback.get("html_url") == _comment_url(repository, issue, cid), "ORACLE_CUSTODY_COMMENT_LOCATION_INVALID")
    return f"{POSTED_LOG_TOKEN} {cid} {_sha256(request_body.encode('utf-8'))}"


def _cmd_plan(args: argparse.Namespace) -> int:
    _require(args.event in EVENT_UNIVERSE, "ORACLE_CUSTODY_EVENT_NOT_ALLOWED")
    _require(1 <= args.run_attempt <= args.max_attempt, "ORACLE_CUSTODY_ATTEMPT_NOT_ALLOWED")
    _require(_positive(args.issue), "ORACLE_CUSTODY_ARGUMENT_INVALID")
    keys = parse_produced(_read_regular(Path(args.produced).parent, Path(args.produced).name, 65536),
                          run_id=args.run_id, run_attempt=args.run_attempt)
    existing = parse_paginated_listing(Path(args.existing).read_text(encoding="utf-8"))
    bodies = {key: build_receipt_from_tree(Path(args.repo_root), key, repository=args.repository,
                                           workflow_path=args.workflow_path, run_id=args.run_id,
                                           run_attempt=args.run_attempt, job=args.job, event=args.event,
                                           head_sha=args.head_sha) for key in keys}
    planned = plan_receipt_posts(existing, bodies)
    for key in sorted(set(bodies) - {k for k, _ in planned}):
        print(f"ORACLE_SETTLEMENT_RECEIPT_ALREADY_POSTED {key}")
    if planned:
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=False)
        for key, body in planned:
            (out / f"{key}.json").write_text(json.dumps({"body": body}), encoding="utf-8")
            print(f"ORACLE_SETTLEMENT_RECEIPT_PLANNED {key} {_sha256(body.encode('utf-8'))}")
    return 0


def _cmd_readback(args: argparse.Namespace) -> int:
    request = _strict_json(Path(args.request).read_bytes(), "ORACLE_CUSTODY_ARGUMENT_INVALID",
                           "ORACLE_CUSTODY_ARGUMENT_INVALID")
    _require(isinstance(request, dict) and set(request) == {"body"} and isinstance(request["body"], str),
             "ORACLE_CUSTODY_ARGUMENT_INVALID")
    readback = _strict_json(Path(args.readback).read_bytes(), "ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH",
                            "ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH")
    print(check_post_readback(request["body"], readback, repository=args.repository, issue=args.issue))
    return 0


def _cmd_stage(args: argparse.Namespace) -> int:
    flag = os.environ.get(FOLLOWUP_SWITCH)
    if flag != "1":
        print("ORACLE_SETTLEMENT_STAGE_OFF")
        return 0
    paths = stage_created_targets(Path(args.repo_root), flag=flag, produced=Path(args.produced), run_id=args.run_id,
                                  run_attempt=args.run_attempt, max_attempt=args.max_attempt)
    for path in paths:
        print(f"ORACLE_SETTLEMENT_STAGED_PATH {path}")
    print(f"ORACLE_SETTLEMENT_STAGED {len(paths)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ORACLE settlement custody receipt (plan/stage/readback; no network)")
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="build canonical receipt bodies for evidence created in this run")
    plan.add_argument("--repo-root", required=True)
    plan.add_argument("--produced", required=True)
    plan.add_argument("--existing", required=True)
    plan.add_argument("--repository", required=True)
    plan.add_argument("--issue", required=True, type=int)
    plan.add_argument("--workflow-path", required=True)
    plan.add_argument("--run-id", required=True, type=int)
    plan.add_argument("--run-attempt", required=True, type=int)
    plan.add_argument("--max-attempt", type=int, default=1)
    plan.add_argument("--job", required=True)
    plan.add_argument("--event", required=True)
    plan.add_argument("--head-sha", required=True)
    plan.add_argument("--out-dir", required=True)
    stage = sub.add_parser("stage", help="add exactly the complete targets this run attempt created, or nothing")
    stage.add_argument("--repo-root", required=True)
    stage.add_argument("--produced", required=True)
    stage.add_argument("--run-id", required=True, type=int)
    stage.add_argument("--run-attempt", required=True, type=int)
    stage.add_argument("--max-attempt", type=int, default=1)
    readback = sub.add_parser("readback", help="check a posted comment against the planned body")
    readback.add_argument("--request", required=True)
    readback.add_argument("--readback", required=True)
    readback.add_argument("--repository", required=True)
    readback.add_argument("--issue", required=True, type=int)
    args = parser.parse_args(argv)
    try:
        return {"plan": _cmd_plan, "stage": _cmd_stage, "readback": _cmd_readback}[args.command](args)
    except CustodyError as exc:
        print(exc.code, file=sys.stderr)
        return 2
    except (OSError, UnicodeDecodeError):
        print("ORACLE_CUSTODY_TREE_READ_FAILED", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
