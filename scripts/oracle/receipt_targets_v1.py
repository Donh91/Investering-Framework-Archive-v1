#!/usr/bin/env python3
"""PROJECT ORACLE #722, requirement R3: due (binding, publication) targets from the existing receipt reader.

The outcome consumer (scripts/learning/strategic_compass_outcomes.py) is NOT
edited. Its own functions are composed read-only:

  receipt_due_candidates   the consumer's receipt_followup selection, step for
                           step (_receipt_frozen_targets per comment, a week
                           with two different cohorts is quarantined, the first
                           occurrence of a target key wins, due by
                           _oracle_time, the same stderr lines), returning
                           (cohort, bound target, publication comment) instead
                           of settling. The comment stays with its cohort, so
                           admission is recomputed from that exact object.
                           Parity with receipt_followup is a test on five
                           collections, and the consumer's selection source is
                           pinned by hash there, so a consumer change fails CI
                           instead of drifting.
  select_production_targets  per target, isolated: oracle_settlement_binding,
                           the owner's binding validation and due check,
                           admission v1 recomputed from the comment, then
                           stored evidence. Stored evidence that verifies is
                           ALREADY_PRESENT and never takes a slot, so history
                           cannot starve new targets; the rest go oldest first,
                           at most MAX_TARGETS, and every remaining key is
                           returned as DEFERRED. Every due key lands in exactly
                           one bucket: selected, already present, deferred or
                           an error with its typed code.
  produce_from_receipts    R3 + R2 (OwnerKlineSource) + the producer batch, for
                           a runner that injects the comments (the consumer's
                           own bounded census of the publication index), the
                           fixed cutoff and
                           the run's AcquisitionClock. Writes evidence only
                           through write_oracle_settlement.

Candidate CP040 (#2479/7539856981), adapted: no edit of the consumer, and no
caller-supplied issuer callback (the consumer's census already reads the Pages
run; the custody verifier re-checks issuer attempt and event at settlement).
Reachable by explicit call, and from the producer CLI only when
CN_ORACLE_RECEIPT_FOLLOWUP is exactly "1" inside the exact settlement job
(production_runner_v1); with the switch off, as on main, the CLI refuses.
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.learning import strategic_compass_outcomes as outcomes  # noqa: E402
from scripts.oracle import custody_receipt_v1 as custody  # noqa: E402
from scripts.oracle import owner_kline_source_v1 as kline  # noqa: E402
from scripts.oracle import settlement_producer_v1 as sp  # noqa: E402

_ISOLATED = (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError, OverflowError)


def receipt_due_candidates(repo: Path, now: datetime, comments: Iterable[Any]) -> list[tuple[dict, dict, Any]]:
    """outcomes.receipt_followup's selection, returning (cohort, bound target, comment)."""
    candidates: dict[str, tuple[dict, Any]] = {}
    conflicts: set[str] = set()
    for comment in comments:
        try:
            cohort = outcomes._receipt_frozen_targets(repo, comment, now)
            if cohort is None:
                continue
            week = cohort['week']
            if week in candidates and candidates[week][0] != cohort:
                conflicts.add(week)
            candidates[week] = (cohort, comment)
        except Exception as exc:
            print('ORACLE_RECEIPT_UNAVAILABLE:' + type(exc).__name__, file=sys.stderr)
    results, seen = [], set()
    for week, (cohort, comment) in sorted(candidates.items()):
        if week in conflicts:
            print('ORACLE_RECEIPT_CONFLICT', file=sys.stderr)
            continue
        for targets in cohort['targets'].values():
            for target in targets.values():
                identity = target['identity']
                key = identity['target_key']
                if key in seen or now < outcomes._oracle_time(identity['target_at_utc']):
                    continue
                seen.add(key)
                results.append((cohort, target, comment))
    return results


def select_production_targets(repo_root: Path, cutoff: datetime, comments: Iterable[Any], *,
                              expected: custody.ExpectedCustody = custody.COMPASS_OUTCOMES_RECEIPTS) -> dict:
    """Producer inputs for the targets due at `cutoff`, with every due key accounted for."""
    sp._require(sp._aware(cutoff), "ORACLE_PRODUCER_ARGUMENT_INVALID")
    ready, present, errors, due = [], [], {}, 0
    for cohort, bound, comment in receipt_due_candidates(Path(repo_root), cutoff, comments):
        due += 1
        key = bound['identity']['target_key']
        try:
            binding = outcomes.oracle_settlement_binding(cohort, bound)
            target, _ = sp.validate_binding(binding, cutoff)
            sp._require(target <= cutoff and binding['target_key'] == key, "ORACLE_PRODUCER_BINDING_INVALID")
            sp.admission_for_publication(binding, comment, expected)
            if sp.existing_evidence_matches(Path(repo_root), binding):
                present.append(key)
                continue
            ready.append((target, key, binding, comment))
        except sp.ProducerError as exc:
            errors[key] = exc.code
        except _ISOLATED:
            errors[key] = "ORACLE_PRODUCER_BINDING_INVALID"
    ready.sort(key=lambda row: (row[0], row[1]))
    chosen, rest = ready[:sp.MAX_TARGETS], ready[sp.MAX_TARGETS:]
    return {"targets": [(binding, comment) for _, _, binding, comment in chosen],
            "already_present": sorted(present), "deferred": [key for _, key, _, _ in rest], "errors": errors,
            "counts": {"due": due, "selected": len(chosen), "already_present": len(present), "deferred": len(rest),
                       "failed": len(errors)}}


def produce_from_receipts(repo_root: Path, comments: Iterable[Any], *, cutoff: datetime,
                          clock: sp.AcquisitionClock) -> dict:
    """Select (R3), fetch through the owner transport (R2), write once. Per-target isolation.

    Returns {"statuses", "created", "errors", "already_present", "deferred", "fetches", "counts"};
    a key's status is CREATED, DUPLICATE_NOOP, ALREADY_PRESENT, DEFERRED or FAILED (with its code
    in "errors"). The caller writes the run-bound produced list from "created"."""
    selection = select_production_targets(repo_root, cutoff, comments)
    source = kline.OwnerKlineSource([binding for binding, _ in selection["targets"]], cutoff=cutoff, clock=clock)
    batch = sp.produce_due_settlements(Path(repo_root), selection["targets"], source, as_of=cutoff,
                                       observation_clock=clock)
    statuses = dict(batch["statuses"])
    statuses.update({key: "ALREADY_PRESENT" for key in selection["already_present"]})
    statuses.update({key: "DEFERRED" for key in selection["deferred"]})
    statuses.update({key: "FAILED" for key in selection["errors"]})
    errors = {**selection["errors"], **batch["errors"]}
    return {"statuses": statuses, "created": batch["created"], "errors": errors,
            "already_present": selection["already_present"], "deferred": selection["deferred"],
            "fetches": source.fetches,
            "counts": {**selection["counts"], "failed": len(errors), "created": len(batch["created"])}}
