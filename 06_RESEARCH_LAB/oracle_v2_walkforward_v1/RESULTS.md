# ORACLE Mission C, slice 1: results of the strategic v2 path walk-forward

- artifact_id: `ORACLE-C1-V2-WALKFORWARD-RESULTS-v1`
- created_at_utc: 2026-12-08
- author_agent: Claude (implementer). **Independent non-Claude review required.**
- artifact_type: research result (`REPRODUCED` on the admitted data). The maximum classification of any finding is `FORWARD_TEST`.
- pre-registration: `PREREGISTRATION.md`, committed and pushed first as `b1a6b2adb71e5492047839db5c12bc8c6aa4f64d`, before any forecast or metric existed. Every rule below is applied as registered; nothing was changed after the results were seen.
- base: `main` `67e0644689934f9035dfcd594e89ddb05e9baa5d`. The issuer `scripts/cycle_navigator/weekly_offline_issuer.py` was imported read-only and not modified.
- exact numbers: `RESULTS.json`, written by `walkforward_v1.py`. Tests require a re-run to be byte-identical.
- authority: research only. There is no producer change, activation, settlement, outcome row, public forecast, product claim or promotion. No external repository other than this research branch was written to.

## Headline

**`NO_SKILL_DETECTED_AT_THIS_POWER`** (kill criterion K1 fires). No harm verdict (K2) and no global band verdict (K3).

1. **Point forecast.** The v2 base path behaves like a slightly damped no-change forecast. Its terminal MAE is numerically worse than no-change in all 12 cells, by 0.01 to 0.80 percentage points (skill score −0.1% to −4.3%). No difference is significant, even unadjusted.
2. **Direction.** The v2 direction (toward the prior week's high/low midpoint) hits 40–52%. Every interval contains 50%. It is never better than 1-week momentum or 28-day drift: it is nominally worse in 22 of 24 comparisons and tied in 2. None of those differences is significant.
3. **Bands.**
   - For BTC and ETH, the v2 band covers 46–53% of terminal closes. Read as a 50% interval, that is the same coverage, width and interval score as a trailing-volatility 50% band. Read as an 80% interval it is far too narrow: in all 8 BTC/ETH cells the coverage interval excludes 0.8.
   - For ETH/BTC, `_cross` stacks the two legs' widths (bull = ETH bull / BTC bear). The band is 40–59% of price wide, about 3× the trailing-vol 50% band, and covers 84–90%. It loses to the trailing-vol 50% band on interval score in 3 of 4 cells after adjustment.
   - The same v2 band therefore corresponds to about a 50% interval for the legs and about an 85% interval for the ratio. That is consistent with its own label, `TERMINAL_SENSITIVITY_NOT_CALIBRATED_INTERVAL`, and it must not be presented as a probability interval.
4. **Centering adds nothing.** A band of the same width centered on no-change (`EQW`) has coverage within ±0.035 of v2 in every cell. V2's IS₀.₅ is nominally worse than EQW's in all 12 cells, and no difference is significant.

## Data and firewall decision (as pre-registered)

**Admitted.** Only `06_RESEARCH_LAB/historical_altseason_pullback_v1/artifacts/hourly_features.csv.gz`, sha256 `f3adc571…89bd8`, git blob `9df69fa3…`. The columns read are `timestamp_ms`, `research_window_id`, `btc_usdt` and `eth_usdt`.

- This is the Round 1/2 closed Binance 1h price tape, covering 2020-09 → 2021-12 and 2025-01 → 2026-07.
- `CROSS_REPO_DATA_BOUNDARY.md` §Round 3 and `AGENTS.md` line 48 say: Round 3 = the SC01/SC03/SC14/SC06 provider values in `Donh91/secrets`, collected prospectively from 2026-08-23, with hypothesis testing and outcome scoring OFF. They also say Round 1/2 = `CLOSED_EVIDENCE`.
- `ROUND3_V2_EPISODE_AND_CONTROL_CONTRACT_v1` calls this file `CLOSED_PRICE_TAPE`.
- Every admitted bar closes on or before 2026-07-31T24:00Z.
- No Round 3 value, label, episode catalog or pair set was read.
- The study scores one pre-registered method on 12 exact cells. That is the condition `ROUND2_TERMINAL_RESEARCH_DECISION.md` sets for further use of this tape.

**Excluded in full.**

- Every 2026-08+ capture (`03_DAILY_CAPTURE_LOGS/**`, weekly packs, CN ledgers, `exact_targets_v2`). It overlaps the Round 3 prospective period, and its Round 3 status is not established.
- All private-plane data.
- 2022–2024, which is not in the repository.

## Sample and effective N

There were 151 Mondays. Nine were excluded for an incomplete source week (a documented gap inside the 168 h) and six for incomplete 28-day trailing context (the first weeks of each window). That leaves 136 eligible issues.

The k column is weeks per independent issue, from ⌈(d + 11/24)/7⌉.

| horizon | scored issues | target missing | N_eff (greedy non-overlap) | ALTSEASON / MODERN N_eff | k | design effect |
|---|---|---|---|---|---|---|
| 14d | 132 | 4 | **46** | 20 / 26 | 3 | 2.87 |
| 21d | 130 | 6 | **34** | 15 / 19 | 4 | 3.82 |
| 28d | 128 | 8 | **27** | 12 / 15 | 5 | 4.74 |
| 30d | 128 | 8 | **27** | 12 / 15 | 5 | 4.74 |

All three assets share these counts. Point estimates use every scored issue. Every interval uses N_eff: Wilson intervals for proportions, and Student-t intervals with N_eff − 1 degrees of freedom for paired means. "adj" means Bonferroni over the 12-cell family (two-sided level 1 − 0.05/12).

## Direction (hit rate; ties excluded; SIDEWAYS = abstain)

| cell | n | N_eff | V2 hit [95%] | V2 [adj] | MOM | DRIFT | V2−MOM [95%] | V2−DRIFT [95%] |
|---|---|---|---|---|---|---|---|---|
| BTC 14d | 132 | 46 | 0.485 [0.347, 0.625] | [0.293, 0.682] | 0.538 | 0.598 | −0.053 [−0.323, 0.217] | −0.114 [−0.356, 0.129] |
| BTC 21d | 130 | 34 | 0.500 [0.341, 0.659] | [0.279, 0.721] | 0.508 | 0.538 | −0.008 [−0.325, 0.310] | −0.038 [−0.328, 0.251] |
| BTC 28d | 128 | 27 | 0.398 [0.238, 0.584] | [0.185, 0.660] | 0.594 | 0.578 | −0.195 [−0.547, 0.156] | −0.180 [−0.499, 0.140] |
| BTC 30d | 128 | 27 | 0.430 [0.264, 0.613] | [0.206, 0.686] | 0.562 | 0.547 | −0.133 [−0.489, 0.223] | −0.117 [−0.441, 0.207] |
| ETH 14d | 132 | 46 | 0.470 [0.333, 0.611] | [0.280, 0.669] | 0.485 | 0.591 | −0.015 [−0.287, 0.257] | −0.121 [−0.370, 0.128] |
| ETH 21d | 130 | 34 | 0.477 [0.320, 0.638] | [0.261, 0.702] | 0.554 | 0.569 | −0.077 [−0.395, 0.241] | −0.092 [−0.385, 0.201] |
| ETH 28d | 128 | 27 | 0.453 [0.283, 0.635] | [0.223, 0.705] | 0.531 | 0.578 | −0.078 [−0.438, 0.282] | −0.125 [−0.454, 0.204] |
| ETH 30d | 128 | 27 | 0.453 [0.283, 0.635] | [0.223, 0.705] | 0.562 | 0.578 | −0.109 [−0.468, 0.249] | −0.125 [−0.454, 0.204] |
| ETH/BTC 14d | 132 | 46 | 0.500 [0.361, 0.639] | [0.305, 0.695] | 0.591 | 0.523 | −0.091 [−0.362, 0.180] | −0.023 [−0.262, 0.216] |
| ETH/BTC 21d | 130 | 34 | 0.523 [0.362, 0.680] | [0.298, 0.739] | 0.554 | 0.523 | −0.031 [−0.350, 0.288] | 0.000 [−0.282, 0.282] |
| ETH/BTC 28d | 128 | 27 | 0.477 [0.303, 0.656] | [0.241, 0.723] | 0.586 | 0.477 | −0.109 [−0.468, 0.249] | 0.000 [−0.318, 0.318] |
| ETH/BTC 30d | 128 | 27 | 0.484 [0.310, 0.663] | [0.247, 0.729] | 0.594 | 0.500 | −0.109 [−0.468, 0.249] | −0.016 [−0.333, 0.302] |

No cell reaches `DIRECTIONAL_SKILL_VS_COIN` or `DIRECTIONAL_SKILL_VS_BASELINE`. The baselines' own hit rates (0.48–0.60) are not significant either. These are bull-heavy eras, so "UP" baselines collect drift.

## Terminal level (absolute % error, `|F/y − 1|·100`, the production `model_abs_pct_error`)

| cell | MAE V2 | MAE NC | MAE DRIFT | MAE MOM | skill vs NC | V2−NC [95%] | V2−NC [adj] |
|---|---|---|---|---|---|---|---|
| BTC 14d | 9.29 | 9.26 | 11.01 | 14.06 | −0.004 | +0.04 [−0.55, 0.63] | [−0.84, 0.92] |
| BTC 21d | 11.60 | 11.60 | 15.65 | 21.48 | −0.001 | +0.01 [−0.87, 0.89] | [−1.33, 1.34] |
| BTC 28d | 14.47 | 13.88 | 19.74 | 26.93 | −0.043 | +0.59 [−0.59, 1.77] | [−1.21, 2.39] |
| BTC 30d | 15.26 | 14.67 | 21.09 | 29.03 | −0.041 | +0.59 [−0.58, 1.77] | [−1.20, 2.39] |
| ETH 14d | 13.06 | 12.80 | 14.88 | 21.32 | −0.021 | +0.27 [−0.57, 1.11] | [−0.99, 1.53] |
| ETH 21d | 16.17 | 15.71 | 20.72 | 32.11 | −0.029 | +0.46 [−0.82, 1.74] | [−1.48, 2.39] |
| ETH 28d | 19.97 | 19.19 | 26.95 | 42.20 | −0.041 | +0.78 [−0.92, 2.48] | [−1.82, 3.38] |
| ETH 30d | 20.83 | 20.03 | 28.90 | 44.94 | −0.040 | +0.80 [−0.96, 2.56] | [−1.89, 3.49] |
| ETH/BTC 14d | 7.68 | 7.52 | 9.77 | 13.47 | −0.021 | +0.16 [−0.35, 0.67] | [−0.60, 0.92] |
| ETH/BTC 21d | 9.81 | 9.61 | 13.66 | 19.38 | −0.020 | +0.19 [−0.64, 1.03] | [−1.07, 1.46] |
| ETH/BTC 28d | 12.10 | 11.76 | 17.91 | 25.73 | −0.028 | +0.33 [−0.83, 1.50] | [−1.45, 2.12] |
| ETH/BTC 30d | 12.88 | 12.41 | 19.23 | 27.18 | −0.038 | +0.47 [−0.75, 1.69] | [−1.39, 2.34] |

- No cell reaches `POINT_SKILL_VS_NC` or `POINT_HARM_VS_NC`.
- The 12 cells all lean the same way, but they are not 12 independent tests: the three assets are strongly correlated and the horizons are nested.
- No-change is clearly the strongest point baseline. Drift and momentum extrapolation are much worse.

## Bands (coverage of the terminal close; width as % of reference; interval score IS on a %-of-reference scale)

| cell | V2 coverage [95%] | V2 width | VOL50 cov / width | VOL80 cov / width | EQW cov | IS₀.₅ V2−VOL50 [adj] | IS₀.₂ V2−VOL80 [adj] |
|---|---|---|---|---|---|---|---|
| BTC 14d | 0.515 [0.375, 0.653] | 16.3 | 0.492 / 15.4 | 0.758 / 29.3 | 0.492 | +0.85 [−2.25, 3.96] | +11.3 [−4.9, 27.6] |
| BTC 21d | 0.531 [0.369, 0.687] | 20.0 | 0.554 / 18.8 | 0.715 / 36.0 | 0.546 | +1.55 [−3.04, 6.15] | +15.3 [−9.1, 39.8] |
| BTC 28d | 0.492 [0.317, 0.670] | 23.0 | 0.469 / 21.8 | 0.711 / 41.7 | 0.484 | +1.29 [−4.92, 7.51] | +20.3 [−12.1, 52.6] |
| BTC 30d | 0.492 [0.317, 0.670] | 23.8 | 0.453 / 22.5 | 0.711 / 43.2 | 0.484 | +1.59 [−4.89, 8.07] | +23.0 [−12.5, 58.4] |
| ETH 14d | 0.492 [0.354, 0.632] | 22.9 | 0.500 / 21.4 | 0.788 / 41.0 | 0.515 | +2.59 [−1.78, 6.96] | +15.6 [−5.1, 36.2] |
| ETH 21d | 0.485 [0.327, 0.645] | 28.2 | 0.492 / 26.3 | 0.746 / 50.6 | 0.508 | +4.31 [−3.08, 11.70] | +22.4 [−9.2, 53.9] |
| ETH 28d | 0.477 [0.303, 0.656] | 32.6 | 0.445 / 30.5 | 0.742 / 58.9 | 0.484 | +4.06 [−6.16, 14.28] | +31.7 [−14.5, 77.9] |
| ETH 30d | 0.461 [0.290, 0.642] | 33.8 | 0.445 / 31.6 | 0.727 / 61.0 | 0.430 | +4.48 [−6.28, 15.23] | +34.7 [−14.1, 83.6] |
| ETH/BTC 14d | 0.902 [0.782, 0.959] | 39.6 | 0.462 / 12.1 | 0.826 / 23.1 | 0.902 | **+17.1 [6.97, 27.3]** | +9.5 [−3.8, 22.8] |
| ETH/BTC 21d | 0.869 [0.718, 0.946] | 49.1 | 0.462 / 14.9 | 0.785 / 28.5 | 0.885 | **+21.2 [4.76, 37.6]** | +12.4 [−7.7, 32.4] |
| ETH/BTC 28d | 0.836 [0.657, 0.931] | 56.8 | 0.430 / 17.3 | 0.742 / 33.1 | 0.836 | **+23.1 [0.22, 45.9]** | +11.9 [−17.2, 41.0] |
| ETH/BTC 30d | 0.836 [0.657, 0.931] | 59.0 | 0.445 / 18.0 | 0.742 / 34.3 | 0.828 | +22.3 [−2.11, 46.7] | +10.4 [−21.5, 42.2] |

**Verdicts.**

| verdict | cells |
|---|---|
| `BAND_CONSISTENT_WITH_50` | all 8 BTC/ETH cells |
| `BAND_CONSISTENT_WITH_80` | all 4 ETH/BTC cells |
| `BAND_LOSES_TO_VOL50` | ETH/BTC 14d, 21d and 28d |
| `BAND_BEATS_*` | none |

The trailing-vol 80% band itself under-covers, at 0.71–0.83. That is consistent with fat tails and volatility clustering; it is a property of the baseline, not of v2.

## Retrospective era breakdown (`RETROSPECTIVE_ERA_LABEL_NOT_A_FORECAST_INPUT`)

The era labels were assigned after the fact. They are reported for robustness only and support no prospective claim.

| era | V2 hit range | V2−NC MAE range | V2 coverage, BTC/ETH | V2 coverage, ETH/BTC |
|---|---|---|---|---|
| ALTSEASON_2020_2021 (N_eff 12–20) | 0.35–0.58 | −0.28 to +1.18 pp | 0.41–0.45 | 0.85–0.93 |
| MODERN_ANALOGUE_2025_2026 (N_eff 15–26) | 0.42–0.54 | −0.06 to +0.65 pp | 0.47–0.60 | 0.81–0.88 |

BTC and ETH direction is weakest in the 2020–21 trend: hit rates of 0.35–0.47. Mean reversion toward the weekly midpoint fights a strong trend. Every per-era cell is underpowered.

## Non-overlapping cross-check

On the greedy non-overlapping subsample alone (n = N_eff, unadjusted intervals), no cell's V2 hit-rate interval excludes 0.5, and no V2−NC error interval excludes 0.

- The closest case is ETH/BTC 14d: +0.55 pp [−0.004, 1.10], so it is nominally worse.
- BTC/ETH coverage stays at 0.41–0.53, and ETH/BTC at 0.81–0.94.
- The overlapping-sample conclusions therefore do not depend on the design-effect correction.

## Power and what this does not show

- **Interval widths.** At N_eff = 27, the 95% hit-rate interval is about ±0.18 wide, and the Bonferroni interval about ±0.24. "No skill detected" means that hit rates above about 0.68 (28–30d) or 0.64 (14d), and MAE gains above about 1 pp, are unlikely. It does **not** prove there is no small effect.
- **Positive control.** A mean-reverting fixture with a 3-day half-life (in the tests) does produce `DIRECTIONAL_SKILL_VS_COIN` and a lower V2 MAE in every cell. Even so, its point gains did not clear the adjusted bar at N_eff 36–60. Point-skill detection at this sample size needs large effects.
- **Adapter bias.** The data has hourly closes only. The production week range uses hourly highs and lows, which are wider than the close-only proxy, so issued bands are somewhat wider than these. Coverage figures are therefore likely slightly understated, and the ETH/BTC over-width is likely slightly understated too. The base path's center also shifts slightly. The direction of this bias is `STRONGLY_SUPPORTED`; its size is `OPEN`.
- **Missing regimes.** There is no 2022–2024 bear market or ETF-launch period. Both eras are bull-heavy.

## Fidelity and look-ahead evidence

- **Fidelity.** `_asset_path`, `_cross`, `_direction`, `build_strategic_target_clock` and `STRATEGIC_TARGET_DAYS` are imported from the issuer. The only new code is the close-only OHLC adapter.
  - `test_identical_to_issuer_finalize_strategic_on_fixture` builds a `WEEKLY_RAW_CALIBRATION_PACK_v3` capture and an `OriginalSpotPriceProof` from the adapter output. It then runs the real `finalize_strategic` and requires exact float equality for every path point (day, base, bull, bear) of BTC, ETH and ETH/BTC, for the target clock, for each horizon's base, bull, bear and direction, and for `flat_baseline`.
- **Look-ahead.**
  - Forecasts read prices only through a `Known` view, which raises `LookaheadError` past the cutoff M (Monday 00:00Z). Issue time is M + 10:31:01, and targets are M + 11h + d days.
  - Tests check four things:
    - mutating or deleting every bar after M leaves the whole forecast identical;
    - a bar before M does change it;
    - the view refuses a read past M;
    - every target is strictly after issue time.

## Recommendations (PROPOSAL; no change made here)

1. Keep `strategic_forward_path_v2` `EXPERIMENTAL`/reference only. No product surface should present its base as a forecast with skill, or its band as a probability interval. On this evidence, the base is no better than "unchanged from last week's close".
2. If a band is ever shown, a trailing-volatility band with a stated nominal level is at least as good for BTC/ETH, and clearly better for ETH/BTC. The `_cross` construction stacks both legs' widths: the ETH/BTC v2 width is roughly the BTC width plus the ETH width (39.6 ≈ 16.3 + 22.9 at 14d), about 3× a ratio-series trailing-vol 50% band. Any change belongs to the issuer owner (#1516 writer). It is not made here.
3. Prospective scoring of real v2 issues (once activated by the owner gate) should reuse this harness unchanged, as `FORWARD_TEST`. Historical power is too low to settle small effects.
4. Mission B: a reproducible 2017→2026 daily or hourly backfill, covering 2022–2024 especially, would roughly double N_eff. It goes through the existing owner, with no paid acquisition.

## Smallest safe delta, cost and kill

- **Delta.** This PR adds only new files: the pre-registration, a script, results and one test module. It changes no producer, workflow, data file or pin.
- **Cost.** The script uses stdlib only and runs in about 3.5 s. The tests take about 7 s.
- **Kill.** K1 fired. The pre-registered consequence is that v2 stays labelled `EXPERIMENTAL`/reference, with no skill wording.

## Reproduction binding (added 2026-12-08; metrics unchanged)

- The official reproduction, `run()` (used by `--check` and by the default write of `RESULTS.json`), refuses to start, with exit code 2 and a `REFUSED:` message, unless both inputs are the pre-registered ones:
  - the tape `06_RESEARCH_LAB/historical_altseason_pullback_v1/artifacts/hourly_features.csv.gz` at exactly that path, sha256 `f3adc5716343c3a6e7dca812f4ca2d607abb5dd37495a7fa268ab41e5e889bd8`, blob `9df69fa3a5675c46d529a277ecd5a7a73693b1e2` (`PREREGISTRATION.md` §2);
  - the issuer `scripts/cycle_navigator/weekly_offline_issuer.py`, blob `79e65245975d22496d637edc4b57e6722907d759` (`PREREGISTRATION.md` §1). The v2 logic is imported from it, not replicated, and a test checks that the imported module is that file.
- The check runs before any computation, so a refused run produces no output. `RESULTS.json` `meta.reproduction_binding` records both hashes. Every other key of `RESULTS.json`, including all of `meta` that existed before, is byte-identical to the original run.
- Synthetic price paths are in `tests/oracle/fixtures/SYNTHETIC_oracle_price_paths.py` (`SYNTHETIC = True`, header `"synthetic": true`). They reach only `evaluate()`. A test proves that neither a fixture file nor a byte-identical copy of the tape at another path can produce official results.

## TAPE_CLOSED_FOR_ORACLE_TUNING

- **Date:** 2026-12-08.
- **Scope:** ORACLE band and centre tuning on the tape above.
- **Prior uses:**
  - #2477 (this study, pre-registered before any result);
  - #2481 (challenger v2.1, chosen after this study's results were seen).
- **Reason:** two looks have been taken. A third band or centre variant chosen on the same tape would be fitted to noise that has already been seen. Any new variant goes to prospective scoring on post-registration data, or to a fresh tape such as the Mission B backfill.
- **Enforcement:** `tests/oracle/test_oracle_v2_walkforward_v1.py::TapeClosureTests` fails if any new `06_RESEARCH_LAB/oracle_*` pre-registration cites this tape's sha256 or blob without a `NOT_TUNING` declaration.
- **Not covered:** COMPASS E1a asks a different question. It is a separately declared third use of the tape and is not ORACLE tuning.
