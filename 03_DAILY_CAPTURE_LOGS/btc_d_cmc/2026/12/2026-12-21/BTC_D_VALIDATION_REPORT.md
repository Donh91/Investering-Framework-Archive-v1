# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1449
- First date: 2023-01-01
- Last date: 2026-12-20
- Required latest complete date: 2026-12-20
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `ce401e2bb5c2e5b787de5383f1a3c0b8ab36e4298863d8ce3689bb158aa53954`
- Normalized CSV SHA-256: `f5504b5a6b42d607785fe36b19618b3b1bac169d71733adf3d4f1f2ce83faa39`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-14: 46.309
- 2023-09-22: 49.2154
- 2024-02-01: 51.2768
- 2024-06-12: 54.4304
- 2024-10-21: 57.198
- 2025-03-02: 60.2114
- 2025-07-11: 63.8418
- 2025-11-20: 58.611
- 2026-04-01: 58.1975
- 2026-08-10: 58.9086
- 2026-12-20: 54.4542

## Latest three complete dates

- 2026-12-18: 54.181
- 2026-12-19: 54.1931
- 2026-12-20: 54.4542

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
