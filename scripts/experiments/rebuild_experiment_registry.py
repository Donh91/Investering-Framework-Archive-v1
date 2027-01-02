#!/usr/bin/env python3
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from experiment_lifecycle import UNIT_CONTRACT_VERSION, canon, registry
import experiment_lifecycle_scientific_admission as scientific
import factor_test_admission as factor


def check_candidate_binding(candidate: dict, record: dict) -> None:
    """Compare the original admission to its current source without requalifying it."""
    spec = candidate["spec"]
    created = candidate.get("created_at_utc")
    if (not scientific.canonical_capture_clock(created)
            or record.get("candidate_created_at_utc") != created):
        raise ValueError("rebuild_admission_creation_mismatch")

    # Use the admission producer's projection, including the two-part factor design.
    # Rehashing an ID with today's identity schema would reject historical candidates.
    if spec.get("kind") == factor.FACTOR_KIND:
        if (record.get("admission_rule_reference") != factor.EXTENSION_CONTRACT
                or not isinstance(candidate.get("source"), dict)
                or candidate["source"].get("admission_extension") != factor.EXTENSION_CONTRACT
                or not isinstance(spec.get("factor_design"), dict)):
            raise ValueError("rebuild_admission_factor_invalid")
        current = factor.semantic_spec(spec)
    else:
        current = scientific.semantic_spec(spec)
    if canon(current) != canon(record["semantic_spec"]):
        raise ValueError("rebuild_admission_semantics_mismatch")

    # Forecast units are outside semantic_spec. Do not copy a qualification onto
    # a legacy target or silently remove an existing unit quarantine.
    if spec.get("kind") == "FORECAST_TEST":
        unit = spec.get("target_unit_contract_version")
        if (candidate.get("target_unit_contract_version", unit) != unit
                or (record["status"] == scientific.QUALIFIED and unit != UNIT_CONTRACT_VERSION)
                or (record["status"] == "TARGET_UNIT_QUARANTINED" and unit == UNIT_CONTRACT_VERSION)):
            raise ValueError("rebuild_admission_unit_mismatch")


def bind_admissions(value: dict, root: Path) -> None:
    """Restore the Director projection without admitting candidates or changing outcomes."""
    if root.parts[-2:] != ("research", "experiment_lifecycle"):
        raise ValueError("rebuild_admission_root_invalid")
    summary = root / "LATEST_SCIENTIFIC_ADMISSION_REGISTRY.json"
    try:
        if summary.is_symlink():
            raise ValueError("summary symlink")
        published = scientific.strict_json_loads(summary.read_text(encoding="utf-8"))
        frozen = scientific.existing_only_admissions(root / "admission")
        # Same earliest representative as registry(), retaining historical duplicates.
        sources, _ = scientific.strict_hold_candidate_rows(root / "candidates")
    except (OSError, ValueError) as exc:
        raise ValueError("rebuild_admission_source_invalid") from exc

    # Count equality alone misses a replaced ID. Never reuse the previous lifecycle
    # snapshot: it may lack these fields and its maturity counts may be stale.
    ids = {row["candidate_id"] for row in value["candidates"]}
    if (len(ids) != value["candidate_count"] or len(ids) != len(value["candidates"])
            or ids != frozen.keys() or ids != {c["candidate_id"] for _, c in sources}):
        raise ValueError("rebuild_admission_candidate_mismatch")
    for _, candidate in sources:
        record = frozen[candidate["candidate_id"]]
        spec = record.get("semantic_spec")
        if (not isinstance(spec, dict)
                or record.get("semantic_fingerprint") != scientific.digest(spec)
                or not isinstance(record.get("status"), str) or not record["status"].strip()
                or record.get("no_retroactive_rescore") is not True):
            raise ValueError("rebuild_admission_record_invalid")
        check_candidate_binding(candidate, record)

    # Use the admission producer's clock, never the later maturation clock.
    clock = published.get("generated_at_utc") if isinstance(published, dict) else None
    if not scientific.canonical_capture_clock(clock):
        raise ValueError("rebuild_admission_clock_invalid")
    expected = scientific.build_admission_registry(frozen, clock)
    if canon(expected) != canon(published):
        raise ValueError("rebuild_admission_projection_mismatch")

    for row in value["candidates"]:
        record = frozen[row["candidate_id"]]
        row["scientific_admission_status"] = record["status"]
        row["semantic_fingerprint"] = record["semantic_fingerprint"]
    value["rules"]["new_forward_execution_requires"] = scientific.QUALIFIED
    value["scientific_admission_registry_path"] = summary.relative_to(root.parent.parent).as_posix()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate-root", type=Path, required=True)
    ap.add_argument("--observation-root", type=Path, required=True)
    ap.add_argument("--forecast-root", type=Path, required=True)
    ap.add_argument("--outcome-root", type=Path, required=True)
    ap.add_argument("--receipt-root", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    if args.candidate_root.name != "candidates":
        raise ValueError("rebuild_admission_candidate_root_invalid")
    value = registry(
        args.candidate_root,
        args.observation_root,
        args.forecast_root,
        args.outcome_root,
        args.receipt_root,
        now,
    )
    bind_admissions(value, args.candidate_root.parent)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(canon(value))
    print(canon({"status": "PASS", "candidate_count": value["candidate_count"], "state_counts": value["state_counts"]}).decode().strip())


if __name__ == "__main__":
    main()
