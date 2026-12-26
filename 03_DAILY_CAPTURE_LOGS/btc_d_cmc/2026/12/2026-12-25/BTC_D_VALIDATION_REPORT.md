# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1453
- First date: 2023-01-01
- Last date: 2026-12-24
- Required latest complete date: 2026-12-24
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `e61d457b33261d3a40cb5e7a4678b25a5b5ade26a7624e0bb5c9f56ea475b1ac`
- Normalized CSV SHA-256: `687929baf4db4a30143b2168f65226ccb4f5bd16cd288518c3744aab62e6a6af`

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
- 2025-03-04: 60.5092
- 2025-07-14: 63.7605
- 2025-11-23: 58.3639
- 2026-04-04: 58.084
- 2026-08-14: 58.4552
- 2026-12-24: 54.7673

## Latest three complete dates

- 2026-12-22: 54.1008
- 2026-12-23: 55.0488
- 2026-12-24: 54.7673

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
