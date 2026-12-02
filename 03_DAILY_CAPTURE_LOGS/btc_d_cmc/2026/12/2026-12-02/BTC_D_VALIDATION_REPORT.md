# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1430
- First date: 2023-01-01
- Last date: 2026-12-01
- Required latest complete date: 2026-12-01
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `747e78d3f2864d3a1a552c7ab2183260117e323ca794dee16a8b6bba809b46bb`
- Normalized CSV SHA-256: `09ab196e2a376d20bccb05e95c66e4d344b299663d508c27d49b2f3534d7175b`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-12: 46.8095
- 2023-09-19: 49.0436
- 2024-01-27: 50.8585
- 2024-06-05: 53.1495
- 2024-10-13: 56.6981
- 2025-02-19: 60.3199
- 2025-06-29: 64.7124
- 2025-11-06: 59.907
- 2026-03-16: 58.826
- 2026-07-24: 58.9473
- 2026-12-01: 58.4

## Latest three complete dates

- 2026-11-29: 58.5298
- 2026-11-30: 58.7065
- 2026-12-01: 58.4

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
