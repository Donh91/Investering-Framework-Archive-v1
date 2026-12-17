# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1445
- First date: 2023-01-01
- Last date: 2026-12-16
- Required latest complete date: 2026-12-16
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `29e83a24d589385a9766d985dbf5d95942709a951bc7dfcb64e77547c7efe127`
- Normalized CSV SHA-256: `a0d62c83ec04958f0e704aae09cfd38520a4ac16006647ad51eddd88e4030027`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-13: 46.2251
- 2023-09-22: 49.2154
- 2024-01-31: 50.9274
- 2024-06-10: 53.8448
- 2024-10-19: 57.7025
- 2025-02-28: 59.7488
- 2025-07-09: 64.2632
- 2025-11-17: 58.8049
- 2026-03-28: 57.9639
- 2026-08-07: 58.832
- 2026-12-16: 54.3692

## Latest three complete dates

- 2026-12-14: 55.3531
- 2026-12-15: 55.0634
- 2026-12-16: 54.3692

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
