#!/usr/bin/env python3
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from experiment_lifecycle import canon, registry
import experiment_lifecycle_scientific_admission as scientific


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
    except (OSError, ValueError) as exc:
        raise ValueError("rebuild_admission_source_invalid") from exc

    # Count equality alone misses a replaced ID. Never reuse the previous lifecycle
    # snapshot: it may lack these fields and its maturity counts may be stale.
    ids = {row["candidate_id"] for row in value["candidates"]}
    if len(ids) != value["candidate_count"] or ids != frozen.keys():
        raise ValueError("rebuild_admission_candidate_mismatch")
    for record in frozen.values():
        spec = record.get("semantic_spec")
        if (not isinstance(spec, dict)
                or record.get("semantic_fingerprint") != scientific.digest(spec)
                or not isinstance(record.get("status"), str) or not record["status"].strip()
                or record.get("no_retroactive_rescore") is not True):
            raise ValueError("rebuild_admission_record_invalid")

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
