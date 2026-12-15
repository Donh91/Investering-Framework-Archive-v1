"""Calibration cohort eligibility: which weeks and rows may enter the weekly calibration at all.

The weekly calibration must learn only from weeks in which the intended product machinery actually ran. 2026-W46..W51
were issued by an owner-authorized API-free continuity fallback whose weekly range equals the deterministic baseline;
W38..W45 were degraded. Labels alone did not stop those rows: they still entered recent scores, counts, peer
comparisons, rollups and the model prompt. This module is the single gate, applied while rows are loaded and before
any feature, lookback, aggregate, peer baseline, prompt/compaction or retuning step sees them.

Policy (CALIBRATION_COHORT_REGISTRY_v1, research/api_agent/CALIBRATION_COHORT_REGISTRY_v1.json):
- positive allowlist, default deny: a row is admitted only when its (product, ISO week, model/product version,
  horizon) has an admission entry, no tombstone, no fallback/degradation detector hit and a verified row identity;
- tombstones (EXCLUDE / QUARANTINE / PENDING) always win; product "*" covers every product;
- the original CN delivery pointer, API receipt and freeze are read as detectors, so a future fallback week is
  excluded without anyone writing a tombstone, and no week turns green automatically;
- a missing or invalid registry admits nothing (fail closed).

Excluded rows leave only week-level diagnostic facts (product, week, status, reason codes); none of their values,
scores or counts. Deterministic, offline, read-only.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

CONTRACT = "CALIBRATION_COHORT_ELIGIBILITY_v1"
REGISTRY_CONTRACT = "CALIBRATION_COHORT_REGISTRY_v1"
REGISTRY_REL = "research/api_agent/CALIBRATION_COHORT_REGISTRY_v1.json"
POLICY = "POSITIVE_ALLOWLIST_DEFAULT_DENY"
PRODUCTS = ("CN_WEEKLY_RANGE", "KOMPAS_OFFICIAL", "KOMPAS_STRATEGIC", "KOMPAS_SHADOW_V2")
TOMBSTONE_STATUSES = ("EXCLUDE", "QUARANTINE", "PENDING")
FALLBACK_ISSUER_METHODS = frozenset({"CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1"})
FALLBACK_REASON_CODES = frozenset({"CONTINUITY_FALLBACK"})
CN_WEEKLY_HORIZON = "7d"
CPH = ZoneInfo("Europe/Copenhagen")
_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
FAMILY_PRODUCTS = {"official": "KOMPAS_OFFICIAL", "strategic": "KOMPAS_STRATEGIC", "shadow_v2": "KOMPAS_SHADOW_V2"}


def _utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp.astimezone(timezone.utc) if stamp.utcoffset() is not None else None


def iso_week_cph(raw: Any) -> tuple[int, int] | None:
    """The Europe/Copenhagen ISO week of a UTC timestamp (the week a product was issued in)."""
    stamp = _utc(raw)
    if stamp is None:
        return None
    iso = stamp.astimezone(CPH).isocalendar()
    return iso.year, iso.week


def week_tag(year: int | None, week: int | None) -> str:
    return f"{year:04d}-W{week:02d}" if isinstance(year, int) and isinstance(week, int) else "UNKNOWN"


def _str_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) and v for v in value)


def _week_ok(year: Any, week: Any) -> bool:
    return type(year) is int and type(week) is int and 2000 <= year <= 2100 and 1 <= week <= 53


def validate_registry(registry: Any) -> str | None:
    """None when the registry is usable, else the reason code that makes the whole cohort fail closed."""
    if not isinstance(registry, dict) or registry.get("contract") != REGISTRY_CONTRACT:
        return "REGISTRY_CONTRACT_INVALID"
    if registry.get("policy") != POLICY:
        return "REGISTRY_POLICY_INVALID"
    tombstones, admitted = registry.get("tombstones"), registry.get("admitted")
    if not isinstance(tombstones, list) or not isinstance(admitted, list):
        return "REGISTRY_SHAPE_INVALID"
    seen: set[tuple[str, int, int]] = set()
    for row in tombstones:
        if (not isinstance(row, dict) or row.get("product") not in (*PRODUCTS, "*") or not _week_ok(row.get("iso_year"), row.get("iso_week"))
                or row.get("status") not in TOMBSTONE_STATUSES or not _str_list(row.get("reasons"))
                or not _str_list(row.get("decision_refs"))):
            return "REGISTRY_TOMBSTONE_INVALID"
        key = (row["product"], row["iso_year"], row["iso_week"])
        if key in seen:
            return "REGISTRY_TOMBSTONE_DUPLICATE"
        seen.add(key)
    admitted_keys: set[tuple[str, int, int]] = set()
    for row in admitted:
        evidence = row.get("evidence") if isinstance(row, dict) else None
        if (not isinstance(row, dict) or row.get("product") not in PRODUCTS or not _week_ok(row.get("iso_year"), row.get("iso_week"))
                or not _str_list(row.get("model_versions")) or not _str_list(row.get("horizons"))
                or not _str_list(row.get("decision_refs")) or not isinstance(evidence, dict)
                or not all(isinstance(evidence.get(k), str) and _HEX40.match(evidence[k])
                           for k in ("forecast_freeze_blob", "delivery_pointer_blob", "api_receipt_blob"))):
            return "REGISTRY_ADMISSION_INVALID"
        key = (row["product"], row["iso_year"], row["iso_week"])
        if key in admitted_keys:
            return "REGISTRY_ADMISSION_DUPLICATE"
        admitted_keys.add(key)
    return None


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


class Cohort:
    """One registry read per build; every lane asks the same object, so every lane applies the same decision."""

    def __init__(self, repo_root: Path, registry_path: Path | None = None) -> None:
        self.repo_root = repo_root
        self.registry_path = registry_path or repo_root / REGISTRY_REL
        try:
            raw = self.registry_path.read_bytes()
        except OSError:
            raw = b""
        self.registry_sha256 = hashlib.sha256(raw).hexdigest() if raw else None
        try:
            registry = json.loads(raw) if raw else None
        except ValueError:
            registry = None
        self.error = "REGISTRY_UNAVAILABLE" if registry is None else validate_registry(registry)
        self.registry = registry if self.error is None else None
        self.tombstones: dict[tuple[str, int, int], dict[str, Any]] = {}
        self.admitted: dict[tuple[str, int, int], dict[str, Any]] = {}
        if self.registry is not None:
            for row in self.registry["tombstones"]:
                self.tombstones[(row["product"], row["iso_year"], row["iso_week"])] = row
            for row in self.registry["admitted"]:
                self.admitted[(row["product"], row["iso_year"], row["iso_week"])] = row
        self._cn_cache: dict[tuple[int, int], tuple[list[str], list[str], str | None]] = {}
        self._lanes: dict[str, dict[str, Any]] = {}

    # ---- week level -------------------------------------------------------------------------------------------
    def cn_week_evidence(self, year: int, week: int) -> tuple[list[str], list[str], str | None]:
        """(fallback hits, degradation hits, model) read from the original CN delivery of that week."""
        key = (year, week)
        if key in self._cn_cache:
            return self._cn_cache[key]
        week_dir = self.repo_root / f"05_CYCLE_NAVIGATOR/weekly/{year:04d}/W{week:02d}"
        pointer = _load_json(week_dir / "CYCLE_NAVIGATOR_DELIVERY_POINTER.json")
        receipt = _load_json(week_dir / "CYCLE_NAVIGATOR_API_RECEIPT.json")
        fallback: list[str] = []
        degraded: list[str] = []
        model = receipt.get("model") if isinstance(receipt, dict) and isinstance(receipt.get("model"), str) else None
        if not isinstance(pointer, dict) or not isinstance(receipt, dict):
            degraded.append("CN_DELIVERY_EVIDENCE_MISSING")
        else:
            codes = pointer.get("status_reason_codes") if isinstance(pointer.get("status_reason_codes"), list) else []
            fallback += [c for c in codes if c in FALLBACK_REASON_CODES]
            if pointer.get("status") != "READY":
                degraded.append(f"DELIVERY_{pointer.get('status') if isinstance(pointer.get('status'), str) else 'UNKNOWN'}")
            degraded += [c for c in codes if isinstance(c, str) and c not in FALLBACK_REASON_CODES]
            if model in FALLBACK_ISSUER_METHODS:
                fallback.append("API_FREE_FALLBACK_ISSUER")
            tokens = receipt.get("input_tokens")
            if type(tokens) is not int or tokens <= 0:
                fallback.append("ZERO_OR_INVALID_INPUT_TOKENS")
            if receipt.get("api_request_performed") is False:
                fallback.append("NO_API_REQUEST")
            if self._range_identical(year, week):
                fallback.append("RANGE_IDENTICAL_TO_DETERMINISTIC_BASELINE")
        result = (sorted(set(fallback)), sorted(set(degraded)), model)
        self._cn_cache[key] = result
        return result

    def _range_identical(self, year: int, week: int) -> bool:
        freeze = _load_json(self.repo_root / f"05_CYCLE_NAVIGATOR/weekly/{year:04d}/W{week:02d}/CYCLE_NAVIGATOR_FORECAST_FREEZE.json")
        base = _load_json(self.repo_root / f"05_CYCLE_NAVIGATOR/range_baselines/forecasts/{year:04d}/W{week:02d}.json")
        if not isinstance(freeze, dict) or not isinstance(base, dict) or not isinstance(base.get("assets"), dict):
            return False
        for asset in ("BTC", "ETH"):
            b = base["assets"].get(asset) or {}
            pair = (freeze.get(f"{asset.lower()}_range_low"), freeze.get(f"{asset.lower()}_range_high"), b.get("low"), b.get("high"))
            if not all(type(x) in (int, float) for x in pair):
                return False
            if (round(float(pair[2]), 2), round(float(pair[3]), 2)) != (float(pair[0]), float(pair[1])):
                return False
        return True

    def week_decision(self, product: str, year: int | None, week: int | None, *, model_version: str | None = None,
                      horizon: str | None = None) -> tuple[bool, str, list[str]]:
        """(admitted, status, reason codes) for one product week. Status: ADMITTED, EXCLUDE, QUARANTINE or PENDING."""
        if self.error is not None:
            return False, "PENDING", [self.error]
        if not _week_ok(year, week):
            return False, "PENDING", ["ISSUANCE_WEEK_UNVERIFIABLE"]
        tomb = self.tombstones.get((product, year, week)) or self.tombstones.get(("*", year, week))
        if tomb is not None:
            return False, tomb["status"], list(tomb["reasons"])
        fallback, degraded, cn_model = self.cn_week_evidence(year, week)
        if fallback:
            return False, "EXCLUDE", ["DETECTED_SYSTEM_FALLBACK", *fallback, *degraded]
        entry = self.admitted.get((product, year, week))
        if entry is None:
            return False, "PENDING", ["NOT_ADMITTED_DEFAULT_DENY", *degraded]
        if degraded:
            return False, "QUARANTINE", ["ADMISSION_VETOED_BY_DEGRADED_DELIVERY", *degraded]
        if product == "CN_WEEKLY_RANGE":
            model_version = model_version or cn_model
        if model_version not in entry["model_versions"]:
            return False, "PENDING", ["MODEL_VERSION_NOT_ADMITTED"]
        if horizon not in entry["horizons"]:
            return False, "PENDING", ["HORIZON_NOT_ADMITTED"]
        return True, "ADMITTED", []

    def week_open(self, product: str, year: int, week: int) -> bool:
        """A calendar week a multi-week window may span: admitted for this product for some version/horizon."""
        if self.error is not None or not _week_ok(year, week):
            return False
        if (product, year, week) in self.tombstones or ("*", year, week) in self.tombstones:
            return False
        fallback, degraded, _ = self.cn_week_evidence(year, week)
        return not fallback and not degraded and (product, year, week) in self.admitted

    # ---- row level --------------------------------------------------------------------------------------------
    def compass_row(self, family: str, value: dict[str, Any]) -> tuple[bool, str, tuple[int, int] | None, str, list[str]]:
        """Admission of one matured Compass outcome: (admitted, product, issuance week, status, reasons)."""
        product = FAMILY_PRODUCTS[family]
        if family == "strategic":
            anchor = _load_json(self.repo_root / value["forecast_path"]) if isinstance(value.get("forecast_path"), str) else None
            issued = None
            if isinstance(anchor, dict) and anchor.get("anchor_id") == value.get("anchor_id"):
                issued = anchor.get("issued_at_utc") or anchor.get("anchored_at_utc") or anchor.get("created_at_utc")
            yw = iso_week_cph(issued)
            horizon = value.get("checkpoint") if isinstance(value.get("checkpoint"), str) else None
        else:
            yw = iso_week_cph(value.get("issued_at_utc"))
            horizon = value.get("horizon") if isinstance(value.get("horizon"), str) else None
        year, week = yw if yw else (None, None)
        if value.get("source_cn_issuer_method") in FALLBACK_ISSUER_METHODS:
            return False, product, yw, "EXCLUDE", ["UPSTREAM_CN_FALLBACK_ISSUER"]
        if self.error is None and _week_ok(year, week) and (product, year, week) in self.admitted:
            identity, version = self._row_identity(family, value)
            if identity:
                return False, product, yw, "PENDING", identity
        else:
            version = None
        admitted, status, reasons = self.week_decision(product, year, week, model_version=version, horizon=horizon)
        return admitted, product, yw, status, reasons

    def _row_identity(self, family: str, value: dict[str, Any]) -> tuple[list[str], str | None]:
        """Original issuance (id, hash, clock, revision) and an independently matured outcome for the same target."""
        problems: list[str] = []
        forecast = _load_json(self.repo_root / value["forecast_path"]) if isinstance(value.get("forecast_path"), str) else None
        if not isinstance(forecast, dict):
            return ["ISSUANCE_RECORD_MISSING"], None
        target, observed, matured = (_utc(value.get(k)) for k in ("target_at_utc", "target_observation_at_utc", "matured_at_utc"))
        if target is None or observed is None or matured is None or matured < observed:
            problems.append("OUTCOME_NOT_INDEPENDENTLY_MATURED")
        if not isinstance(value.get("outcome_sha256"), str) or not _HEX64.match(value["outcome_sha256"]):
            problems.append("OUTCOME_HASH_MISSING")
        if family == "official":
            for key in ("compass_id", "issued_at_utc", "compass_sha256"):
                if not value.get(key) or forecast.get(key) != value.get(key):
                    problems.append(f"ISSUANCE_{key.upper()}_MISMATCH")
            if not isinstance(forecast.get("bound_main_sha"), str) or not _HEX40.match(forecast["bound_main_sha"]):
                problems.append("ISSUANCE_REVISION_MISSING")
            if value.get("source_data_status") != "OK" or value.get("source_mapping_integrity_status") != "PASS":
                problems.append("OUTCOME_SOURCE_NOT_VERIFIED")
            version = forecast.get("decision_policy_version")
        elif family == "shadow_v2":
            for key in ("forecast_id", "issued_at_utc", "model_id"):
                if not value.get(key) or forecast.get(key) != value.get(key):
                    problems.append(f"ISSUANCE_{key.upper()}_MISMATCH")
            version = value.get("reasoner_version")
        else:
            if forecast.get("anchor_id") != value.get("anchor_id"):
                problems.append("ISSUANCE_ANCHOR_ID_MISMATCH")
            version = value.get("scoring_contract")
        return problems, version if isinstance(version, str) else None

    # ---- accounting -------------------------------------------------------------------------------------------
    def record(self, lane: str, admitted: bool, product: str, yw: tuple[int, int] | None, status: str, reasons: list[str]) -> None:
        book = self._lanes.setdefault(lane, {"admitted": 0, "excluded": {}})
        if admitted:
            book["admitted"] += 1
            return
        key = (product, *(yw or (None, None)))
        entry = book["excluded"].setdefault(key, {"status": status, "reasons": set()})
        if TOMBSTONE_STATUSES.index(status) < TOMBSTONE_STATUSES.index(entry["status"]):
            entry["status"] = status  # the strictest status seen for that week wins
        entry["reasons"].update(reasons)

    def lane_block(self, lane: str) -> dict[str, Any]:
        book = self._lanes.get(lane, {"admitted": 0, "excluded": {}})
        excluded = [{"product": p, "week": week_tag(y, w), "status": e["status"], "reasons": sorted(e["reasons"])}
                    for (p, y, w), e in sorted(book["excluded"].items(), key=lambda kv: (kv[0][0], kv[0][1] or 0, kv[0][2] or 0))]
        return {"contract": CONTRACT, "policy": POLICY, "registry_sha256": self.registry_sha256, "filter_applied": True,
                "status": "EVALUABLE" if book["admitted"] else "NOT_EVALUABLE", "admitted_row_count": book["admitted"],
                "excluded_weeks": excluded}

    def summary(self) -> dict[str, Any]:
        tombstones = [{"product": t["product"], "week": week_tag(t["iso_year"], t["iso_week"]), "status": t["status"],
                       "disposition": t.get("disposition"), "reasons": t["reasons"], "source_refs": t.get("source_refs")}
                      for t in (self.registry or {}).get("tombstones", [])]
        admitted = [{"product": a["product"], "week": week_tag(a["iso_year"], a["iso_week"]), "model_versions": a["model_versions"],
                     "horizons": a["horizons"]} for a in (self.registry or {}).get("admitted", [])]
        return {
            "contract": CONTRACT,
            "status": "APPLIED" if self.error is None else "REGISTRY_INVALID_FAIL_CLOSED",
            "filter_applied": True,
            "policy": POLICY,
            "registry_path": REGISTRY_REL,
            "registry_sha256": self.registry_sha256,
            "registry_error": self.error,
            "admitted": admitted,
            "tombstones": tombstones,
            "lanes": {lane: self.lane_block(lane) for lane in sorted(self._lanes)},
            "rules": [
                "Calibration lanes contain admitted rows only; a lane with status NOT_EVALUABLE has no clean evidence: say NOT_EVALUABLE, do not recalibrate.",
                "Excluded, quarantined and pending weeks are permanent gaps: never a zero, a miss, a success, a population member or a trend point.",
                "Never stitch a 2-4 week window across a non-admitted week, and never treat calendar weeks on both sides of a gap as neighbours.",
                "Prior weekly summaries built without this filter carry a hidden contribution from the gap and are excluded from calibration memory.",
                "A completed but degraded week is not a good product week; Master Monday delivery status READY is not admission.",
            ],
        }


def prior_summary_admitted(machine: Any) -> bool:
    """A prior Master Monday summary is calibration evidence only if that week's build already applied this filter."""
    cohort = machine.get("calibration_cohort") if isinstance(machine, dict) else None
    return isinstance(cohort, dict) and cohort.get("contract") == CONTRACT and cohort.get("filter_applied") is True


def machine_record(context_cohort: Any) -> dict[str, Any]:
    """What the publisher stores with every week, so later memory can tell clean summaries from pre-filter ones."""
    if not isinstance(context_cohort, dict) or context_cohort.get("contract") != CONTRACT:
        return {"contract": None, "filter_applied": False}
    return {"contract": CONTRACT, "filter_applied": context_cohort.get("filter_applied") is True,
            "status": context_cohort.get("status"), "registry_sha256": context_cohort.get("registry_sha256"),
            "lane_status": {k: (v or {}).get("status") for k, v in (context_cohort.get("lanes") or {}).items()}}
