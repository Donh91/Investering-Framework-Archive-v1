# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1434
- First date: 2023-01-01
- Last date: 2026-12-05
- Required latest complete date: 2026-12-05
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `ac7441c7a6a6d079419e10a4b4ca52c87aa67f0824c07d0405de035226c5303a`
- Normalized CSV SHA-256: `595c57e06e8e2c6f87cd453e552b17c51f1ee626829a87cd5d8a709192056966`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-12: 46.8095
- 2023-09-20: 49.2221
- 2024-01-28: 50.8987
- 2024-06-06: 53.0347
- 2024-10-14: 56.6712
- 2025-02-22: 60.3624
- 2025-07-02: 64.6941
- 2025-11-09: 59.2883
- 2026-03-19: 58.3076
- 2026-07-28: 58.6387
- 2026-12-05: 54.8037

## Latest three complete dates

- 2026-12-03: 58.4257
- 2026-12-04: 56.2778
- 2026-12-05: 54.8037

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
