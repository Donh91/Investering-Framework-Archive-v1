#!/usr/bin/env python3
"""S1 precedent health v1: the learning loop over the router's own receipts.

Counts, per rule, the AUTO decisions it made and the owner overrides of them (an override makes the rule CONTESTED,
and a CONTESTED rule stops auto-resolving until the owner re-confirms it), plus the escalation rate: the share of
valid receipts that went to the owner. Receipts whose self-hash does not verify are counted apart and never used.
With --queue it also reports the owner decision queue: pending items, owner answers (given, executed by S1, minted into
rules) and expiries, counted from its rule_stats plus its resolved entries, so compaction never changes the totals.
Output: S1_PRECEDENT_HEALTH_v1 with a health_sha256 self-hash. Pure; the clock is an argument.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_queue as Q  # noqa: E402
import precedent_ledger as PL  # noqa: E402
import route_escalation as RE  # noqa: E402

HEALTH_CONTRACT = "S1_PRECEDENT_HEALTH_v1"


def health(ledger: dict, receipts: list, now_utc: str, queue: dict | None = None) -> dict:
    now = PL.parse_utc(now_utc)
    if now is None:
        raise ValueError("now must be UTC Z time")
    valid = [r for r in receipts if RE.verify_receipt(r)]
    owner = sum(1 for r in valid if r.get("decision") == "OWNER_REQUIRED")
    rules = {}
    for rule in ledger.get("rules") or []:
        rid = rule.get("id")
        since = PL.parse_utc(rule.get("reconfirmed_utc")) or PL.parse_utc(rule.get("created_utc"))
        overrides = sum(1 for o in ledger.get("overrides") or []
                        if o.get("rule_id") == rid and since is not None and (PL.parse_utc(o.get("at_utc")) or since) > since)
        rules[rid] = {"auto_decisions": sum(1 for r in valid if r.get("auto") is True and r.get("matched_rule") == rid),
                      "overrides": overrides, "status": PL.rule_status(rule, ledger, now)}
    out = {
        "contract": HEALTH_CONTRACT,
        "at_utc": now_utc,
        "ledger_version": ledger.get("version"),
        "ledger_sha256": PL.canonical_sha256(ledger),
        "receipts_valid": len(valid),
        "receipts_invalid": len(receipts) - len(valid),
        "auto_decisions": sum(1 for r in valid if r.get("auto") is True),
        "owner_required": owner,
        "incomplete_escalations": sum(1 for r in valid if "S1_ESCALATION_INCOMPLETE" in (r.get("flags") or [])),
        "escalation_rate": f"{owner / len(valid):.4f}" if valid else None,
        "rules": rules,
        "contested": sorted((rid for rid, v in rules.items() if v["status"] == "CONTESTED"), key=lambda i: int(i[1:])),
    }
    if queue is not None:
        totals = Q.resolution_totals(queue)
        out["queue"] = {"pending": len(queue.get("items") or []), "owner_answers": totals["OWNER_ANSWER"],
                        "expired": totals["EXPIRED_FACTS_GONE"]["resolved"]}
    out["health_sha256"] = PL.canonical_sha256(out)
    return out


def verify(doc: dict) -> bool:
    if not isinstance(doc, dict) or doc.get("contract") != HEALTH_CONTRACT:
        return False
    return PL.canonical_sha256({k: v for k, v in doc.items() if k != "health_sha256"}) == doc.get("health_sha256")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", default=str(PL.LEDGER_PATH))
    ap.add_argument("--receipts", required=True, help="JSONL file, one S1_DECISION_RECEIPT_v1 per line")
    ap.add_argument("--now", required=True)
    ap.add_argument("--queue", help="the owner decision queue (S1_OWNER_DECISION_QUEUE_v1) to report as well")
    a = ap.parse_args(argv)
    receipts = []
    for line in Path(a.receipts).read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                receipts.append(json.loads(line))
            except ValueError:
                receipts.append(None)                          # counted as invalid
    queue = PL.load_json(a.queue) if a.queue else None
    print(json.dumps(health(PL.load_json(a.ledger), receipts, a.now, queue), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
