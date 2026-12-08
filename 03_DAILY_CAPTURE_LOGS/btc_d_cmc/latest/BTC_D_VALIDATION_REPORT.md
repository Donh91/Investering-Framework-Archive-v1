# BTC.D Validation Report

- Validation status: `PASS`
- Normalized rows: 1435
- First date: 2023-01-01
- Last date: 2026-12-06
- Required latest complete date: 2026-12-06
- Future/current partial rows excluded: 0
- Duplicate dates rejected: 0
- Parse errors: 0
- Genuine date-gap ranges: 1
- Raw SHA-256: `d66f81d5843b778a3b419873efadef25725962ddaaea6e74c50647cef574762b`
- Normalized CSV SHA-256: `ce7b9da98cebb6b73991c9c70d8df89aa2bf5a78ab444aa492abcebe6186c428`

## Convention

`CMC_DIRECT_SOURCE_CONVENTION`: BTC market cap divided by the total market cap of cryptoassets tracked by CoinMarketCap.

This is not the TradingView top-125 convention.

## Twelve dispersed anchor dates

- 2023-01-01: 40.0387
- 2023-05-12: 46.8095
- 2023-09-20: 49.2221
- 2024-01-28: 50.8987
- 2024-06-06: 53.0347
- 2024-10-15: 56.8389
- 2025-02-22: 60.3624
- 2025-07-03: 64.4382
- 2025-11-10: 59.2195
- 2026-03-20: 58.2034
- 2026-07-29: 58.5583
- 2026-12-06: 53.9863

## Latest three complete dates

- 2026-12-04: 56.2778
- 2026-12-05: 54.8037
- 2026-12-06: 53.9863

## Genuine gap ranges

- 2023-01-05 through 2023-01-05

## Issues

- None

## Readiness

A `PASS` result supports a daily CoinMarketCap direct-source BTC-dominance replay.
It does not reproduce `CRYPTOCAP:BTC.D` or TradingView's top-125 denominator.
