# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1458
- First date: 2023-01-01
- Last date: 2026-12-29
- Required latest complete date: 2026-12-29
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `a26d6ea22de73c5e65b23c20b52534ffcf9f8baff834a58895b7e5ae76c4758c`
- Normalized CSV SHA-256: `fbab61a3ddaa7e0556c6d30b14b0d8548ecdbac871b8480b9c5b62ea1bc26042`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-14: 46.309
- 2023-09-24: 49.1253
- 2024-02-03: 51.198
- 2024-06-15: 54.2257
- 2024-10-25: 57.7814
- 2025-03-07: 60.6268
- 2025-07-17: 62.1934
- 2025-11-27: 58.2653
- 2026-04-08: 58.7047
- 2026-08-19: 58.9047
- 2026-12-29: 55.4899

## Latest three complete dates

- 2026-12-27: 55.4591
- 2026-12-28: 55.5312
- 2026-12-29: 55.4899

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
