# ORACLE Mission C, slice 1: walk-forward of the strategic v2 path against simple baselines (pre-registration)

- artifact_id: `ORACLE-C1-V2-WALKFORWARD-PREREG-v1`
- created_at_utc: 2026-12-08
- author_agent: Claude (implementer; independent non-Claude review required)
- status: PRE-REGISTERED. This file is committed before any forecast, outcome or metric has been computed.
- authority: research only. No producer change, no activation, no settlement, no outcome row, no public forecast, no promotion. A positive result can reach at most `FORWARD_TEST` (`00_ARCHIVE_CONTROL/CROSS_REPO_DATA_BOUNDARY.md`, Round 3 analysis firewall).
- base: `main` at `67e0644689934f9035dfcd594e89ddb05e9baa5d`

## 1. Question

Does the experimental strategic v2 path (`CN_OWNER_AUTHORIZED_API_FREE_STRATEGIC_v2`, field `strategic_forward_path_v2`) have any skill, or well-calibrated bands, against simple baselines at 14, 21, 28 and 30 days, for BTC, ETH and ETH/BTC?

The method is used exactly as issued, by importing it read-only from `scripts/cycle_navigator/weekly_offline_issuer.py` (blob `79e65245975d22496d637edc4b57e6722907d759`):

- `_asset_path(o)`: reference = completed-week close; the base log price mean-reverts toward the week's high/low log midpoint with a 14-day half-life; bull/bear = base ± (week log half-range × √(d/7)).
- `_cross(btc, eth)`: ETH/BTC base = ETH base / BTC base, bull = ETH bull / BTC bear, bear = ETH bear / BTC bull.
- `build_strategic_target_clock(generated_unix, n)`: origin = generated_unix rounded up to the hour; target_d = origin + d × 86400.
- `STRATEGIC_TARGET_DAYS = (14, 21, 28, 30)`; issued direction = `_direction(base_d, ref)`.

Nothing is reimplemented. The only new code is a pure adapter that turns hourly closes into the `{open, high, low, close}` dict the method consumes. A test proves that, on a fixture, the adapter-plus-import output equals `finalize_strategic` output field for field.

## 2. Data and firewall decision

**Admitted input (only this file):** `06_RESEARCH_LAB/historical_altseason_pullback_v1/artifacts/hourly_features.csv.gz`

- sha256 `f3adc5716343c3a6e7dca812f4ca2d607abb5dd37495a7fa268ab41e5e889bd8`, git blob `9df69fa3a5675c46d529a277ecd5a7a73693b1e2`;
- columns used: `timestamp_utc`, `timestamp_ms`, `research_window_id`, `btc_usdt`, `eth_usdt`. No other column is read.
- `timestamp_ms` is the Binance 1h kline **open** time and the price columns are that kline's **close** (`scripts/historical_lab/free_altseason_bootstrap.py`: `ts = r[0]`, `close = r[4]`). The price at instant t is therefore the close of the bar opened at t − 1h, known at t.
- Windows: `ALTSEASON_2020_2021` (2020-09-01T01Z → 2021-12-31T23Z) and `MODERN_ANALOGUE_2025_2026` (2025-01-01T01Z → 2026-07-31T23Z). There are 10 documented gaps (`TIME_INTEGRITY_AUDIT.json`, blob `e241ba14901813dd894a8650aa38473ae6f0692c`), including the 2022-01 → 2024-12 hole between the windows. No interpolation, and nothing crosses a window boundary.

**Why it is allowed:**

- It is the Round 1/2 closed price tape. `ROUND2_TERMINAL_RESEARCH_DECISION.md` (blob `cb483942…`) and the Round 3 V2 contract call it `CLOSED_PRICE_TAPE`. `round1_round2_evidence_status: CLOSED`.
- The Round 3 firewall (`CROSS_REPO_DATA_BOUNDARY.md` §Round 3, blob `c8ead1b0…`; `AGENTS.md` line 48) covers Round 3 **provider values** (SC01 OKX ETH OI, SC03 OKX funding, SC14 Deribit skew, SC06 depth) held in `Donh91/secrets`. Their collection began 2026-08-23. This study reads none of them, nor any Round 3 label, episode catalog or pair set. Every admitted bar closes on or before 2026-07-31T24:00Z, before Round 3 collection began.
- This is not a rescoring of a Round 1/2 hypothesis. It is one pre-registered method on 12 exact cells (3 assets × 4 horizons), fixed before any outcome is inspected. That is the condition the Round 2 decision sets for further use of this tape.

**Excluded:**

- every 2026-08+ capture (`03_DAILY_CAPTURE_LOGS/**`, weekly packs, CN ledgers, `exact_targets_v2` outcomes). They overlap the Round 3 prospective period, and their Round 3 status is not established, so they are excluded in full;
- all private-plane data;
- the 2022–2024 period (not in the repository).

**Inspected before this registration** (no outcomes, forecasts or metrics): row count (25,506), window bounds, gap list, column names, timestamp semantics, the absence of missing BTC/ETH values, and the first two raw rows.

## 3. Issue grid and look-ahead rule

For each window and each Monday M (00:00 UTC), define p(t) as the close of the bar opened at t − 1h. An issue is **eligible** only if all of the following hold, inside the same window:

1. **Source week.** All 168 bars of the completed ISO week (opens M − 168h … M − 1h) are present for BTC and ETH, plus the bar giving p(M − 7d). This mirrors production's 168/168 rule.
2. **Trailing context.** p(M − 28d) is present, and at least 605 of the 672 consecutive 1h log returns over (M − 28d, M] are computable.
3. **Clock.** `generated_unix = M + 37,861 s` (Monday 10:31:01Z, the observed W50 freeze clock), so `origin = M + 11h` via the imported `build_strategic_target_clock`.

For each horizon d, the (issue, d) pair is scored only if p(T_d), at T_d = origin + d·86400, is present in the same window. Otherwise it is counted as `TARGET_MISSING`.

**Information set:** every forecast, the v2 path and all baselines, uses only p(t) for t ≤ M. That is strictly before the issue time, M + 10:31. This is enforced in code and tested: changing any bar after M must leave every forecast byte-identical.

**Adapter (the only deviation from production input).** The data has hourly closes only:

| Field | Production (`range_summary`) | Adapter |
|---|---|---|
| `open` | first bar's open | p(M − 7d), the prior close |
| `high` | max of the 168 hourly highs | max of {p(M − 7d)} ∪ the 168 closes |
| `low` | min of the 168 hourly lows | min of the same set |
| `close` | last close | p(M) |

Known bias: the proxy range is narrower than production's high/low range, so v2 bands are narrower than issued bands and coverage is likely understated. This is reported as a limitation and is not corrected.

ETH/BTC is the two-leg ratio p_ETH/p_BTC everywhere: for inputs to baselines, and for the realized outcome. This matches the issuer and the #722 settlement rule ("never directly"). The direct `ethbtc` column is not read.

## 4. Models (identical clock and information set)

The horizon index is d for all models. All of them use the same reference, ref = p(M).

| id | point at d | direction | band |
|---|---|---|---|
| `V2` | `base_d` | `_direction(base_d, ref)` (SIDEWAYS = abstain) | [`bear_d`, `bull_d`] |
| `NC` no-change | ref | none (coin, 0.5) | none |
| `DRIFT` trailing drift | ref·exp(r28·d/28), r28 = ln(p(M)/p(M−28d)) | sign(r28) | none |
| `MOM` 1-week momentum | ref·exp(r1w·d/7), r1w = ln(p(M)/p(M−7d)) | sign(r1w); equals v2's own `prior_week_momentum_direction` | none |
| `VOL50`, `VOL80` trailing-vol band | ref | none | ref·exp(±z·σ_h·√(24d)), σ_h = sample sd of the trailing 1h log returns; z50 = 0.674490, z80 = 1.281552 |
| `EQW` equal-width diagnostic | ref | none | ref·exp(±w_d), w_d = (ln bull_d − ln bear_d)/2 from V2 (isolates V2's centering) |

For ETH/BTC, the baselines are computed on the ratio series.

## 5. Metrics (per asset × horizon cell, over eligible issues)

- **Direction.** Realized direction = sign(ln(y/ref)); ties are excluded. Hit rate = hits / scored directions. It is compared with 0.5, and with `MOM` and `DRIFT` via paired per-issue hit differences on issues where both models give a direction.
- **Point.** Absolute percentage error |F/y − 1|·100, the production definition (`model_abs_pct_error`). Report MAE per model, the paired difference D = |e_V2| − |e_NC| (also against `DRIFT` and `MOM`), and the skill score 1 − MAE_V2/MAE_NC.
- **Band.**
  - Coverage = share of issues with lo ≤ y ≤ hi.
  - Mean relative width = mean of (hi − lo)/ref·100.
  - Interval score on a %-of-ref scale, IS_α = (u − l) + (2/α)(l − y)⁺ + (2/α)(y − u)⁺, for α = 0.5 and α = 0.2. V2 is scored as if it were a 50% interval against `VOL50`, and as if it were an 80% interval against `VOL80`. Paired IS differences are reported, and V2 is also compared with `EQW` on coverage and IS.
  - V2 has no declared nominal level: its semantics are `TERMINAL_SENSITIVITY_NOT_CALIBRATED_INTERVAL_OR_INTRAPERIOD_EXTREMA`. Its coverage is therefore reported empirically and tested for consistency with 0.5 and 0.8.

## 6. Sampling, effective N and intervals

Targets 14–30 days ahead overlap across weekly issues, so the overlapping sample is not independent.

- **N_eff(cell).** Greedy non-overlapping selection, per window, in time order. Select the first eligible scored issue; then select the next issue whose M ≥ the previously selected T_d. N_eff is the summed count, and the design effect is n_all / N_eff. For a fully contiguous run of n weekly issues, this gives N_eff = ⌈n / k⌉ with k = ⌈(d + 11/24)/7⌉, which is 3, 4, 5 and 5 weeks for d = 14, 21, 28 and 30. That identity is tested.
- **Primary estimates.** Point estimates use all overlapping eligible issues.
- **Intervals.**
  - Proportions: Wilson intervals with n replaced by N_eff.
  - Paired means: Student-t intervals with sd/√N_eff and N_eff − 1 degrees of freedom.
  - This conservative design-effect correction is applied to every interval.
- **Cross-check.** The greedy non-overlapping subsample alone is reported with its own unadjusted intervals.
- **Multiplicity.** There are 12 cells per test family. A "skill detected" verdict needs the Bonferroni-adjusted two-sided interval at 1 − 0.05/12. Unadjusted 95% intervals are shown alongside.
- **Regimes.** The only stratification is `research_window_id`. It is a **retrospective era label**, chosen after the fact, not a forecast input, and it is never used as a prospective claim.

## 7. Verdicts and kill criteria (fixed now)

Per cell:

- `INSUFFICIENT_EVIDENCE` if N_eff < 10. No skill verdict is issued for such a cell.
- `DIRECTIONAL_SKILL_VS_COIN` if the adjusted Wilson lower bound of the V2 hit rate is > 0.5.
- `DIRECTIONAL_SKILL_VS_BASELINE[m]` if the adjusted t lower bound of the paired hit difference (V2 − m) is > 0, for m ∈ {MOM, DRIFT}.
- `POINT_SKILL_VS_NC` if the adjusted t upper bound of the paired error difference D is < 0.
- `POINT_HARM_VS_NC` if the adjusted t lower bound of D is > 0.
- Band:
  - `BAND_CONSISTENT_WITH_50` / `BAND_CONSISTENT_WITH_80` if the 95% Wilson interval of coverage (N_eff-adjusted) contains 0.5 / 0.8;
  - `BAND_BEATS_VOL50` / `BAND_BEATS_VOL80` if the adjusted upper bound of the paired IS difference is < 0;
  - `BAND_LOSES_TO_...` if the adjusted lower bound is > 0.
- `ERA_UNSTABLE` is attached to any skill verdict whose point effect has opposite signs in the two eras.

Global:

- **K1, the no-skill kill.** If no cell is `DIRECTIONAL_SKILL_VS_COIN` and no cell is `POINT_SKILL_VS_NC`, the headline is `NO_SKILL_DETECTED_AT_THIS_POWER`. The v2 path then stays labelled `EXPERIMENTAL`/reference only, and no product text may describe it as a forecast with skill.
- **K2, harm.** Any `POINT_HARM_VS_NC` cell is reported in the headline.
- **K3, band.** If V2 coverage is inconsistent with both 0.5 and 0.8 in a majority of cells, the headline states `BAND_NOT_INTERPRETABLE_AS_A_NOMINAL_INTERVAL`. If V2 loses to VOL50 or VOL80 on IS in a majority of cells, it states `BAND_DOMINATED_BY_TRAILING_VOL`.
- Any positive verdict is `FORWARD_TEST` at most and needs prospective confirmation on post-registration, governed data. Nothing here is an edge claim, and none is entered in the edge ledger.

## 8. Reproducibility

- The script is `06_RESEARCH_LAB/oracle_v2_walkforward_v1/walkforward_v1.py`. It is stdlib only, deterministic, and makes no network calls; tests use a socket tripwire.
- It writes `RESULTS.json` (canonical, sorted keys, no wall-clock time), and a test requires a re-run to be byte-identical.
- `RESULTS.md` reports every cell, including null results, with N_eff and intervals.

## 9. Limitations known in advance

- About 2.9 years of data in two bull-heavy eras. 2022–2024 (the bear market and the ETF launch) is absent.
- N_eff is roughly 20–45 per cell, so power is low. Hit-rate intervals will be about ±0.15–0.2.
- The close-only range proxy is a source of bias (§3).
- The three assets are strongly correlated, and the horizons are nested, so the 12 cells are not independent tests.
