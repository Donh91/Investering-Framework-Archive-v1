# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1427
- First date: 2023-01-01
- Last date: 2026-11-28
- Required latest complete date: 2026-11-28
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `8cf93cedc9d7cf8b7aa42e4362c83fa0d417cc9228f9f0f60496b6958317b03e`
- Normalized CSV SHA-256: `9bd75e0e74bbbffb8f42aa444a414788aa14483eb4df1600ec20a90cc4ae9955`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-12: 46.8095
- 2023-09-18: 49.0559
- 2024-01-26: 50.4185
- 2024-06-04: 53.1059
- 2024-10-11: 56.4506
- 2025-02-18: 59.6711
- 2025-06-27: 65.1177
- 2025-11-04: 60.1276
- 2026-03-14: 58.7378
- 2026-07-21: 58.7049
- 2026-11-28: 58.5347

## Latest three complete dates

- 2026-11-26: 58.665
- 2026-11-27: 58.7462
- 2026-11-28: 58.5347

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
