# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1443
- First date: 2023-01-01
- Last date: 2026-12-14
- Required latest complete date: 2026-12-14
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `455f7decd90bb86a45c8d4cdd8929c104a476f61678e496a87c10dab28dbd415`
- Normalized CSV SHA-256: `0cd0950197a4d81877d95e25e221488951ff937fae179e907f564d97efdf0fb3`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-13: 46.2251
- 2023-09-21: 49.3078
- 2024-01-30: 51.0465
- 2024-06-09: 53.9207
- 2024-10-18: 57.7655
- 2025-02-27: 59.5722
- 2025-07-08: 64.4749
- 2025-11-16: 58.7952
- 2026-03-27: 58.3307
- 2026-08-05: 58.7589
- 2026-12-14: 55.3531

## Latest three complete dates

- 2026-12-12: 55.2233
- 2026-12-13: 55.5116
- 2026-12-14: 55.3531

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
