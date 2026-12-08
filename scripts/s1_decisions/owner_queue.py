#!/usr/bin/env python3
"""S1 owner decision queue v1: the only things that still need the owner, with escalating visibility.

Contract S1_OWNER_DECISION_QUEUE_v1 (00_FMOS/S1_DECISIONS/OWNER_DECISION_QUEUE.json). Operations:
  add        an OWNER_REQUIRED S1_DECISION_RECEIPT_v1 becomes one pending item (idempotent by action + targets); when the
             same item is raised again with other target heads, another S1 recommendation or another rule result, its
             decision fields, evidence, cost and receipt are refreshed and its age and showings are kept;
  shown      count one more showing of every pending item (S1 calls it once per printed banner); the count stops at 3,
             the L2 threshold, so an unanswered item does not change the queue, and so re-post it, every hour;
  resolve    the owner's decision text plus its source closes an item; with "remember this" it also mints a new
             precedent rule, which must pass the hard-line validator or nothing changes;
  override   the owner reversed an AUTO decision: recorded in the ledger, the rule becomes CONTESTED;
  reconfirm  the owner re-confirms a CONTESTED rule;
  expire     items whose PRs are all closed or merged leave the queue;
  consume    S1 acted on an auto OWNER_ANSWER receipt: that resolved answer is spent (single use);
  settle     S1 acted on an auto receipt: a pending item for the same action, targets and subject is settled
             (AUTO_DECIDED), so the banner stops asking the owner about something S1 has already decided;
  pages      the #1156 comment pages (per_page=10) S1 reads to find the live queue: ceil(N/10) and at most 3 earlier ones.
The live queue Q is the newest queue comment in the last 40 comments of #1156 (recover): the read stays small, because S1
runs as a ChatGPT task and a large connector payload can exhaust its context. Without one, Q starts from the seed, and S1
posts it with recovered_from_seed=true on the first line, so a possibly lost queue is never replaced silently.
Every queue change also compacts it (compact): the posted queue keeps every pending item, but only the 20 newest resolved
entries and none older than 14 days, whichever bound is hit first. An owner answer that S1 can still execute and has not
spent is kept outside that count (in a slim form, up to 20 more) until it is spent or 14 days old, so an answer is never
lost before S1 acts on it. A dropped entry is folded into rule_stats first (owner answers given, executed and minted into
rules; automatic settlements; expiries), so no learning is lost: a minted rule lives in the ledger, and owner overrides of
AUTO decisions are ledger entries that compaction never touches.
An item records the target heads it was raised at. The router executes a resolved owner answer only at those heads.
Levels: L1 younger than 24 h (bold in S1 output); L2 24 h or older, or shown 3 or more times (also in every framework
thread); L3 72 h or older (top of every framework thread, plus a line in the daily S1 heartbeat).

The module itself is a pure function of its inputs (the clock is always an argument). The CLI reads and writes local
files only. The queue is public on Archive main: it must never hold private-plane data.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import precedent_ledger as PL  # noqa: E402
import route_escalation as RE  # noqa: E402

QUEUE_CONTRACT = "S1_OWNER_DECISION_QUEUE_v1"
QUEUE_PATH = PL.REPO_ROOT / "00_FMOS" / "S1_DECISIONS" / "OWNER_DECISION_QUEUE.json"
LEVELS = ("L1", "L2", "L3")
ITEM_FIELDS = ("id", "key", "action", "targets", "subject", "question_da", "question_en", "s1_recommendation", "rule_result",
               "evidence", "cost_of_waiting", "first_raised_utc", "last_shown_utc", "times_shown", "level", "receipt_sha256", "reply_da",
               "target_heads", "revised_utc")
PRIVATE_LOOKING = re.compile(r"0x[0-9a-fA-F]{40}|-----BEGIN|(?i:api[_-]?key|password|private[_-]?key)\s*[:=]")
MAX_EVIDENCE = 8
MAX_TEXT = 300
UNKNOWN_ACTION = "UNKNOWN"          # an incomplete escalation whose action is not in the vocabulary (the receipt says None)
# A re-raised item is refreshed when one of these changes. Evidence and cost are free text that S1 rewords every run: on
# their own they refresh nothing, or every run would re-post the queue (AGENTS.md section 4a item 4: a tick alone is no work).
REFRESH_TRIGGERS = ("target_heads", "s1_recommendation", "rule_result")
REFRESH_FIELDS = REFRESH_TRIGGERS + ("evidence", "cost_of_waiting", "receipt_sha256")
RESOLVED_KEEP = 20                         # the posted queue keeps the 20 newest resolved entries ...
RESOLVED_MAX_AGE = RE.ANSWER_MAX_AGE       # ... and none older than 14 days, whichever bound is hit first (the router's answer life)
ANSWER_KEEP = 20                           # unspent executable owner answers kept beyond those 20 (slim), newest first
ANSWER_ITEM_FIELDS = ("id", "key", "action", "targets", "subject", "target_heads")   # what the router and consume read
# GitHub refuses a comment over 65,536 characters; the queue JSON (as the CLI writes it) stays under this, leaving room for
# the first line and the ```json fence. Past it compaction slims and drops resolved history, then trims pending evidence.
QUEUE_CHARS_MAX = 60_000
TIGHT_EVIDENCE, TIGHT_TEXT = 2, 120
SHOWN_SATURATE = 3                         # showings are counted up to the L2 threshold, then no longer
QUEUE_FIELDS = {"contract", "version", "updated_utc", "items", "resolved"}
# What a dropped resolved entry leaves behind, per deciding rule (OWNER_ANSWER is key 1, as in a receipt's matched_rule).
RULE_STATS = {"OWNER_ANSWER": ("resolved", "auto", "minted"), "AUTO_DECIDED": ("resolved",), "EXPIRED_FACTS_GONE": ("resolved",)}
RESOLUTIONS = ("OWNER_DECIDED", "AUTO_DECIDED", "EXPIRED_FACTS_GONE")
QUEUE_LINE = "S1_OWNER_DECISION_QUEUE_v1"   # the first line of a queue comment on #1156
QUEUE_AUTHOR = "Donh91"
FROM_SEED_MARK = "recovered_from_seed=true"
RECOVERY_PER_PAGE = 10
RECOVERY_MAX_PAGES = 4                     # the last page and at most 3 earlier ones: 40 comments at most
JSON_BLOCK = re.compile(r"^```json\n(.*?)\n```", re.S | re.M)

REPLY_WORDS = PL.REPLY_WORDS
QUESTIONS = {
    "BRANCH_UPDATE": ("Skal {t} opdateres med main?", "Should {t} take main (branch update)?"),
    "MERGE": ("Skal {t} merges?", "Should {t} be merged?"),
    "PAGES_CHANGE": ("Skal Pages-ændringen i {t} udgives?", "Should the Pages change in {t} go live?"),
    "CLOSE": ("Skal {t} lukkes?", "Should {t} be closed?"),
    "PARK": ("Skal {t} parkeres?", "Should {t} be parked?"),
    "REQUEST_REVIEW": ("Skal der bedes om review af {t}?", "Should a review of {t} be requested?"),
    "PAID_API": ("Må S1 bruge et betalt API ({s})?", "May S1 use a paid API ({s})?"),
    "CAP_RAISE": ("Må et budgetloft hæves ({s})?", "May a spend cap be raised ({s})?"),
    UNKNOWN_ACTION: ("S1's eskalering om {t} er ufuldstændig: hvad skal der ske?", "S1's escalation about {t} is incomplete: what should happen?"),
}


def reply_words(action: str) -> tuple[str, str]:
    return PL.reply_words(action)


def recommended_word(action: str, rec: Any) -> str | None:
    if not isinstance(rec, str) or PL.outcome_verb(rec) == "OWNER_REQUIRED":
        return None
    yes, no = reply_words(action)
    return yes if PL.outcome_verb(rec) == "AUTO_APPROVE" else no


def item_key(action: str, targets: list[int], subject: str | None) -> str:
    return f"{action}:{','.join(str(n) for n in sorted(set(targets)))}:{subject or '-'}"


def level(item: dict, now: datetime) -> str:
    first = PL.parse_utc(item.get("first_raised_utc"))
    age_h = (now - first).total_seconds() / 3600 if first else 1e9     # an unreadable age is the oldest age
    if age_h >= 72:
        return "L3"
    if age_h >= 24 or int(item.get("times_shown") or 0) >= SHOWN_SATURATE:
        return "L2"
    return "L1"


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def validate_queue(doc: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(doc, dict) or doc.get("contract") != QUEUE_CONTRACT:
        return ["BAD_CONTRACT"]
    if not QUEUE_FIELDS <= set(doc) <= QUEUE_FIELDS | {"rule_stats"}:
        errors.append("BAD_FIELDS")
    stats = doc.get("rule_stats", {})
    if not isinstance(stats, dict) or any(key not in RULE_STATS or not isinstance(counts, dict) or set(counts) != set(RULE_STATS[key])
                                          or any(type(n) is not int or n < 0 for n in counts.values()) for key, counts in stats.items()):
        errors.append("BAD_RULE_STATS")
    if type(doc.get("version")) is not int or doc["version"] < 1:
        errors.append("BAD_VERSION")
    if PL.parse_utc(doc.get("updated_utc")) is None:
        errors.append("BAD_TIME:updated_utc")
    items, resolved = doc.get("items"), doc.get("resolved")
    if not isinstance(items, list) or not isinstance(resolved, list):
        return errors + ["BAD_LISTS"]
    ids, keys = set(), set()
    for it in items:
        if not isinstance(it, dict) or set(it) != set(ITEM_FIELDS):
            errors.append("BAD_ITEM_FIELDS")
            continue
        p = it["id"]
        if not re.match(r"^Q-[0-9a-f]{12}$", str(p)) or p in ids:
            errors.append(f"{p}:BAD_OR_DUPLICATE_ID")
        if it["key"] in keys:
            errors.append(f"{p}:DUPLICATE_KEY")
        ids.add(p)
        keys.add(it["key"])
        if not isinstance(it["action"], str) or (it["action"] not in PL.ACTIONS and it["action"] != UNKNOWN_ACTION):
            errors.append(f"{p}:BAD_ACTION")
        if it["level"] not in LEVELS or type(it["times_shown"]) is not int or it["times_shown"] < 0:
            errors.append(f"{p}:BAD_LEVEL")
        if PL.parse_utc(it["first_raised_utc"]) is None or PL.parse_utc(it["revised_utc"]) is None:
            errors.append(f"{p}:BAD_TIME")
        for key in ("question_da", "question_en", "cost_of_waiting"):
            if not isinstance(it[key], str) or not it[key].strip():
                errors.append(f"{p}:EMPTY:{key}")
        if not isinstance(it["evidence"], list):
            errors.append(f"{p}:BAD_EVIDENCE")
        heads = it["target_heads"]
        if not isinstance(heads, dict) or not isinstance(it["targets"], list) or set(heads) != {str(n) for n in it["targets"]} \
                or any(h is not None and not (isinstance(h, str) and RE.SHA40.match(h)) for h in heads.values()):
            errors.append(f"{p}:BAD_TARGET_HEADS")
    for r in resolved:
        if not isinstance(r, dict) or r.get("resolution") not in RESOLUTIONS or "item" not in r:
            errors.append("BAD_RESOLVED_ENTRY")
    if any(PRIVATE_LOOKING.search(s) for s in _strings(doc)):
        errors.append("PRIVATE_LOOKING_TEXT")
    return errors


def _bump(doc: dict, now: str) -> dict:
    doc["version"] = int(doc.get("version") or 0) + 1
    doc["updated_utc"] = now
    return doc


def _fold(stats: dict, entry: Any) -> dict:
    """Count one resolved entry into rule_stats (in place)."""
    resolution = entry.get("resolution") if isinstance(entry, dict) else None
    key = "OWNER_ANSWER" if resolution == "OWNER_DECIDED" else resolution if resolution in ("AUTO_DECIDED", "EXPIRED_FACTS_GONE") else None
    if key is None:
        return stats
    counts = stats.setdefault(key, dict.fromkeys(RULE_STATS[key], 0))
    counts["resolved"] += 1
    if key == "OWNER_ANSWER":
        counts["auto"] += entry.get("consumed_utc") is not None     # S1 executed the answer (OWNER_ANSWER:<id>) and spent it
        counts["minted"] += entry.get("minted_rule") is not None    # the owner said "remember this": the rule is in the ledger
    return stats


def resolution_totals(queue: dict) -> dict:
    """rule_stats plus the resolved entries still in the queue: the same totals before and after any compaction."""
    stats = copy.deepcopy(queue.get("rule_stats") or {})
    for key, fields in RULE_STATS.items():
        stats.setdefault(key, dict.fromkeys(fields, 0))
    for entry in queue.get("resolved") or []:
        _fold(stats, entry)
    return stats


def _answer_key(item: dict) -> str:
    """What find_owner_answer matches an entry on: action, subject, targets and target heads."""
    return PL.canonical_sha256([item.get("action"), item.get("subject"), item.get("targets"), item.get("target_heads")])


def live_answers(resolved: list) -> set[int]:
    """Indexes of the resolved entries the router can still execute: an unspent OWNER_DECIDED answer in the controlled reply
    format, for a known action with target PRs and their heads, that is not an irreversible approval, and that is the
    newest OWNER_DECIDED entry for its action, subject, targets and heads (find_owner_answer never reaches an older one)."""
    newest: dict[str, int] = {}
    for i, entry in enumerate(resolved):
        item = entry.get("item") if isinstance(entry, dict) else None
        if isinstance(item, dict) and entry.get("resolution") == "OWNER_DECIDED":
            newest[_answer_key(item)] = i
    live = set()
    for i in newest.values():
        entry, item = resolved[i], resolved[i]["item"]
        action, targets, heads = item.get("action"), item.get("targets"), item.get("target_heads")
        if entry.get("consumed_utc") is not None or action not in PL.ACTIONS or not isinstance(item.get("id"), str) \
                or not isinstance(targets, list) or not targets or not all(type(n) is int for n in targets) \
                or not isinstance(heads, dict) or set(heads) != {str(n) for n in targets} \
                or not all(isinstance(h, str) and RE.SHA40.match(h) for h in heads.values()):
            continue
        outcome = RE.owner_answer_outcome(action, targets, entry.get("owner_decision"), item["id"])
        if outcome is None or (outcome == "AUTO_APPROVE" and PL.ACTION_REVERSIBLE.get(action) is not True):
            continue
        live.add(i)
    return live


def _slim(entry: dict) -> dict:
    return dict(entry, item={k: entry["item"][k] for k in ANSWER_ITEM_FIELDS if k in entry["item"]})


def compact(queue: dict, now: str) -> dict:
    """Keep every pending item; keep a suffix of resolved: the 20 newest, then drop from its oldest end every entry older
    than 14 days (or with an unreadable time). A suffix, so a newer entry for the same heads, which hides every older one
    from the router, is never dropped while an older one stays. Before that suffix, the 20 newest live owner answers (see
    live_answers) no older than 14 days are kept too, slim: each is the newest entry for its heads, so it hides nothing.
    Each dropped entry is counted into rule_stats first."""
    when = PL.parse_utc(now)
    if when is None:
        raise ValueError("now must be UTC Z time")
    resolved = queue.get("resolved") or []

    def recent(entry: Any) -> bool:
        at = PL.parse_utc(entry.get("resolved_utc")) if isinstance(entry, dict) else None
        return at is not None and at >= when - RESOLVED_MAX_AGE

    cut = max(0, len(resolved) - RESOLVED_KEEP)
    while cut < len(resolved) and not recent(resolved[cut]):
        cut += 1
    if cut == 0:
        return fit_budget(queue)
    live = live_answers(resolved)
    extra = [i for i in range(cut) if i in live and recent(resolved[i])][-ANSWER_KEEP:]
    out = copy.deepcopy(queue)
    stats = out.get("rule_stats") or {}
    for i, entry in enumerate(out["resolved"][:cut]):
        if i not in extra:
            _fold(stats, entry)
    out["rule_stats"] = stats
    out["resolved"] = [_slim(out["resolved"][i]) for i in extra] + out["resolved"][cut:]
    return fit_budget(out)


class QueueOverBudget(ValueError):
    """Even a trimmed queue would not fit one #1156 comment: nothing changes, and the entry stays on S1's line."""


def serialized_chars(queue: dict) -> int:
    return len(json.dumps(queue, ensure_ascii=False, indent=2) + "\n")


def fit_budget(queue: dict) -> dict:
    """The queue within QUEUE_CHARS_MAX, by the least loss first: (1) every resolved entry slim (the router, consume and
    the counters read nothing else); (2) the oldest resolved entries dropped and counted, history before live answers;
    (3) pending evidence and cost trimmed to 2 lines and 120 characters (S1 rewrites them every run; no pending item is
    ever dropped). Still too large: QueueOverBudget."""
    if serialized_chars(queue) <= QUEUE_CHARS_MAX:
        return queue
    out = copy.deepcopy(queue)
    out["resolved"] = [_slim(e) if isinstance(e, dict) and isinstance(e.get("item"), dict) else e for e in out.get("resolved") or []]
    stats = out.get("rule_stats") or {}
    while serialized_chars(out) > QUEUE_CHARS_MAX and out["resolved"]:
        live = live_answers(out["resolved"])
        # the oldest entry that is no live answer goes first: an entry that hides an older one for the same heads is never
        # live, and the older one is dropped before it; only then the oldest live answer (it is void; the owner is asked again)
        i = next((k for k in range(len(out["resolved"])) if k not in live), 0)
        _fold(stats, out["resolved"].pop(i))
    if stats:
        out["rule_stats"] = stats
    if serialized_chars(out) > QUEUE_CHARS_MAX:
        for it in out.get("items") or []:
            it["evidence"] = [x if len(x) <= TIGHT_TEXT else x[:TIGHT_TEXT - 1] + "…" for x in (it.get("evidence") or [])[:TIGHT_EVIDENCE]]
            cost = str(it.get("cost_of_waiting") or "")
            it["cost_of_waiting"] = cost if len(cost) <= TIGHT_TEXT else cost[:TIGHT_TEXT - 1] + "…"
    if serialized_chars(out) > QUEUE_CHARS_MAX:
        raise QueueOverBudget(f"the queue would be {serialized_chars(out)} characters, over {QUEUE_CHARS_MAX}")
    return out


def _bump_queue(doc: dict, now: str) -> dict:
    return compact(_bump(doc, now), now)


def _short(text: str) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT - 1] + "…"


# ------------------------------------------------------------------------------------------------ the live queue on #1156
def recovery_pages(comments: Any) -> list[int]:
    """The pages of API/issues/1156/comments?per_page=10 to read, newest first: ceil(N/10) and at most 3 earlier ones."""
    if type(comments) is not int or comments < 0:
        raise ValueError("the comment count must be a non-negative int")
    last = -(-comments // RECOVERY_PER_PAGE)
    return list(range(last, max(last - RECOVERY_MAX_PAGES, 0), -1))


def _queue_comment(rows: Any) -> dict | None:
    """The newest queue comment by the owner account on one page of issue comments (GitHub lists a page oldest first)."""
    if not isinstance(rows, list):
        raise ValueError("a comment page must be a list")
    for c in reversed(rows):
        user = c.get("user") if isinstance(c, dict) else None
        body = c.get("body") if isinstance(c, dict) else None
        if isinstance(user, dict) and user.get("login") == QUEUE_AUTHOR and isinstance(body, str) \
                and body.split("\n", 1)[0].split(" ", 1)[0] == QUEUE_LINE:
            return c
    return None


def recover(comments: Any, read_page, seed: dict) -> tuple[dict, dict]:
    """(Q, how). Q is the ```json block of the newest queue comment in the last 40 comments of #1156, or else a copy of the
    seed (how.from_seed: S1 posts it in this run with recovered_from_seed=true). how.repost: the comment is not on the first
    two pages read, so S1 posts Q again before it leaves the window. A failed read or a broken queue raises: Q is unknown,
    and S1 writes no queue."""
    pages = recovery_pages(comments)
    for page in pages:
        c = _queue_comment(read_page(page))
        if c is None:
            continue
        block = JSON_BLOCK.search(c["body"])
        if block is None:
            raise ValueError(f"queue comment {c.get('id')} has no ```json block")
        queue = json.loads(block.group(1))
        errors = validate_queue(queue)
        if errors:
            raise ValueError(f"queue comment {c.get('id')} is invalid: " + "; ".join(errors))
        return queue, {"source": "comment", "page": page, "comment_id": c.get("id"), "posted_utc": c.get("created_at"),
                       "from_seed": FROM_SEED_MARK in c["body"].split("\n", 1)[0].split(), "repost": page not in pages[:2]}
    return copy.deepcopy(seed), {"source": "seed", "page": None, "comment_id": None, "posted_utc": None, "from_seed": True,
                                 "repost": True}


# ------------------------------------------------------------------------------------------------ operations
def add(queue: dict, receipt: dict, escalation: dict, now: str) -> tuple[dict, bool]:
    """(queue, added). Only a verified OWNER_REQUIRED receipt of exactly this escalation enters the queue. An item already
    queued under the same key is refreshed (added is False) when a REFRESH_TRIGGERS field changed, else left as it is."""
    if not RE.verify_receipt(receipt) or receipt.get("decision") != "OWNER_REQUIRED":
        raise ValueError("only a verified OWNER_REQUIRED receipt enters the owner queue")
    if receipt.get("escalation_sha256") != PL.canonical_sha256(escalation):
        raise ValueError("the receipt is not bound to this escalation")
    if PL.parse_utc(now) is None:
        raise ValueError("now must be UTC Z time")
    action = receipt.get("action") if isinstance(receipt.get("action"), str) and receipt["action"] in PL.ACTIONS else UNKNOWN_ACTION
    targets = sorted({t["pr"] for t in receipt.get("targets") or []})
    subject = escalation.get("subject") if isinstance(escalation.get("subject"), str) else None
    key = item_key(action, targets, subject)
    out = copy.deepcopy(queue)
    t = " ".join(f"#{n}" for n in targets) or "-"
    da, en = QUESTIONS.get(action, ("Godkender du {a} ({s})?", "Do you approve {a} ({s})?"))
    owner = receipt.get("owner_item") or {}
    yes, no = reply_words(action)
    evidence = [_short(x) for x in (owner.get("evidence") or [])][:MAX_EVIDENCE]
    if receipt.get("flags"):
        evidence.append("S1-eskaleringen var ufuldstændig: " + ", ".join(receipt["flags"]))
    answer = owner.get("owner_answer")
    if isinstance(answer, dict):                                  # the owner answered, but S1 may not do it: he acts by hand
        why = ", ".join(r for r in receipt.get("reasons") or [] if r.startswith(("HARD_LINE:", "IRREVERSIBLE"))) or "-"
        evidence.append(_short(f"Ejeren svarede \"{answer.get('words')}\" ({answer.get('source')}); S1 udfører det ikke selv ({why}): "
                               "ejeren gør det manuelt"))
    cost = escalation.get("cost_of_waiting")
    item = {
        "id": "Q-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12],
        "key": key,
        "action": action,
        "targets": targets,
        "subject": subject,
        "question_da": da.format(t=t, s=subject or "-", a=action),
        "question_en": en.format(t=t, s=subject or "-", a=action),
        "s1_recommendation": owner.get("s1_recommendation"),
        "rule_result": owner.get("rule_result"),
        "evidence": evidence,
        "cost_of_waiting": _short(cost) if isinstance(cost, str) and cost.strip() else "ikke angivet af S1 / not stated by S1",
        "first_raised_utc": now,
        "last_shown_utc": None,
        "times_shown": 0,
        "level": "L1",
        "receipt_sha256": receipt["receipt_sha256"],
        "reply_da": {"yes": yes, "no": no},
        "target_heads": {str(t["pr"]): t.get("head") for t in receipt.get("targets") or []},
        "revised_utc": now,                                       # the last change of a decision-bearing field (a reply must be newer)
    }
    item["level"] = level(item, PL.parse_utc(now))
    queued = next((it for it in out.get("items") or [] if it.get("key") == key), None)
    if queued is not None:
        if all(queued.get(f) == item[f] for f in REFRESH_TRIGGERS):
            return queue, False                                   # the same decision again: nothing changes
        queued.update({f: item[f] for f in REFRESH_FIELDS})       # id, key, question, age and showings are kept
        queued["revised_utc"] = now                               # a reply sent before this is about the old question
        queued["level"] = level(queued, PL.parse_utc(now))
        return _bump_queue(out, now), False
    out.setdefault("items", []).append(item)
    return _bump_queue(out, now), True


def mark_shown(queue: dict, now: str) -> dict:
    """One more showing of every pending item, counted up to SHOWN_SATURATE (the L2 threshold). An item already counted
    that far, and an empty queue, change nothing, so a showing alone re-posts the queue at most SHOWN_SATURATE times."""
    out = copy.deepcopy(queue)
    when = PL.parse_utc(now)
    if when is None:
        raise ValueError("now must be UTC Z time")
    changed = False
    for it in out.get("items") or []:
        if int(it.get("times_shown") or 0) >= SHOWN_SATURATE:
            continue
        it["times_shown"] = int(it.get("times_shown") or 0) + 1
        it["last_shown_utc"] = now
        it["level"] = level(it, when)
        changed = True
    return _bump_queue(out, now) if changed else queue


def _require_owner_text(text: Any, source: Any) -> None:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("the owner's decision text is required")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("a source (comment URL or id) for the owner's decision is required")


def mint_rule(ledger: dict, item: dict, decision_text: str, source: str, now: str, remember: dict) -> tuple[dict, str]:
    out = copy.deepcopy(ledger)
    numbers = [int(r["id"][1:]) for r in out.get("rules") or [] if isinstance(r, dict) and PL.RULE_ID_RE.match(str(r.get("id")))]
    rid = f"R{max(numbers, default=0) + 1}"
    rule = {"id": rid, "source": source, "owner_decision": decision_text,
            "scope": {"actions": [item["action"]], "predicates": copy.deepcopy(remember.get("predicates") or {})},
            "outcome": remember.get("outcome"), "reversible": remember.get("reversible"), "created_utc": now,
            "expires_utc": remember.get("expires_utc"), "condition": copy.deepcopy(remember.get("condition")),
            "status": "ACTIVE", "reconfirmed_utc": None}
    out.setdefault("rules", []).append(rule)
    _bump(out, now)
    errors, _w = PL.validate_ledger(out)
    if errors:
        raise ValueError("the remembered rule is refused: " + "; ".join(errors))
    return out, rid


class StaleReply(ValueError):
    """The reply was sent before the item's last decision change (a new head, recommendation or rule result): it answers a
    question the queue no longer asks, so it is not applied and the item stays pending."""


def resolve(queue: dict, ledger: dict, item_id: str, decision_text: str, source: str, now: str,
            remember: dict | None = None, answered_utc: str | None = None) -> tuple[dict, dict]:
    """(queue, ledger). Atomic: on any refusal neither document changes. answered_utc is the reply comment's created_at
    (S1 always passes it): a reply not newer than the item's revised_utc is a StaleReply."""
    _require_owner_text(decision_text, source)
    if PL.parse_utc(now) is None:
        raise ValueError("now must be UTC Z time")
    items = queue.get("items") or []
    item = next((it for it in items if it.get("id") == item_id), None)
    if item is None:
        raise KeyError(item_id)
    if answered_utc is not None:
        sent = PL.parse_utc(answered_utc)
        revised = PL.parse_utc(item.get("revised_utc")) or PL.parse_utc(item.get("first_raised_utc"))
        if sent is None:
            raise ValueError("answered must be UTC Z time")
        if revised is None or sent <= revised:
            raise StaleReply(f"{item_id}: the reply of {answered_utc} is not newer than the item's last change {item.get('revised_utc')}")
    new_ledger, rid = (mint_rule(ledger, item, decision_text, source, now, remember) if remember is not None else (ledger, None))
    out = copy.deepcopy(queue)
    out["items"] = [it for it in out["items"] if it.get("id") != item_id]
    out.setdefault("resolved", []).append({"item": copy.deepcopy(item), "resolution": "OWNER_DECIDED", "owner_decision": decision_text,
                                           "source": source, "resolved_utc": now, "minted_rule": rid})
    return _bump_queue(out, now), new_ledger


def override(ledger: dict, receipt: dict, decision_text: str, source: str, now: str) -> dict:
    """The owner reversed an AUTO decision. The rule that made it becomes CONTESTED until re-confirmed."""
    _require_owner_text(decision_text, source)
    if not RE.verify_receipt(receipt) or receipt.get("auto") is not True or not receipt.get("matched_rule"):
        raise ValueError("only a verified AUTO receipt can be overridden")
    out = copy.deepcopy(ledger)
    out.setdefault("overrides", []).append({"rule_id": receipt["matched_rule"], "receipt_sha256": receipt["receipt_sha256"],
                                            "owner_decision": decision_text, "source": source, "at_utc": now})
    _bump(out, now)
    errors, _w = PL.validate_ledger(out)
    if errors:
        raise ValueError("override refused: " + "; ".join(errors))
    return out


def reconfirm(ledger: dict, rule_id: str, source: str, now: str) -> dict:
    _require_owner_text("reconfirm", source)
    out = copy.deepcopy(ledger)
    rule = next((r for r in out.get("rules") or [] if r.get("id") == rule_id), None)
    if rule is None:
        raise KeyError(rule_id)
    rule["reconfirmed_utc"] = now
    rule["reconfirm_source"] = source
    _bump(out, now)
    errors, _w = PL.validate_ledger(out)
    if errors:
        raise ValueError("reconfirm refused: " + "; ".join(errors))
    return out


def expire(queue: dict, pr_states: dict, now: str) -> dict:
    """Items whose every target PR is closed or merged leave the queue. An unknown state never expires an item."""
    out = copy.deepcopy(queue)
    keep, gone = [], []
    for it in out.get("items") or []:
        states = [pr_states.get(str(n)) for n in it.get("targets") or []]
        (gone if states and all(s in ("closed", "merged") for s in states) else keep).append(it)
    if not gone:
        return queue
    out["items"] = keep
    for it in gone:
        out.setdefault("resolved", []).append({"item": it, "resolution": "EXPIRED_FACTS_GONE", "owner_decision": None,
                                               "source": "pr_states", "resolved_utc": now, "minted_rule": None})
    return _bump_queue(out, now)


def consume(queue: dict, receipt: dict, now: str) -> dict:
    """S1 acted on an auto OWNER_ANSWER decision: the resolved answer it used is spent, so it is never used again."""
    rule = receipt.get("matched_rule") if isinstance(receipt, dict) else None
    answer = receipt.get("owner_answer") if isinstance(receipt, dict) else None
    if not RE.verify_receipt(receipt) or receipt.get("auto") is not True or not isinstance(rule, str) \
            or not rule.startswith("OWNER_ANSWER:") or not isinstance(answer, dict) or answer.get("item") != rule.split(":", 1)[1]:
        raise ValueError("only a verified auto OWNER_ANSWER receipt spends an owner answer")
    if PL.parse_utc(now) is None:
        raise ValueError("now must be UTC Z time")
    out = copy.deepcopy(queue)
    for entry in reversed(out.get("resolved") or []):
        if isinstance(entry, dict) and entry.get("resolution") == "OWNER_DECIDED" and (entry.get("item") or {}).get("id") == answer["item"] \
                and entry.get("source") == answer.get("source") and entry.get("consumed_utc") is None:
            entry["consumed_utc"] = now
            entry["consumed_receipt_sha256"] = receipt["receipt_sha256"]
            return _bump_queue(out, now)
    raise KeyError(answer["item"])


def settle(queue: dict, receipt: dict, escalation: dict, now: str) -> tuple[dict, bool]:
    """(queue, settled). S1 acted on a verified auto receipt of exactly this escalation: a pending item for the same action,
    targets and subject (the add key) leaves the queue as AUTO_DECIDED with the receipt's decision, rule and hash. Without
    such an item nothing changes."""
    if not RE.verify_receipt(receipt) or receipt.get("auto") is not True or receipt.get("action") not in PL.ACTIONS:
        raise ValueError("only a verified auto receipt settles a pending item")
    if not isinstance(escalation, dict) or receipt.get("escalation_sha256") != PL.canonical_sha256(escalation):
        raise ValueError("the receipt is not bound to this escalation")
    if PL.parse_utc(now) is None:
        raise ValueError("now must be UTC Z time")
    subject = escalation.get("subject") if isinstance(escalation.get("subject"), str) else None
    key = item_key(receipt["action"], sorted({t["pr"] for t in receipt.get("targets") or []}), subject)
    item = next((it for it in queue.get("items") or [] if it.get("key") == key), None)
    if item is None:
        return queue, False
    out = copy.deepcopy(queue)
    out["items"] = [it for it in out["items"] if it.get("key") != key]
    out.setdefault("resolved", []).append({"item": copy.deepcopy(item), "resolution": "AUTO_DECIDED", "owner_decision": None,
                                           "source": "receipt", "resolved_utc": now, "minted_rule": None,
                                           "decision": receipt["decision"], "matched_rule": receipt["matched_rule"],
                                           "receipt_sha256": receipt["receipt_sha256"]})
    return _bump_queue(out, now), True


# ------------------------------------------------------------------------------------------------ CLI
def _write(path: str, doc: dict) -> None:
    Path(path).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("op", choices=("add", "shown", "resolve", "override", "reconfirm", "expire", "consume", "settle", "validate", "pages"))
    ap.add_argument("--queue", default=str(QUEUE_PATH))
    ap.add_argument("--ledger", default=str(PL.LEDGER_PATH))
    ap.add_argument("--now")
    ap.add_argument("--receipt")
    ap.add_argument("--escalation")
    ap.add_argument("--item")
    ap.add_argument("--rule")
    ap.add_argument("--decision")
    ap.add_argument("--source")
    ap.add_argument("--answered", help="resolve: the created_at of the owner's reply comment (required)")
    ap.add_argument("--remember", help="JSON: {outcome, predicates, reversible, expires_utc?, condition?}")
    ap.add_argument("--pr-states", help="JSON: {\"2161\": \"closed\", ...}")
    ap.add_argument("--comments", type=int, help="pages: the comments count of #1156")
    a = ap.parse_args(argv)
    if a.op == "pages":
        if a.comments is None:
            ap.error("--comments is required")
        print(json.dumps(recovery_pages(a.comments)))
        return 0
    queue, ledger = PL.load_json(a.queue), PL.load_json(a.ledger)
    queue_in, ledger_in = copy.deepcopy(queue), copy.deepcopy(ledger)
    if a.op == "validate":
        errors = validate_queue(queue) + PL.validate_ledger(ledger)[0]
        print("S1_DECISIONS_VALID" if not errors else "S1_DECISIONS_INVALID " + "; ".join(errors))
        return 0 if not errors else 1
    if not a.now:
        ap.error("--now is required")
    if a.op == "add":
        queue, added = add(queue, PL.load_json(a.receipt), PL.load_json(a.escalation), a.now)
        print("ADDED" if added else "REFRESHED" if queue != queue_in else "ALREADY_QUEUED")
    elif a.op == "shown":
        queue = mark_shown(queue, a.now)
    elif a.op == "resolve":
        if not a.answered:
            ap.error("--answered is required for resolve")
        try:
            queue, ledger = resolve(queue, ledger, a.item, a.decision, a.source, a.now, json.loads(a.remember) if a.remember else None,
                                    answered_utc=a.answered)
        except StaleReply:
            print("STALE_REPLY")
            return 0
    elif a.op == "override":
        ledger = override(ledger, PL.load_json(a.receipt), a.decision, a.source, a.now)
    elif a.op == "reconfirm":
        ledger = reconfirm(ledger, a.rule, a.source, a.now)
    elif a.op == "expire":
        queue = expire(queue, json.loads(a.pr_states or "{}"), a.now)
    elif a.op == "consume":
        queue = consume(queue, PL.load_json(a.receipt), a.now)
    elif a.op == "settle":
        queue, settled = settle(queue, PL.load_json(a.receipt), PL.load_json(a.escalation), a.now)
        print("SETTLED" if settled else "NOTHING_PENDING")
    if validate_queue(queue):
        raise SystemExit("refused: the queue would be invalid: " + "; ".join(validate_queue(queue)))
    if queue != queue_in:
        _write(a.queue, queue)
    if ledger != ledger_in:
        _write(a.ledger, ledger)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
