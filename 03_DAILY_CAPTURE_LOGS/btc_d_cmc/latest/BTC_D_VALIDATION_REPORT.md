# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1433
- First date: 2023-01-01
- Last date: 2026-12-04
- Required latest complete date: 2026-12-04
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `efe90a4fb61cfde5d9bb79cbf0a73840b26224e0c47188f267335b7927b76107`
- Normalized CSV SHA-256: `35b0cbdfbd0f9703c183dd7dd7842f3996ea184e5660c0c367cafde301a3097b`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-12: 46.8095
- 2023-09-19: 49.0436
- 2024-01-28: 50.8987
- 2024-06-06: 53.0347
- 2024-10-14: 56.6712
- 2025-02-21: 60.2324
- 2025-07-01: 64.3824
- 2025-11-08: 59.2964
- 2026-03-19: 58.3076
- 2026-07-27: 58.6687
- 2026-12-04: 56.2778

## Latest three complete dates

- 2026-12-02: 58.4573
- 2026-12-03: 58.4257
- 2026-12-04: 56.2778

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
