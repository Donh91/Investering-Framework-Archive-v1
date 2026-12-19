# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1447
- First date: 2023-01-01
- Last date: 2026-12-18
- Required latest complete date: 2026-12-18
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `71940102050143787b5048f0ae58726b48900de208ab227cbe5a07df8397ba14`
- Normalized CSV SHA-256: `8c987f0190b9cf25818d9dc0f9a10583e4e711ec4909c1d69b9f95926b46edc7`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-13: 46.2251
- 2023-09-22: 49.2154
- 2024-01-31: 50.9274
- 2024-06-11: 54.2512
- 2024-10-20: 57.5791
- 2025-03-01: 59.8498
- 2025-07-10: 63.9403
- 2025-11-19: 58.3588
- 2026-03-30: 57.8964
- 2026-08-09: 58.859
- 2026-12-18: 54.181

## Latest three complete dates

- 2026-12-16: 54.3692
- 2026-12-17: 54.3057
- 2026-12-18: 54.181

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
