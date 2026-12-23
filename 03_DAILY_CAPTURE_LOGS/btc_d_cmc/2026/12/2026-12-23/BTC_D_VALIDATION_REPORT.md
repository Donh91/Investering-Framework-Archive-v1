# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1451
- First date: 2023-01-01
- Last date: 2026-12-22
- Required latest complete date: 2026-12-22
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `dfee7239d5b933c5659e81e55c4b282736669bd47c7df130722fc3eb8d24e45f`
- Normalized CSV SHA-256: `8c4c07e9ed0659142a7baf3e1bb2cf36a106f32a96adef387ac68f3d05a9a972`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-14: 46.309
- 2023-09-23: 49.1232
- 2024-02-01: 51.2768
- 2024-06-12: 54.4304
- 2024-10-22: 57.0998
- 2025-03-03: 59.4301
- 2025-07-13: 63.8392
- 2025-11-22: 58.4373
- 2026-04-02: 58.0117
- 2026-08-12: 58.4654
- 2026-12-22: 54.1008

## Latest three complete dates

- 2026-12-20: 54.4542
- 2026-12-21: 54.3596
- 2026-12-22: 54.1008

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
