# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1432
- First date: 2023-01-01
- Last date: 2026-12-03
- Required latest complete date: 2026-12-03
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `95386157e59025f4e9328baeb0062ad409382774edc1ba4e658b928dd73e1c14`
- Normalized CSV SHA-256: `a13d23dbb33535504e45cfb3a06e2712cd6a0c880131c32488bce30d8a2f0c6b`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-12: 46.8095
- 2023-09-19: 49.0436
- 2024-01-27: 50.8585
- 2024-06-05: 53.1495
- 2024-10-13: 56.6981
- 2025-02-21: 60.2324
- 2025-07-01: 64.3824
- 2025-11-08: 59.2964
- 2026-03-18: 58.4988
- 2026-07-26: 58.6907
- 2026-12-03: 58.4257

## Latest three complete dates

- 2026-12-01: 58.4
- 2026-12-02: 58.4573
- 2026-12-03: 58.4257

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
