# COMPASS-E1a results: deterministic baseline bar for 1–3 / 5–7 / 14–20 day direction

- artifact_id: `COMPASS-E1A-CONVICTION-BASELINES-RESULTS-v1`
- created_at_utc: 2026-12-08
- author_agent: Claude (implementer). Claude-authored: needs an independent non-Claude exact-head review.
- artifact_type: REPRODUCED research result. Research only, **UNCALIBRATED**. Maximum classification `FORWARD_TEST`.
- pre-registration: `E1_CONVICTION_PREREGISTRATION_v1.md`, id `7af7116093ecd0bdc5fb175dfb5da9dd6b127c36`, committed and pushed alone before any harness or metric code existed.
- base: `main` at `e005121af6fca3736e097abf51d29f77c68503b9`
- data: `06_RESEARCH_LAB/historical_altseason_pullback_v1/artifacts/hourly_features.csv.gz`, sha256 `f3adc5716343c3a6e7dca812f4ca2d607abb5dd37495a7fa268ab41e5e889bd8`, blob `9df69fa3a5675c46d529a277ecd5a7a73693b1e2`. Last bar open `2026-07-31T23:00:00Z`. Columns read: `timestamp_ms`, `research_window_id`, `btc_usdt`, `eth_usdt`.
- exact numbers: `E1_CONVICTION_RESULTS_v1.json` (canonical; `--check` re-run is byte-identical).
- outcomes: O1 `PATH_FROM_ISSUE` and O2 `TERMINAL_AT_WINDOW_END` are **research outcomes on a closed tape; neither is the ratified live target** (gate A is open at #1516 / #1596 / #2348).
- scope: no producer, scorer, display, workflow, data or schedule change. No paid call, no network call, no private data, no Round 3 data.

## Headline

| Kill rule | Fired | What it says |
|---|---|---|
| K0 INVALID | **no** | The pin, admitted path and firewall are enforced in code, and the re-run is byte-identical (test). Ancestry of the pre-registration is for the reviewer to confirm (see Reproduction). |
| K1 NO_BAR_ABOVE_CLIMATOLOGY | **yes** | No cell has `BEATS_B1` for momentum (B2) or 28-day drift (B3). No deterministic directional bar beyond climatology exists at any E1 horizon, for either outcome. |
| K2 14_20D_NOT_VALIDATABLE | **yes** (pre-known) | Era N_eff 21 and 28 (both < 30), pooled N_eff 49, pooled MDE 0.695 > 0.65. This was stated in advance from the outcome-blind census. |
| K3 VOL_BAND_IS_THE_BAR | **yes, all 6** | The trailing-vol VOL50 and VOL80 bands are `CONSISTENT_WITH_50/80` for BTC and ETH at every horizon. They become the mandatory range comparator and default range. |
| K4 HARM | no | No challenger has a Bonferroni-significant negative d. |
| K5 REGIME_FLIP | **yes, 12 of 24** | The sign of mean d flips between ALTSEASON and MODERN in 12 challenger cells, all at 1_3d and 5_7d. No pooled claim is made for those cells. It changes nothing here because no cell beats B1. |

**Consequences, as pre-registered (plan §6.1):**

1. **K1.** E1 directional leans have no empirical bar beyond climatology. The F-phase default is `NO_EDGE` with null bull/bear unless a forward-validated conviction exists. Any 1–99 number shown is labelled `UNCALIBRATED`.
2. **K2.** 14–20d is published only as `NO_EDGE` plus a range. No 14–20d bull/bear lean is shown in any later slice until a qualified source and forward evidence exist.
3. **K3.** At 1–3d, 5–7d and 14–20d, the trailing-vol band ref·exp(±z·σ_h·√h) is the default range for F1/F2. Any other band must beat it on interval score (as #2481 KC2).

This is a **null result for directional bars**, plus a **usable range comparator**. It is not evidence about the LLM conviction, which is not replayable here.

## Directional cells (12)

d = HIT − p_clim (climatology-adjusted skill). Bonferroni intervals are at 1 − 0.05/12, with t on ne = N_eff × n_used / n_rows. A "beat" needs both the d lower bound and the paired hit-difference lower bound above 0, and no era flip.

| Cell | rows / N_eff | UP share | B1 hit / d | B2 hit / d [Bonf. CI] | B3 hit / d [Bonf. CI] | B2−B1 hit [Bonf.] | B3−B1 hit [Bonf.] | Verdicts B2 ; B3 |
|---|---|---|---|---|---|---|---|---|
| BTC 1_3d O1 | 1031 / 347 | 0.524 | 0.481 / -0.068 | 0.485 / -0.023 [-0.102, +0.057] | 0.546 / +0.027 [-0.053, +0.107] | -0.002 [-0.116, +0.112] | +0.068 [-0.040, +0.177] | REGIME_FLIP ; none |
| BTC 1_3d O2 | 1031 / 347 | 0.531 | 0.491 / -0.069 | 0.498 / -0.010 [-0.089, +0.070] | 0.544 / +0.015 [-0.065, +0.095] | +0.005 [-0.106, +0.116] | +0.053 [-0.045, +0.150] | REGIME_FLIP ; REGIME_FLIP |
| ETH 1_3d O1 | 1031 / 347 | 0.522 | 0.524 / -0.035 | 0.488 / -0.012 [-0.092, +0.068] | 0.528 / +0.008 [-0.072, +0.089] | -0.030 [-0.139, +0.080] | +0.002 [-0.097, +0.101] | REGIME_FLIP ; REGIME_FLIP |
| ETH 1_3d O2 | 1031 / 347 | 0.520 | 0.497 / -0.058 | 0.482 / -0.016 [-0.096, +0.064] | 0.536 / +0.011 [-0.069, +0.092] | -0.010 [-0.120, +0.099] | +0.036 [-0.059, +0.131] | none ; REGIME_FLIP |
| BTC 5_7d O1 | 992 / 145 | 0.530 | 0.490 / -0.086 | 0.501 / -0.005 [-0.130, +0.121] | 0.564 / +0.032 [-0.094, +0.157] | +0.018 [-0.154, +0.190] | +0.072 [-0.088, +0.231] | REGIME_FLIP ; none |
| BTC 5_7d O2 | 992 / 145 | 0.530 | 0.479 / -0.105 | 0.505 / -0.004 [-0.131, +0.122] | 0.571 / +0.036 [-0.090, +0.163] | +0.036 [-0.136, +0.208] | +0.092 [-0.066, +0.250] | REGIME_FLIP ; none |
| ETH 5_7d O1 | 992 / 145 | 0.526 | 0.531 / -0.063 | 0.505 / +0.003 [-0.123, +0.129] | 0.552 / +0.011 [-0.115, +0.137] | -0.016 [-0.183, +0.151] | +0.021 [-0.130, +0.173] | REGIME_FLIP ; REGIME_FLIP |
| ETH 5_7d O2 | 992 / 145 | 0.523 | 0.515 / -0.072 | 0.502 / +0.003 [-0.124, +0.131] | 0.551 / +0.016 [-0.111, +0.144] | -0.002 [-0.171, +0.167] | +0.038 [-0.118, +0.194] | REGIME_FLIP ; REGIME_FLIP |
| BTC 14_20d O1 | 875 / 49 | 0.501 | 0.413 / -0.207 | 0.547 / +0.026 [-0.214, +0.266] | 0.575 / +0.051 [-0.188, +0.290] | +0.139 [-0.173, +0.450] | +0.164 [-0.144, +0.472] | none ; none |
| BTC 14_20d O2 | 875 / 49 | 0.482 | 0.444 / -0.192 | 0.560 / +0.034 [-0.208, +0.276] | 0.571 / +0.046 [-0.196, +0.288] | +0.123 [-0.192, +0.437] | +0.131 [-0.180, +0.441] | none ; none |
| ETH 14_20d O1 | 875 / 49 | 0.513 | 0.430 / -0.223 | 0.598 / +0.072 [-0.171, +0.315] | 0.589 / +0.046 [-0.199, +0.291] | +0.173 [-0.148, +0.493] | +0.156 [-0.154, +0.466] | none ; none |
| ETH 14_20d O2 | 875 / 49 | 0.486 | 0.376 / -0.310 | 0.613 / +0.071 [-0.183, +0.324] | 0.585 / +0.024 [-0.232, +0.279] | +0.235 [-0.068, +0.537] | +0.204 [-0.088, +0.496] | none ; none |

Coverage, balanced accuracy and era split (era labels are retrospective, never forecast inputs):

| Cell | B1 coverage | B2 coverage | B3 coverage | B1 bal. acc. | B2 bal. acc. | B3 bal. acc. | ties | era mean d B2 (ALT / MOD) | era mean d B3 (ALT / MOD) |
|---|---|---|---|---|---|---|---|---|---|
| BTC 1_3d O1 | 0.943 | 0.994 | 0.946 | 0.475 | 0.483 | 0.544 | 0 | +0.002 / -0.042 | +0.054 / +0.006 |
| BTC 1_3d O2 | 0.949 | 0.994 | 0.946 | 0.483 | 0.495 | 0.541 | 0 | +0.020 / -0.033 | +0.051 / -0.013 |
| ETH 1_3d O1 | 0.943 | 0.994 | 0.946 | 0.518 | 0.486 | 0.525 | 0 | +0.010 / -0.029 | +0.020 / -0.001 |
| ETH 1_3d O2 | 0.946 | 0.994 | 0.946 | 0.493 | 0.481 | 0.534 | 0 | -0.017 / -0.015 | +0.032 / -0.004 |
| BTC 5_7d O1 | 0.942 | 0.986 | 0.944 | 0.487 | 0.498 | 0.561 | 0 | -0.039 / +0.020 | +0.049 / +0.019 |
| BTC 5_7d O2 | 0.930 | 0.986 | 0.944 | 0.474 | 0.502 | 0.568 | 0 | -0.032 / +0.016 | +0.073 / +0.010 |
| ETH 5_7d O1 | 0.945 | 0.986 | 0.944 | 0.527 | 0.503 | 0.549 | 0 | -0.013 / +0.016 | +0.029 / -0.002 |
| ETH 5_7d O2 | 0.939 | 0.986 | 0.944 | 0.510 | 0.500 | 0.548 | 0 | -0.016 / +0.017 | +0.060 / -0.015 |
| BTC 14_20d O1 | 0.898 | 0.954 | 0.936 | 0.413 | 0.547 | 0.575 | 0 | +0.068 / +0.004 | +0.069 / +0.041 |
| BTC 14_20d O2 | 0.893 | 0.954 | 0.936 | 0.439 | 0.561 | 0.572 | 0 | +0.072 / +0.014 | +0.070 / +0.033 |
| ETH 14_20d O1 | 0.894 | 0.954 | 0.936 | 0.432 | 0.598 | 0.589 | 0 | +0.097 / +0.058 | +0.054 / +0.041 |
| ETH 14_20d O2 | 0.896 | 0.954 | 0.936 | 0.378 | 0.613 | 0.585 | 0 | +0.112 / +0.048 | +0.060 / +0.004 |

Reading the table:

- **Raw hit rate is misleading.** B3 (28-day drift) has raw hits of 0.53–0.59 and balanced accuracy up to 0.59. But its d is only +0.01 to +0.05, and every Bonferroni interval contains 0. Most of the raw hit rate is the bull drift that climatology already prices.
- **The 14_20d challengers look best on raw numbers and are the least resolvable.** B2 has ETH O2 hit 0.613 and d +0.071, but the d interval is [−0.18, +0.32] at N_eff 49. These cells are also selection-exposed (see Data reuse).
- **No tie occurred** in any cell. Abstentions are counted: B1 abstains on 5–11% of rows (fewer than 20 matured events early in each window), B2 on 1–5%, B3 on 5–7%.

**Descriptive observation, not a pre-registered verdict.** The reference B1 itself has negative mean d in all 12 cells: −0.03 to −0.31. "Follow the trailing 180-day majority direction" hit less often than the base rate it claims. The unadjusted 95% interval excludes 0 in 9 of 12 cells, and the Bonferroni interval excludes 0 only in ETH 14_20d O2 ([−0.53, −0.09]). Read this as "trailing climatology is a poor probability here", not as a contrarian signal. It was not hypothesised, and using it would be selection on this tape.

**Paired McNemar (descriptive, non-overlap subsample, not a kill input).** The only unadjusted p < 0.05 is ETH 5_7d O1, B2 vs B1: 21 vs 42 discordant, p = 0.011, in B1's favour. It is not significant after any multiplicity correction, and the d interval for B2 there contains 0 (not K4). All counts are in the JSON.

## Range cells: trailing-vol bands (6 × 2)

Scored against the terminal price p(D + h). Interval score is on a %-of-ref scale, with α = 0.5 (VOL50) and α = 0.2 (VOL80). 50 rows per horizon have no band, because fewer than 605 trailing returns were available early in each window.

| Band | coverage | 95% CI (N_eff) | Bonf. CI | mean width % | interval score | ALT / MOD coverage | verdicts |
|---|---|---|---|---|---|---|---|
| BTC 1_3d VOL50 | 0.536 | [0.482, 0.589] | [0.458, 0.613] | 7.15 | 12.70 | 0.500 / 0.565 | CONSISTENT_WITH_50 |
| BTC 1_3d VOL80 | 0.832 | [0.788, 0.868] | [0.765, 0.883] | 13.60 | 18.48 | 0.819 / 0.842 | CONSISTENT_WITH_80 |
| ETH 1_3d VOL50 | 0.541 | [0.487, 0.594] | [0.463, 0.618] | 9.92 | 18.41 | 0.525 / 0.554 | CONSISTENT_WITH_50 |
| ETH 1_3d VOL80 | 0.823 | [0.778, 0.860] | [0.755, 0.875] | 18.88 | 27.60 | 0.831 / 0.816 | CONSISTENT_WITH_80 |
| BTC 5_7d VOL50 | 0.556 | [0.473, 0.637] | [0.435, 0.671] | 10.82 | 19.81 | 0.526 / 0.578 | CONSISTENT_WITH_50 |
| BTC 5_7d VOL80 | 0.804 | [0.729, 0.861] | [0.691, 0.882] | 20.60 | 29.60 | 0.763 / 0.833 | CONSISTENT_WITH_80 |
| ETH 5_7d VOL50 | 0.542 | [0.459, 0.623] | [0.422, 0.658] | 15.10 | 29.22 | 0.529 / 0.552 | CONSISTENT_WITH_50 |
| ETH 5_7d VOL80 | 0.801 | [0.727, 0.860] | [0.688, 0.881] | 28.80 | 43.90 | 0.788 / 0.811 | CONSISTENT_WITH_80 |
| BTC 14_20d VOL50 | 0.553 | [0.411, 0.686] | [0.351, 0.738] | 17.56 | 34.35 | 0.491 / 0.586 | CONSISTENT_WITH_50 |
| BTC 14_20d VOL80 | 0.764 | [0.624, 0.863] | [0.554, 0.894] | 33.55 | 52.80 | 0.689 / 0.805 | CONSISTENT_WITH_80 |
| ETH 14_20d VOL50 | 0.505 | [0.367, 0.644] | [0.310, 0.699] | 25.18 | 50.76 | 0.478 / 0.521 | CONSISTENT_WITH_50 |
| ETH 14_20d VOL80 | 0.793 | [0.656, 0.885] | [0.585, 0.912] | 48.33 | 77.34 | 0.829 / 0.773 | CONSISTENT_WITH_80 |

`CONSISTENT` means "not detectably miscalibrated at this power", not "proven calibrated". Points to note:

- The bands run slightly wide at 50%: pooled coverage is 0.51–0.56.
- At 14_20d the intervals are broad (about ±0.14).
- The ALTSEASON BTC 14_20d VOL80 era coverage is 0.69. That is an under-cover, but at era N_eff 21 it carries no verdict.

These interval scores are the numbers any F1/F2 range must beat.

## Power: what this tape and a forward shadow can resolve

| Horizon | N_eff ALT / MOD / pooled | MDE k=1 pooled | MDE k=12 pooled | MDE k=1 ALT / MOD | shadow units/week | weeks to n≈194 | MDE after 26 weeks |
|---|---|---|---|---|---|---|---|
| 1_3d | 155 / 192 / 347 | 0.575 | 0.599 | 0.612 / 0.600 | 2.33 | 83 | 0.676 |
| 5_7d | 63 / 82 / 145 | 0.615 | 0.652 | 0.673 / 0.652 | 1.00 | 194 | 0.762 |
| 14_20d | 21 / 28 / 49 | 0.695 | 0.756 | 0.789 / 0.754 | 0.35 | 554 | 0.906 |

These are normal approximations against 0.5; the real null is climatology. A forward-only daily shadow at 5–7d or 14–20d cannot reach a 60%-vs-50% decision in under about 3.7 or 10.6 years. Within the 26-week EDGE_LEDGER `n_max`, it can only detect hit rates of about 0.76 (5–7d) or 0.91 (14–20d). Only 1–3d is realistically falsifiable forward.

## Not replayable (declared, not evaluated)

- **The paid LLM conviction (model-proposed 1–99).** Replaying it needs paid calls, and model training data contains this history, so a replay would be contaminated.
- **The official coarse Bull/Bear mapping** (UP→7/3, DOWN→3/7, else 5/5). It depends on CN LLM directions that were never issued for these dates.

## Data reuse and disclosure

- This is the **third** use of this tape, after #2477 and #2481.
- The author read the #2477 / #2481 aggregates before registering. The 14_20d O2 cells and 14_20d bands are therefore **selection-exposed**. The 1_3d and 5_7d cells and all O1 cells were not previously inspected by this author on this tape.
- Maximum classification is `FORWARD_TEST`. Nothing here is an edge claim, and nothing is entered in the edge ledger.

## Controls and tests

`test_e1_conviction_baselines.py` covers the following. All run offline, under a socket tripwire.

- **Data pin and firewall.**
  - A wrong sha256 is refused.
  - A second path with identical bytes is refused.
  - A bar opened after `2026-07-31T23:00Z` raises; it is not skipped.
- **Look-ahead.**
  - Every baseline at issues ≤ D is unchanged after every bar after D is altered.
  - Climatology uses only windows that ended strictly before D.
- **The frozen N_eff identity:** 155/63/21 and 192/82/28.
- **The O1 = UP / O2 = DOWN counterexample** (71 hours above the reference, then below). It is cross-checked against the merged `synthetic_path_geometry`.
- **Tie and abstention accounting:** abstain + directed-on-tie + scored = rows, in every cell.
- **Controls.** A random walk fires K1 (negative control). A persistent-trend series is detected as `BEATS_B1` (positive control, so the harness can see a bar when one exists).
- **Re-run.** It is byte-identical and runs in under 60 s (about 4 s locally).
- **Guard-removal mutants that must fail:**
  - firewall removed;
  - a future read with the look-ahead view intact, which raises;
  - a future read with the view removed, which is caught by invariance;
  - N_eff replaced by n.

## Deviations from the plan (all fixed in the pre-registration before computing)

1. **Price instant.** The close is known at bar open + 1h, as #2477 does. The plan's census read the open time as the instant.
2. **Shared cohort.** O1, O2 and every baseline use one complete-hourly-grid cohort. The plan's N_eff 161/69/24 (ALTSEASON) and 191/82/28 (MODERN) therefore become 155/63/21 and 192/82/28. The test asserts the frozen values.
3. **"Beats B1"** requires both an adjusted positive d and an adjusted positive paired hit difference against B1, with no era flip.
4. **Branch name** `claude/compass-e1-baselines-20261208`; the plan said `-20261209`.

## Limitations

- About 2.9 years in two bull-heavy eras. 2022–2024 (the bear market and the ETF launch) is absent.
- BTC and ETH are strongly correlated, and horizons and outcomes are nested, so the 12 cells are not independent.
- Daily issues overlap heavily at 5–7d and 14–20d. The N_eff design-effect correction is conservative but approximate.
- POSITIONING and REGIME families are not on the tape, so five-family conviction cannot be replayed.
- Gate-A semantics are open: 0–72h vs 24–72h, and path vs terminal. The results hold for O1 and O2 as defined; any other target needs its own registration.

## Follow-ups (not done here)

- **Dedupe.** The Wilson, Student-t (incomplete beta), `mean_ci` and greedy non-overlap helpers are inlined copies of the #2477 harness (`oracle_v2_walkforward_v1/walkforward_v1.py`, unmerged). Importing from an unmerged branch is not possible, and `cre_shadow_guard.py` fails mixed-scope diffs. After #2477 merges, a CRE-only follow-up can import them and delete the copies.
- **Next E1 work.**
  - **E1b:** a typed `14_20d` row that is always `UNAVAILABLE` (OWNER_GATED, needs Chief allocation and gate A).
  - **E2:** numeric conviction. It needs D5 #2476 and the #1827 admission.
  - **E3:** a forward stream. 1–3d goes first, with identical-clock B1 / B2 / B3 / VOL baselines emitted by the producer run.
- Chief may cite this as the #2318 M06 "C1 simple independent baseline" evidence for 1–3d / 5–7d / 14–20d.

## Reproduction

- Re-run and compare: `python 06_RESEARCH_LAB/compass_research_engine_v1/e1_conviction_baselines.py --check` prints `REPRODUCED`.
- Tests: `python -m unittest discover -s 06_RESEARCH_LAB/compass_research_engine_v1`.
- Pre-registration ancestry (K0): the PR history shows `7af7116093ecd0bdc5fb175dfb5da9dd6b127c36`, which adds only `E1_CONVICTION_PREREGISTRATION_v1.md`, as the first change on the PR, before the change that adds the harness.
