# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1440
- First date: 2023-01-01
- Last date: 2026-12-11
- Required latest complete date: 2026-12-11
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `3fa5aa0bebb6217868f6e091ad3f948a66d0153448e1c6cb539c177c8f76f515`
- Normalized CSV SHA-256: `d0ffadb0f2b4f1cc10332eebb33d132927e65042c97e2f5497267d40fbc48d3c`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-13: 46.2251
- 2023-09-21: 49.3078
- 2024-01-29: 50.9403
- 2024-06-08: 53.6546
- 2024-10-17: 57.6043
- 2025-02-25: 60.9141
- 2025-07-06: 64.6551
- 2025-11-14: 59.4296
- 2026-03-24: 58.4511
- 2026-08-02: 58.5326
- 2026-12-11: 55.2218

## Latest three complete dates

- 2026-12-09: 55.3667
- 2026-12-10: 56.3322
- 2026-12-11: 55.2218

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
