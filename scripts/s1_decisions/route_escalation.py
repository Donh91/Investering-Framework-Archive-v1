#!/usr/bin/env python3
"""S1 escalation router v1: decide an S1 escalation from owner precedent, or send it to the owner.

Input: an S1_ESCALATION_v1 JSON (the action, the target PR facts, the current gates, the clock, and S1's own
recommendation with evidence). Output: an S1_DECISION_RECEIPT_v1 with a receipt_sha256 self-hash.

Two keys. An escalation is resolved without the owner (and without Claude) only when ALL hold:
  (a) at least one active, unexpired, uncontested rule matches, and all matching rules agree (same verb; for PARK
      the reasons may differ and S1's recommendation picks one of them);
  (b) S1's recommendation equals a matching rule's outcome (the rule key and the S1 key turn together);
  (c) the decision is reversible (the rule says so, S1 does not say otherwise, and an AUTO_APPROVE is only for an
      action that can be undone);
  (d) no hard line is hit.
Anything else is OWNER_REQUIRED, and the receipt carries S1's recommendation and the rule result for the owner.
An escalation without a recommendation and evidence is S1_ESCALATION_INCOMPLETE and goes to the owner.

Owner answer (key 1 is the owner). When the queue Q holds a resolved item for the same action, the same targets and the
same target heads, the owner's answer is the decision: S1's recommendation and every rule are ignored. It is auto
(matched_rule OWNER_ANSWER:<item id>) only when (c) and (d) hold; otherwise it is OWNER_REQUIRED with
OWNER_ANSWER_HELD:<item id>, and the owner acts by hand. A new head makes the answer stale, and owner_queue.py consume
spends it once S1 has acted, so an answer is used at most once.

Stdlib only, deterministic (the clock is the escalation's now_utc), no network, no git, no write except stdout.
A receipt is never release authority: it only decides whether S1 asks the owner.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))
import precedent_ledger as PL  # noqa: E402

ESCALATION_CONTRACT = "S1_ESCALATION_v1"
RECEIPT_CONTRACT = "S1_DECISION_RECEIPT_v1"
ROUTER_VERSION = "1"
SHA40 = re.compile(r"^[0-9a-f]{40}$")
CODE_PREFIXES = ("scripts/", "tests/")
ANSWER_MAX_AGE = timedelta(days=14)     # an owner answer S1 has not executed within 14 days is void (README, compaction)
FACT_FLAGS = ("moves_funds", "live_trading", "publishes_private_data", "touches_credentials", "deletes_data",
              "workflow_permissions_changed", "reversible")


def weekly_freeze_window(now: datetime) -> bool:
    """W49-style weekly freeze: Sunday 20:00Z up to (not including) Monday 12:00Z."""
    wd, h = now.weekday(), now.hour
    return (wd == 6 and h >= 20) or (wd == 0 and h < 12)


# ------------------------------------------------------------------------------------------------ escalation facts
def _count(n: Any) -> bool:
    return type(n) is int and n >= 0


def _check_escalation(e: Any) -> tuple[list[str], dict]:
    """(problems, cleaned). Any problem makes the escalation incomplete. The cleaned part is used best-effort, so the
    owner still sees what the rules and the hard lines say about an incomplete escalation."""
    problems: list[str] = []
    if not isinstance(e, dict):
        return ["not_an_object"], {}
    if e.get("contract") != ESCALATION_CONTRACT:
        problems.append("contract")
    now = PL.parse_utc(e.get("now_utc"))
    if now is None:
        problems.append("now_utc")
    action = e.get("action")
    if not isinstance(action, str) or action not in PL.ACTIONS:    # a string first: [] or {} is unhashable in a set test
        problems.append("action")
        action = None                                               # every later membership test sees None, never the raw value
    targets = e.get("targets")
    if not isinstance(targets, list):
        problems.append("targets")
        targets = []
    if action in PL.PR_ACTIONS and not targets:
        problems.append("targets_empty")
    clean_targets = []
    for i, t in enumerate(targets):
        if not (isinstance(t, dict) and type(t.get("pr")) is int and t["pr"] > 0 and isinstance(t.get("files"), list) and t["files"]):
            problems.append(f"target_{i}")
            continue
        files = []
        for f in t["files"]:
            if isinstance(f, str):
                f = {"path": f, "status": "modified"}
            if not (isinstance(f, dict) and isinstance(f.get("path"), str) and f["path"] and isinstance(f.get("status"), str)):
                problems.append(f"target_{i}_files")
                files = []
                break
            files.append({"path": f["path"], "status": f["status"], "previous_filename": f.get("previous_filename"),
                          "additions": f.get("additions"), "deletions": f.get("deletions"), "truncated": f.get("truncated")})
        if action == "MERGE" and not all(_count(f["additions"]) and _count(f["deletions"]) for f in files):
            problems.append(f"target_{i}_file_counts")              # without them a truncation is invisible (DATA_DELETION)
        if not files:
            continue
        clean_targets.append(dict(t, files=files))
    gates = e.get("gates")
    if not isinstance(gates, dict) or type(gates.get("research_freeze")) is not bool or not isinstance(gates.get("budget_state"), str):
        problems.append("gates")
        gates = {}
    if "weekly_freeze_window" in gates and type(gates["weekly_freeze_window"]) is not bool:
        problems.append("gates.weekly_freeze_window")
    rec = e.get("s1_recommendation")
    if not isinstance(rec, str) or not PL.OUTCOME_RE.match(rec):
        problems.append("s1_recommendation")
        rec = None
    evidence = e.get("s1_evidence")
    if not (isinstance(evidence, list) and evidence and all(isinstance(x, str) and x.strip() for x in evidence)):
        problems.append("s1_evidence")
        evidence = []
    facts = e.get("facts") if isinstance(e.get("facts"), dict) else {}
    if "facts" in e and not isinstance(e.get("facts"), dict):
        problems.append("facts")
    for flag in FACT_FLAGS:                                       # a safety fact is a JSON boolean or absent: "false" is not false
        if flag in facts and type(facts[flag]) is not bool:
            problems.append(f"facts.{flag}")
    return problems, {"now": now, "action": action, "targets": clean_targets, "gates": gates, "rec": rec,
                      "evidence": evidence, "facts": facts, "subject": e.get("subject") if isinstance(e.get("subject"), str) else None}


# ------------------------------------------------------------------------------------------------ owner answers
def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


REPLY_REF = re.compile(r"#\d+|q-[0-9a-f]{12}")     # a target reference as the banner offers it: #<pr> or the item id
REPLY_QUOTES = "\"'“”„«»"
MAX_REPLY = 200


def owner_answer_outcome(action: Any, targets: list[int], words: Any, item_id: Any = None) -> str | None:
    """The owner's words as an outcome, or None unless they are the controlled reply format: target references (#<pr>, or
    the item's own id) and exactly one of the action's two reply words, nothing else (accents, case, commas, surrounding
    quotes and a final . or ! aside). Any other word, such as "ikke" or "kun hvis", leaves the answer unresolved, and so
    does a PR set other than the item's. The words come from PL.REPLY_WORDS, never from the queue item."""
    if not isinstance(words, str) or len(words) > MAX_REPLY:
        return None
    yes, no = (_fold(w) for w in PL.reply_words(action))
    text = _fold(words).strip().strip(REPLY_QUOTES).strip().rstrip(".!").strip()
    tokens = [t for t in re.split(r"[\s,]+", text) if t]
    said = [t for t in tokens if t in (yes, no)]
    if len(said) != 1 or any(t not in (yes, no) and not REPLY_REF.fullmatch(t) for t in tokens):
        return None
    named = {int(t[1:]) for t in tokens if t.startswith("#")}
    ids = {t for t in tokens if t.startswith("q-")}
    if (named and named != set(targets)) or (ids and ids != {_fold(str(item_id))}):
        return None
    if said[0] == yes:
        return "AUTO_APPROVE"
    return "PARK:OWNER_ANSWER" if no == "parker" else "AUTO_DENY"


def find_owner_answer(queue: Any, action: Any, subject: Any, targets: list[dict], now: datetime | None = None) -> dict | None:
    """The newest resolved owner decision in Q for exactly this action, subject, target set and target heads, if it is
    unspent, its words are a clear answer and it was resolved at most 14 days before the escalation's clock (never after it).
    A newer entry for the same heads, spent, unclear or expired, hides every older one."""
    resolved = queue.get("resolved") if isinstance(queue, dict) else None
    prs = sorted(t["pr"] for t in targets)
    heads = {str(t["pr"]): t.get("head") for t in targets}
    if not isinstance(resolved, list) or not prs or len(set(prs)) != len(prs) \
            or not all(isinstance(h, str) and SHA40.match(h) for h in heads.values()):
        return None
    for entry in reversed(resolved):
        item = entry.get("item") if isinstance(entry, dict) else None
        if not isinstance(item, dict) or entry.get("resolution") != "OWNER_DECIDED" or item.get("action") != action \
                or item.get("subject") != subject or item.get("targets") != prs or item.get("target_heads") != heads:
            continue
        outcome = owner_answer_outcome(action, prs, entry.get("owner_decision"), item.get("id"))
        if entry.get("consumed_utc") is not None or outcome is None or not isinstance(item.get("id"), str):
            return None
        at = PL.parse_utc(entry.get("resolved_utc"))                  # expiry is checked here, never left to a queue change
        if now is None or at is None or at > now or now - at > ANSWER_MAX_AGE:
            return None
        return {"item": item["id"], "source": entry.get("source"), "outcome": outcome,
                "words": " ".join(str(entry["owner_decision"]).split())[:300]}
    return None


def effective_target(t: Mapping[str, Any], research_prefixes, governance) -> dict:
    """The target as the router sees it. S1 may RAISE a class or a risk, never lower one (forgery resistance, as in
    STEWARD_STATES.md): classes are the union of S1's and the router's own, risk is the highest of S1's and the floor of
    those classes; a missing or unknown risk is EXTREME (unclear risk is OWNER_GATED in AGENTS.md section 0.2e)."""
    derived = set()
    for f in t["files"]:
        derived.add(PL.classify_path(f["path"], research_prefixes, governance))
        if f.get("previous_filename"):
            derived.add(PL.classify_path(str(f["previous_filename"]), research_prefixes, governance))
    supplied = t.get("path_classes")
    if isinstance(supplied, list):
        derived |= {c for c in supplied if c in PL.PATH_CLASSES}
    risk = t.get("risk_class") if t.get("risk_class") in PL.RISKS else "EXTREME"
    for c in derived:
        floor = PL.CLASS_RISK_FLOOR[c]
        if not PL.risk_at_least(risk, floor):
            risk = floor
    return {"pr": t["pr"], "head": t.get("head") if isinstance(t.get("head"), str) and SHA40.match(t.get("head")) else None,
            "state": t.get("state"), "draft": t.get("draft"), "behind": t.get("behind"), "ahead": t.get("ahead"),
            "labels": t.get("labels") if isinstance(t.get("labels"), list) else [],
            "path_classes": sorted(derived), "risk_class": risk, "files": t["files"]}


def removes_tracked_data(f: Mapping[str, Any]) -> bool:
    """AGENTS.md section 0.2e item 7: deleting, moving away or truncating a tracked file outside scripts/ and tests/. A
    rename (or any file that names a different previous_filename and is not a copy) moves its previous path away; an
    unreadable origin fails closed. A truncation is a change that only removes lines (additions 0, deletions above 0, as
    GitHub counts them), or one S1 marks truncated: true."""
    if f["status"] == "removed":
        return not f["path"].startswith(CODE_PREFIXES)
    old = f.get("previous_filename")
    if f["status"] == "renamed" or (old is not None and old != f["path"] and f["status"] != "copied"):
        return not isinstance(old, str) or not old or not old.startswith(CODE_PREFIXES)
    if f.get("truncated") is True or (f.get("additions") == 0 and _count(f.get("deletions")) and f["deletions"] > 0
                                      and type(f.get("additions")) is int):
        return not f["path"].startswith(CODE_PREFIXES)
    return False


def hard_lines_hit(action: Any, targets: list[dict], facts: Mapping[str, Any]) -> list[str]:
    """Every hard line this escalation touches. Independent of every rule: no ledger content changes this."""
    hit = []
    classes = set().union(*(set(t["path_classes"]) for t in targets)) if targets else set()
    merge = action == "MERGE"
    publish = action in ("MERGE", "PAGES_CHANGE")
    paths = [f["path"] for t in targets for f in t["files"]]
    if action in ("LIVE_TRADING", "ORDER_EXECUTION", "FUND_MOVEMENT") or facts.get("moves_funds") is True or facts.get("live_trading") is True:
        hit.append("LIVE_TRADING_OR_FUND_MOVEMENT")
    if action == "PUBLISH_PRIVATE_DATA" or facts.get("publishes_private_data") is True or (publish and "PRIVATE" in classes):
        hit.append("PRIVATE_DATA_PUBLICATION")
    if action in ("CREDENTIAL_CHANGE", "SECRET_CHANGE", "PERMISSION_CHANGE", "SETTINGS_CHANGE") or facts.get("touches_credentials") is True \
            or (merge and "CUSTODY" in classes):
        hit.append("CREDENTIALS_SECRETS_PERMISSIONS_SETTINGS")
    removed_outside_code = any(removes_tracked_data(f) for t in targets for f in t["files"])
    if action == "DELETE_DATA" or facts.get("deletes_data") is True or (merge and removed_outside_code):
        hit.append("DATA_DELETION")
    if action == "WORKFLOW_PERMISSION_CHANGE" or facts.get("workflow_permissions_changed") is True \
            or (merge and any(p.startswith(".github/workflows/") for p in paths)):
        hit.append("WORKFLOW_PERMISSION_CHANGE")
    if merge and any(PL.risk_at_least(t["risk_class"], "HIGH_IMPACT") for t in targets):
        hit.append("HIGH_IMPACT_MERGE")
    return hit


def decision_reversible(action: str, outcome: str, rules: list[dict], facts: Mapping[str, Any]) -> bool:
    if any(r.get("reversible") is not True for r in rules):
        return False
    if facts.get("reversible") is False:                      # S1 may lower reversibility, never raise it
        return False
    if PL.outcome_verb(outcome) == "AUTO_APPROVE":
        return PL.ACTION_REVERSIBLE.get(action, False) is True
    return PL.outcome_verb(outcome) in ("PARK", "AUTO_DENY")


# ------------------------------------------------------------------------------------------------ the router
def route(escalation: Any, ledger: Any, manifest_path: Path | str = PL.MANIFEST_PATH, validate: bool = True,
          queue: Any = None) -> dict:
    reasons: list[str] = []
    flags: list[str] = []
    problems, x = _check_escalation(escalation)
    if problems:
        flags.append("S1_ESCALATION_INCOMPLETE")
        reasons += [f"ESCALATION_MISSING:{p}" for p in problems]
    ledger_ok = isinstance(ledger, dict)
    if validate:
        errors, _warnings = PL.validate_ledger(ledger)
        if errors:
            ledger_ok = False
            reasons += [f"LEDGER_ERROR:{err}" for err in errors[:10]]
    if not ledger_ok:
        flags.append("LEDGER_INVALID")
        ledger = {"rules": [], "overrides": [], "path_classes": {"RESEARCH": []}}
    governance = PL.load_governance_paths(manifest_path)
    if governance is None:
        reasons.append("MANIFEST_UNREADABLE:all_paths_governance")
    research_prefixes = (ledger.get("path_classes") or {}).get("RESEARCH") or []
    targets = [effective_target(t, research_prefixes, governance) for t in x.get("targets", [])]
    now, action, gates, rec, facts = x.get("now"), x.get("action"), x.get("gates", {}), x.get("rec"), x.get("facts", {})

    window = bool(now and weekly_freeze_window(now)) or gates.get("weekly_freeze_window") is True   # S1 may raise it only
    match_facts = {"research_freeze": gates.get("research_freeze"), "budget_state": gates.get("budget_state"),
                   "weekly_freeze_window": window if now else None, "targets": targets}

    hit = hard_lines_hit(action, targets, facts)
    reasons += [f"HARD_LINE:{h}" for h in hit]
    answer = find_owner_answer(queue, action, x.get("subject"), targets, now) if queue is not None else None

    matched: list[tuple[dict, str]] = []
    if now is not None and action in PL.ACTIONS and ledger_ok:
        try:
            matched = PL.matching_rules(ledger, action, match_facts, now)
        except (KeyError, TypeError, AttributeError):          # only reachable with validate=False on a broken ledger
            matched, reasons = [], reasons + ["LEDGER_UNMATCHABLE"]
    rules = [r for r, _s in matched]
    outcomes = sorted({r["outcome"] for r in rules})
    verbs = {PL.outcome_verb(o) for o in outcomes}

    agree = rec is not None and rec in outcomes
    if answer is not None:                                     # key 1 is the owner: S1's recommendation and the rules step aside
        chosen, chosen_rules = answer["outcome"], []
        if not decision_reversible(action, chosen, chosen_rules, facts):
            reasons.append("IRREVERSIBLE")
    else:
        if not rules:
            reasons.append("NO_PRECEDENT")
        reasons += [f"RULE_CONTESTED:{r['id']}" for r, s in matched if s == "CONTESTED"]
        if len(verbs) > 1:
            reasons.append("RULES_DISAGREE")
        if verbs == {"OWNER_REQUIRED"}:
            reasons.append("RULE_REQUIRES_OWNER")
        if rules and rec is not None and not agree:
            reasons.append("KEYS_DISAGREE")
        chosen = rec if agree else None
        chosen_rules = [r for r in rules if r["outcome"] == chosen]
        if chosen is not None and verbs != {"OWNER_REQUIRED"} and not decision_reversible(action, chosen, chosen_rules, facts):
            reasons.append("IRREVERSIBLE")

    blocking = [r for r in reasons if not r.startswith("MANIFEST_UNREADABLE")]
    auto = not flags and not blocking and chosen is not None and PL.outcome_verb(chosen) != "OWNER_REQUIRED"
    decision = chosen if auto else "OWNER_REQUIRED"
    if answer is not None and not auto:
        reasons.append(f"OWNER_ANSWER_HELD:{answer['item']}")
    if answer is not None and auto:
        matched_rule = f"OWNER_ANSWER:{answer['item']}"
    else:
        matched_rule = min((r["id"] for r in chosen_rules), key=lambda i: int(i[1:])) if auto else None
    receipt = {
        "contract": RECEIPT_CONTRACT,
        "router_version": ROUTER_VERSION,
        "decided_at_utc": PL.fmt_utc(now) if now else None,
        "action": action if isinstance(action, str) else None,
        "targets": [{"pr": t["pr"], "head": t["head"], "path_classes": t["path_classes"], "risk_class": t["risk_class"]} for t in targets],
        "gates": {"research_freeze": gates.get("research_freeze"), "budget_state": gates.get("budget_state"), "weekly_freeze_window": window},
        "decision": decision,
        "auto": auto,
        "matched_rule": matched_rule,
        "matched_rules": sorted((r["id"] for r in rules), key=lambda i: int(i[1:])),
        "keys": {"rule_key": {"outcomes": outcomes, "rule_ids": sorted((r["id"] for r in rules), key=lambda i: int(i[1:]))},
                 "s1_key": {"recommendation": rec, "evidence_n": len(x.get("evidence", []))},
                 "agree": agree},
        "hard_lines_hit": hit,
        "flags": flags,
        "reasons": reasons,
        "owner_answer": answer,
        "owner_item": None if auto else {"s1_recommendation": rec, "rule_result": outcomes or "NO_MATCH",
                                         "evidence": list(x.get("evidence", [])),
                                         "cost_of_waiting": escalation.get("cost_of_waiting") if isinstance(escalation, dict) else None,
                                         **({"owner_answer": answer} if answer is not None else {})},
        "ledger_version": ledger.get("version") if ledger_ok else None,
        "ledger_sha256": PL.canonical_sha256(ledger) if ledger_ok else None,
        "escalation_sha256": PL.canonical_sha256(escalation),
    }
    receipt["receipt_sha256"] = PL.canonical_sha256(receipt)
    return receipt


def verify_receipt(receipt: Any) -> bool:
    if not isinstance(receipt, dict) or receipt.get("contract") != RECEIPT_CONTRACT or not isinstance(receipt.get("receipt_sha256"), str):
        return False
    body = {k: v for k, v in receipt.items() if k != "receipt_sha256"}
    return PL.canonical_sha256(body) == receipt["receipt_sha256"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--escalation", help="S1_ESCALATION_v1 JSON file ('-' for stdin)")
    ap.add_argument("--ledger", default=str(PL.LEDGER_PATH))
    ap.add_argument("--manifest", default=str(PL.MANIFEST_PATH))
    ap.add_argument("--queue", help="the owner decision queue Q (S1_OWNER_DECISION_QUEUE_v1): its resolved owner answers are key 1")
    ap.add_argument("--verify", help="verify the self-hash of a receipt JSON file and exit 0/1")
    a = ap.parse_args(argv)
    if a.verify:
        ok = verify_receipt(PL.load_json(a.verify))
        print("RECEIPT_OK" if ok else "RECEIPT_BAD")
        return 0 if ok else 1
    if not a.escalation:
        ap.error("--escalation is required")
    try:
        esc = json.load(sys.stdin) if a.escalation == "-" else PL.load_json(a.escalation)
    except (OSError, ValueError):
        esc = None                                             # unreadable input is an incomplete escalation
    try:
        ledger = PL.load_json(a.ledger)
    except (OSError, ValueError):
        ledger = None
    try:
        queue = PL.load_json(a.queue) if a.queue else None
    except (OSError, ValueError):
        queue = None                                           # an unreadable queue carries no owner answer
    print(json.dumps(route(esc, ledger, a.manifest, queue=queue), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
