# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1450
- First date: 2023-01-01
- Last date: 2026-12-21
- Required latest complete date: 2026-12-21
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `020952f2420dd2079a93f583bc742b3da4b04c8ceb59fc01b2ec8dce4b57dcc5`
- Normalized CSV SHA-256: `0bb126b0f980819feb739bf011940d60b172c38b9ef11e0a09acb46095899e5a`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-14: 46.309
- 2023-09-22: 49.2154
- 2024-02-01: 51.2768
- 2024-06-12: 54.4304
- 2024-10-22: 57.0998
- 2025-03-02: 60.2114
- 2025-07-12: 63.7757
- 2025-11-21: 58.2184
- 2026-04-02: 58.0117
- 2026-08-11: 58.7087
- 2026-12-21: 54.3596

## Latest three complete dates

- 2026-12-19: 54.1931
- 2026-12-20: 54.4542
- 2026-12-21: 54.3596

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
