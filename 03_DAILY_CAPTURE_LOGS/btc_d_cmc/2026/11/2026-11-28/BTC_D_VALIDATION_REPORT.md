# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1426
- First date: 2023-01-01
- Last date: 2026-11-27
- Required latest complete date: 2026-11-27
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `cc9f21ae4b530ddd98d543c00e2da005f519b3793fa797e1afe5eec7e01bf3e8`
- Normalized CSV SHA-256: `f704cb783d80ee47c2e06e5efedec92ec29792757e0a7e444995e15a399f8f17`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-12: 46.8095
- 2023-09-18: 49.0559
- 2024-01-26: 50.4185
- 2024-06-03: 52.8211
- 2024-10-11: 56.4506
- 2025-02-17: 59.7272
- 2025-06-27: 65.1177
- 2025-11-03: 59.2448
- 2026-03-13: 58.6906
- 2026-07-20: 58.6991
- 2026-11-27: 58.7462

## Latest three complete dates

- 2026-11-25: 58.6146
- 2026-11-26: 58.665
- 2026-11-27: 58.7462

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
