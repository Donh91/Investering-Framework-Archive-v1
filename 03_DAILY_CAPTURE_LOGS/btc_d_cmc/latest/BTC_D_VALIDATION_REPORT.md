# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1456
- First date: 2023-01-01
- Last date: 2026-12-27
- Required latest complete date: 2026-12-27
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `31f86dcd523263909e0348a0e485d48f07afa3e259c0e24aa11ca572df889cf2`
- Normalized CSV SHA-256: `0768d4e058ad114e987a94c2a0014814f1151565e698e2026ad54561be4b931a`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-14: 46.309
- 2023-09-24: 49.1253
- 2024-02-03: 51.198
- 2024-06-14: 54.3245
- 2024-10-24: 57.5139
- 2025-03-06: 60.6374
- 2025-07-16: 62.8844
- 2025-11-25: 58.1036
- 2026-04-06: 58.4894
- 2026-08-17: 58.3911
- 2026-12-27: 55.4591

## Latest three complete dates

- 2026-12-25: 55.436
- 2026-12-26: 55.5896
- 2026-12-27: 55.4591

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
