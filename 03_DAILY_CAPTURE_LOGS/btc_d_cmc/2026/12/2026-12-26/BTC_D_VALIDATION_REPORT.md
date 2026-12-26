# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1454
- First date: 2023-01-01
- Last date: 2026-12-25
- Required latest complete date: 2026-12-25
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `b44566ac66151e3623689ab4f5d15a378c449f9b22101851c4b8dc3c5498af8e`
- Normalized CSV SHA-256: `bbf019820cf50039cdeaf1c3e6e10d43f6a84d928382ae7f5dd0c5beca54fb67`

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
- 2025-03-05: 60.316
- 2025-07-15: 63.6484
- 2025-11-24: 58.6059
- 2026-04-05: 58.0873
- 2026-08-15: 58.3664
- 2026-12-25: 55.436

## Latest three complete dates

- 2026-12-23: 55.0488
- 2026-12-24: 54.7673
- 2026-12-25: 55.436

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
