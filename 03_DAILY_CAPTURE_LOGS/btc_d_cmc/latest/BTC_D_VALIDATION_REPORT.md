# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1452
- First date: 2023-01-01
- Last date: 2026-12-23
- Required latest complete date: 2026-12-23
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `e8eae52b7d86e1033c6ad420b3361d8b4df4f363081dc7dd295bc6377b86c3f2`
- Normalized CSV SHA-256: `ce2d2729f0779da3612ae1119d7369b92f18be856a646cdf910c030306767b85`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-14: 46.309
- 2023-09-23: 49.1232
- 2024-02-02: 51.3476
- 2024-06-13: 54.0922
- 2024-10-23: 57.3079
- 2025-03-03: 59.4301
- 2025-07-13: 63.8392
- 2025-11-22: 58.4373
- 2026-04-03: 58.1008
- 2026-08-13: 58.5199
- 2026-12-23: 55.0488

## Latest three complete dates

- 2026-12-21: 54.3596
- 2026-12-22: 54.1008
- 2026-12-23: 55.0488

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
