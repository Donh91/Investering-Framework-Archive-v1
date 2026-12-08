#!/usr/bin/env python3
"""S1 owner banner v1: the FIRST block of every S1 output, in bold Danish, from the owner decision queue.

Modes:
  owner      (default) every pending item, for the top of S1's output;
  --thread   compact, only items at L2 or higher, for the top of every ChatGPT thread doing GitHub framework work;
  --heartbeat one line for the daily S1_HEARTBEAT_v1 (it names L3 items).
With nothing pending every mode prints exactly one line: S1_OWNER_QUEUE: 0
--posted <created_at of the queue comment>: when that comment is 26 h or older, S1 recovered a stale queue after an
outage; owner and thread mode then print a bold GENOPRETTET line first, and heartbeat mode appends recovered=<age>.
--from-seed: no queue comment was in the last 40 comments of #1156, so Q started from the seed (or Q's comment carries
recovered_from_seed=true): a bold GENOPRETTET_FRA_SEED line comes first; heartbeat mode appends recovered_from_seed=true.

Pure: the clock is an argument, nothing is written.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_queue as Q  # noqa: E402
import precedent_ledger as PL  # noqa: E402

EMPTY = "S1_OWNER_QUEUE: 0"
STALE_AFTER_H = 26                  # a queue comment this old means S1 did not refresh the queue (README section (a))
FROM_SEED_LINE = "**S1_OWNER_QUEUE: GENOPRETTET_FRA_SEED (kø ikke fundet i de seneste 40 kommentarer)**"


def age_hours(item: dict, now) -> float:
    first = PL.parse_utc(item.get("first_raised_utc"))
    return max(0.0, (now - first).total_seconds() / 3600) if first else 0.0


def age_text(hours: float, compact: bool = False) -> str:
    if hours < 24:
        return f"{int(hours)}h" if compact else f"{int(hours)} t"
    return f"{int(hours // 24)}d" if compact else f"{int(hours // 24)} d"


def rec_text(item: dict) -> str:
    rec = item.get("s1_recommendation")
    word = Q.recommended_word(item.get("action"), rec)
    if word is None:
        return "ingen anbefaling"
    if PL.outcome_verb(rec) == "PARK":
        return f"{word} ({rec.split(':', 1)[1]})"
    return word


def reply_text(item: dict) -> str:
    prefix = " ".join(f"#{n}" for n in item.get("targets") or []) or item.get("id")
    yes, no = (item.get("reply_da") or {}).get("yes", "JA"), (item.get("reply_da") or {}).get("no", "NEJ")
    first = Q.recommended_word(item.get("action"), item.get("s1_recommendation")) or no
    second = yes if first == no else no
    return f'Svar: "{prefix} {first}" / "{prefix} {second}"'


def shown_text(item: dict) -> str:
    n = int(item.get("times_shown") or 0)
    return f"{Q.SHOWN_SATURATE}+×" if n >= Q.SHOWN_SATURATE else f"{n}×"     # owner_queue.py counts showings up to 3


def rule_text(item: dict) -> str:
    rr = item.get("rule_result")
    if rr == "NO_MATCH" or not rr:
        return "ingen præcedens"
    names = {"OWNER_REQUIRED": "kun ejeren afgør"}
    return ", ".join(names.get(x, x) for x in rr) if isinstance(rr, list) else str(rr)


def _sorted(queue: dict, now) -> list[tuple[str, float, dict]]:
    rows = [(Q.level(it, now), age_hours(it, now), it) for it in queue.get("items") or []]
    return sorted(rows, key=lambda r: (-Q.LEVELS.index(r[0]), -r[1], r[2].get("id")))


def render(queue: dict, now_utc: str, mode: str = "owner", posted_utc: str | None = None, from_seed: bool = False) -> str:
    now = PL.parse_utc(now_utc)
    if now is None:
        raise ValueError("now must be UTC Z time")
    stale = None
    if posted_utc is not None:
        posted = PL.parse_utc(posted_utc)
        if posted is None:
            raise ValueError("posted must be UTC Z time")
        hours = (now - posted).total_seconds() / 3600
        stale = hours if hours >= STALE_AFTER_H else None
    body = _render(queue, now, mode)
    if mode == "heartbeat":
        return body + (f" recovered={age_text(stale, True)}" if stale is not None else "") + (" recovered_from_seed=true" if from_seed else "")
    lines = [FROM_SEED_LINE] if from_seed else []
    if stale is not None:
        lines.append(f"**⚠️ S1_OWNER_QUEUE: GENOPRETTET — køen blev sidst skrevet for {age_text(stale)} siden: S1 har ikke opdateret den siden**")
    return "\n".join(lines + [body])


def _render(queue: dict, now, mode: str) -> str:
    rows = _sorted(queue, now)
    if not rows:
        return EMPTY
    oldest = max(r[1] for r in rows)
    if mode == "heartbeat":
        count = {lv: sum(1 for r in rows if r[0] == lv) for lv in Q.LEVELS}
        l3 = [r[2]["id"] for r in rows if r[0] == "L3"]
        return (f"S1_OWNER_QUEUE: {len(rows)} L1={count['L1']} L2={count['L2']} L3={count['L3']} oldest={age_text(oldest, True)}"
                + (f" l3={','.join(l3)}" if l3 else ""))
    if mode == "thread":
        shown = [r for r in rows if r[0] in ("L2", "L3")]
        if not shown:
            return f"S1_OWNER_QUEUE: {len(rows)} (L1, kun i S1-output)"
        lines = [f"**⚠️ S1 AFVENTER EJERENS BESLUTNING ({len(shown)}) — ældste {age_text(max(r[1] for r in shown))} — "
                 f"svar her, så skriver tråden svaret i køen**"]
        for lv, _h, it in shown:
            lines.append(f"**[{lv}] {it['question_da']} S1: {rec_text(it)}. {reply_text(it)}**")
        return "\n".join(lines)
    lines = [f"**⚠️ AFVENTER DIN BESLUTNING ({len(rows)}) — ældste {age_text(oldest)}**"]
    for i, (lv, h, it) in enumerate(rows, 1):
        lines.append(f"**{i}. [{lv}] {it['question_da']} S1 anbefaler: {rec_text(it)}. Venter {age_text(h)}, vist {shown_text(it)}. "
                     f"{reply_text(it)}**")
        evidence = "; ".join(it.get("evidence") or []) or "ingen"
        lines.append(f"   Regel: {rule_text(it)} · Bevis: {evidence} · Pris ved at vente: {it.get('cost_of_waiting')}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--queue", default=str(Q.QUEUE_PATH))
    ap.add_argument("--now", required=True)
    ap.add_argument("--posted", help="created_at of the queue comment Q was read from (omit for the seed file)")
    ap.add_argument("--from-seed", action="store_true", help="Q started from the seed, or its comment carries recovered_from_seed=true")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--thread", action="store_true")
    mode.add_argument("--heartbeat", action="store_true")
    a = ap.parse_args(argv)
    queue = PL.load_json(a.queue)
    errors = Q.validate_queue(queue)
    if errors:                                                  # an unreadable queue is never shown as empty
        print(f"**⚠️ S1_OWNER_QUEUE: UNKNOWN (køen kan ikke læses: {errors[0]})**")
        return 1
    print(render(queue, a.now, "thread" if a.thread else "heartbeat" if a.heartbeat else "owner", a.posted, a.from_seed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
