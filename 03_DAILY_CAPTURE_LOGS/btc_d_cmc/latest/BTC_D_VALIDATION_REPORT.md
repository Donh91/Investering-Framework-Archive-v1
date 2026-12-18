# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1446
- First date: 2023-01-01
- Last date: 2026-12-17
- Required latest complete date: 2026-12-17
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `f22185a8c9ba5fd610f0eae12e5e44fdea02223ed9aeb30a8530d0a8a610d24c`
- Normalized CSV SHA-256: `8a12f4c84ba6e8c76535be981ef25d9b9343611408a64e413d05f5787e18cf5f`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-13: 46.2251
- 2023-09-22: 49.2154
- 2024-01-31: 50.9274
- 2024-06-10: 53.8448
- 2024-10-20: 57.5791
- 2025-02-28: 59.7488
- 2025-07-10: 63.9403
- 2025-11-18: 58.7592
- 2026-03-29: 57.9106
- 2026-08-08: 59.0299
- 2026-12-17: 54.3057

## Latest three complete dates

- 2026-12-15: 55.0634
- 2026-12-16: 54.3692
- 2026-12-17: 54.3057

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
