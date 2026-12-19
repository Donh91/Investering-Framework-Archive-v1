#!/usr/bin/env python3
"""Master Monday weekly idempotency: one paid calibration and one publication per frozen ISO week.

Why: GitHub delays this account's schedules by about 7 h. Once the Framework Metronome dispatches
Master Monday on time, the late `40 2 * * 1` cron fires a SECOND run for the same week. Without
this guard that second run makes a second paid Terra call and re-publishes (overwrites) the
week's finished outputs with a new delivery pointer (FRAMEWORK_INCIDENT_LEARNING_v1 rule 4:
a clock tick alone must never create new work).

Decision (deterministic, read-only):
  - week already published  -> skip=true  (no freeze commit, no paid call, no re-publication)
  - first run for the week  -> skip=false
  - owner force_reissue     -> skip=false (explicit, owner-initiated workflow_dispatch input only), and only for a
                               week whose published receipt is cost-final and whose latest freeze was published
  - an unreleased inference write-ahead marker, an unpublished prior freeze or a prior receipt whose cost is not
    final refuses, force or not: fallback, transport retry and unknown prior cost never borrow the force exception
Prints GitHub step outputs: skip=<true|false> and reason=<CODE>.
--publish-guard (publish job): refuses a second publication of the week, and a force run publishing twice.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import re
import sys
from pathlib import Path

SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))
from api_agent.api_gateway import PRICES_PER_MILLION  # noqa: E402
from api_agent.check_api_lane_budget import effective_cost, is_verified_completion, paid_proof  # noqa: E402
from lib.evidence_io import finite_nonnegative  # noqa: E402

FROZEN_PREFIX = "research/master_monday_preflight/frozen/"
OUTPUT_ROOT = "research/api_agent/outputs/weekly"
POINTER_NAME = "MASTER_MONDAY_DELIVERY_POINTER.json"
MACHINE_NAME = "MASTER_MONDAY_MACHINE_PACKAGE.json"
MARKER_NAME = "INFERENCE_WRITE_AHEAD_RECEIPT.json"
FINAL_STATUSES = {"PASS", "API_OUTPUT_INVALID", "COST_EXCEEDED"}
WEEK_DIR = re.compile(r"^research/master_monday_preflight/frozen/([0-9]{4})/W([0-9]{2})$")  # ASCII digits only


def week_output(repo_root: Path, week_dir: str) -> Path:
    match = WEEK_DIR.match(week_dir.strip().rstrip("/"))
    if not match:
        # Fail closed and visibly: an unknown layout must never silently allow a paid call.
        raise ValueError(f"MASTER_MONDAY_WEEK_DIR_UNRECOGNIZED:{week_dir!r}")
    year, week = match.groups()
    return repo_root / OUTPUT_ROOT / year / f"W{week}"


def receipt_cost_final(machine: object) -> bool:
    """Reissue only after a proven no-send or a verified, priced paid receipt."""
    receipt = machine.get("api_receipt") if isinstance(machine, dict) else None
    if (not isinstance(receipt, dict) or receipt.get("contract") != "API_AGENT_RECEIPT_v3"
            or receipt.get("task") != "WEEKLY_CALIBRATION_SHADOW"
            or not isinstance(receipt.get("model"), str) or receipt["model"] not in PRICES_PER_MILLION):
        return False
    status = receipt.get("status")
    if not isinstance(status, str):
        return False
    attempts = receipt.get("attempt_count")
    i, o = receipt.get("input_tokens"), receipt.get("output_tokens")
    cost = receipt.get("estimated_cost_usd")
    if (type(attempts) is not int or attempts < 0 or type(i) is not int or i < 0
            or type(o) is not int or o < 0 or not finite_nonnegative(cost)
            or "durable_write_ahead" in receipt):
        return False
    if attempts == 0:
        return (status in {"BLOCKED_NO_INFERENCE", "SKIPPED_NO_ELIGIBLE_INPUT"}
                and receipt.get("post_attempted") is False
                and "response_id" in receipt and receipt["response_id"] is None
                and receipt.get("response_ids") == [] and i == o == cost == 0
                and "usage_reconciliation" not in receipt and "provider_usage" not in receipt)
    if i == 0 or cost <= 0 or status not in FINAL_STATUSES or receipt.get("post_attempted") is False:
        return False
    try:
        # The path is not a fallback for paid_proof: it requires actual provider IDs.
        proof = paid_proof(receipt, Path(MACHINE_NAME))
        if proof is None or attempts != len(proof[0][1]):
            return False
        actual, repriced, error = effective_cost(receipt)
        if error or repriced or actual is None or actual != cost:
            return False
        if "usage_reconciliation" in receipt:
            recon = receipt["usage_reconciliation"]
            facts = receipt.get("provider_usage")
            reservation = receipt.get("reservation_check")
            return (is_verified_completion(receipt) and attempts == 1
                    and isinstance(reservation.get("reservation_sha256"), str)
                    and re.fullmatch(r"[a-f0-9]{64}", reservation["reservation_sha256"]) is not None
                    and isinstance(facts, list) and len(facts) == 1 and isinstance(facts[0], dict)
                    and facts[0].get("response_id") == proof[0][1][0]
                    and isinstance(facts[0].get("usage"), dict)
                    and type(facts[0]["usage"].get("input_tokens")) is int
                    and facts[0]["usage"]["input_tokens"] == i
                    and type(facts[0]["usage"].get("output_tokens")) is int
                    and facts[0]["usage"]["output_tokens"] == o
                    and type(recon.get("input_tokens")) is int and recon["input_tokens"] == i
                    and type(recon.get("output_tokens")) is int and recon["output_tokens"] == o
                    and recon.get("reasons") == [])
        # An actually historical receipt can still be priced; never downgrade a
        # partial modern reservation/usage receipt into the legacy branch.
        return not any(k in receipt for k in ("reservation_check", "provider_usage", "offer", "token_count"))
    except (TypeError, ValueError, OverflowError):
        return False


def decide(repo_root: Path, week_dir: str, force_reissue: bool) -> dict:
    out = week_output(repo_root, week_dir)
    pointer = out / POINTER_NAME
    rel = pointer.relative_to(repo_root).as_posix()
    if (out / MARKER_NAME).exists() and (force_reissue or not pointer.is_file()):
        # A prior run reserved and may have sent an inference that no publication accounts for.
        raise ValueError("MASTER_MONDAY_INFERENCE_MARKER_UNRELEASED: reconcile the original run and its paid receipt")
    if pointer.is_file() and not force_reissue:
        return {"skip": True, "reason": "WEEK_ALREADY_PUBLISHED", "pointer": rel}
    if pointer.is_file():
        try:
            machine = json.loads((out / MACHINE_NAME).read_text())
        except (OSError, ValueError):
            machine = None
        if not receipt_cost_final(machine):
            raise ValueError("MASTER_MONDAY_FORCE_REISSUE_REFUSED_PRIOR_COST_NOT_FINAL")
        return {"skip": False, "reason": "OWNER_FORCE_REISSUE", "pointer": rel}
    # Nothing published: force adds nothing, and the unpublished-freeze guard still applies.
    return {"skip": False, "reason": "FIRST_PUBLICATION_FOR_WEEK", "pointer": rel}


def guard_unpublished_freeze(repo_root: Path, week_dir: str) -> None:
    path = week_dir.rstrip("/") + "/WEEKLY_EVIDENCE_FREEZE.json"
    prior = subprocess.run(
        ["git", "log", "-1", "--format=%s", "--grep=^freeze: deterministic weekly evidence [0-9]", "HEAD", "--", path],
        cwd=repo_root, capture_output=True, text=True, check=True,
    ).stdout.strip()
    if prior:
        raise ValueError(f"MASTER_MONDAY_PRIOR_FREEZE_WITHOUT_DELIVERY: {prior}; reconcile original run and paid receipt")


def latest_run_id(repo_root: Path, grep: str, path: str) -> str | None:
    subject = subprocess.run(["git", "log", "-1", "--format=%s", f"--grep={grep}", "HEAD", "--", path],
                             cwd=repo_root, capture_output=True, text=True, check=True).stdout.strip()
    match = re.search(r"([0-9]+)$", subject)
    return match.group(1) if match else None


def guard_force_freeze_published(repo_root: Path, week_dir: str) -> None:
    """A force reissue is only for a week whose most recent freeze was itself published."""
    out = week_output(repo_root, week_dir).relative_to(repo_root).as_posix()
    freeze = latest_run_id(repo_root, "^freeze: deterministic weekly evidence [0-9]", week_dir.rstrip("/") + "/WEEKLY_EVIDENCE_FREEZE.json")
    published = latest_run_id(repo_root, "^ai: publish weekly calibration [0-9]", out + "/" + POINTER_NAME)
    if freeze is None or published is None or freeze != published:
        raise ValueError(f"MASTER_MONDAY_FORCE_REISSUE_REFUSED_FREEZE_NOT_PUBLISHED: freeze={freeze} publish={published}")


def publish_guard(repo_root: Path, week_dir: str, force_reissue: bool, run_id: str, in_workflow: bool) -> str:
    out = week_output(repo_root, week_dir)
    if (out / POINTER_NAME).is_file() and not force_reissue:
        raise ValueError("MASTER_MONDAY_PUBLISH_REFUSED_WEEK_ALREADY_PUBLISHED")
    if force_reissue and in_workflow:
        rel = out.relative_to(repo_root).as_posix() + "/" + POINTER_NAME
        if latest_run_id(repo_root, "^ai: publish weekly calibration [0-9]", rel) == run_id:
            raise ValueError("MASTER_MONDAY_PUBLISH_REFUSED_ALREADY_PUBLISHED_BY_THIS_RUN")
    return "PUBLISH_ALLOWED"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo-root", type=Path, default=Path("."))
    ap.add_argument("--week-dir", required=True)
    ap.add_argument("--force-reissue", default="false", help="'true' only from the owner's workflow_dispatch input")
    ap.add_argument("--publish-guard", action="store_true", help="publish job: one publication per week and per run")
    ap.add_argument("--run-id", default="")
    a = ap.parse_args(argv)
    force = str(a.force_reissue).strip().lower() == "true"
    in_workflow = os.environ.get("GITHUB_WORKFLOW") == "Weekly API Calibration Shadow"
    if a.publish_guard:
        if not a.run_id.isdigit():
            raise ValueError("MASTER_MONDAY_PUBLISH_GUARD_RUN_ID_REQUIRED")
        print(f"publish={publish_guard(a.repo_root, a.week_dir, force, a.run_id, in_workflow)}")
        return 0
    result = decide(a.repo_root, a.week_dir, force)
    if result["reason"] == "FIRST_PUBLICATION_FOR_WEEK" and in_workflow:
        # Read the committed tree. Materialization earlier in this job also
        # creates a working-tree freeze on the legitimate first execution.
        guard_unpublished_freeze(a.repo_root, a.week_dir)
    if result["reason"] == "OWNER_FORCE_REISSUE" and in_workflow:
        guard_force_freeze_published(a.repo_root, a.week_dir)
    print(f"skip={'true' if result['skip'] else 'false'}")
    print(f"reason={result['reason']}")
    print(f"MASTER_MONDAY_IDEMPOTENCY {result['reason']} {result['pointer']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
