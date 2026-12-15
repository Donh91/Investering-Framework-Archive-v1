"""Weekly calibration memory: the machine's own recent conclusions and 1/2/4-week outcome rollups.

Each weekly calibration used to see one frozen week only. Many claims cannot be checked inside that week: a 168h
Compass forecast issued late in week N matures in week N+1, and recurring calibration errors only show over several
weeks. This deterministic builder gives every weekly run:

- prior_weeks: the last four published Master Monday machine packages (own conclusions, delivery health, cost);
- rollups: matured Official/Shadow Compass outcomes counted over the last 1, 2 and 4 weeks, per horizon and asset;
- checkpoint: a fixed cadence anchored on ISO 2026-W51: every 4th week a 4-week retrospective, every other week a
  2-week retrospective, and a catch-up retrospective when the last due one was not delivered.

Every row and prior summary passes the calibration cohort gate (calibration_cohort_v1) first: only admitted outcome
rows are counted, a window that spans a non-admitted week is NOT_EVALUABLE instead of being stitched across the gap,
and a prior summary counts only when its own build already applied the gate (older summaries carry a hidden
contribution from the excluded weeks). An empty clean cohort makes the memory NOT_EVALUABLE, never a recalibration.

No model call, no network, no write outside the returned object. Shadow/calibration evidence only: no framework-state,
model-weight, threshold or portfolio authority. Windows are nested (1W in 2W in 4W) and overlap, so they are never
independent evidence.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

try:  # package import inside the repository; file-path loading in tests falls back to the sibling module
    from scripts.master_monday.calibration_cohort_v1 import CPH, FAMILY_PRODUCTS, Cohort, prior_summary_admitted, week_tag
except ModuleNotFoundError:  # pragma: no cover - exercised by spec_from_file_location loaders
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location("calibration_cohort_v1", Path(__file__).with_name("calibration_cohort_v1.py"))
    _cc = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_cc)
    CPH, FAMILY_PRODUCTS, Cohort, prior_summary_admitted, week_tag = (_cc.CPH, _cc.FAMILY_PRODUCTS, _cc.Cohort,
                                                                       _cc.prior_summary_admitted, _cc.week_tag)

CONTRACT = "WEEKLY_CALIBRATION_MEMORY_v1"
ANCHOR_MONDAY = date(2026, 12, 14)  # Monday of ISO 2026-W51: week_index 0, a 4-week checkpoint
LOOKBACK_WEEKS = 4
SUMMARY_CHARS = 1200
WINDOWS = (("1W", 7), ("2W", 14), ("4W", 28))
CHECKPOINT_KINDS = ("CHECKPOINT_2W", "CHECKPOINT_4W", "CHECKPOINT_CATCHUP")
VERDICT_PREFIX = "RETROSPECTIVE"
OUTCOME_FAMILIES = (
    ("official", "04_MARKET_LEARNING/handlekompas/official/outcomes", "OFFICIAL_DAILY_COMPASS_OUTCOME_v1"),
    ("shadow_v2", "04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes", "SHADOW_COMPASS_V2_OUTCOME_v1"),
)


def _canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _clip(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    return text if len(text) <= SUMMARY_CHARS else text[:SUMMARY_CHARS] + " [truncated]"


def _utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp.astimezone(timezone.utc) if stamp.utcoffset() is not None else None


def week_index(iso_year: int, iso_week: int) -> int:
    return (date.fromisocalendar(iso_year, iso_week, 1) - ANCHOR_MONDAY).days // 7


def previous_weeks(iso_year: int, iso_week: int, count: int = LOOKBACK_WEEKS) -> list[tuple[int, int]]:
    """The `count` ISO weeks before the given one, newest first, across year boundaries."""
    monday = date.fromisocalendar(iso_year, iso_week, 1)
    out = []
    for back in range(1, count + 1):
        iso = (monday - timedelta(days=7 * back)).isocalendar()
        out.append((iso.year, iso.week))
    return out


def scheduled_kind(iso_year: int, iso_week: int) -> str:
    index = week_index(iso_year, iso_week)
    if index % 4 == 0:
        return "CHECKPOINT_4W"
    if index % 2 == 0:
        return "CHECKPOINT_2W"
    return "WEEKLY"


def _str_list(value: Any) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def load_prior_week(weekly_root: Path, iso_year: int, iso_week: int) -> dict[str, Any]:
    base = {"iso_year": iso_year, "iso_week": iso_week}
    path = weekly_root / str(iso_year) / f"W{iso_week:02d}" / "MASTER_MONDAY_MACHINE_PACKAGE.json"
    if not path.is_file():
        return {**base, "status": "MISSING"}
    raw = path.read_bytes()
    try:
        machine = json.loads(raw)
    except ValueError:
        return {**base, "status": "UNREADABLE"}
    if (not isinstance(machine, dict) or machine.get("contract") != "MASTER_MONDAY_MACHINE_PACKAGE_v1"
            or machine.get("iso_year") != iso_year or machine.get("iso_week") != iso_week):
        return {**base, "status": "IDENTITY_MISMATCH"}
    receipt = machine.get("api_receipt") if isinstance(machine.get("api_receipt"), dict) else {}
    scorecard = machine.get("scorecard") if isinstance(machine.get("scorecard"), dict) else {}
    layer = scorecard.get("analysis_layer") if isinstance(scorecard.get("analysis_layer"), dict) else {}
    counts = layer.get("experiment_outcome_counts") if isinstance(layer.get("experiment_outcome_counts"), dict) else {}
    translation = machine.get("operational_translation") if isinstance(machine.get("operational_translation"), dict) else {}
    learning = machine.get("learning_decision_impact") if isinstance(machine.get("learning_decision_impact"), dict) else {}
    memory = machine.get("calibration_memory") if isinstance(machine.get("calibration_memory"), dict) else {}
    cost = receipt.get("estimated_cost_usd")
    delivery = {
        **base,
        "delivery_status": "PUBLISHED",
        "source_path": str(path),
        "machine_package_file_sha256": hashlib.sha256(raw).hexdigest(),
        "api_status": machine.get("api_status") if isinstance(machine.get("api_status"), str) else None,
        "receipt_status": receipt.get("status") if isinstance(receipt.get("status"), str) else None,
        "model": receipt.get("model") if isinstance(receipt.get("model"), str) else None,
        "estimated_cost_usd": cost if type(cost) in (int, float) else None,
        "scorecard_status": scorecard.get("status") if isinstance(scorecard.get("status"), str) else None,
        "retrospective": {k: memory.get(k) for k in ("checkpoint_kind", "window_weeks", "model_verdict_status")
                          if k in memory} or None,
    }
    if not prior_summary_admitted(machine):
        # Delivery facts only: its conclusions were built from rows the cohort gate now excludes.
        return {**delivery, "status": "EXCLUDED_FROM_CALIBRATION", "calibration_admission": "EXCLUDED_BUILT_WITHOUT_COHORT_FILTER"}
    return {
        **delivery,
        "status": "PUBLISHED",
        "calibration_admission": "ADMITTED_BUILT_WITH_COHORT_FILTER",
        "analysis": _clip(machine.get("analysis")),
        "scorecard": {"status": scorecard.get("status"), "summary": _clip(layer.get("research_only_scorecard")),
                      "evidence_keys": _str_list(layer.get("evidence_keys"))},
        "operational_translation": {"status": translation.get("status"),
                                    "summary": _clip(translation.get("research_only_translation")),
                                    "evidence_keys": _str_list(translation.get("evidence_keys"))},
        "experiment_outcome_counts": {k: counts.get(k) for k in ("matured_outcome_count", "hit_count", "miss_count")
                                      if type(counts.get(k)) is int},
        "learning_decision_impact_status": learning.get("assessment_status"),
    }


def _empty_cell() -> dict[str, int]:
    return {"n": 0, "correct": 0, "incorrect": 0, "abstained": 0, "other": 0}


def _window_weeks(end: datetime, days: int) -> set[tuple[int, int]]:
    """The ISO weeks (Europe/Copenhagen) a 1/2/4-week window covers: the end's week and the ones before it."""
    last = end.astimezone(CPH).date()
    return {(d.isocalendar().year, d.isocalendar().week) for d in (last - timedelta(days=7 * k) for k in range(days // 7))}


def outcome_rollups(repo_root: Path, window_end: datetime, cohort: Any = None) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Count admitted matured Compass outcomes by family, window, horizon and asset. Counts only.

    A window is EVALUABLE only when every calendar week it spans is open for the product and every row maturing in
    it is admitted; otherwise it is NOT_EVALUABLE and carries no counts (no 2-4 week window across a gap).
    """
    cohort = cohort if cohort is not None else Cohort(repo_root)
    starts = {name: window_end - timedelta(days=days) for name, days in WINDOWS}
    earliest = min(starts.values())
    rollups: dict[str, Any] = {}
    diagnostics: list[dict[str, str]] = []
    for family, rel, contract in OUTCOME_FAMILIES:
        product = FAMILY_PRODUCTS[family]
        table: dict[str, dict[str, dict[str, dict[str, int]]]] = {name: {} for name, _ in WINDOWS}
        gaps: dict[str, set[str]] = {name: {week_tag(*wk) for wk in _window_weeks(window_end, days)
                                            if not cohort.week_open(product, *wk)} for name, days in WINDOWS}
        root = repo_root / rel
        for path in sorted(root.rglob("*.json")) if root.is_dir() else []:
            try:
                value = json.loads(path.read_bytes())
            except ValueError:
                diagnostics.append({"path": str(path.relative_to(repo_root)), "reason": "OUTCOME_UNREADABLE"})
                continue
            if not isinstance(value, dict) or value.get("contract") != contract:
                continue
            stamp = _utc(value.get("target_observation_at_utc") or value.get("matured_at_utc") or value.get("target_at_utc"))
            if stamp is None or not earliest <= stamp <= window_end:
                continue
            admitted, _, yw, status, reasons = cohort.compass_row(family, value)
            cohort.record("calibration_memory", admitted, product, yw, status, reasons)
            if not admitted:
                for name, _ in WINDOWS:
                    if stamp >= starts[name]:
                        gaps[name].add(week_tag(*(yw or (None, None))))
                continue
            horizon = value.get("horizon") if isinstance(value.get("horizon"), str) else "UNKNOWN"
            accuracy = value.get("direction_accuracy") if isinstance(value.get("direction_accuracy"), dict) else {}
            for name, _ in WINDOWS:
                if stamp < starts[name]:
                    continue
                by_asset = table[name].setdefault(horizon, {})
                for asset in ("btc", "eth"):
                    cell = by_asset.setdefault(asset, _empty_cell())
                    row = accuracy.get(asset)
                    cell["n"] += 1
                    correct = row.get("correct") if isinstance(row, dict) else None
                    if correct is True:
                        cell["correct"] += 1
                    elif correct is False:
                        cell["incorrect"] += 1
                    elif isinstance(row, dict) and row.get("result") == "ABSTAINED":
                        cell["abstained"] += 1  # a deliberate abstention, not missing evidence
                    else:
                        cell["other"] += 1
        rollups[family] = {name: ({"status": "NOT_EVALUABLE", "reason": "WINDOW_SPANS_NON_ADMITTED_WEEK",
                                   "non_admitted_weeks": sorted(gaps[name])} if gaps[name]
                                  else {"status": "EVALUABLE", "horizons": table[name]}) for name, _ in WINDOWS}
    return rollups, diagnostics


def _delivered_verdict(week: dict[str, Any]) -> bool:
    """PRESENT, or deterministically NOT_EVALUABLE (no clean cohort): neither is a missed checkpoint to catch up."""
    retro = week.get("retrospective") or {}
    return retro.get("checkpoint_kind") in CHECKPOINT_KINDS and retro.get("model_verdict_status") in ("PRESENT", "NOT_EVALUABLE")


def checkpoint_for(iso_year: int, iso_week: int, prior: list[dict[str, Any]]) -> dict[str, Any]:
    kind = scheduled_kind(iso_year, iso_week)
    window = {"CHECKPOINT_4W": 4, "CHECKPOINT_2W": 2}.get(kind, 1)
    # Catch-up: the most recent due checkpoint (among weeks that already ran with memory, newest first) was not
    # delivered. A failed checkpoint is therefore retried the very next week, never silently skipped.
    latest_due = next((w for w in prior if (w.get("retrospective") or {}).get("checkpoint_kind") in CHECKPOINT_KINDS), None)
    if kind == "WEEKLY" and latest_due is not None and not _delivered_verdict(latest_due):
        last_delivered = next((i for i, w in enumerate(prior) if _delivered_verdict(w)), None)
        window = max(2, min(4, last_delivered + 1 if last_delivered is not None else 4))
        kind = "CHECKPOINT_CATCHUP"
    return {"kind": kind, "due": kind != "WEEKLY", "window_weeks": window, "week_index": week_index(iso_year, iso_week),
            "anchor_monday": ANCHOR_MONDAY.isoformat(), "cadence": "4W when week_index%4==0, 2W when even, catch-up after a missed due verdict",
            "verdict_contract": f"When due, the scorecard summary starts with '{VERDICT_PREFIX} <window>W:' and cites calibration_memory."}


def build_calibration_memory(repo_root: Path, iso_year: int, iso_week: int, window_end_utc: str,
                             weekly_root: Path | None = None,
                             rollup_loader: Callable[..., tuple[dict[str, Any], list[dict[str, str]]]] = outcome_rollups,
                             cohort: Any = None) -> dict[str, Any]:
    weekly_root = weekly_root or repo_root / "research/api_agent/outputs/weekly"
    end = _utc(window_end_utc)
    if end is None:
        return {"contract": CONTRACT, "status": "UNAVAILABLE", "reason": "WINDOW_END_INVALID"}
    prior = [load_prior_week(weekly_root, y, w) for y, w in previous_weeks(iso_year, iso_week)]
    for week in prior:
        source = Path(week["source_path"]) if week.get("source_path") else None
        if source is not None and source.is_relative_to(repo_root):
            week["source_path"] = str(source.relative_to(repo_root))
    cohort = cohort if cohort is not None else Cohort(repo_root)
    rollups, diagnostics = rollup_loader(repo_root, end, cohort=cohort)
    delivered = [w for w in prior if w.get("delivery_status") == "PUBLISHED"]
    admitted = [w for w in prior if w["status"] == "PUBLISHED"]
    evaluable = any(isinstance(cell, dict) and cell.get("status") == "EVALUABLE"
                    for family in rollups.values() if isinstance(family, dict) for cell in family.values())
    costs = [w["estimated_cost_usd"] for w in delivered if w.get("estimated_cost_usd") is not None]
    memory = {
        "contract": CONTRACT,
        "authority": "SHADOW_CALIBRATION_MEMORY_ONLY",
        "status": "AVAILABLE" if admitted or evaluable else "NOT_EVALUABLE",
        "reason": None if admitted or evaluable else "CLEAN_COHORT_EMPTY",
        "iso_year": iso_year,
        "iso_week": iso_week,
        "window_end_utc": window_end_utc,
        "checkpoint": checkpoint_for(iso_year, iso_week, prior),
        "prior_weeks": prior,
        "machine_health": {
            "basis": "delivery facts of every published week, admitted or not; not calibration evidence",
            "weeks_examined": len(prior),
            "weeks_published": len(delivered),
            "weeks_admitted_for_calibration": len(admitted),
            "weeks_api_success": sum(1 for w in delivered if w.get("api_status") == "success"),
            "weeks_scorecard_ready": sum(1 for w in delivered if w.get("scorecard_status") == "READY"),
            "models": [w.get("model") for w in delivered],
            "cost_usd_total": round(sum(costs), 6) if costs else 0.0,
        },
        "outcome_rollups": {"windows": [name for name, _ in WINDOWS], "window_end_utc": window_end_utc,
                            "basis": "matured-at (target observation) time, same rule as compass_learning; admitted rows only", **rollups},
        "cohort": cohort.lane_block("calibration_memory"),
        "diagnostics": diagnostics,
        "rules": [
            "prior_weeks are this machine's own published shadow conclusions: re-test them against newly matured evidence, never defer to them.",
            "Late-maturing outcomes (168h tactical, strategic checkpoints) make week-N claims checkable only in weeks N+1..N+3; look for them here.",
            "Rollup windows are nested and overlapping (1W in 2W in 4W): never count them as independent samples.",
            "Counts are descriptive only: no forecast-skill claim, promotion, threshold or weight change follows from them.",
            "A missing or failed prior week is missing evidence, not a neutral or good week.",
            "A prior week with status EXCLUDED_FROM_CALIBRATION shows delivery facts only; its conclusions were built from excluded rows.",
            "A NOT_EVALUABLE window or memory has no clean population: no retrospective skill claim, no recalibration.",
        ],
    }
    memory["memory_sha256"] = hashlib.sha256(_canonical(memory)).hexdigest()
    return memory


def safe_build_calibration_memory(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """The weekly run must never fail because memory could not be built; it degrades to an explicit UNAVAILABLE lane."""
    try:
        return build_calibration_memory(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - memory is optional evidence; the failure is recorded, not hidden
        return {"contract": CONTRACT, "status": "UNAVAILABLE", "reason": f"BUILD_FAILED:{type(exc).__name__}:{str(exc)[:200]}"}


def model_verdict_status(memory: Any, api_status: str, api: Any) -> str:
    """Whether the model delivered the due retrospective in its scorecard section."""
    if not isinstance(memory, dict) or memory.get("contract") != CONTRACT:
        return "MEMORY_UNAVAILABLE"
    checkpoint = memory.get("checkpoint") if isinstance(memory.get("checkpoint"), dict) else {}
    if not checkpoint.get("due"):
        return "NOT_DUE"
    if memory.get("status") == "NOT_EVALUABLE":
        return "NOT_EVALUABLE"
    if api_status != "success" or not isinstance(api, dict):
        return "API_UNAVAILABLE"
    section = api.get("scorecard")
    if not isinstance(section, dict) or section.get("status") != "READY":
        return "MISSING"
    summary = section.get("summary")
    refs = section.get("evidence_keys")
    prefix = f"{VERDICT_PREFIX} {checkpoint.get('window_weeks')}W:"
    if isinstance(summary, str) and summary.lstrip().startswith(prefix) and isinstance(refs, list) and "calibration_memory" in refs:
        return "PRESENT"
    return "MISSING"


def checkpoint_record(memory: Any, api_status: str, api: Any) -> dict[str, Any]:
    """Deterministic, model-independent record the publisher stores with every week."""
    checkpoint = memory.get("checkpoint") if isinstance(memory, dict) and isinstance(memory.get("checkpoint"), dict) else {}
    return {
        "contract": "WEEKLY_CALIBRATION_MEMORY_RECORD_v1",
        "memory_contract": memory.get("contract") if isinstance(memory, dict) else None,
        "memory_status": memory.get("status") if isinstance(memory, dict) else "UNAVAILABLE",
        "memory_sha256": memory.get("memory_sha256") if isinstance(memory, dict) else None,
        "checkpoint_kind": checkpoint.get("kind", "UNAVAILABLE"),
        "window_weeks": checkpoint.get("window_weeks"),
        "model_verdict_status": model_verdict_status(memory, api_status, api),
    }
