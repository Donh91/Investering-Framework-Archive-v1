# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1428
- First date: 2023-01-01
- Last date: 2026-11-29
- Required latest complete date: 2026-11-29
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `c7d5ad3c91e8476aef98335ef204294c91bc073bede82aff56720c1bc583ef36`
- Normalized CSV SHA-256: `4ffeb02be1668a063845f0c7c7db3374070af95e06028a830ff1c6de4cc3e2c3`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-12: 46.8095
- 2023-09-18: 49.0559
- 2024-01-26: 50.4185
- 2024-06-04: 53.1059
- 2024-10-12: 56.7188
- 2025-02-18: 59.6711
- 2025-06-28: 64.9492
- 2025-11-05: 60.1201
- 2026-03-15: 58.7661
- 2026-07-22: 59.0128
- 2026-11-29: 58.5298

## Latest three complete dates

- 2026-11-27: 58.7462
- 2026-11-28: 58.5347
- 2026-11-29: 58.5298

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
