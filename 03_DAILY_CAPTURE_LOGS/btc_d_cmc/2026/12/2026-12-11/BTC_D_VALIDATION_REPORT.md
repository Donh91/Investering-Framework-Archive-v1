# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1439
- First date: 2023-01-01
- Last date: 2026-12-10
- Required latest complete date: 2026-12-10
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `0b2307a8bc696d46941d60cfed3bc69d37dfb8c0fdbadf3a10bdca555d38d3a3`
- Normalized CSV SHA-256: `8cdd4e6cb77a2232654ed37ea7901aced4aafb7f45af94085924dbcc9450bd18`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-13: 46.2251
- 2023-09-20: 49.2221
- 2024-01-29: 50.9403
- 2024-06-08: 53.6546
- 2024-10-17: 57.6043
- 2025-02-24: 59.8519
- 2025-07-05: 64.6629
- 2025-11-13: 59.24
- 2026-03-24: 58.4511
- 2026-08-01: 58.405
- 2026-12-10: 56.3322

## Latest three complete dates

- 2026-12-08: 55.4501
- 2026-12-09: 55.3667
- 2026-12-10: 56.3322

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
