#!/usr/bin/env python3
"""PROJECT ORACLE #722, requirement R2: the production KlineSource over the owner's own transport.

OwnerKlineSource answers the producer (settlement_producer_v1.observe_leg) with
the legacy settlement owner's existing GET client, owner.fetch_bytes: the fixed
Binance spot klines base, the owner's headers and timeout, no credential. It adds
only refusals around it:

  * an exact URL allowlist built from verified due bindings: each leg's URL is
    owner.binance_request(symbol, target) for a binding the owner's own validator
    accepts and whose target is at or before the fixed cutoff. A caller cannot
    name a URL, a symbol or the direct ETHBTC instrument;
  * one fetch per (binding, leg) allowance, spent before the fetch, so a failed
    fetch is never tried again and no other URL is tried instead;
  * the receipt time is a sample of the run's AcquisitionClock (CP036), taken
    after the bytes arrived, on the same non-decreasing clock the producer
    samples before and after: cutoff <= started <= retrieved <= upper;
  * typed ProducerError refusals; the adapter bounds the bytes it returns.

What it is not: #722 source authority, an admission, or redirect pinning (the
owner transport follows redirects by default and reads the whole body before
the size check here). Adapted from candidate CP039 (#2479/7539773920).

Reachable only by explicit construction (produce_from_receipts). The producer
CLI reaches it only when CN_ORACLE_RECEIPT_FOLLOWUP is exactly "1" inside the
exact settlement job; otherwise it refuses with
ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.learning import forecast_settlement_price_owner as owner  # noqa: E402
from scripts.oracle import settlement_producer_v1 as sp  # noqa: E402


class OwnerKlineSource:
    """KlineSource for exactly the legs of `bindings` that are due at `cutoff`."""

    def __init__(self, bindings: Sequence[Mapping[str, Any]], *, cutoff: datetime, clock: sp.AcquisitionClock):
        sp._require(sp._aware(cutoff) and isinstance(clock, sp.AcquisitionClock), "ORACLE_PRODUCER_ARGUMENT_INVALID")
        sp._require(isinstance(bindings, Sequence) and not isinstance(bindings, (str, bytes))
                    and all(isinstance(b, Mapping) for b in bindings), "ORACLE_PRODUCER_ARGUMENT_INVALID")
        sp._require(len(bindings) <= sp.MAX_TARGETS, "ORACLE_PRODUCER_TOO_MANY_TARGETS")
        allowance: dict[str, int] = {}
        keys: set[str] = set()
        for binding in bindings:
            target, symbols = sp.validate_binding(binding, cutoff)
            sp._require(target <= cutoff, "ORACLE_PRODUCER_NOT_DUE")
            sp._require(binding["target_key"] not in keys, "ORACLE_PRODUCER_DUPLICATE_TARGET")
            keys.add(binding["target_key"])
            for symbol in symbols:
                url, opened = owner.binance_request(symbol, target)
                sp._require(opened == target - timedelta(minutes=1), "ORACLE_PRODUCER_TARGET_NOT_MINUTE_ALIGNED")
                allowance[url] = allowance.get(url, 0) + 1
        self._allowance = allowance
        self._allowed = frozenset(allowance)
        self._clock = clock
        self.fetches = 0

    @property
    def allowed_urls(self) -> frozenset:
        return self._allowed

    def get(self, request_url: str) -> sp.KlineResponse:
        sp._require(isinstance(request_url, str) and request_url in self._allowed, "ORACLE_PRODUCER_REQUEST_MISMATCH")
        sp._require(self._allowance[request_url] > 0, "ORACLE_PRODUCER_REQUEST_REPEATED")
        self._allowance[request_url] -= 1          # spent before the fetch: never a second try
        self.fetches += 1
        try:
            raw = owner.fetch_bytes(request_url)
        except Exception:
            raise sp.ProducerError("ORACLE_PRODUCER_SOURCE_UNAVAILABLE") from None
        received = self._clock.sample()            # after the bytes arrived
        sp._require(isinstance(raw, bytes) and 0 < len(raw) <= sp.RAW_LIMIT, "ORACLE_PRODUCER_RAW_INVALID")
        return sp.KlineResponse(request_url, raw, received)
