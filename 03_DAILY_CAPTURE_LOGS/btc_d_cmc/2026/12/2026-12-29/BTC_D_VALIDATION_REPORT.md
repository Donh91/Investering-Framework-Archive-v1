# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1457
- First date: 2023-01-01
- Last date: 2026-12-28
- Required latest complete date: 2026-12-28
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `11535757b3e464d6b46ed4f3f30ae35296f23864f2f35218648e49dd29f33cda`
- Normalized CSV SHA-256: `ae2a245215cf690f8d7749311298e163d73911b2fc6af954b333c71f270c4b5f`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-14: 46.309
- 2023-09-24: 49.1253
- 2024-02-03: 51.198
- 2024-06-14: 54.3245
- 2024-10-25: 57.7814
- 2025-03-06: 60.6374
- 2025-07-17: 62.1934
- 2025-11-26: 57.8378
- 2026-04-07: 58.5454
- 2026-08-18: 58.803
- 2026-12-28: 55.5312

## Latest three complete dates

- 2026-12-26: 55.5896
- 2026-12-27: 55.4591
- 2026-12-28: 55.5312

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
