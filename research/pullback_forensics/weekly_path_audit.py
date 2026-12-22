"""Offline #1553 OHLC audit. One asset per CSV, ascending consecutive days.
Run: python weekly_path_audit.py < prices.csv
Columns: date,close,high,low. Dates are source session dates, not receipt clocks.
Sunday close anchor, 7 subsequent bars. No fill, live signal or forecast inferred.
"""
import csv
import json
import sys
from datetime import date, timedelta
from decimal import Decimal
from collections import Counter


def benchmark(weeks):
    """Expanding Brier scores after 52 weeks. Lower is better, no live use."""
    if len(weeks) <= 52:
        return None
    scores = {"n": len(weeks)-52}
    for key in ("low_hit", "end_down", "positive"):
        y = [int(w[key]) for w in weeks]
        losses = {"base": [], "previous_event": []}
        for j in range(52, len(y)):
            for model in losses:
                history = [y[i] for i in range(1, j)
                           if model == "base" or y[i-1] == y[j-1]]
                probability = (1 + sum(history)) / (2 + len(history))
                losses[model].append((probability - y[j]) ** 2)
        scores[key] = {m: sum(v)/len(v) for m, v in losses.items()}
    return scores


def audit(rows, weekday=6):
    if type(weekday) is not int or not 0 <= weekday <= 6:
        raise ValueError("invalid anchor weekday")
    bars = []
    for row in rows:
        day = date.fromisoformat(row["date"])
        if bars and day != bars[-1][0] + timedelta(days=1):
            raise ValueError("missing, duplicated or unordered day")
        c, h, l = (Decimal(str(row[k])) for k in ("close", "high", "low"))
        if not all(v.is_finite() for v in (c, h, l)) or not 0 < l <= c <= h:
            raise ValueError("invalid OHLC")
        bars.append((day, c, h, l))
    if not bars:
        raise ValueError("empty series")
    start = (weekday - bars[0][0].weekday()) % 7
    counts = Counter()
    weeks = []
    for i in range(start, len(bars) - 7, 7):
        day, p, _, _ = bars[i]
        window = bars[i+1:i+8]
        end = window[-1][1]
        lower, upper = p * Decimal("0.95"), p * Decimal("1.05")
        down = next((k for k, b in enumerate(window, 1) if b[3] <= lower), None)
        up = next((k for k, b in enumerate(window, 1) if b[2] >= upper), None)
        order = "neither"
        if down and up:
            order = "unknown" if down == up else ("down" if down < up else "up")
        elif down or up:
            order = "down" if down else "up"
        flags = dict(low_hit=down is not None, close_hit=any(b[1] <= lower for b in window),
                     end_down=end <= lower, recovered=down is not None and end > p,
                     high_hit=up is not None, end_up=end >= upper, positive=end > p)
        counts.update({k: int(v) for k, v in flags.items()})
        weeks.append(dict(anchor=day.isoformat(), first_down_day=down, first_up_day=up,
                          first_side=order, **flags))
    if not weeks:
        raise ValueError("no complete week")
    return dict(n=len(weeks), brier=benchmark(weeks), counts=dict(counts), skipped_leading=start,
                trailing_days=len(bars)-1-start-7*len(weeks), weeks=weeks)


if __name__ == "__main__":
    print(json.dumps(audit(csv.DictReader(sys.stdin)), sort_keys=True))
