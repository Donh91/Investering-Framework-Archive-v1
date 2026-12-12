#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

UTC = timezone.utc
STATES = {
    "OBSERVED", "SUSPECTED_TRANSIENT", "PERSISTING", "CONFIRMED",
    "NEEDS_MORE_EVIDENCE", "CODEX_READY", "IN_REMEDIATION",
    "POST_FIX_OBSERVATION", "RESOLVED", "REOPENED", "CLEARED_NO_CHANGE",
}
IMMEDIATE = {"HASH_MISMATCH", "FALSE_PASS", "SECURITY", "DATA_LOSS", "CANONICAL_CORRUPTION"}
TRANSIENT = {"RATE_LIMIT", "TIMEOUT", "SCHEDULE_DELAY", "SOURCE_UNAVAILABLE", "PUSH_CONFLICT"}
CLASS_C_MARKERS = {"MODEL_WEIGHT", "CANONICAL_PREDECESSOR", "PORTFOLIO", "AUTHORITY_BOUNDARY", "API_BUDGET"}
NON_ACTIONABLE_FINDINGS = {"EXPECTED_BLOCK", "PENDING_FIRST_EXPECTED_RUN", "RETIRED_WORKFLOW_LOCAL_FILE_PRESENT"}
# A generic job failure whose failing step ended on the monthly API cost guard's
# fail-closed exit is a deliberate budget hold, not a code defect. It is routed
# under the existing API_BUDGET class-C marker (framework owner), never to Codex.
GENERIC_FAILURE_FINDINGS = ("REPEATED_CONSECUTIVE_FAILURES", "LATEST_RUN_FAILED")
API_BUDGET_HOLD_FINDING = "API_BUDGET_HOLD"
MONTHLY_GUARD_BLOCK_MARKER = "monthly_api_cost_guard_blocked"
# Job conclusions the budget-hold evidence can account for: "failure" jobs (their logs
# are read and must each prove the guard) and the health GOOD_CONCLUSIONS. Any other
# conclusion is an unsuccessful job no log can attribute to the guard (Codex P2 4739179258).
_ATTRIBUTABLE_JOB_CONCLUSIONS = frozenset({"failure", "success", "neutral", "skipped"})
ROUTING_LOCKED_STATES = {"IN_REMEDIATION", "POST_FIX_OBSERVATION", "REOPENED", "RESOLVED"}
_LOG_TS = re.compile(r"^\ufeff?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ?")
FailureLogProvider = Callable[[str, Any], "list[str] | None"]


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def canonical_hash(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def signature(workflow: str, finding: str) -> str:
    raw = f"{workflow}|{finding}".encode()
    return hashlib.sha256(raw).hexdigest()[:20]


def risk_class(finding: str) -> str:
    upper = finding.upper()
    if any(marker in upper for marker in CLASS_C_MARKERS):
        return "C_FRAMEWORK_OWNER"
    if any(marker in upper for marker in IMMEDIATE):
        return "B_CODEX_PR_IMMEDIATE"
    if upper in {"LATEST_RUN_FAILED", "REPEATED_CONSECUTIVE_FAILURES", "SCHEDULE_STALE", "NO_RUN_HISTORY"}:
        return "B_CODEX_PR"
    return "A_SELF_HEAL_OR_OBSERVE"


def evidence_threshold(workflow: dict[str, Any], finding: str) -> int:
    if any(marker in finding.upper() for marker in IMMEDIATE):
        return 1
    if finding == "REPEATED_CONSECUTIVE_FAILURES":
        return 2
    if workflow.get("scheduled") and int(workflow.get("cron_count") or 0) >= 4:
        return 3
    if workflow.get("scheduled"):
        return 2
    return 2


def post_fix_gate(workflow: dict[str, Any]) -> str:
    return "3_SUCCESSFUL_EXPECTED_RUNS" if workflow.get("scheduled") else "CI_PLUS_ONE_PRODUCTION_SHAPE_RUN"


def task_contract(name: str, finding: str, sig: str, workflow: dict[str, Any]) -> dict[str, Any]:
    allowed = [f".github/workflows/{name}", "directly related scripts and tests"]
    forbidden = ["market gates", "model weights", "canonical authority", "portfolio logic"]
    gate = post_fix_gate(workflow)
    required = ["workflow job logs", "reproduction or repeated identical signature", "positive and negative acceptance tests"]
    return {
        "objective": f"Resolve {finding} for {name} with the smallest bounded code change that satisfies the existing acceptance gates.",
        "precondition": f"Fresh Automation Production Health still contains signature {sig} for {name}/{finding}, and verified lifecycle state does not make the finding non-actionable.",
        "success_evidence": required + [gate],
        "clean_noop_condition": "The finding is absent from fresh health, is non-actionable under verified lifecycle semantics, or the target workflow has been superseded or retired.",
        "stop_condition": "Stop without code changes if the precondition fails, the finding cannot be reproduced from scoped evidence, or the required fix exceeds allowed change scope.",
        "escalation_condition": "Escalate to the framework owner if resolution requires market gates, model weights, canonical authority, portfolio logic, API budget, or new policy semantics.",
        "allowed_change_scope": allowed,
        "forbidden_changes": forbidden,
        "required_evidence": required,
        "post_fix_gate": gate,
        "transition_receipt_required": True,
        "transition_receipt_path": f"research/remediation/transitions/{sig}.json",
        "fresh_state_preflight_command": f"python scripts/remediation/write_transition_receipt.py --signature {sig} --branch <TASK_BRANCH>",
    }


def _valid_transition_receipt(data: dict[str, Any], path: Path) -> tuple[bool, str | None]:
    sig = str(data.get("signature") or "")
    if data.get("contract") != "REMEDIATION_TRANSITION_RECEIPT_v1":
        return False, "CONTRACT"
    if data.get("state") != "IN_REMEDIATION":
        return False, "STATE"
    if not sig or path.stem != sig:
        return False, "SIGNATURE_PATH"
    branch = str(data.get("branch") or "")
    if not branch or branch in {"main", "master"} or branch.startswith("backup/"):
        return False, "BRANCH"
    workflow = str(data.get("workflow") or "")
    finding = str(data.get("finding") or "")
    if not workflow or not finding or signature(workflow, finding) != sig:
        return False, "SIGNATURE_CONTENT"
    declared_hash = str(data.get("receipt_sha256") or "")
    actual_hash = canonical_hash({k: v for k, v in data.items() if k != "receipt_sha256"})
    if not declared_hash or declared_hash != actual_hash:
        return False, "HASH"
    if not data.get("task_contract_sha256"):
        return False, "TASK_CONTRACT_HASH"
    return True, None


def load_transition_receipts(repo: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]]]:
    root = repo / "research/remediation/transitions"
    receipts: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []
    if not root.exists():
        return receipts, errors
    for path in sorted(root.glob("*.json")):
        data = read_json(path, {})
        if not isinstance(data, dict):
            errors.append({"path": str(path.relative_to(repo)), "reason": "NOT_OBJECT"})
            continue
        valid, reason = _valid_transition_receipt(data, path)
        if valid:
            receipts[str(data["signature"])] = data
        else:
            errors.append({"path": str(path.relative_to(repo)), "reason": str(reason)})
    return receipts, errors


def _health_live_input_status(health: dict[str, Any]) -> tuple[bool, str | None]:
    """Fail closed when Automation Health lacks a usable live GitHub observation.

    A static-only health build is useful for YAML/static risks but it cannot be used
    to mature runtime failures: absent live rows would otherwise look like fixes.
    """
    api_error = health.get("api_error")
    if api_error:
        return False, "AUTOMATION_HEALTH_API_ERROR"

    scheduled = int(health.get("scheduled_workflow_count") or 0)
    registered = int(health.get("registered_workflow_count") or 0)
    workflows = [row for row in health.get("workflows", []) if isinstance(row, dict)]
    scheduled_rows = [row for row in workflows if row.get("scheduled")]
    live_scheduled = sum(1 for row in scheduled_rows if isinstance(row.get("live"), dict) and row.get("live"))

    # Prefer row-level evidence because old reports may lack aggregate counters.
    denominator = len(scheduled_rows) or scheduled
    observed = live_scheduled if scheduled_rows else registered
    if denominator > 0 and observed * 2 < denominator:
        return False, "AUTOMATION_HEALTH_LIVE_COVERAGE_INSUFFICIENT"
    return True, None


def _carry_prior_on_blind_health(prior: dict[str, Any], health: dict[str, Any], reason: str) -> dict[str, Any]:
    """Return prior routing state without crediting successes or minting findings."""
    carried = json.loads(json.dumps(prior)) if isinstance(prior, dict) else {}
    items = [row for row in carried.get("items", []) if isinstance(row, dict)]
    codex = [row for row in carried.get("codex_ready_tasks", []) if isinstance(row, dict)]
    needs = [row for row in carried.get("needs_more_evidence", []) if isinstance(row, dict)]
    active = [row for row in carried.get("active_remediation", []) if isinstance(row, dict)]
    if not carried:
        carried = {
            "contract": "REMEDIATION_MATURATION_ENGINE_v1",
            "contract_revision": "1.2",
            "authority": "OPERATIONAL_REMEDIATION_ROUTING_ONLY",
            "items": items,
            "codex_ready_tasks": codex,
            "needs_more_evidence": needs,
            "active_remediation": active,
            "summary": {
                "total": 0,
                "codex_ready": 0,
                "needs_more_evidence": 0,
                "active_remediation": 0,
            },
        }
    carried["generated_at_utc"] = now_iso()
    carried["source_health_generated_at_utc"] = health.get("generated_at_utc")
    carried["maturation_refusal"] = {
        "status": "FAIL_CLOSED_PRIOR_STATE_CARRIED",
        "reason": reason,
        "health_api_error_present": bool(health.get("api_error")),
        "scheduled_workflow_count": int(health.get("scheduled_workflow_count") or 0),
        "registered_workflow_count": int(health.get("registered_workflow_count") or 0),
        "post_fix_successes_incremented": False,
        "new_health_signatures_created": False,
    }
    carried["automatic_code_write"] = False
    carried["automatic_merge"] = False
    carried["framework_state_change"] = False
    carried["portfolio_action"] = False
    return carried


def failing_step_lines(job_log: str) -> list[str]:
    """Return the lines of the step that failed first in a GitHub Actions job log.

    The failing step is the last ``##[group]Run`` section that starts before the
    first ``##[error]`` line, up to and including that error line. A log with no
    error line has no failing step.
    """
    lines = [_LOG_TS.sub("", line, count=1) for line in str(job_log).splitlines()]
    error_at = next((i for i, line in enumerate(lines) if line.startswith("##[error]")), None)
    if error_at is None:
        return []
    start = next((i for i in range(error_at, -1, -1) if lines[i].startswith("##[group]Run ")), None)
    if start is None:
        return []
    return lines[start:error_at + 1]


def error_steps(job_log: str) -> list[list[str]]:
    """Return every step section of a job log that ends on an ``##[error]`` line.

    A step with ``continue-on-error: true`` still prints ``##[error]``, so a log can
    hold several failed steps; only looking at the first one would let a tolerated
    failure hide the step that actually decides the job conclusion.
    """
    lines = [_LOG_TS.sub("", line, count=1) for line in str(job_log).splitlines()]
    steps: list[list[str]] = []
    start: int | None = None
    for i, line in enumerate(lines):
        if line.startswith("##[group]Run "):
            start = i
        elif line.startswith("##[error]"):
            steps.append(lines[start:i + 1] if start is not None else [line])
            start = None
    return steps


_SYSTEM_STEP_NAMES = frozenset({"Set up job", "Complete job"})


def error_sections_bound_to_failed_steps(job_log: str, steps: list[dict[str, Any]]) -> bool:
    """True only when the log's error sections are exactly the jobs API ``failure`` steps.

    A ``continue-on-error`` step prints ``##[error]`` yet the API reports it
    ``conclusion: "success"``, so it never decides the job conclusion. Each executed
    main step (not skipped, not set-up/complete/post) opens one ``##[group]Run`` section
    in order; the i-th section is bound to the i-th such step. Any mismatch (header
    count, an error outside a section, a second error in one section, a tolerated
    error, or a failed step with no error) is unbound evidence.
    """
    executed = [s for s in steps if s.get("conclusion") != "skipped"
                and s.get("name") not in _SYSTEM_STEP_NAMES and not str(s.get("name", "")).startswith("Post ")]
    failed_positions = [i for i, s in enumerate(executed) if s.get("conclusion") == "failure"]
    headers = 0
    current: int | None = None
    error_positions: list[int] = []
    for line in str(job_log).splitlines():
        line = _LOG_TS.sub("", line, count=1)
        if line.startswith("##[group]Run "):
            current, headers = headers, headers + 1
        elif line.startswith("##[error]"):
            if current is None:
                return False
            error_positions.append(current)
            current = None
    return bool(failed_positions) and headers == len(executed) and error_positions == failed_positions


def monthly_guard_budget_block(job_logs: list[str] | None) -> bool:
    """True only when every failed job carries affirmative, causal monthly-guard evidence.

    Fail-safe: any other failed step (a genuine code failure after a tolerated budget
    step, or a second failing job) keeps the run on the generic failure path.
    """
    logs = list(job_logs or [])
    if not logs:
        return False
    for job_log in logs:
        # Every supplied log is a failed job. A job with no recognised failed step is
        # unknown evidence, not a clean job, so it can never support a budget hold.
        steps = error_steps(job_log)
        if not steps or not all(_guard_caused_step_exit(step) for step in steps):
            return False
    return True


def _guard_caused_step_exit(step: list[str]) -> bool:
    """True only when the guard marker is the last output before the step's error.

    A marker followed by any other output (a handled rejection, then a later
    command that fails in the same step) does not prove the guard caused the exit.
    """
    output = [line.strip() for line in step[:-1] if line.strip()]
    return bool(output) and output[-1] == MONTHLY_GUARD_BLOCK_MARKER


def _routing_locked(sig: str, prior_by_sig: dict[Any, Any], transition_by_sig: dict[str, Any]) -> bool:
    old = prior_by_sig.get(sig) or {}
    return sig in transition_by_sig or old.get("state") in ROUTING_LOCKED_STATES


def route_findings(
    name: str,
    findings: list[str],
    budget_hold: bool,
    prior_by_sig: dict[Any, Any],
    transition_by_sig: dict[str, Any],
) -> list[tuple[str, list[str]]]:
    """Map raw health findings to routed findings for one workflow's latest run.

    Returns ``(routed_finding, source_findings)`` pairs. A generic failure finding
    whose signature is already bound to remediation keeps its own row, so a
    post-fix gate is never advanced by a rename.
    """
    routed: list[tuple[str, list[str]]] = []
    generic = [f for f in findings if f in GENERIC_FAILURE_FINDINGS
               and not _routing_locked(signature(name, f), prior_by_sig, transition_by_sig)]
    if budget_hold and generic:
        routed.append((API_BUDGET_HOLD_FINDING, sorted(generic)))
    for finding in findings:
        if finding in generic and budget_hold:
            continue
        if (finding == "LATEST_RUN_FAILED" and finding in generic
                and "REPEATED_CONSECUTIVE_FAILURES" in findings):
            # Both findings describe the same latest run; REPEATED is the stronger one.
            continue
        routed.append((finding, [finding]))
    return routed


def _read_complete(resp: Any, max_bytes: int) -> bytes | None:
    """Read a bounded body and prove it is complete, or return None (unknown evidence).

    A server that closes a Content-Length response early makes a bounded ``read(n)``
    return the available prefix without raising, so the advertised length is checked.
    """
    body = resp.read(max_bytes + 1)
    if len(body) > max_bytes:
        return None
    headers = getattr(resp, "headers", None)
    advertised = headers.get("Content-Length") if headers is not None else None
    if advertised is not None:
        try:
            expected = int(str(advertised).strip())
        except ValueError:
            return None
        if expected != len(body):
            return None
    return body


def github_failure_log_provider(repository: str, token: str, timeout: float = 30.0,
                                max_jobs: int = 5, max_bytes: int = 5_000_000) -> FailureLogProvider:
    """Read-only provider of failed-job logs for one run (latest attempt).

    Returns ``None`` (unknown, generic routing kept) whenever the evidence is not
    complete: more failed jobs than ``max_jobs``, a job list beyond one page, a
    log longer than ``max_bytes``, or any job concluded other than failure/success/
    neutral/skipped (timed_out, cancelled, ...), or a failed job whose log error sections
    are not one-to-one with its API ``failure`` steps (a tolerated continue-on-error error).
    The bounds stay; incomplete evidence never becomes a budget hold.
    """
    api = "https://api.github.com"
    headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "remediation-maturation"}

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args: Any, **kwargs: Any) -> None:
            return None

    opener = urllib.request.build_opener(_NoRedirect)

    def load(workflow: str, run_id: Any) -> list[str] | None:
        try:
            run = int(run_id)
        except (TypeError, ValueError):
            return None
        try:
            url = f"{api}/repos/{repository}/actions/runs/{run}/jobs?filter=latest&per_page=100"
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as resp:
                page = json.loads(resp.read().decode("utf-8"))
            jobs = page.get("jobs", [])
            total = page.get("total_count")
            if not isinstance(jobs, list) or (total is not None and (not isinstance(total, int) or total > len(jobs))):
                return None  # job list not complete in one page: evidence unknown
            if any(not isinstance(j, dict) or j.get("conclusion") not in _ATTRIBUTABLE_JOB_CONCLUSIONS
                   for j in jobs):
                # timed_out, cancelled, startup_failure, null, ...: no log can attribute it to the guard.
                return None
            failed = [j for j in jobs if j.get("conclusion") == "failure"]
            if len(failed) > max_jobs:
                return None  # bounded fetch would skip failed jobs: evidence unknown
            logs: list[str] = []
            for job in failed:
                # A continue-on-error step prints ``##[error]`` yet the jobs API reports it
                # ``conclusion: "success"``; only API ``failure`` steps decide the job
                # conclusion. Each failed step must account for exactly one log error
                # section, so a tolerated guard error can never stand in for the step that
                # actually failed the job (Codex P2 4731257152 / 4736323135).
                steps = job.get("steps")
                if not isinstance(steps, list) or any(
                        not isinstance(s, dict) or s.get("conclusion") not in _ATTRIBUTABLE_JOB_CONCLUSIONS
                        for s in steps):
                    return None
                log_url = f"{api}/repos/{repository}/actions/jobs/{int(job['id'])}/logs"
                try:
                    resp = opener.open(urllib.request.Request(log_url, headers=headers), timeout=timeout)
                    body = _read_complete(resp, max_bytes)
                except urllib.error.HTTPError as exc:
                    location = exc.headers.get("Location") if exc.code in {301, 302, 303, 307, 308} else None
                    if not location or urllib.parse.urlparse(location).scheme != "https":
                        return None
                    # The signed log URL must not receive the API token.
                    with urllib.request.urlopen(location, timeout=timeout) as signed:
                        body = _read_complete(signed, max_bytes)
                if body is None:
                    return None  # oversized or incomplete log: a later failure may be hidden
                text = body.decode("utf-8", errors="replace")
                if not error_sections_bound_to_failed_steps(text, steps):
                    return None  # a tolerated error section, or a failed step without one: unbound
                logs.append(text)
            return logs
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, json.JSONDecodeError):
            # IncompleteRead and other protocol errors are not OSError: treat as unknown evidence.
            return None

    return load


def build(repo: Path, failure_log_provider: FailureLogProvider | None = None) -> dict[str, Any]:
    health = read_json(repo / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json", {})
    prior = read_json(repo / "research/remediation/LATEST_REMEDIATION_QUEUE.json", {})
    usable, refusal_reason = _health_live_input_status(health if isinstance(health, dict) else {})
    if not usable:
        return _carry_prior_on_blind_health(
            prior if isinstance(prior, dict) else {},
            health if isinstance(health, dict) else {},
            str(refusal_reason),
        )
    prior_by_sig = {x.get("signature"): x for x in prior.get("items", []) if isinstance(x, dict)}
    transition_by_sig, transition_errors = load_transition_receipts(repo)
    current_signatures: set[str] = set()
    rerouted_signatures: set[str] = set()
    items: list[dict[str, Any]] = []

    for workflow in health.get("workflows", []):
        if not isinstance(workflow, dict):
            continue
        name = str(workflow.get("workflow") or "UNKNOWN")
        live = workflow.get("live") if isinstance(workflow.get("live"), dict) else {}
        failure_streak = int(live.get("failure_streak") or 0)
        success_streak = int(live.get("success_streak") or 0)
        latest = live.get("latest_run") if isinstance(live.get("latest_run"), dict) else {}
        raw_findings = [str(f) for f in workflow.get("findings", []) if str(f) not in NON_ACTIONABLE_FINDINGS]
        budget_hold = False
        if failure_log_provider is not None and latest.get("id") is not None and any(
                f in GENERIC_FAILURE_FINDINGS for f in raw_findings):
            budget_hold = monthly_guard_budget_block(failure_log_provider(name, latest.get("id")))
        for finding, source_findings in route_findings(name, raw_findings, budget_hold, prior_by_sig, transition_by_sig):
            sig = signature(name, finding)
            current_signatures.add(sig)
            old = prior_by_sig.get(sig, {})
            transition = transition_by_sig.get(sig)
            old_transition = old.get("transition_receipt") if isinstance(old.get("transition_receipt"), dict) else {}
            transition_is_new = bool(transition) and transition.get("receipt_sha256") != old_transition.get("receipt_sha256")
            observations = int(old.get("observations") or 0) + 1
            threshold = evidence_threshold(workflow, finding)
            rclass = risk_class(finding)
            upper = finding.upper()
            contract = task_contract(name, finding, sig, workflow)

            if old.get("state") in {"POST_FIX_OBSERVATION", "RESOLVED"}:
                state = "REOPENED"
                route = "CODEX_PR" if rclass.startswith("B_") else "OBSERVE"
            elif old.get("state") == "REOPENED" and not transition_is_new:
                state = "REOPENED"
                route = "CODEX_PR" if rclass.startswith("B_") else "OBSERVE"
            elif transition is not None and (transition_is_new or old.get("state") == "IN_REMEDIATION"):
                state = "IN_REMEDIATION"
                route = "CODEX_PR_IN_PROGRESS"
            elif any(marker in upper for marker in CLASS_C_MARKERS):
                state = "NEEDS_MORE_EVIDENCE"
                route = "FRAMEWORK_OWNER_PROPOSAL_ONLY"
            elif any(marker in upper for marker in IMMEDIATE):
                state = "CODEX_READY"
                route = "CODEX_PR"
            elif upper in TRANSIENT and observations < threshold:
                state = "SUSPECTED_TRANSIENT"
                route = "OBSERVE"
            elif finding == "LATEST_RUN_FAILED" and failure_streak < threshold:
                state = "OBSERVED"
                route = "OBSERVE"
            elif observations >= threshold or failure_streak >= threshold:
                state = "CODEX_READY" if rclass.startswith("B_") else "PERSISTING"
                route = "CODEX_PR" if rclass.startswith("B_") else "SELF_HEAL_ALLOWLIST_OR_OBSERVE"
            else:
                state = "PERSISTING" if observations > 1 else "OBSERVED"
                route = "OBSERVE"

            row = {
                "signature": sig,
                "workflow": name,
                "finding": finding,
                "state": state,
                "risk_class": rclass,
                "route": route,
                "observations": observations,
                "required_observations": threshold,
                "first_observed_at_utc": old.get("first_observed_at_utc") or now_iso(),
                "last_observed_at_utc": now_iso(),
                "failure_streak": failure_streak,
                "success_streak": success_streak,
                "latest_run_id": latest.get("id"),
                "latest_run_url": latest.get("html_url"),
                "lifecycle_state": workflow.get("lifecycle_state", "ACTIVE"),
                "source_health_generated_at_utc": health.get("generated_at_utc"),
                **contract,
            }
            if finding == API_BUDGET_HOLD_FINDING:
                row["budget_hold_evidence"] = {
                    "marker": MONTHLY_GUARD_BLOCK_MARKER,
                    "source": "FAILING_STEP_JOB_LOG",
                    "run_id": latest.get("id"),
                    "source_findings": source_findings,
                    "source_signatures": [signature(name, f) for f in source_findings],
                }
                rerouted_signatures.update(row["budget_hold_evidence"]["source_signatures"])
            if transition is not None:
                row["transition_receipt"] = transition
            row["task_contract_sha256"] = canonical_hash({k: row[k] for k in (
                "signature", "workflow", "finding", "objective", "precondition", "success_evidence",
                "clean_noop_condition", "stop_condition", "escalation_condition", "allowed_change_scope",
                "forbidden_changes", "required_evidence", "post_fix_gate"
            )})
            items.append(row)

    for sig, old in prior_by_sig.items():
        if sig in current_signatures:
            continue
        state = old.get("state")
        transition = transition_by_sig.get(sig)
        old_transition = old.get("transition_receipt") if isinstance(old.get("transition_receipt"), dict) else {}
        transition_is_new = bool(transition) and transition.get("receipt_sha256") != old_transition.get("receipt_sha256")
        if state in {"IN_REMEDIATION", "POST_FIX_OBSERVATION"} or transition_is_new:
            successes = int(old.get("post_fix_successes") or 0) + 1
            resolved = successes >= 3
            row = dict(old)
            row.update({
                "state": "RESOLVED" if resolved else "POST_FIX_OBSERVATION",
                "route": "OBSERVE_POST_FIX" if not resolved else "NONE",
                "post_fix_successes": successes,
                "last_evaluated_at_utc": now_iso(),
                "terminal_reason": "POST_FIX_GATE_SATISFIED" if resolved else None,
            })
            if transition is not None:
                row["transition_receipt"] = transition
            items.append(row)
        elif state in {"CODEX_READY", "REOPENED"}:
            row = dict(old)
            row.update({
                "state": "CLEARED_NO_CHANGE",
                "route": "NONE",
                "last_evaluated_at_utc": now_iso(),
                "terminal_reason": ("REROUTED_TO_API_BUDGET_HOLD" if sig in rerouted_signatures
                                    else "FINDING_ABSENT_BEFORE_REMEDIATION_BINDING"),
            })
            items.append(row)

    codex = [x for x in items if x.get("state") == "CODEX_READY"]
    needs = [x for x in items if x.get("state") in {"OBSERVED", "SUSPECTED_TRANSIENT", "PERSISTING", "NEEDS_MORE_EVIDENCE"}]
    active_remediation = [x for x in items if x.get("state") in {"IN_REMEDIATION", "POST_FIX_OBSERVATION", "REOPENED"}]
    return {
        "contract": "REMEDIATION_MATURATION_ENGINE_v1",
        "contract_revision": "1.2",
        "authority": "OPERATIONAL_REMEDIATION_ROUTING_ONLY",
        "generated_at_utc": now_iso(),
        "source_health_generated_at_utc": health.get("generated_at_utc"),
        "items": sorted(items, key=lambda x: (x.get("state", ""), x.get("workflow", ""), x.get("finding", ""))),
        "summary": {
            "total": len(items),
            "codex_ready": len(codex),
            "needs_more_evidence": len(needs),
            "active_remediation": len(active_remediation),
        },
        "codex_ready_tasks": codex,
        "needs_more_evidence": needs,
        "active_remediation": active_remediation,
        "transition_receipt_errors": transition_errors,
        "self_heal_allowlist": ["rerun_failed_job", "regenerate_dashboard", "rebuild_pointer_from_hash_verified_output", "publish_failure_receipt"],
        "automatic_code_write": False,
        "automatic_merge": False,
        "framework_state_change": False,
        "portfolio_action": False,
    }


def write_outputs(data: dict[str, Any], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "LATEST_REMEDIATION_QUEUE.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "LATEST_CODEX_READY_TASKS.json").write_text(json.dumps({"contract":"CODEX_READY_TASKS_v1","contract_revision":"1.1","generated_at_utc":data["generated_at_utc"],"tasks":data["codex_ready_tasks"]}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "LATEST_NEEDS_MORE_EVIDENCE.json").write_text(json.dumps({"contract":"NEEDS_MORE_EVIDENCE_v1","generated_at_utc":data["generated_at_utc"],"items":data["needs_more_evidence"]}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with (out / "REMEDIATION_HISTORY.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"generated_at_utc":data["generated_at_utc"],"summary":data["summary"]}, sort_keys=True) + "\n")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--repo-root", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    args = p.parse_args()
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GH_TOKEN", "")
    provider = github_failure_log_provider(repository, token) if repository and token else None
    write_outputs(build(args.repo_root, failure_log_provider=provider), args.output_dir)


if __name__ == "__main__":
    main()
