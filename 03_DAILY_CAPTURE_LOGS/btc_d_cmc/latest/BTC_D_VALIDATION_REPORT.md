# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1431
- First date: 2023-01-01
- Last date: 2026-12-02
- Required latest complete date: 2026-12-02
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `e2027b597168d0bc556b7f8ab9eb62a968bdeb4e7f66b2cd26945b722c15e425`
- Normalized CSV SHA-256: `3132eda502eae019ee325274175f8f847092d39fd5a73bc6d2ca036f55d103cd`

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
- 2025-02-20: 60.118
- 2025-06-30: 64.5198
- 2025-11-07: 59.9145
- 2026-03-17: 58.5796
- 2026-07-25: 58.729
- 2026-12-02: 58.4573

## Latest three complete dates

- 2026-11-30: 58.7065
- 2026-12-01: 58.4
- 2026-12-02: 58.4573

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
