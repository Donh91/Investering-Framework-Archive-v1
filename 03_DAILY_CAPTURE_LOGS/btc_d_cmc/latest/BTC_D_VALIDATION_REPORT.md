# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1441
- First date: 2023-01-01
- Last date: 2026-12-12
- Required latest complete date: 2026-12-12
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `8e0f6f817f634cca224ba28e69bdc7094dc376ac3e872ccf1c838326c174a837`
- Normalized CSV SHA-256: `9077b431e0a4d19443512d56c7148c93ae88bf574b17d08f76ba87c47336fbd8`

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
- 2025-02-25: 60.9141
- 2025-07-06: 64.6551
- 2025-11-14: 59.4296
- 2026-03-25: 58.349
- 2026-08-03: 58.4967
- 2026-12-12: 55.2233

## Latest three complete dates

- 2026-12-10: 56.3322
- 2026-12-11: 55.2218
- 2026-12-12: 55.2233

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
