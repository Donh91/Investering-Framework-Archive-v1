"""Scoreboard #1596 shared scorer: registration schema, verdict enum, clocks and provenance.

Pure library (WO-CN2-02, Bridge CN-CRITICAL-REDESIGN-20261203 section 3.1).
No clock reads, no network, no git, no file writes: every caller injects
``now`` and every input row carries its own provenance.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REGISTRATION_CONTRACT = "SCOREBOARD_1596_REGISTRATION_v1"
VERDICT_CONTRACT = "SCOREBOARD_1596_VERDICT_v1"
REGISTRATIONS_DIR = Path("06_RESEARCH_LAB/scoreboard_1596/registrations")
FAMILIES = ("F-INT", "F-EVT", "F-PRB")

# Verdict enum (section 3.1). Every verdict file carries exactly one of these.
RUNNING = "RUNNING"
PASS = "PASS"
FAIL = "FAIL"
INCONCLUSIVE = "INCONCLUSIVE"
REVERSED = "REVERSED"
NOT_SUPPORTED = "NOT_SUPPORTED"
KILLED = "KILLED"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
INVALID_REGISTRATION = "INVALID_REGISTRATION"
ENDED_METHOD_CHANGED = "ENDED_METHOD_CHANGED"
VERDICTS = (RUNNING, PASS, FAIL, INCONCLUSIVE, REVERSED, NOT_SUPPORTED, KILLED,
            INSUFFICIENT_EVIDENCE, INVALID_REGISTRATION, ENDED_METHOD_CHANGED)

# Row states shared by the families.
SCORED = "SCORED"
UNTESTABLE = "UNTESTABLE"
EXCLUDED_LATE = "EXCLUDED_COMMITTED_AFTER_EVALUATION"
EXCLUDED_PROVENANCE = "EXCLUDED_PROVENANCE_MISSING"
EXCLUDED_AFTER_CUTOFF = "EXCLUDED_COMMITTED_AFTER_ARRIVAL_CUTOFF"
DUPLICATE_ROW = "DUPLICATE_ROW"

REQUIRED_FIELDS = ("contract", "id", "family", "status", "prereg_sha256", "locked_at_utc", "lock_deadline_utc",
                   "lock_effective", "first_week", "subject", "comparators", "metric", "alpha", "week_validity",
                   "looks", "decision_rule", "kill_rule", "max_weeks", "authority", "promotion_rule",
                   "arrival_rule")
PROMOTION_RULE_SOURCE = "owner 2026-12-03 D2 amendment"
COMPARATOR_CONSTRUCTIONS = ("EQUAL_WIDTH_AROUND_ROW_P0_WITH_SUBJECT_WIDTH", "FROZEN_FORECAST_BAND")
FALSE_AUTHORITY = ("official_forecast", "trading", "paid_call", "dispatch", "automatic_promotion")
HOUR = timedelta(hours=1)
WEEK = timedelta(days=7)


# --------------------------------------------------------------------------- clocks
def parse_utc(value: Any) -> datetime | None:
    """Timezone-aware ISO timestamp to UTC; anything else is None (fail closed)."""
    if not isinstance(value, str):
        return None
    try:
        out = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if out.utcoffset() is None:
        return None
    return out.astimezone(timezone.utc)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def week_key(value: datetime) -> str:
    year, week, _ = value.astimezone(timezone.utc).isocalendar()
    return f"{year}-W{week:02d}"


def week_start(key: str) -> datetime:
    year, week = key.split("-W")
    return datetime.fromisocalendar(int(year), int(week), 1).replace(tzinfo=timezone.utc)


def week_end(key: str) -> datetime:
    return week_start(key) + WEEK


def weeks_from(first_week: str, count: int) -> list[str]:
    start = week_start(first_week)
    return [week_key(start + k * WEEK) for k in range(count)]


def week_bars(key: str) -> list[datetime]:
    """The 168 hourly bar opens of an ISO week (UTC)."""
    start = week_start(key)
    return [start + k * HOUR for k in range(168)]


def grace(registration: Mapping[str, Any]) -> timedelta:
    """arrival_rule.grace_hours of a validated registration (a window's cutoff is its close plus this)."""
    return timedelta(hours=int(registration["arrival_rule"]["grace_hours"]))


def _grace_hours_ok(rule: Any) -> bool:
    if not isinstance(rule, Mapping):
        return False
    hours = rule.get("grace_hours")
    return isinstance(hours, int) and not isinstance(hours, bool) and 1 <= hours <= 24


# --------------------------------------------------------------------------- numbers
def finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    return out if math.isfinite(out) else None


def mean(values: Iterable[float]) -> float | None:
    items = list(values)
    return sum(items) / len(items) if items else None


def round6(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


# --------------------------------------------------------------------------- canonical JSON
def canonical_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def render(doc: Mapping[str, Any]) -> bytes:
    """Deterministic verdict bytes: a rerun on the same inputs is byte-identical."""
    return (json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


# --------------------------------------------------------------------------- registrations
def prereg_digest(registration: Mapping[str, Any]) -> str:
    body = {k: v for k, v in registration.items() if k != "prereg_sha256"}
    return sha256_bytes(canonical_bytes(body))


def load_registration(path: Path) -> tuple[dict[str, Any], str]:
    raw = Path(path).read_bytes()
    return json.loads(raw), sha256_bytes(raw)


def validate_registration(registration: Any, *, lock_commit_utc: datetime | None) -> list[str]:
    """Errors that make a registration INVALID_REGISTRATION (empty list when valid).

    ``lock_commit_utc`` is the first main commit time holding the registration
    blob, supplied by the caller. An unknown lock time is an unproven lock.
    """
    if not isinstance(registration, Mapping):
        return ["REGISTRATION_NOT_AN_OBJECT"]
    errors = [f"MISSING_FIELD:{name}" for name in REQUIRED_FIELDS if name not in registration]
    if errors:
        return errors
    if registration.get("contract") != REGISTRATION_CONTRACT:
        errors.append("WRONG_CONTRACT")
    if registration.get("family") not in FAMILIES:
        errors.append("UNKNOWN_FAMILY")
    if registration.get("status") != "LOCKED_PREREGISTRATION":
        errors.append("NOT_LOCKED")
    if registration.get("prereg_sha256") != prereg_digest(registration):
        errors.append("PREREG_SHA256_MISMATCH")
    authority = registration.get("authority") if isinstance(registration.get("authority"), Mapping) else {}
    if authority.get("research_only") is not True or any(authority.get(k) is not False for k in FALSE_AUTHORITY):
        errors.append("AUTHORITY_NOT_RESEARCH_ONLY")
    # Owner D2 amendment: no automatic promotion, never on one week.
    promotion = registration.get("promotion_rule") if isinstance(registration.get("promotion_rule"), Mapping) else {}
    calibration = promotion.get("non_e1_upgrade_calibration")
    calibration = calibration if isinstance(calibration, Mapping) else {}
    if (promotion.get("source") != PROMOTION_RULE_SOURCE or promotion.get("promotion_allowed") is not False
            or not isinstance(calibration.get("minor_min_valid_scored_weeks"), int)
            or calibration["minor_min_valid_scored_weeks"] < 2
            or calibration.get("official_output_change_min_valid_scored_weeks") != 4):
        errors.append("PROMOTION_RULE_NOT_OWNER_D2")
    if not _grace_hours_ok(registration.get("arrival_rule")):
        errors.append("BAD_ARRIVAL_RULE")
    comparators = registration.get("comparators")
    if (not isinstance(comparators, list) or not comparators
            or not all(isinstance(c, Mapping) and isinstance(c.get("id"), str) and c["id"] for c in comparators)):
        errors.append("NO_COMPARATORS")
    elif any(c.get("construction", "FROZEN_FORECAST_BAND") not in COMPARATOR_CONSTRUCTIONS for c in comparators):
        errors.append("UNKNOWN_COMPARATOR_CONSTRUCTION")
    looks = registration.get("looks")
    if not isinstance(looks, list) or not looks or not all(isinstance(lk, Mapping) for lk in looks):
        errors.append("NO_LOOKS")
    try:
        week_start(str(registration["first_week"]))
    except (ValueError, TypeError):
        errors.append("BAD_FIRST_WEEK")
    # late_lock_rule of the registration: the first main commit holding the
    # blob must be strictly before lock_deadline_utc.
    deadline = parse_utc(registration.get("lock_deadline_utc"))
    if deadline is None:
        errors.append("BAD_LOCK_DEADLINE")
    elif lock_commit_utc is None:
        errors.append("LOCK_COMMIT_UNKNOWN")
    elif lock_commit_utc >= deadline:
        errors.append("LOCKED_TOO_LATE")
    return errors


# --------------------------------------------------------------------------- provenance and point in time
def provenance(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"source_commit": row.get("source_commit"), "source_sha256": row.get("source_sha256"),
            "committed_at_utc": row.get("committed_at_utc")}


def admit(row: Mapping[str, Any], now: datetime) -> str | None:
    """None when the row may be read at ``now``; otherwise the exclusion state.

    A row must cite its source commit, sha256 and first main commit time; a
    row committed after the evaluation time is excluded (point in time).
    """
    committed = parse_utc(row.get("committed_at_utc"))
    commit = row.get("source_commit")
    digest = row.get("source_sha256")
    if committed is None or not isinstance(commit, str) or not commit or not isinstance(digest, str) or not digest:
        return EXCLUDED_PROVENANCE
    if committed > now:
        return EXCLUDED_LATE
    return None


def committed_at(row: Mapping[str, Any]) -> datetime | None:
    return parse_utc(row.get("committed_at_utc")) if isinstance(row, Mapping) else None


def split_admitted(rows: Iterable[Mapping[str, Any]], now: datetime) -> tuple[list[Mapping[str, Any]], dict[str, int]]:
    admitted: list[Mapping[str, Any]] = []
    excluded = {EXCLUDED_LATE: 0, EXCLUDED_PROVENANCE: 0, EXCLUDED_AFTER_CUTOFF: 0}
    for row in rows:
        if not isinstance(row, Mapping):
            excluded[EXCLUDED_PROVENANCE] += 1
            continue
        state = admit(row, now)
        if state is None:
            admitted.append(row)
        else:
            excluded[state] += 1
    return admitted, excluded


def duplicate_keys(rows: Iterable[Mapping[str, Any]], key) -> set:
    """Keys held by more than one row; every row of such a key is UNTESTABLE (DUPLICATE_ROW)."""
    counts: dict[Any, int] = {}
    for row in rows:
        k = key(row)
        counts[k] = counts.get(k, 0) + 1
    return {k for k, n in counts.items() if n > 1}
