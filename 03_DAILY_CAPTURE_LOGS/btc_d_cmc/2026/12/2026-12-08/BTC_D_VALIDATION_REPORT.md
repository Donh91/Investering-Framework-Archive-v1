# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1436
- First date: 2023-01-01
- Last date: 2026-12-07
- Required latest complete date: 2026-12-07
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `49e0fa4f6730f343444e57f2368dad820bf2594ea71111e615298ba30a6a0006`
- Normalized CSV SHA-256: `88b42e164f6d86182c72759d6aadddf5c6a6068b564123dc75834d6974484c16`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-12: 46.8095
- 2023-09-20: 49.2221
- 2024-01-28: 50.8987
- 2024-06-07: 53.151
- 2024-10-15: 56.8389
- 2025-02-23: 59.9388
- 2025-07-03: 64.4382
- 2025-11-11: 59.2666
- 2026-03-21: 58.362
- 2026-07-30: 58.6576
- 2026-12-07: 54.8479

## Latest three complete dates

- 2026-12-05: 54.8037
- 2026-12-06: 53.9863
- 2026-12-07: 54.8479

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
