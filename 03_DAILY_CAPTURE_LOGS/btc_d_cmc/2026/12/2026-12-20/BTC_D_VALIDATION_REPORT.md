# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1448
- First date: 2023-01-01
- Last date: 2026-12-19
- Required latest complete date: 2026-12-19
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `eb668355624b56b77cee6c26094ec03faa2e86af661322f8044bdf1c1816be03`
- Normalized CSV SHA-256: `f41ecbff75dd5b41a2e5dd3bfea4b89594624c37f8bba0a821504b0c5390df83`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-14: 46.309
- 2023-09-22: 49.2154
- 2024-02-01: 51.2768
- 2024-06-11: 54.2512
- 2024-10-21: 57.198
- 2025-03-01: 59.8498
- 2025-07-11: 63.8418
- 2025-11-19: 58.3588
- 2026-03-31: 58.003
- 2026-08-09: 58.859
- 2026-12-19: 54.1931

## Latest three complete dates

- 2026-12-17: 54.3057
- 2026-12-18: 54.181
- 2026-12-19: 54.1931

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
