# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1437
- First date: 2023-01-01
- Last date: 2026-12-08
- Required latest complete date: 2026-12-08
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `bccea57ac82e04a7f5ea516fae5bd7f1fa20d1f012e6cbd36809a27b135728a6`
- Normalized CSV SHA-256: `514c360dfb6496d9276c29d9d6b9aedbcc02139c5bf4e525ea5e4b7627308e2a`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-13: 46.2251
- 2023-09-20: 49.2221
- 2024-01-29: 50.9403
- 2024-06-07: 53.151
- 2024-10-16: 57.4001
- 2025-02-23: 59.9388
- 2025-07-04: 64.4485
- 2025-11-11: 59.2666
- 2026-03-22: 58.1525
- 2026-07-30: 58.6576
- 2026-12-08: 55.4501

## Latest three complete dates

- 2026-12-06: 53.9863
- 2026-12-07: 54.8479
- 2026-12-08: 55.4501

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
