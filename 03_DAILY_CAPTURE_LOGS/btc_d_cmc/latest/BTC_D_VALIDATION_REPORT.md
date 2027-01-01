# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1460
- First date: 2023-01-01
- Last date: 2026-12-31
- Required latest complete date: 2026-12-31
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `f73d50bbe2b7ad1c00befbe9e287fea617f1e1a70292d14d9784e45e943d5ebf`
- Normalized CSV SHA-256: `c8476b767cba01ca53d82a680127eee64c813872f59fdcbbdb8d925d1eb1bfa3`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-15: 46.3312
- 2023-09-24: 49.1253
- 2024-02-04: 51.2095
- 2024-06-16: 53.9242
- 2024-10-26: 58.3698
- 2025-03-08: 60.4212
- 2025-07-18: 61.3959
- 2025-11-28: 58.5707
- 2026-04-10: 58.9868
- 2026-08-20: 58.8085
- 2026-12-31: 55.794

## Latest three complete dates

- 2026-12-29: 55.4899
- 2026-12-30: 55.2867
- 2026-12-31: 55.794

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
