"""Small strict JSON reader: missing evidence is not unreadable evidence."""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Evidence:
    path: str
    state: str
    value: Any = None
    reason: str | None = None


def _finite_float(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("NON_FINITE_NUMBER")
    return value


def _reject_constant(raw: str) -> None:
    raise ValueError("NON_FINITE_NUMBER")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("DUPLICATE_OBJECT_KEY")
        value[key] = item
    return value


def load_evidence(path: Path | str) -> Evidence:
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Evidence(str(path), "MISSING", reason="FILE_NOT_FOUND")
    except (OSError, UnicodeError):
        return Evidence(str(path), "UNREADABLE", reason="READ_ERROR")
    try:
        value = json.loads(raw, parse_float=_finite_float, parse_constant=_reject_constant,
                           object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        # Never include exception messages or document fragments in diagnostics.
        return Evidence(str(path), "UNREADABLE", reason="INVALID_JSON")
    return Evidence(str(path), "USABLE", value=value)


def json_evidence_paths(root: Path) -> tuple[list[Path], list[dict[str, str]]]:
    """Do not silently omit an unreadable subtree during accounting."""
    paths = []
    errors = []
    def onerror(exc: OSError) -> None:
        errors.append({"path": str(exc.filename or root), "reason": "DIRECTORY_UNREADABLE"})
    for directory, _, filenames in os.walk(root, onerror=onerror):
        paths.extend(Path(directory) / name for name in filenames if name.endswith(".json"))
    return sorted(paths), errors


def finite_nonnegative(value: Any) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    except (OverflowError, ValueError):
        return False


def held_usage_exposure(value: dict) -> tuple[bool, float | None, str | None]:
    """Budget view of a gateway receipt whose provider usage did not reconcile.

    Returns (applies, held_cost, error). A receipt marked UNRECONCILED is accounted at its recorded cost, which must be
    a positive held exposure; it is never repriced from token fields to something lower. Receipts without the marker,
    or marked RECONCILED, keep their existing accounting.
    """
    if "usage_reconciliation" not in value:
        return False, None, None
    recon = value["usage_reconciliation"]
    if not isinstance(recon, dict) or recon.get("result") not in ("RECONCILED", "UNRECONCILED"):
        return True, None, "USAGE_RECONCILIATION_INVALID"
    if recon["result"] == "RECONCILED":
        return False, None, None
    held, recorded = recon.get("held_exposure_usd"), value.get("estimated_cost_usd")
    if not (finite_nonnegative(held) and held > 0 and finite_nonnegative(recorded) and recorded >= held):
        return True, None, "UNRECONCILED_USAGE_WITHOUT_HELD_EXPOSURE"
    return True, float(recorded), None


def created_utc(value: dict) -> datetime | None:
    """Require explicit timezones; never infer a machine-local timezone."""
    if "created_unix" in value:
        raw = value["created_unix"]
        if not finite_nonnegative(raw):
            return None
        try:
            return datetime.fromtimestamp(raw, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    for key in ("created_at_utc", "generated_at_utc", "retrieved_at_utc"):
        if key not in value:
            continue
        raw = value[key]
        if not isinstance(raw, str):
            return None
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return stamp.astimezone(timezone.utc) if stamp.utcoffset() is not None else None
        except (OverflowError, ValueError):
            return None
    return None


def budget_receipt(value: dict) -> dict:
    """The weekly publisher embeds the original gateway receipt in its package."""
    if value.get("contract") != "MASTER_MONDAY_MACHINE_PACKAGE_v1":
        return value
    receipt = value.get("api_receipt")
    if not receipt and isinstance(receipt, (dict, type(None))) and value.get("api_status") in {"failure", "skipped", "no_inference", "artifact_lost"}:
        # This package supplies no priced receipt. Existing liability accounting
        # remains authoritative for an unresolved transport or interrupted call.
        return value
    if (not isinstance(receipt, dict) or receipt.get("contract") != "API_AGENT_RECEIPT_v3"
            or receipt.get("task") != "WEEKLY_CALIBRATION_SHADOW"):
        raise ValueError("INVALID_MASTER_MONDAY_COST_RECEIPT")
    return receipt


def cost_receipt_identity(value: dict, path: Path, created: datetime) -> tuple:
    """Prefer provider call IDs to a weaker request/creation-time observation."""
    single = value.get('response_id')
    multiple = value.get('response_ids')
    if single is not None and (not isinstance(single, str) or not single.strip()):
        raise ValueError('COST_IDENTITY_INVALID')
    if multiple is not None and (not isinstance(multiple, list) or
            any(not isinstance(x, str) or not x.strip() for x in multiple)):
        raise ValueError('COST_IDENTITY_INVALID')
    if multiple:
        if len(set(multiple)) != len(multiple) or (single is not None and single not in multiple):
            raise ValueError('COST_IDENTITY_INVALID')
        return ('paid_responses', tuple(sorted(multiple)))
    if single is not None:
        return ('paid_responses', (single,))
    request = value.get('request_hash') or value.get('request_sha256')
    return ('request_observation', str(request), created.isoformat()) if request else ('path', str(path))
