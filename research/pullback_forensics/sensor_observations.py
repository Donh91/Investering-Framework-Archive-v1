"""Public evidence coverage in Rolling14. No registry transitions or scores.

The immutable July cases are pinned historical checkpoints, never current
signals. Modern owners and related observations do not replace legacy rules.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path

from research.pullback_forensics.calibration_audit import a, unique

LAB = Path("06_RESEARCH_LAB")
ML = Path("04_MARKET_LEARNING")
TESTS = ML / "forward_tests/historical_shadow_v1"
WEEKLY = LAB / "shared_row_model_tournament_v1/weekly"
ENTRY = ML / "entry_signals/LATEST.json"
FNP = Path("research/framework_memory/fnp_forward_rows/LATEST.json")
FABLE = (
    ML / "fable_ota_shadow/2026-07-14T164600Z__fable-ota-ping-13__shadow-evaluation.md"
)
CHECK = Path(
    "02_DATA_PING/live_state_handover/registries/2026-07-20T054959Z__active-gate-and-edge-event-registry__canonical.md"
)
BREADTH = ML / "breadth/forward/2026-07-11__breadth-snapshot-forward-001-compact.csv"
T2 = (
    LAB
    / "m2_checkpoints/2026-10-05__T2-legacy-btc-partial-evaluator-recovery-status-v2.json"
)
T3 = (
    LAB
    / "forward_tests/2026-07-12__active-test-registry-sensor-audit-v1__canonical-addendum.md"
)
CLOSED = LAB / "historical_altseason_pullback_v1/ROUND2_TERMINAL_RESEARCH_DECISION.md"
PINS = {
    T2: "a65f80c04cd2494f2c8c8e09e4051bca9c39ba6e1d28b75bd64a19eb15fe3718",
    T3: "0f4de848cf83d19ae51ae17367d5c8b0ddedeed3e1008c0cecda62cad81e1a2c",
    FABLE: "0e9185bae05fe08ff8b431e5a77001fd5cdd5801ce60f85caaabb939bad00752",
    CHECK: "789d08630da0dd8d183fb107abf8903f47bb4519e0acf80e0a980738e4290165",
    BREADTH: "ade04f99ae0494a93845de0d2a7715a850da0cb17259f74f988d1bdb42bde087",
    CLOSED: "ea8eee8133a1af2da967af9d3972908d74dd3f052d0d355638e0b3af2de32e7a",
}


def check(condition):
    if not condition:
        raise ValueError("unverified owner output")


def count(n):
    check(type(n) is int and n >= 0)
    return n


def packet(root, path):
    p = root / path
    check(not p.is_symlink() and p.resolve().is_relative_to(root.resolve()))
    check(p.stat().st_size <= 1_000_000)
    raw = p.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if path in PINS:
        check(digest == PINS[path])
    return raw, digest


def read(root, path, contract):
    raw, digest = packet(root, path)
    doc = json.loads(raw, object_pairs_hook=unique)
    check(doc["contract"] == contract)
    return doc, digest


def fresh(doc, now, days):
    issued = a.utc(doc["generated_at_utc"])
    check(timedelta(0) <= now - issued <= timedelta(days=days))
    return issued


def tournament(root, now, *_):
    report, digest = read(
        root, WEEKLY / "LATEST.json", "SHARED_ROW_TOURNAMENT_WEEKLY_v1"
    )
    stamp = fresh(report, now, 9)
    week = stamp.strftime("%G-W%V")
    check((report["iso_year"], report["iso_week"]) == stamp.isocalendar()[:2])
    check(
        packet(root, WEEKLY / f"SHARED_ROW_TOURNAMENT_WEEKLY_{week}.json")[1] == digest
    )
    check(
        report["canonical_effect"] is False
        and report["decision_quality_not_proven"] is True
    )
    check(
        report["authority"] == "RESEARCH_ONLY_NON_CANONICAL"
        and report["status"] == "EVALUATING"
    )
    check(
        report["binary_outcome_semantics"]
        == "ETHBTC_FORWARD_RELATIVE_RETURN_GT_ZERO_NOT_ALTSEASON_LIFECYCLE"
    )
    integrity = report["consumer_integrity_filter"]
    n = count(report["eligible_rows_total"])
    check(n > 0 and n == count(integrity["raw_rows"]))
    check(count(integrity["raw_divergences"]) == count(report["divergences_total"]))
    check(
        "outcome_receipt" in integrity["excluded"]
        and all(count(v) == 0 for v in integrity["excluded"].values())
    )
    census = report["dependence_census"]
    check(
        census["statistical_independence_verified"] is False
        and count(census["eligible_row_n"]) == n
    )
    blocks = count(census["fixed_28d_calendar_block_n"])
    check(
        blocks == len(census["calendar_blocks"])
        and sum(count(b["observed_row_n"]) for b in census["calendar_blocks"]) == n
    )
    check(
        blocks > 0
        and len({count(b["block_index"]) for b in census["calendar_blocks"]}) == blocks
    )
    if "endpoint_clock" not in report:
        return {"status": "PRE_CLOCK_FIX_UNVERIFIED", "week": week,
                "sha256": digest, "parents": n}
    check(report["endpoint_clock"] == "FIRST_SETTLED_HOURLY_CLOSE_V1")
    p = report["component_vetoes"]
    check(
        p["status"] == "DESCRIPTIVE_ONLY"
        and p["candidate"] == "C07_SIMPLE_3"
        and p["unit"] == "ADMITTED_PARENT_NOT_PAIRWISE_COPIES"
    )
    coverage = {}
    for h in ("24h", "72h", "7d"):
        m = report["candidate_performance"]["C07_SIMPLE_3"][h]
        total = count(m["n"])
        check(total == sum(count(m[k]) for k in ("tp", "tn", "fp", "fn")) <= n)
        results = p["horizons"][h]
        pending = count(results["pending"])
        late = count(results["clock_quarantined"])
        check(count(results["observed"]) == total and pending + late + total == n)
        check(count(results["disjoint_n"]) <= total)
        coverage[h] = {"observed": total, "pending": pending,
                       "clock_quarantined": late, "disjoint": results["disjoint_n"]}
    return {
        "status": "OWNER_WEEKLY_COVERAGE_ONLY",
        "week": week,
        "asof": report["generated_at_utc"],
        "sha256": digest,
        "parents": n,
        "calendar_blocks_28d": blocks,
        "independent_shocks": None,
        "ethbtc_only": coverage,
    }


def partial(root, now, *_):
    packet(root, T2)
    doc, digest = read(root, FNP, "FNP_CUMULATIVE_RUN_RECEIPT_v1")
    fresh(doc, now, 2)
    check(
        doc["authority"]["research_only"] is True
        and doc["authority"]["binding"] is False
    )
    check(
        doc["authoritative_fnp_evaluator_available"] is False
        and doc["derived_fnp_metrics_emitted"] is False
    )
    check(
        doc["status"] in {"PASS", "PASS_NO_ELIGIBLE_INPUT"}
        and not doc["errors"]
        and count(doc["invalid_input_count"]) == 0
    )
    return {
        "status": "SUPERSEDED_NO_POLICY_REPLAY",
        "fnp_source_rows": count(doc["current_source_row_count"]),
        "fnp_asof": doc["generated_at_utc"],
        "sha256": digest,
        "trigger": "FROZEN_REPLACEMENT_AND_EXECUTION_RECEIPT",
    }


def deployment(root, now, *_):
    packet(root, T3)
    doc, digest = read(root, ENTRY, "ENTRY_SIGNAL_LATEST_v1")
    fresh(doc, now, 2)
    gate = doc["promotion_authority"]
    check(
        gate["permits_active_state"] is False
        and gate["status"] == "FORWARD_ONLY_NOT_PROMOTION_READY"
    )
    check(doc["measurement_validity"]["graduated_deployment_promotion"] == gate)
    check(doc["authority"]["portfolio_execution"] is False and doc["state"] == "WAIT")
    return {
        "status": "NO_DEPLOYMENT_EVALUATOR",
        "related_entry_gate": gate["status"],
        "sha256": digest,
        "trigger": "POINT_IN_TIME_UNIVERSE_FAKE_ROTATION_METHOD_AND_DECISION_ROWS",
    }


def breadth(root, now, *_):
    packet(root, BREADTH)
    doc, digest = read(root, ENTRY, "ENTRY_SIGNAL_LATEST_v1")
    fresh(doc, now, 2)
    m = doc["measurement_validity"]
    snap = doc["market_snapshot"]
    check(m == snap["measurement_validity"] and m["evidence_role"] == "PROXY_ONLY")
    check(
        m["independent_rotation_confirmation_eligible"] is False
        and m["breadth_entry_permission"] == "RETIRED_ZERO_WEIGHT"
    )
    check(timedelta(0) <= now - a.utc(snap["captured_at_utc"]) <= timedelta(days=2))
    files = list((root / BREADTH.parent).glob("*.csv"))
    check(len(files) == 1)
    return {
        "status": "SINGLE_HISTORICAL_SNAPSHOT",
        "included_at_freeze": 71,
        "archived_files": len(files),
        "related_proxy_only": True,
        "proxy_asof": snap["captured_at_utc"],
        "sha256": digest,
        "trigger": "COMPARABLE_FROZEN_MEMBERSHIP_AND_OUTCOME",
    }


def legacy(root, now, archive, _cn):
    queue, _ = read(
        root,
        ML / "shadow_registry/LEGACY_RECOVERY_QUEUE.json",
        "LEGACY_SHADOW_RECOVERY_QUEUE_v1_2",
    )
    definitions, _ = read(
        root,
        LAB
        / "historical_sensor_recovery_v1/RECOVERED_LEGACY_SENSOR_DEFINITIONS_2026-08-21.json",
        "RECOVERED_LEGACY_SENSOR_DEFINITIONS_v1",
    )
    reg, _ = read(
        root,
        TESTS / "PROSPECTIVE_TEST_REGISTRY.json",
        "HISTORICAL_SHADOW_PROSPECTIVE_TEST_REGISTRY_v1",
    )
    gate, digest = read(
        root,
        TESTS / "SOURCE_ACQUISITION_BLOCKERS.json",
        "HISTORICAL_SHADOW_PROSPECTIVE_SOURCE_BLOCKERS_v1",
    )
    check(
        all(
            d["authority"] == "RESEARCH_ONLY_NON_CANONICAL"
            for d in (queue, definitions, reg, gate)
        )
    )
    check(
        all(
            gate[k] is False
            for k in (
                "activation_allowed",
                "eligible_rows_allowed",
                "proxy_substitution_allowed",
            )
        )
    )
    check(archive["source_gate_open"] is False and reg["promotion_authority"] is False)
    ids = unique((r["sensor_id"], r) for r in definitions["recovered_definitions"])
    check(ids.keys() == unique((r["sensor_id"], r) for r in queue["candidates"]).keys())
    tests = unique((r["test_id"], r) for r in reg["tests"])
    check(tests.keys() == {"PT-HS-001", "PT-HS-002"})
    check(
        packet(root, TESTS / "PROSPECTIVE_EVENT_LEDGER.csv")[1]
        == "e561d899523a7b54a21ee6cdc1fc38057b955d7d3121c9c1c64649cda2e6baa8"
    )
    fields = unique((r["field_id"], r) for r in gate["blocking_fields"])
    check(
        fields.keys()
        == {
            "stablecoin_alt_inflow_3d",
            "large_cap_alt_volume_share_3d",
            "btc_dominance",
        }
    )
    check(
        {t["sensor_id"] for t in tests.values()}
        == {"EARLY_ROTATION_PRE_TRIGGER_V1_1", "FAKE_ROTATION_TYPE3_V2"}
    )
    for test in tests.values():
        check(
            test["sensor_id"] in ids
            and count(test["row_count"]) == count(test["eligible_row_count"]) == 0
        )
        check(
            test["promotion_eligible"] is False
            and test["status"] == "PREREGISTERED_DATA_READINESS_PENDING"
        )
    check(
        all(
            set(v["applies_to"]) == set(tests)
            and v["required_resolution"]
            and v["status"].endswith("_BLOCKED")
            for v in fields.values()
        )
    )
    return {
        "status": "BLOCKED_NO_PROXY",
        "definitions": len(ids),
        "tests": len(tests),
        "registered_rows": 0,
        "required_contract_items": {
            k: len(v["required_resolution"]) for k, v in fields.items()
        },
        "sha256": digest,
    }


def fable(root, *_):
    packet(root, FABLE)
    packet(root, CHECK)
    return {
        "status": "HISTORICAL_CASE_ONLY",
        "event": "ROTATION_REPAIR_EDGE_20260712_01",
        "at_2026_07_20": "OPEN_TRIGGERED",
        "files": len(list((root / FABLE.parent).glob("*.md"))),
        "trigger": "FROZEN_TYPE2_ADJUDICATION_AND_COMPARABLE_BREADTH",
    }


def historical(root, *_):
    packet(root, CLOSED)
    return {
        "status": "CLOSED_ROUND2_NO_ROBUST_EDGE",
        "anchors": 46,
        "controls": 45,
        "trigger": "SEPARATE_PREREGISTRATION_REQUIRED",
    }


def navigator(root, now, archive, cn):
    check(count(cn["all"]["paired"]["rows"]) <= count(cn["all"]["eligible"]))
    check(cn["status"] in {"NO_COMPLETE_PAIR", "DESCRIPTIVE"})
    return {
        "status": "LEGACY_RULES_UNRECOVERED",
        "modern_observed": count(cn["all"]["eligible"]),
        "modern_paired": count(cn["all"]["paired"]["rows"]),
        "drift_weeks": count(cn["census"].get("DESCRIPTIVE_SOURCE_DRIFT", 0)),
        "trigger": "ORIGINAL_CLOCK_HORIZONS_AND_WEIGHTS",
    }


FAMILIES = {
    "SHARED_ROW_MODEL_TOURNAMENT_V1": tournament,
    "LEGACY_GATE_BTC_PARTIAL_FT1": partial,
    "LEGACY_GRADUATED_DEPLOYMENT_V1_1": deployment,
    "BREADTH_FORWARD_FAMILY": breadth,
    "RECOVERED_LEGACY_SENSOR_FAMILY_2026_08_21": legacy,
    "FABLE_OTA_SHADOW_FAMILY": fable,
    "HISTORICAL_ALTSEASON_PULLBACK_LAB": historical,
    "CYCLE_NAVIGATOR_RESEARCH_FAMILY": navigator,
}


def observe(root, now, archive, cn):
    results = {}
    for sid, fn in FAMILIES.items():
        try:
            row = archive["registered"][sid]
            check(
                archive["status"] == "INVENTORY_ONLY"
                and row["forward_enabled"] is False
            )
            check(row["shape"] == "RECOVERY_REQUIRED" and count(row["missing"]) == 0)
            results[sid] = fn(root, now, archive, cn)
        except Exception:  # noqa: BLE001 - optional sources are isolated, never emit raw errors
            results[sid] = {"status": "UNKNOWN_RECHECK_OWNER"}
    return results
