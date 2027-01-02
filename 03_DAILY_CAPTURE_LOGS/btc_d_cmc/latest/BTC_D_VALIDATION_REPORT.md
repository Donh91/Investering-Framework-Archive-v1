# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1461
- First date: 2023-01-01
- Last date: 2027-01-01
- Required latest complete date: 2027-01-01
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `a1e1fda3a5f242f5c5ec0f0f62838b33ef440e5bb9b678f6a3fde3111453136c`
- Normalized CSV SHA-256: `42a060d574bd7a90f01375522ff37c11954be9f54c1cf0f1880a1329e57e0bdd`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-15: 46.3312
- 2023-09-24: 49.1253
- 2024-02-04: 51.2095
- 2024-06-16: 53.9242
- 2024-10-27: 58.1199
- 2025-03-08: 60.4212
- 2025-07-19: 61.0259
- 2025-11-29: 58.5733
- 2026-04-11: 59.1501
- 2026-08-21: 59.2811
- 2027-01-01: 55.5576

## Latest three complete dates

- 2026-12-30: 55.2867
- 2026-12-31: 55.794
- 2027-01-01: 55.5576

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
