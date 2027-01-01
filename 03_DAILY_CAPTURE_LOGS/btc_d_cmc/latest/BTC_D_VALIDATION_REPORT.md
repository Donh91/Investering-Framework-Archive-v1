# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1459
- First date: 2023-01-01
- Last date: 2026-12-30
- Required latest complete date: 2026-12-30
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `58391ef65ccd8d1ae515589e6d06400e81ec451c63d310ed811bbbc571c82b8d`
- Normalized CSV SHA-256: `7115d7cf945a4a3cdb1c1b964cf8572396845d27b353905a7b39ba1d088b347b`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-15: 46.3312
- 2023-09-24: 49.1253
- 2024-02-04: 51.2095
- 2024-06-15: 54.2257
- 2024-10-26: 58.3698
- 2025-03-07: 60.6268
- 2025-07-18: 61.3959
- 2025-11-27: 58.2653
- 2026-04-09: 58.8573
- 2026-08-19: 58.9047
- 2026-12-30: 55.2867

## Latest three complete dates

- 2026-12-28: 55.5312
- 2026-12-29: 55.4899
- 2026-12-30: 55.2867

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
