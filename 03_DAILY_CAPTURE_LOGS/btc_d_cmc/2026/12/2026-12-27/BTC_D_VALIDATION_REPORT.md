# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1455
- First date: 2023-01-01
- Last date: 2026-12-26
- Required latest complete date: 2026-12-26
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `7bb40aa97417efaeced9df8eb3f77ba20c619f54dcc445a0b578e02d982e46ee`
- Normalized CSV SHA-256: `bcef15a52188799b60eba9e8197548fdd114e9da00a049594f792df6f1c09c21`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-14: 46.309
- 2023-09-23: 49.1232
- 2024-02-03: 51.198
- 2024-06-14: 54.3245
- 2024-10-24: 57.5139
- 2025-03-05: 60.316
- 2025-07-15: 63.6484
- 2025-11-24: 58.6059
- 2026-04-06: 58.4894
- 2026-08-16: 58.423
- 2026-12-26: 55.5896

## Latest three complete dates

- 2026-12-24: 54.7673
- 2026-12-25: 55.436
- 2026-12-26: 55.5896

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
