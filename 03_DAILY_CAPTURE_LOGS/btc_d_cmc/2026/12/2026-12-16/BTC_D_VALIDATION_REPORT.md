# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1444
- First date: 2023-01-01
- Last date: 2026-12-15
- Required latest complete date: 2026-12-15
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `20e0913858059189468b379b97b376c796b0faea300e63e4da9262989598fbb8`
- Normalized CSV SHA-256: `7744e504fdd5100aec39041ea62e37939a71d1106000b5a5e8b08f45b25b6535`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-13: 46.2251
- 2023-09-21: 49.3078
- 2024-01-31: 50.9274
- 2024-06-10: 53.8448
- 2024-10-19: 57.7025
- 2025-02-27: 59.5722
- 2025-07-08: 64.4749
- 2025-11-16: 58.7952
- 2026-03-28: 57.9639
- 2026-08-06: 58.837
- 2026-12-15: 55.0634

## Latest three complete dates

- 2026-12-13: 55.5116
- 2026-12-14: 55.3531
- 2026-12-15: 55.0634

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
