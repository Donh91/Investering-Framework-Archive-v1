# ORACLE challenger v2.1: results (no-change centre with an empirical-quantile band)

- artifact_id: `ORACLE-C1-CHALLENGER-V21-RESULTS-v1`
- created_at_utc: 2026-12-08
- author_agent: Claude (implementer). **Independent non-Claude review required.**
- artifact_type: research result (`REPRODUCED` on the admitted data). The maximum classification of any finding is `FORWARD_TEST`.
- pre-registration: `PREREGISTRATION.md`, committed and pushed first as `f363dd3b9ac7ccc10474680c871053bfec1253c2`, before any challenger forecast, band or metric existed. Every rule is applied as registered. Nothing was changed after the results were seen.
- base: stacked on PR #2477 (`claude/oracle-v2-walkforward-20261208` at `e60fe55b5407b5d6544c90684dd8c5643bfe884c`).
  - The #2477 harness is imported, not copied: data loading, the issue schedule, the `Known` look-ahead view, `score_row`, Wilson and t intervals, and `greedy_nonoverlap`.
  - The harness file was unchanged at the original run (sha256 `d778aa1a…a8019`, kept in `RESULTS.json` as `meta.reproduction_binding.harness_sha256_original_run`). It later gained only the reproduction-binding gate from #2477, which changes no metric (see "Reproduction binding" below).
- exact numbers: `RESULTS.json`, written by `challenger_v21.py`. Running `--check` and the tests requires a byte-identical re-run.
- authority: research only. There is no producer change, activation, settlement, outcome row, public forecast, product claim or promotion. No external repository other than this research branch was written to.
- **data reuse:** this is the second use of the admitted tape, after #2477. The challenger was chosen after #2477's results were seen. Any positive result would therefore be at most `FORWARD_TEST` and would need prospective confirmation.

## Headline

**`KC1:EMPIRICAL_BAND_NOT_CALIBRATED`, `KC2:NO_GAIN_OVER_EXISTING_BANDS`, `KC4:HARM:BTC|30:LOSES_TO_VOL_80`.** KC3 (abstention) did not fire. There is no positive outcome.

- **H1, calibration: `REJECTED`.**
  - 19 of 24 (cell, level) checks are `CALIBRATED`.
  - ETH/BTC over-covers at the nominal 50% level in all 4 horizons (coverage 0.74–0.77). At 14d the Bonferroni interval (1 − 0.05/24) also excludes 0.5 (`MISCALIBRATED_ADJ_50`), which is the registered rejection trigger.
  - ETH/BTC 30d also over-covers at 80% (0.989).
  - The BTC and ETH bands are not detectably miscalibrated in any cell. However, all 8 of their 50% coverages lie above 0.5 (0.56–0.69), and 7 of their 8 80% coverages lie above 0.8 (0.80–0.90). The band is systematically too wide; at this power it is not significant per cell.
- **H2, interval score against v2: `NOT_SUPPORTED`.**
  - At 50%, the challenger beats v2 only in ETH/BTC 14d and 21d (`BEATS_V2_50`, adjusted). Those are the two cells where v2's ETH/BTC band is far too wide. This is 2 of 12 cells, not a majority.
  - At 80%: 0 of 12.
  - It never loses to v2 after adjustment.
- **Secondary, against the trailing-vol band.** The challenger beats VOL50 or VOL80 in no cell. It loses to VOL80 in BTC 30d (+24.3 IS points, adjusted [8.4, 40.2]). Its mean IS is nominally worse than the trailing-vol band in all 24 (cell, level) comparisons (+2.1 to +24.3).
- **Abstention:**
  - pooled rate 0.199 (309 of 1,554 cell-issues);
  - by horizon: 14d 0.106, 21d 0.185, 28d 0.242, 30d 0.266;
  - all abstentions fall in the ALTSEASON window (25–63% of its issues); MODERN issues never abstain;
  - no cell exceeds 0.5.

**Pre-registered consequence.** The empirical-quantile band is not proposed as a nominal interval (KC1), and the challenger goes no further than this research note (KC2). On this tape, the #2477 trailing-volatility band stays the best or tied band on interval score.

## Sample, abstention and effective N

The 136 eligible Monday issues are those of #2477, read through the imported `build_issues`. The challenger issues on an (issue, horizon) only when at least N_MIN = 10 completed epoch-grid k-day windows are known at the cutoff M. N_eff is the greedy non-overlapping count over the issued, target-present rows.

| horizon | target present | abstained | issued | N_eff (challenger) | ALTSEASON / MODERN N_eff | N_eff full sample (#2477) | history windows min / median / max |
|---|---|---|---|---|---|---|---|
| 14d | 132 | 14 | 118 | **41** | 15 / 26 | 46 | 10 / 44 / 73 |
| 21d | 130 | 24 | 106 | **28** | 9 / 19 | 34 | 10 / 30 / 47 |
| 28d | 128 | 31 | 97 | **20** | 5 / 15 | 27 | 10 / 23 / 35 |
| 30d | 128 | 34 | 94 | **20** | 5 / 15 | 27 | 10 / 23 / 33 |

- Abstention is the same for all three assets. This is asserted in code.
- Every cell has N_eff ≥ 10, so all 12 are scorable.
- Abstentions are excluded from coverage and IS. Every comparison below is paired on the same issued subset, so V2 and VOL figures here differ slightly from the full-sample figures in #2477.

## Coverage (terminal close inside the band; 95% Wilson interval with N_eff)

| cell | n | N_eff | abstention | CH50 coverage [95%] | CH80 coverage [95%] | V2 coverage | VOL50 / VOL80 coverage | H1 verdicts |
|---|---|---|---|---|---|---|---|---|
| BTC 14d | 118 | 41 | 0.106 | 0.593 [0.441, 0.729] | 0.864 [0.728, 0.938] | 0.534 | 0.517 / 0.797 | CALIBRATED_50, CALIBRATED_80 |
| BTC 21d | 106 | 28 | 0.185 | 0.604 [0.421, 0.762] | 0.840 [0.665, 0.933] | 0.557 | 0.585 / 0.755 | CALIBRATED_50, CALIBRATED_80 |
| BTC 28d | 97 | 20 | 0.242 | 0.670 [0.452, 0.833] | 0.897 [0.695, 0.971] | 0.515 | 0.505 / 0.753 | CALIBRATED_50, CALIBRATED_80 |
| BTC 30d | 94 | 20 | 0.266 | 0.691 [0.473, 0.849] | 0.872 [0.666, 0.959] | 0.500 | 0.468 / 0.745 | CALIBRATED_50, CALIBRATED_80 |
| ETH 14d | 118 | 41 | 0.106 | 0.602 [0.449, 0.737] | 0.839 [0.699, 0.921] | 0.508 | 0.508 / 0.797 | CALIBRATED_50, CALIBRATED_80 |
| ETH 21d | 106 | 28 | 0.185 | 0.594 [0.412, 0.754] | 0.811 [0.633, 0.915] | 0.519 | 0.528 / 0.774 | CALIBRATED_50, CALIBRATED_80 |
| ETH 28d | 97 | 20 | 0.242 | 0.598 [0.385, 0.780] | 0.866 [0.658, 0.956] | 0.515 | 0.474 / 0.763 | CALIBRATED_50, CALIBRATED_80 |
| ETH 30d | 94 | 20 | 0.266 | 0.564 [0.354, 0.753] | 0.798 [0.582, 0.918] | 0.500 | 0.468 / 0.745 | CALIBRATED_50, CALIBRATED_80 |
| ETH/BTC 14d | 118 | 41 | 0.106 | 0.746 [0.596, 0.854] | 0.890 [0.759, 0.954] | 0.898 | 0.475 / 0.839 | **OVER_COVERS_50, MISCALIBRATED_ADJ_50**, CALIBRATED_80 |
| ETH/BTC 21d | 106 | 28 | 0.185 | 0.774 [0.592, 0.890] | 0.934 [0.781, 0.983] | 0.877 | 0.500 / 0.821 | **OVER_COVERS_50**, CALIBRATED_80 |
| ETH/BTC 28d | 97 | 20 | 0.242 | 0.742 [0.523, 0.883] | 0.948 [0.762, 0.991] | 0.856 | 0.464 / 0.753 | **OVER_COVERS_50**, CALIBRATED_80 |
| ETH/BTC 30d | 94 | 20 | 0.266 | 0.745 [0.526, 0.885] | 0.989 [0.822, 0.999] | 0.851 | 0.447 / 0.755 | **OVER_COVERS_50, OVER_COVERS_80** |

Bonferroni (1 − 0.05/24) coverage intervals are in `RESULTS.json` (`coverage_ci_adj24`). Only ETH/BTC 14d at 50% excludes the nominal level: [0.505, 0.894].

## Width and interval score (% of reference; paired differences with the Bonferroni 1 − 0.05/12 t interval)

IS₀.₅ scores the 50% bands and IS₀.₂ scores the 80% bands. A negative difference means the challenger is better.

| cell | CH50 / CH80 width | V2 width | VOL50 / VOL80 width | IS₀.₅ CH50 / V2 / VOL50 | IS₀.₂ CH80 / V2 / VOL80 | CH50 − V2 [adj] | CH80 − V2 [adj] | CH50 − VOL50 [adj] | CH80 − VOL80 [adj] |
|---|---|---|---|---|---|---|---|---|---|
| BTC 14d | 17.7 / 39.0 | 15.7 | 15.2 / 29.1 | 30.7 / 28.9 / 28.6 | 49.1 / 48.8 / 39.9 | +1.80 [−4.99, 8.59] | +0.28 [−23.55, 24.11] | +2.10 [−3.85, 8.05] | +9.18 [−4.48, 22.84] |
| BTC 21d | 23.8 / 50.1 | 18.1 | 17.4 / 33.2 | 40.0 / 35.4 / 34.0 | 64.9 / 61.3 / 51.1 | +4.60 [−8.05, 17.24] | +3.65 [−30.81, 38.10] | +5.98 [−5.12, 17.07] | +13.82 [−9.34, 36.97] |
| BTC 28d | 34.5 / 64.8 | 19.1 | 18.9 / 36.1 | 45.2 / 39.5 / 38.6 | 70.4 / 70.0 / 54.8 | +5.68 [−11.78, 23.15] | +0.43 [−50.67, 51.52] | +6.57 [−9.20, 22.34] | +15.66 [−8.72, 40.05] |
| BTC 30d | 35.6 / 71.7 | 19.1 | 18.8 / 35.9 | 46.8 / 40.0 / 38.6 | 78.0 / 71.2 / 53.7 | +6.86 [−12.66, 26.37] | +6.86 [−39.27, 52.99] | +8.17 [−9.72, 26.06] | **+24.29 [8.42, 40.15]** |
| ETH 14d | 25.2 / 51.9 | 22.7 | 21.4 / 41.0 | 43.1 / 43.2 / 40.8 | 66.1 / 74.0 / 60.5 | −0.11 [−9.98, 9.75] | −7.87 [−37.02, 21.27] | +2.23 [−5.83, 10.30] | +5.57 [−9.82, 20.96] |
| ETH 21d | 36.1 / 69.3 | 27.4 | 25.3 / 48.6 | 58.4 / 54.6 / 51.5 | 85.9 / 95.5 / 80.4 | +3.74 [−14.67, 22.15] | −9.60 [−76.33, 57.13] | +6.88 [−8.85, 22.60] | +5.48 [−40.29, 51.26] |
| ETH 28d | 50.3 / 92.3 | 29.0 | 27.6 / 52.9 | 68.2 / 62.7 / 59.8 | 99.4 / 113.2 / 86.6 | +5.50 [−20.19, 31.19] | −13.85 [−99.41, 71.71] | +8.45 [−15.11, 32.01] | +12.79 [−34.62, 60.20] |
| ETH 30d | 46.4 / 82.3 | 29.4 | 27.7 / 53.1 | 67.2 / 65.3 / 61.5 | 97.7 / 119.2 / 88.0 | +1.85 [−23.09, 26.79] | −21.43 [−110.06, 67.20] | +5.65 [−17.32, 28.62] | +9.71 [−41.45, 60.88] |
| ETH/BTC 14d | 19.0 / 37.5 | 38.6 | 12.0 / 22.8 | 28.4 / 42.5 / 25.6 | 45.3 / 48.2 / 39.4 | **−14.11 [−24.14, −4.07]** | −2.92 [−14.20, 8.36] | +2.77 [−0.63, 6.16] | +5.91 [−6.67, 18.48] |
| ETH/BTC 21d | 25.8 / 53.0 | 46.0 | 14.1 / 26.8 | 34.6 / 51.8 / 30.2 | 58.4 / 60.6 / 46.7 | **−17.18 [−32.47, −1.90]** | −2.13 [−24.46, 20.21] | +4.47 [−2.24, 11.18] | +11.78 [−16.60, 40.16] |
| ETH/BTC 28d | 26.8 / 69.2 | 48.9 | 15.3 / 29.2 | 37.6 / 54.0 / 33.4 | 70.2 / 61.7 / 49.2 | −16.45 [−34.33, 1.42] | +8.49 [−21.63, 38.61] | +4.19 [−3.48, 11.86] | +20.98 [−20.44, 62.40] |
| ETH/BTC 30d | 32.4 / 70.4 | 49.1 | 15.5 / 29.6 | 42.2 / 54.7 / 35.8 | 71.9 / 63.0 / 50.8 | −12.45 [−29.40, 4.50] | +8.97 [−21.36, 39.29] | +6.41 [−3.60, 16.43] | +21.15 [−18.01, 60.30] |

**Verdict counts:**

| verdict | count |
|---|---|
| `CALIBRATED_50` | 8 |
| `CALIBRATED_80` | 11 |
| `OVER_COVERS_50` | 4 |
| `OVER_COVERS_80` | 1 |
| `MISCALIBRATED_ADJ_50` | 1 |
| `BEATS_V2_50` | 2 |
| `LOSES_TO_VOL_80` | 1 |

Every other `BEATS_*` and `LOSES_*` count is 0.

## Retrospective era breakdown (`RETROSPECTIVE_ERA_LABEL_NOT_A_FORECAST_INPUT`; descriptive, not tested)

| era | abstention | CH50 coverage, BTC/ETH | CH80 coverage, BTC/ETH | CH50 coverage, ETH/BTC | CH80 coverage, ETH/BTC |
|---|---|---|---|---|---|
| ALTSEASON_2020_2021 (issued N_eff 5–15) | 0.25–0.63 | 0.32–0.70 | 0.76–1.00 | 0.71–1.00 | 0.88–1.00 |
| MODERN_ANALOGUE_2025_2026 (N_eff 15–26) | 0.00 | 0.57–0.73 | 0.76–0.92 | 0.68–0.76 | 0.89–0.99 |

- In MODERN, the BTC CH50 coverage is 0.70–0.73 in every horizon, against 0.51–0.61 for VOL50.
- The MODERN bands are built mostly from pooled history, including every completed ALTSEASON window. A plausible reading is that the 2020–21 return distribution, which was more volatile and strongly trending, widens the 2025–26 bands. **Status: `OPEN`.** This explanation was not pre-registered, it is not tested here, and it must not drive a re-specification on this tape.

## Non-overlapping cross-check (greedy subsample alone; n = N_eff, unadjusted 95%)

- **Coverage.** CH50 is 0.50–0.75 for BTC/ETH and 0.70–0.79 for ETH/BTC. CH80 is 0.70–0.95 for BTC/ETH and 0.90–1.00 for ETH/BTC.
Ten paired IS intervals exclude 0 (unadjusted):

- **In the challenger's favour (2), both ETH/BTC CH50 − V2:**
  - 14d [−21.9, −8.9];
  - 21d [−29.7, −10.7].

  These are the same cells as the overlapping sample.
- **Against the challenger (8):**
  - CH − VOL in BTC 21d (both levels), BTC 30d (both levels) and ETH/BTC 21d at 50%;
  - CH − V2 in BTC 21d at 50% and BTC 30d at both levels.
- No CH − VOL interval favours the challenger.

The overlapping-sample conclusions therefore do not depend on the design-effect correction. Under the subsample's own unadjusted intervals, the challenger looks worse rather than better. Exact values are in `RESULTS.json` (`nonoverlap_crosscheck`).

## Interpretation (what this does and does not show)

1. **Does a nominal-quantile band from the asset's own k-day history give calibrated intervals? Not on this tape.**
   - For ETH/BTC, the band is detectably too wide at 50%.
   - For BTC/ETH, no cell is detectably miscalibrated, but every cell leans toward over-coverage.
   - It fixes VOL80's under-coverage (0.74–0.80 for BTC/ETH on this subset) by over-shooting, and the extra width costs more interval score than the tail misses it saves.
2. **ETH/BTC.** A ratio-series band of either kind is far better than `_cross`'s stacked-leg band at 50%. The trailing-vol ratio band (VOL50) is narrower still, and nominally better than the challenger. This confirms #2477 recommendation 2: if ETH/BTC is ever banded, it should come from the ratio series. It does not establish that the empirical-quantile version is the right one.
3. **Power.** At N_eff 20–41, `CALIBRATED` means "not detectably miscalibrated" (95% Wilson half-width about ±0.13–0.2). The per-cell BTC/ETH over-coverage of +0.06 to +0.19 is below what a single cell can detect, so its consistent direction across all 8 cells is descriptive only. The cells are correlated, so they are not 8 independent tests.
4. **Data reuse.** A pass would have been at most `FORWARD_TEST`. The kill criteria fired instead, so nothing here is proposed for prospective testing in this form.

## Fidelity and look-ahead evidence (tests in `tests/oracle/test_oracle_challenger_v21.py`)

- **No look-ahead.**
  - The band reads prices only through the harness's `Known` view at cutoff M. A spy test asserts that every read is at or before the cutoff.
  - Multiplying every later bar, deleting bars more than 9 days later, and adding a whole later research window leave all 24 (horizon, asset) bands identical.
  - Changing a past grid endpoint does change the quantiles.
  - The cutoff is the #2477 Monday M.
- **Abstention.**
  - With exactly N_MIN completed windows the challenger issues. One hour earlier, with N_MIN − 1 windows, it abstains and carries no band.
  - A missing grid endpoint drops both adjacent windows.
  - The evaluation counts abstentions, keeps them out of scoring, and pools them correctly.
- **Quantile arithmetic.** Type 6 is checked on 0.01…0.10 (Q(0.10) = 0.011, Q(0.25) = 0.0275, Q(0.75) = 0.0825, Q(0.90) = 0.099). Edge cases: h = 1 gives x₍₁₎, h = n gives x₍ₙ₎, and h < 1 raises. The band equals ref·exp(Q) at each level.
- **i.i.d. fixture.** Two 200-week windows of i.i.d. Gaussian hourly returns. Every cell's coverage is within 0.15 of nominal, and the mean across cells is within 0.06 (observed means about 0.47 and 0.78). No cell is `MISCALIBRATED_ADJ`, and H1 is not `REJECTED`.
- **Ratio.** The ETH/BTC quantiles equal type 6 quantiles of the ratio series' own window returns, computed independently in the test. They differ from leg-quantile differences and are narrower than a `_cross`-style stacked-leg band.
- **Harness reuse.** The script defines none of the harness functions and uses the harness's `greedy_nonoverlap` and `DATA`.
- **Reproduction.** A re-run is byte-identical to the committed `RESULTS.json`, with no network (socket tripwire).

## Recommendations (PROPOSAL; no change made here)

1. Do not adopt the pooled empirical-quantile band as a nominal interval (KC1/KC2). If a band with a stated nominal level is ever shown, the #2477 trailing-volatility band, computed on the ratio series for ETH/BTC, is at least as good on interval score on this evidence. Its known 80% under-coverage should be disclosed rather than patched on this tape.
2. Any further band variant, for example era-local history, a demeaned variant, or a volatility-scaled empirical quantile, would be a new hypothesis chosen after two looks at this tape. It belongs to prospective scoring on post-registration, governed data, or to the Mission B 2017→2026 backfill, as a fresh pre-registration. It must not be tuned here.
3. The issuer's `_cross` ETH/BTC band remains the clearest defect: about 3× too wide, and beaten by both ratio-series bands at 50%. Any change belongs to the issuer owner and is not made here.

## Smallest safe delta, cost and kill

- **Delta.** This PR adds new files (the pre-registration, a script, the results as `.md` and `.json`, and one test module) and 31 lines of synthetic paths to the shared test fixture. It changes no producer, workflow, data file, harness or pin.
- **Cost.** Stdlib only. The script runs in about 1.7 s, and the challenger tests in about 7 s.
- **Kill.** KC1, KC2 and KC4 fired. The pre-registered consequence is that the challenger is not proposed as a nominal interval and goes no further than this note.

## Reproduction binding (added 2026-12-08, rebound to the merged #2477 harness 2026-12-10 and to the #2509 harness 2026-12-13; metrics unchanged)

- The official reproduction, `run()` (used by `--check` and by the default write of `RESULTS.json`), refuses to start, with exit code 2 and a `REFUSED:` message, unless all three inputs are pinned:
  - **Tape:** the #2477 binding: path, sha256 `f3adc5716343c3a6e7dca812f4ca2d607abb5dd37495a7fa268ab41e5e889bd8` and blob `9df69fa3a5675c46d529a277ecd5a7a73693b1e2`.
  - **Issuer:** the issuer blob `79e65245975d22496d637edc4b57e6722907d759`, whose v2 band is the `V2` comparator.
  - **Harness:** the imported harness as on main after #2509 (cd9b0cee), blob `fb6340f76fbdc939d5e55f9188348304e2e82459`. #2509 changed only how the harness loads the pre-registered issuer: from git objects at its base commit instead of the live file. The issuer bytes and every metric are the same. The previous pin, the #2477 merge (3d3a0ba2) blob `5891bd13bae444c495121e1ea9602f1affd382b8`, is kept in the binding as `harness_git_blob_pre_historical_load`.
- **Harness provenance.** The original run used harness blob `6f6dcb5075d30845e7904d129cbd1b77d62dacd9` (sha256 `d778aa1a…a8019`). Since then the harness has gained three things, none of which changes a metric:
  - the binding gate (blob `63309a5c…`, the version NEXUS reviewed this stack against);
  - the canonical `RESULTS.json` text, one line per top-level key and per cell, added when #2477 was finished (2026-12-10). The JSON is the same; only its layout changed, so a pull request diff can show it;
  - the historical issuer load path from #2509 (2026-12-13). Regenerating `RESULTS.json` on it changed only `meta.harness_sha256` and the harness fields of `meta.reproduction_binding`.
- **What changed in `RESULTS.json`.** It gains `meta.reproduction_binding`, and `meta.harness_sha256` now holds the bound harness's hash. Every other key, including every metric, verdict and headline, is identical to the original run. Since 2026-12-10 the file uses the harness's canonical layout (31 lines instead of 2,484), and the parsed JSON is unchanged apart from the binding's harness fields.
- **Fixtures.** Synthetic price paths are in `tests/oracle/fixtures/SYNTHETIC_oracle_price_paths.py`. Tests prove that a fixture path cannot produce official results.

## TAPE_CLOSED_FOR_ORACLE_TUNING

- **Date:** 2026-12-08.
- **Scope:** ORACLE band and centre tuning on the tape above.
- **Prior uses:**
  - #2477 (the pre-registered v2 walk-forward);
  - #2481 (this challenger, chosen after #2477's results were seen).
- **Reason:** two looks have been taken. A further variant chosen on the same tape would be fitted to noise that has already been seen (see Recommendation 2).
- **Enforcement:** `tests/oracle/test_oracle_v2_walkforward_v1.py::TapeClosureTests` fails if any new `06_RESEARCH_LAB/oracle_*` pre-registration cites this tape's sha256 or blob without a `NOT_TUNING` declaration.
- **Not covered:** COMPASS E1a asks a different question. It is a separately declared third use of the tape and is not ORACLE tuning.
