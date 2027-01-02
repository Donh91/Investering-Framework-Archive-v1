# ORACLE challenger v2.1: no-change centre with an empirical-quantile band (pre-registration)

- artifact_id: `ORACLE-C1-CHALLENGER-V21-PREREG-v1`
- created_at_utc: 2026-12-08
- author_agent: Claude (implementer; independent non-Claude review required)
- status: PRE-REGISTERED. This file is committed and pushed before any challenger forecast, band, outcome or metric has been computed. No challenger code had been run on the admitted data when it was written.
- authority: research only. No producer change, no activation, no settlement, no outcome row, no public forecast, no promotion. A positive result can reach at most `FORWARD_TEST`.
- base: `claude/oracle-v2-walkforward-20261208` at `e60fe55b5407b5d6544c90684dd8c5643bfe884c` (PR #2477), a stacked study. The #2477 harness `06_RESEARCH_LAB/oracle_v2_walkforward_v1/walkforward_v1.py` is imported, not copied.

## 0. Data reuse and snooping statement (read first)

- The admitted data was already used once, in #2477 (`ORACLE-C1-V2-WALKFORWARD-RESULTS-v1`, headline `NO_SKILL_DETECTED_AT_THIS_POWER`).
- The author of this registration has read the #2477 aggregate results. In short: v2's centre adds nothing over no-change; the BTC/ETH v2 band covers about 50% and is far too narrow as an 80% interval; the ETH/BTC v2 band is about 3× too wide; the trailing-vol 80% band under-covers (0.71–0.83).
- The challenger was chosen **after** those results were seen, so it is not blind to this data. To limit snooping, it has **no fitted or tuned parameter**. Every constant below is fixed by a stated rule before any challenger output exists.
- Consequence: any positive result here is at most `FORWARD_TEST`. It needs prospective confirmation on post-registration, governed data before any further claim. This study cannot by itself promote, activate or justify product wording.

## 1. Question

Is a no-change centre with an empirical-quantile band of the asset's own past k-day returns a calibrated 50% and 80% interval, and does it beat the issued v2 band, and the #2477 trailing-volatility band, on interval score? The scope is the same 12 cells as #2477: BTC, ETH and ETH/BTC × 14, 21, 28 and 30 days.

## 2. Data, firewall and schedule (identical to #2477; nothing is widened)

- **Admitted input (only this file):** `06_RESEARCH_LAB/historical_altseason_pullback_v1/artifacts/hourly_features.csv.gz`, sha256 `f3adc5716343c3a6e7dca812f4ca2d607abb5dd37495a7fa268ab41e5e889bd8`. It is loaded with the imported `load_windows`, which reads the columns `timestamp_ms`, `research_window_id`, `btc_usdt` and `eth_usdt`.
- **Firewall decision:** exactly that of #2477 `PREREGISTRATION.md` §2.
  - This is the closed Round 1/2 Binance 1h price tape (`CLOSED_PRICE_TAPE`). Every admitted bar closes on or before 2026-07-31T24:00Z, before Round 3 collection began on 2026-08-23.
  - No Round 3 provider value, label, episode catalog or pair set is read.
  - Every 2026-08+ capture, all private-plane data, and 2022–2024 (absent from the repository) are excluded.
  - No other file is read for data.
- **Issue schedule and eligibility:** the imported `build_issues` gives the same 136 eligible Monday issues as #2477, the same clock (`origin = M + 11h`, issue time M + 10:31:01) and the same targets T_d = origin + d·86400. The challenger issues only on these issues, so every comparison is paired.
- **Information set:** p(t) for t ≤ M (Monday 00:00Z), read through the imported look-ahead-refusing `Known` view. This is the #2477 cutoff, strictly before issue time.
- **Price convention:** p(t) is the close of the 1h bar opened at t − 1h. ETH/BTC is the ratio p_ETH/p_BTC, via the imported `price`.

## 3. Challenger model (no fitted parameters)

**Centre.** No-change: the point forecast at every horizon is ref = p(M), the last close in the #2477 information set. This is the same point as #2477's `NC`, so the challenger has no separate point test.

**Band at horizon d ∈ {14, 21, 28, 30} (k = d days).**

1. **Grid (data-independent anchor).** Non-overlapping k-day windows on a fixed global grid anchored at the Unix epoch: window j spans [t_j, t_{j+1}] with t_j = j·k·86400 s. The anchor is not chosen from the data.
2. **Admission (completed and known before issue).** Window j enters the history for issue M if, and only if:
   - t_{j+1} ≤ M; and
   - p(t_j) and p(t_{j+1}) are both present in the **same** research window.

   Windows from every research window are pooled. A MODERN issue therefore also uses the completed ALTSEASON windows, which are known before it. No window spans the gap between research windows. Missing bars between the endpoints do not matter, because only the endpoint log return is used. The history only grows as M advances: it is an expanding window.
3. **Window return.** r_j = ln(p(t_{j+1}) / p(t_j)), using the asset's own series. For ETH/BTC this is the ratio series' own return, ln(R(t_{j+1}) / R(t_j)) with R = p_ETH/p_BTC. It is never a combination of the two legs' quantiles or bands.
4. **Quantiles.** The Hyndman–Fan type 6 sample quantile (Weibull plotting position) of the sorted returns x_(1) ≤ … ≤ x_(n):
   - Q(p) = x_(⌊h⌋) + (h − ⌊h⌋)·(x_(⌊h⌋+1) − x_(⌊h⌋)), with h = (n + 1)·p, and Q(p) = x_(n) when h = n.
   - **Why type 6:** under exchangeability, the expected coverage of [x_(i), x_(j)] is (j − i)/(n + 1). With h = (n + 1)p, the central interval [Q(α/2), Q(1 − α/2)] has expected coverage 1 − α at every n where it is defined. That removes the finite-sample under-coverage of the more common type 7 (for example, a type 7 80% interval from n = 10 has expected coverage of about 0.65). The choice is made on that theoretical ground, not on data.
5. **Bands.**
   - `CH50` = [ref·exp(Q(0.25)), ref·exp(Q(0.75))];
   - `CH80` = [ref·exp(Q(0.10)), ref·exp(Q(0.90))].

   The bands keep any historical drift in the returns: they are not demeaned and need not be symmetric around ref.
6. **Minimum history, N_MIN = 10 windows.** If fewer than 10 windows are admitted, the challenger **ABSTAINS** for that (issue, horizon), and the abstention is counted.
   - Type 6 at p = 0.10 needs (n + 1)·0.10 ≥ 1, that is n ≥ 9.
   - 10 is the smallest round number above that bound.
   - It is fixed a priori and is not tuned. No alternative N_MIN is evaluated.
   - Abstention depends only on the timestamps that are present, so it is the same for the three assets.

**Known approximations, stated now and not corrected.**

- The band uses exact k-day returns, but the target lies d days + 11 h after the cutoff. That is about 1.5–3.3% more variance than the band assumes. #2477's VOL band has the same approximation (√(24d)).
- Pooling across the two eras is part of the registered method, not a choice made after seeing the data.

**A priori expected abstention.** From the window bounds alone (ALTSEASON starts 2020-09-01): the ALTSEASON issues abstain until about 10·k days of completed grid windows exist, roughly the first 140–300+ days of that window. MODERN issues are expected never to abstain, because the 486-day ALTSEASON window holds about 15 or more grid windows at every k (more than N_MIN, unless documented gaps remove several endpoints). The expected pooled abstention is therefore roughly 15–35%, rising with k. This figure is arithmetic from the dates, not a computed outcome.

## 4. Comparators (from #2477, unchanged and recomputed by the imported harness)

- `V2`, the issued strategic band [bear_d, bull_d]. It is scored as if it were a 50% interval against `CH50`, and as if it were an 80% interval against `CH80`, exactly as #2477 scored it against VOL50 and VOL80.
- `VOL50` and `VOL80`, the #2477 trailing-volatility bands ref·exp(±z·σ_h·√(24d)).

Every comparison is paired, on the issues where the challenger issued (did not abstain) and the target is present.

## 5. Metrics (per asset × horizon cell, over challenger-issued issues)

- **Coverage.** The share of issues with lo ≤ y ≤ hi, for `CH50` and `CH80`, and for V2, VOL50 and VOL80 on the same subset.
  - 95% Wilson interval with n replaced by N_eff.
  - Bonferroni Wilson interval at 1 − 0.05/24 (family: 12 cells × 2 levels).
- **Mean relative width.** The mean of (hi − lo)/ref·100.
- **Interval (Winkler) score.** On a %-of-ref scale, IS_α = (u − l) + (2/α)(l − y)⁺ + (2/α)(y − u)⁺. Use α = 0.5 for 50% bands and α = 0.2 for 80% bands, computed by the imported `score_row`.
  - Paired differences: CH50 − V2 and CH50 − VOL50 on IS₀.₅; CH80 − V2 and CH80 − VOL80 on IS₀.₂.
  - Each difference gets a Student-t interval with sd/√N_eff and N_eff − 1 degrees of freedom (imported `mean_ci`), at 95% and Bonferroni 1 − 0.05/12 (one family of 12 cells per comparison and level, as in #2477).
- **Abstention.** Per cell: abstained / (eligible issues with a present target), plus the count. It is also reported per retrospective era. Abstentions are excluded from coverage and IS. They are neither hits nor misses, and they are reported next to every metric.
- **Effective N.** The imported `greedy_nonoverlap`, applied per horizon to the challenger-issued, target-present rows. Per window and in time order, it takes an issue when its M ≥ the previously taken T_d. Every interval uses this N_eff. A greedy non-overlapping cross-check (n = N_eff, unadjusted) is also reported.
- **Eras.** `research_window_id` is a retrospective label only (`RETROSPECTIVE_ERA_LABEL_NOT_A_FORECAST_INPUT`). Per-era coverage and abstention are descriptive and are not tested.

## 6. Hypotheses, verdicts and multiplicity (fixed now)

A cell is **scorable** if its challenger N_eff ≥ 10. Otherwise it is `INSUFFICIENT_EVIDENCE`, and no verdict is issued for it.

**H1, calibration.** For each scorable cell and level L ∈ {50, 80}:

- `CALIBRATED_L` if the 95% N_eff-Wilson interval of CH_L coverage contains L/100;
- otherwise `UNDER_COVERS_L` or `OVER_COVERS_L`;
- in addition, `MISCALIBRATED_ADJ_L` if the Bonferroni (1 − 0.05/24) interval excludes L/100.

Global H1:

- `SUPPORTED` if every scorable (cell, level) is `CALIBRATED`;
- `REJECTED` if any (cell, level) is `MISCALIBRATED_ADJ`, or if more than half of the scorable (cell, level) pairs are not `CALIBRATED`;
- `PARTIAL` otherwise;
- `INSUFFICIENT_EVIDENCE` if fewer than half of the 12 cells are scorable.

**Power caveat (fixed now).** At N_eff about 20–45, a 95% Wilson interval is about ±0.13–0.2 wide. `CALIBRATED` therefore means "not detectably miscalibrated", not "proven calibrated".

**H2, interval score against v2.** For each scorable cell and level L, let D_L = IS(CH_L) − IS(V2), using α = 0.5 for L = 50 and α = 0.2 for L = 80.

- `BEATS_V2_L` if the Bonferroni (1 − 0.05/12) t upper bound of mean D_L is < 0.
- `LOSES_TO_V2_L` if the lower bound is > 0.

Per level:

- H2_L is `SUPPORTED` if `BEATS_V2_L` holds in more than half of the scorable cells and `LOSES_TO_V2_L` holds in none.
- H2_L is `REVERSED` if `LOSES_TO_V2_L` holds in more than half of them.

Global H2:

- `SUPPORTED` if H2 is supported at both levels;
- `PARTIAL` if at exactly one;
- `NOT_SUPPORTED` otherwise;
- `+REVERSED` is appended if either level is `REVERSED`.

**Secondary comparison with the trailing-vol band (not a hypothesis).** `BEATS_VOL_L` / `LOSES_TO_VOL_L` use the same rule, with D = IS(CH_L) − IS(VOL_L). Counts are reported.

## 7. Kill criteria (fixed now)

- **KC1, calibration kill.** If H1 is `REJECTED`, the headline states `EMPIRICAL_BAND_NOT_CALIBRATED`. The challenger is then not proposed as a nominal interval.
- **KC2, no-gain kill.** If H2 is `NOT_SUPPORTED` (or reversed), and no scorable cell is `BEATS_VOL_*` at either level, the headline states `NO_GAIN_OVER_EXISTING_BANDS`. The challenger then goes no further than this research note.
- **KC3, abstention.** If the pooled abstention rate over all 12 cells is > 0.5, the headline states `ABSTENTION_DOMINATED`: the method is unusable at this data length. Any cell with abstention > 0.5 is flagged `ABSTENTION_HIGH`.
- **KC4, harm.** Any cell that is `LOSES_TO_V2_*` or `LOSES_TO_VOL_*` is named in the headline.
- **Positive outcome.** H1 `SUPPORTED` or `PARTIAL`, together with H2 `SUPPORTED` or `PARTIAL`, gives at most `FORWARD_TEST_CANDIDATE`. That needs prospective confirmation (see §0). It makes no edge claim, makes no edge-ledger entry, and changes no product wording.

## 8. Reproducibility

- **Script.** `06_RESEARCH_LAB/oracle_challenger_v21/challenger_v21.py`: stdlib only, deterministic, no network. It imports the #2477 harness for data loading, the issue schedule, the look-ahead view, scoring, Wilson and t intervals, and effective N.
- **Output.** It writes `RESULTS.json` (canonical, sorted keys, no wall-clock time). `--check` exits non-zero unless a re-run is byte-identical.
- **Tests.** `tests/oracle/test_oracle_challenger_v21.py`, offline and deterministic. They cover:
  - no look-ahead;
  - abstention below N_MIN;
  - type 6 quantile arithmetic on a fixture;
  - near-nominal coverage on a synthetic i.i.d. fixture;
  - ETH/BTC computed from the ratio series;
  - byte-identical reproduction.
- **Reporting.** `RESULTS.md` reports every cell, including null results, with N_eff, intervals and abstention.

## 9. Limitations known in advance

- About 2.9 years of data in two bull-heavy eras, with no 2022–2024. The pooled history makes MODERN bands partly reflect 2020–21 behaviour.
- The data was reused after #2477 (§0).
- Low power (§6).
- The three assets are strongly correlated and the horizons are nested, so the cells are not independent tests.
- Early-history quantiles rest on as few as 10 windows, so their tails are coarse. At n = 10, the 80% band is close to [min, max] of the history.
