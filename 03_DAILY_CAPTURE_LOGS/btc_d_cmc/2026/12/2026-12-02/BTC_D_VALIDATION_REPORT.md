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
- Raw SHA-256: `8802e48741196274f3810caa529cc61b9af6b07bb46a0764b6bd16d5e4d0dbf7`
- Normalized CSV SHA-256: `0b34fbe5ffd8bc37faaacd1ff40b0238a9dc9090b0256caa2f9906de7c962987`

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
