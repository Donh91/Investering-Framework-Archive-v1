"""Read-only comparison of archived Director examples. No live imports or model calls.

Run from a full checkout: python -m scripts.research.director_exposure_replay TIP COUNT
TIP is a pinned publication commit. COUNT is the number of consecutive archived runs.
Reject gaps and mismatched snapshots instead of inferring the population from examples.
"""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
import os
import re
import subprocess
import sys

REGISTRY = "research/experiment_lifecycle/LATEST_EXPERIMENT_REGISTRY.json"
ROOT = "research/api_agent/outputs/daily/"
PRIORITY = ("MATURED_SUPPORTED", "MATURED_NOT_SUPPORTED", "MATURED_INCONCLUSIVE")
FIELDS = ("candidate_id", "state", "kind", "title", "matured_outcome_count", "observation_count")
LIMIT = 20


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON key")
    return result


def _integer(value):
    return type(value) is int and value >= 0


def output_summary(output):
    """Report observable fields of the actual response. No shadow decision exists."""
    doc = json.loads(output, object_pairs_hook=_unique)
    require(isinstance(doc, dict) and doc.get("status") in ("READY", "DEGRADED", "BLOCKED"),
            "unknown response status")
    forecasts = doc.get("forecast_candidates")
    require(isinstance(forecasts, list) and all(isinstance(item, dict) for item in forecasts),
            "unknown forecast slots")
    # Count exact ID tokens once per response. A mention does not establish influence.
    # Search decoded values: serializing a newline would insert a literal 'n'
    # just before an ID and hide its word boundary. Object keys are schema.
    named = set()
    pending = [doc]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str):
            named.update(re.findall(r"\bEC-[0-9a-f]{20}\b", value))
    return doc["status"], len(forecasts), named


def snapshot(registry, context, receipt, output):
    """Verify archived bytes and reproduce the visible order independently."""
    src, ctx, rec = (json.loads(raw, object_pairs_hook=_unique)
                     for raw in (registry, context, receipt))
    require(rec["task"] == "DAILY_DIRECTOR_SHADOW" and rec["contract"] == "API_AGENT_RECEIPT_v3"
            and rec["status"] == "PASS" and isinstance(rec["response_id"], str)
            and rec["response_id"].strip(), "unconfirmed run")
    require(rec["context_hash"] == sha256(context).hexdigest()
            and rec["output_hash"] == sha256(output).hexdigest(), "receipt mismatch")
    refs = [row for row in ctx["learning_context_provenance"] if row["field"] == "experiment_learning"]
    require(len(refs) == 1 and refs[0]["path"] == REGISTRY
            and refs[0]["sha256"] == sha256(registry).hexdigest(), "wrong input generation")
    stamp = datetime.strptime(src["generated_at_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    require(_integer(rec["created_unix"]) and stamp.timestamp() <= rec["created_unix"], "future input")
    view = ctx["experiment_learning"]
    require(src["contract"] == "EXPERIMENT_LIFECYCLE_REGISTRY_v1"
            and src["authority"] == view["authority"] == "SHADOW_ONLY_NO_AUTOMATIC_PROMOTION", "authority")
    require(src.get("outcome_count_contract") == "EXPERIMENT_OUTCOME_COUNTS_v2", "count contract")
    rows = src["candidates"]
    require(isinstance(rows, list) and rows, "missing roster")
    indexed = {}
    for row in rows:
        key, state = row["candidate_id"], row["state"]
        require(re.fullmatch(r"EC-[0-9a-f]{20}", key) and key not in indexed, "candidate identity")
        require(isinstance(state, str) and state and
                (not state.startswith("MATURED") or state in PRIORITY), "state")
        require(_integer(row["matured_outcome_count"]) and _integer(row["observation_count"]), "count")
        require(state not in PRIORITY or row["matured_outcome_count"] > 0, "missing maturity")
        indexed[key] = row
    counts = Counter(row["state"] for row in rows)
    for owner in (src, view):
        require(_integer(owner["candidate_count"]) and owner["candidate_count"] == len(indexed)
                and owner["state_counts"] == dict(counts)
                and all(_integer(v) for v in owner["state_counts"].values()), "incomplete roster")
    ranked = [key for state in PRIORITY for key in sorted(indexed) if indexed[key]["state"] == state]
    actual = ranked[:LIMIT]
    projected = [{field: indexed[key][field] for field in FIELDS} for key in actual]
    require(json.dumps(projected, sort_keys=True) ==
            json.dumps(view["decision_relevant_matured_examples"], sort_keys=True), "projection drift")
    return rec["created_unix"], stamp, indexed, actual, output_summary(output), rec


def receipt_usage(receipts):
    """Whole historical responses only. Never price examples or infer an invoice."""
    unavailable = {"status": "UNAVAILABLE"}
    if not receipts:
        return unavailable
    seen = set()
    inputs = outputs = 0
    estimated = Decimal(0)
    for rec in receipts:
        ids = rec.get("response_ids")
        count = rec.get("attempt_count")
        # A missing usage block can be encoded as zero by the gateway. Do not
        # attribute a partial total, or count the same response twice on retry.
        if (not _integer(count) or not count or not isinstance(ids, list)
                or len(ids) != count or ids[-1] != rec["response_id"]
                or any(not isinstance(key, str) or not key or key != key.strip() for key in ids)
                or len(set(ids)) != count or not seen.isdisjoint(ids)):
            return unavailable
        seen.update(ids)
        if not all(_integer(rec.get(k)) and rec[k] > 0 for k in ("input_tokens", "output_tokens")):
            return unavailable
        cost = rec.get("estimated_cost_usd")
        if type(cost) not in (int, float):
            return unavailable
        amount = Decimal(str(cost))
        if (not amount.is_finite() or amount < 0 or amount.as_tuple().exponent < -8
                or amount.adjusted() > 15):
            return unavailable
        inputs += rec["input_tokens"]
        outputs += rec["output_tokens"]
        estimated += amount
    return {"status": "REPORTED", "attempts": len(seen), "input_tokens": inputs,
            "output_tokens": outputs, "estimated_cost_usd": format(estimated, ".8f")}


def change_fields(old, current):
    """Offline only. An entry has no comparable prior in this pool."""
    if current["state"] != PRIORITY[-1]:
        return {}
    if old is None or old["state"] != PRIORITY[-1]:
        return {"change": "entry"}
    before = old["matured_outcome_count"]
    delta = current["matured_outcome_count"] - before
    require(delta >= 0, "count reversal")
    if not delta:
        return {}
    return {"change": "increase", "previous_matured_outcome_count": before,
            "matured_outcome_delta": delta}


def compact_size(examples):
    return len(json.dumps(examples, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def replay(snapshots):
    """First run is a baseline. Each count increase is one changed candidate per run."""
    last_time = previous = last_stamp = None
    pending = {}
    groups = ("increase", "entry")
    totals = Counter()
    seen = {"actual": set(), "shadow": set()}
    hits = {lane: Counter() for lane in seen}
    last_display = {lane: set() for lane in seen}
    adjacent = Counter()
    list_bytes = Counter()
    runs = slots = deferred = resolved_later = withdrawn = 0
    statuses = Counter()
    forecast_slots = named_examples = named_changes = 0
    receipts = []
    for now, stamp, rows, actual, response, rec in snapshots:
        receipts.append(rec)
        if previous is not None:
            require(now > last_time and stamp >= last_stamp, "clock reversal or repeat")
            require(previous.keys() <= rows.keys(), "missing candidates")
            require(stamp != last_stamp or previous == rows, "generation changed at fixed time")
            require(all(rows[key]["matured_outcome_count"] >= old["matured_outcome_count"]
                        for key, old in previous.items()), "count reversal")
        pool = {key: row["matured_outcome_count"] for key, row in rows.items()
                if row["state"] == PRIORITY[-1]}
        # A departure is unresolved evidence, never a successful display.
        for key in list(pending):
            if key not in pool:
                pending.pop(key)
                withdrawn += 1
        changes = {}
        if previous is not None:
            for key in pool:
                fields = change_fields(previous.get(key), rows[key])
                if fields:
                    changes[key] = fields
            for key, fields in changes.items():
                group = fields["change"]
                totals[group] += 1
                # Only the latest count can still be displayed. Preserve queue age.
                if key in pending:
                    withdrawn += 1
                pending[key] = (pending.get(key, (runs,))[0], runs)
        status, proposals, named = response
        statuses[status] += 1
        forecast_slots += proposals
        matched = named.intersection(actual)
        named_examples += len(matched)
        named_changes += len(matched.intersection(changes))
        # Preserve every supported/negative slot. Oldest outstanding changes first.
        reserved = [k for k in actual if k not in pool]
        order = sorted(pool, key=lambda k: (pending[k][0] if k in pending else runs + 1, -pool[k], k))
        shadow = (reserved + order)[:LIMIT]
        require(len(shadow) == len(actual), "slot count drift")
        # Compare adjacent lists by run and ID. Never compare to a stale last sighting.
        paired = {}
        for lane, ids in (("actual", actual), ("shadow", shadow)):
            seen[lane].update(ids)
            hits[lane].update(changes[key]["change"] for key in ids if key in changes)
            paired[lane] = {key for key in ids if key in last_display[lane]
                            and changes.get(key, {}).get("change") == "increase"}
            adjacent[lane] += len(paired[lane])
            last_display[lane] = set(ids)
            examples = [{field: rows[key][field] for field in FIELDS} for key in ids]
            list_bytes[lane] += compact_size(examples)
            if lane == "shadow":
                # A deferred count shown later is not a new delta on its display date.
                tagged = [{**example, **changes.get(example["candidate_id"], {})}
                          for example in examples]
                list_bytes["shadow_with_changes"] += compact_size(tagged)
        adjacent["both"] += len(paired["actual"] & paired["shadow"])
        for key in shadow:
            if key in pending:
                # A later count cannot establish visibility of a superseded value.
                _, changed_at = pending.pop(key)
                resolved_later += int(changed_at < runs)
        deferred += sum(key in pending for key in changes)
        slots += len(actual)
        runs += 1
        previous, last_time, last_stamp = rows, now, stamp
    require(runs >= 2, "no comparison")
    require(deferred == resolved_later + withdrawn + len(pending), "unbalanced deferrals")
    return {
        "runs": runs, "slots_per_lane": slots, "unique": {k: len(v) for k, v in seen.items()},
        "changes": {g: totals[g] for g in groups},
        "immediate": {k: {g: c[g] for g in groups} for k, c in hits.items()},
        "adjacent_increases": dict(adjacent),
        "compact_list_utf8_bytes": dict(list_bytes),
        "shadow_deferred": deferred, "shadow_seen_later": resolved_later,
        "shadow_outstanding": len(pending), "shadow_unresolved": withdrawn,
        "actual_receipt_usage": receipt_usage(receipts),
        "actual_responses": {
            "status_counts": dict(statuses), "forecast_slots": forecast_slots,
            "displayed_ids_mentioned": named_examples, "changed_displayed_ids_mentioned": named_changes,
        },
        "decision_quality": "UNKNOWN", "economic_effect": "UNKNOWN",
    }


def _git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], timeout=30,
                                   env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})


def history(tip, count):
    require(re.fullmatch("[0-9a-f]{40}", tip) and 2 <= count <= 100, "pin and count required")
    revisions = _git("rev-list", "--first-parent", "--max-count=" + str(count),
                     tip, "--", ROOT).decode().splitlines()
    require(len(revisions) == count and revisions[0] == tip, "incomplete history or wrong tip")
    for rev in reversed(revisions):
        names = _git("diff-tree", "-r", "--no-commit-id", "--name-only",
                     rev + "^", rev, "--", ROOT).decode().splitlines()
        paths = [s for s in names if re.fullmatch(ROOT + r"\d{4}/\d\d/\d\d/\d{6}/context\.json", s)]
        require(len(paths) == 1, "ambiguous publication")
        prefix = rev + ":" + paths[0].removesuffix("context.json")
        yield snapshot(_git("show", rev + "^:" + REGISTRY), _git("show", prefix + "context.json"),
                       _git("show", prefix + "DAILY_DIRECTOR_RECEIPT.json"),
                       _git("show", prefix + "DAILY_DIRECTOR_OUTPUT.json"))


if __name__ == "__main__":
    try:
        report = replay(history(sys.argv[1], int(sys.argv[2])))
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, subprocess.SubprocessError):
        sys.exit("UNAVAILABLE: missing or inconsistent Director archive")
    print(json.dumps(report, sort_keys=True))
