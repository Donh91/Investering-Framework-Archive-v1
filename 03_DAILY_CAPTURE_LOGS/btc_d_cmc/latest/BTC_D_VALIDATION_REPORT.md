# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1438
- First date: 2023-01-01
- Last date: 2026-12-09
- Required latest complete date: 2026-12-09
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `39f019e939709fb2274b09fb5b4dac338550a6fb933e6104f42106fe801eb4e4`
- Normalized CSV SHA-256: `bcf541ed980db715a3ad147bcb0e6544b97b745c20d2c62101b68ccf6e49cef1`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-13: 46.2251
- 2023-09-20: 49.2221
- 2024-01-29: 50.9403
- 2024-06-08: 53.6546
- 2024-10-16: 57.4001
- 2025-02-24: 59.8519
- 2025-07-04: 64.4485
- 2025-11-12: 59.491
- 2026-03-23: 58.0662
- 2026-07-31: 58.8041
- 2026-12-09: 55.3667

## Latest three complete dates

- 2026-12-07: 54.8479
- 2026-12-08: 55.4501
- 2026-12-09: 55.3667

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
