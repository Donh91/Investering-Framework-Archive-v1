# COMPASS-E1a: deterministic baseline bar and power study for 1–3 / 5–7 / 14–20 day direction (pre-registration)

- artifact_id: `COMPASS-E1A-CONVICTION-BASELINES-PREREG-v1`
- created_at_utc: 2026-12-08
- author_agent: Claude (implementer). Claude-authored, so an independent non-Claude exact-head review is required.
- status: PRE-REGISTERED. This file is committed and pushed alone, before any harness, metric or outcome code exists. No hit rate, coverage, interval score, return or base rate has been computed for this study.
- authority: research only, `UNCALIBRATED`. No producer, scorer, display, workflow, data or schedule change. No public forecast, no promotion, no edge-ledger entry. The best possible classification of any positive result is `FORWARD_TEST` (`00_ARCHIVE_CONTROL/CROSS_REPO_DATA_BOUNDARY.md`, Round 3 analysis firewall).
- base: `main` at `e005121af6fca3736e097abf51d29f77c68503b9`
- plan: Bridge report `COMPASS-E1-DISCOVERY-20261208` §5 and §6.1 (this file implements it; deviations are listed in §10)
- naming: "COMPASS-E1" is used throughout, to avoid the label collision with EDGE_LEDGER rule E1, the `E1_CN_DAILY_CLOSE_BAND_v1` registration id and `F1_DIRECTIONAL_ONLY`.

## 1. Question

Before any numeric 1–99 conviction is issued at the three owner windows `1_3d (1,3)`, `5_7d (5,7)` and `14_20d (14,20)` (`forward_conviction_preflight.py` `WINDOWS`), what is the empirical bar it must beat?

1. Does any simple, deterministic, issue-time-only directional baseline beat trailing climatology (B1) on climatology-adjusted directional skill, for BTC and ETH, under two research outcome definitions (O1 path, O2 terminal)?
2. Is a trailing-volatility band a usable nominal 50% / 80% range at each horizon?
3. How much can this closed tape, and a forward shadow, actually resolve (effective N and minimum detectable effect)?

The paid LLM conviction and the official coarse Bull/Bear mapping are declared `NOT_REPLAYABLE` (§5) and are not evaluated. This study sets a bar; it does not validate any conviction.

## 2. Data and firewall decision

**Admitted input (exactly one path):** `06_RESEARCH_LAB/historical_altseason_pullback_v1/artifacts/hourly_features.csv.gz`

- sha256 `f3adc5716343c3a6e7dca812f4ca2d607abb5dd37495a7fa268ab41e5e889bd8`
- blob id `9df69fa3a5675c46d529a277ecd5a7a73693b1e2`
- columns read: `timestamp_ms`, `research_window_id`, `btc_usdt`, `eth_usdt`. No other column is read.
- `timestamp_ms` is the Binance 1h kline **open** time and the price columns are that kline's **close** (`scripts/historical_lab/free_altseason_bootstrap.py`; the same reading as #2477). The price at instant t is therefore p(t) = close of the bar opened at t − 1h, known at t.

**Firewall, enforced by the harness itself (fail closed, never skip):**

- the file's sha256 must equal the pin above, or the run is refused;
- the resolved path must equal the admitted path, or the run is refused (no second data path);
- any bar whose open time is after `2026-07-31T23:00:00Z` is refused (the run raises). Round 3 collection began 2026-08-23 (`CROSS_REPO_DATA_BOUNDARY.md`); this tape ends before it;
- no network call, no paid call, no private-plane data, no 2026-08+ capture (`03_DAILY_CAPTURE_LOGS/**`, weekly packs, CN ledgers, official or Shadow V2 outcome files). Those overlap the Round 3 prospective period and their status for new hypothesis tests is not established, so they are excluded in full.

**Inspected before this registration (outcome-blind only):** sha256 and blob id; row count 25,506; 65 columns; first bar open `2020-09-01T01:00Z`, last bar open `2026-07-31T23:00Z`; per-window price-instant ranges (`ALTSEASON_2020_2021` 11,659 instants, `2020-09-01T02Z → 2022-01-01T00Z`; `MODERN_ANALOGUE_2025_2026` 13,847 instants, `2025-01-01T02Z → 2026-08-01T00Z`); every row has finite positive BTC and ETH prices; and the presence-only cohort census in §3. No price value was compared with another.

## 3. Unit, cohort and effective N

**Unit.** One issue per UTC day D at 00:00Z, inside one research window. Reference ref = p(D), the completed hourly close known at the issue.

**Horizons.** End hour h = 72 (`1_3d`), 168 (`5_7d`) and 480 (`14_20d`), measured from the issue. The start markers 1/5/14 are not used by O1 or O2 (see §4 and open question 1).

**Cohort (one per window × horizon, shared by O1, O2 and every baseline).** D is in the cohort if p(D) and every p(D + k·1h), k = 1 … h, are present in the same window. The complete hourly grid is required because O1 is a path mean (CRE Phase IV: "no missing"). No interpolation, and nothing crosses a window boundary.

**Effective N.** Greedy non-overlap per window in time order: take the first cohort issue, then the next issue D with D ≥ (previously taken D) + h. N_eff is the summed count.

Outcome-blind census (presence only), frozen now and asserted by a test:

| Horizon | ALTSEASON cohort / N_eff | MODERN cohort / N_eff | Pooled N_eff |
|---|---|---|---|
| `1_3d` (72h) | 457 / **155** | 574 / **192** | **347** |
| `5_7d` (168h) | 422 / **63** | 570 / **82** | **145** |
| `14_20d` (480h) | 318 / **21** | 557 / **28** | **49** |

For information only (not scored): with only p(D) and p(D + h) required, the counts are 484/162, 480/69, 467/24 (ALTSEASON) and 574/192, 570/82, 557/28 (MODERN). The ALTSEASON tape has 10 segments, so the complete-grid rule removes issues near each gap.

**Per-metric N_eff.** When a metric uses only n_used of the n_rows cohort rows (abstentions, ties, missing climatology), its interval uses ne = N_eff × n_used / n_rows, as #2477 did.

## 4. Outcomes (research outcomes on a closed tape; neither is the ratified live target)

Both are labelled "research outcome on closed tape; **not** the ratified live target". Gate-A target semantics (#1516 / #1596 / #2348) are unratified, and this study does not choose between them.

- **O1 `PATH_FROM_ISSUE`** = sign of mean over k = 1 … h of ln(p(D + k·1h) / ref). This is the CRE Phase III / IV proposal (completed-hour grid floor(issue) + 1h … + h).
- **O2 `TERMINAL_AT_WINDOW_END`** = sign of ln(p(D + h) / ref) (`forward_conviction_preflight.py` `CLOSE_ABOVE_REFERENCE_AT_WINDOW_END`).

An exact zero is a `TIE`. Ties are counted in every cell and excluded only from hit and skill denominators; they are never dropped silently.

**Cells (12).** {BTC, ETH} × {`1_3d`, `5_7d`, `14_20d`} × {O1, O2}.

## 5. Baselines (issue-time information only)

Every baseline reads prices only through a look-ahead view that raises on any instant after D. A test mutates every bar after D and requires every baseline value to stay identical.

| id | definition | abstains when |
|---|---|---|
| `B0` ABSTAIN | always null | always (reported for completeness: coverage 0) |
| `B1` CLIMATOLOGY | q = #UP / (#UP + #DOWN) over cohort issues D′ in the same window, asset, horizon and outcome, with D − 180d ≤ D′ and D′ + h **strictly before** D (the whole realized horizon has ended before the issue; FORECAST_SKILL v1.3.1 rule). Direction UP if q > 0.5, DOWN if q < 0.5 | fewer than 20 non-tie events (`minimum_admissible_events` = 20, v1.3.1), or q = 0.5 |
| `B2` MOMENTUM | sign of ln(p(D) / p(D − h)): the trailing return over the window-end length. Sign via `persistence_baseline.sign` (imported, unchanged) | p(D − h) absent in the window, or zero return |
| `B3` DRIFT28 | sign of ln(p(D) / p(D − 28d)), as #2477 | p(D − 28d) absent, or zero return |
| `B4` VOL50 / VOL80 | band ref·exp(±z·σ_h·√h), σ_h = sample sd of the trailing 672 one-hour log returns over (D − 28d, D], at least 605 computable; z50 = 0.674490, z80 = 1.281552 (as #2477) | fewer than 605 trailing returns |

`B4` is a range, not a direction. It is scored against the terminal price p(D + h) only (6 cells: asset × horizon, at each of two levels).

**Not replayable (declared, not evaluated):**

- the paid LLM conviction (`forward_conviction_shadow_contract.py` model-proposed 1–99): replay needs paid calls, and model training data contains this history, so a replay is contaminated;
- the official coarse Bull/Bear mapping (`native_handlekompas.py` UP→7/3, DOWN→3/7, else 5/5): it depends on CN LLM directions that were never issued for these dates.

## 6. Metrics

Per directional baseline m ∈ {B1, B2, B3}, per cell:

- **Counts (all reported, summing to the cohort):** cohort rows, outcome ties, m abstentions, rows scored (m directs and the outcome is not a tie), rows with climatology available.
- **Hit rate** over scored rows, with a Wilson interval on ne.
- **Climatology-adjusted skill** d_r = HIT_r − p_clim_r, where p_clim_r = q if m says UP and 1 − q if m says DOWN (the FORECAST_SKILL v1.3.1 primary endpoint). Defined only on scored rows with climatology available. Mean d with a Student-t interval: sd / √ne and ne − 1 degrees of freedom.
- **Balanced accuracy** = ½ (hit rate among actual UP + hit rate among actual DOWN), over scored rows; null if a class is empty.
- **Coverage** = share of cohort rows where m gives a direction.
- **Paired hit difference** m − B1 on rows where both direct and the outcome is not a tie: mean with a t interval on ne.
- **Paired McNemar** for B2–B1, B3–B1 and B2–B3: discordant counts on all rows, and an exact two-sided binomial p-value on the greedy non-overlapping subsample only. Descriptive; not an input to any kill rule.
- **Eras.** Hit rate, mean d and N_eff are also reported separately for `ALTSEASON_2020_2021` and `MODERN_ANALOGUE_2025_2026`. The era label is a retrospective label, never a forecast input.

Per band `VOL50` / `VOL80`, per asset × horizon:

- coverage = share with lo ≤ p(D + h) ≤ hi, with a 95% Wilson interval and a Bonferroni Wilson interval on ne;
- mean relative width (% of ref);
- interval (Winkler) score on a %-of-ref scale, IS_α = (u − l) + (2/α)(l − y)⁺ + (2/α)(y − u)⁺, α = 0.5 for VOL50 and 0.2 for VOL80;
- per-era coverage.

**Power (outcome-blind, from N_eff only).** For each horizon, pooled and per era: the minimum detectable hit rate against 0.5 at 80% power, two-sided, at k = 1 and at Bonferroni k = 12, from n = (z_{1−α/2}·0.5 + z_{0.8}·√(p(1−p)))² / (p − 0.5)². Also the forward-shadow accrual arithmetic: units per week for daily issues = 7 / (h/24).

**Multiplicity.** Directional family: 12 cells per challenger and metric, Bonferroni α = 0.05 / 12 (the same family size as #2477). As a sensitivity it is also reported whether each verdict survives α = 0.05 / 24 (12 cells × 2 challengers). Band family: 6 cells × 2 levels = 12, α = 0.05 / 12.

## 7. Verdicts (per cell, fixed now)

For each challenger m ∈ {B2, B3}:

- `INSUFFICIENT_EVIDENCE` if the ne for mean d is below 10. No other directional verdict is issued for that cell.
- `REGIME_FLIP` if mean d is non-zero in both eras with opposite signs.
- `BEATS_B1` if **both** the Bonferroni t lower bound of mean d is > 0 **and** the Bonferroni t lower bound of the paired hit difference m − B1 is > 0, and the cell is not `REGIME_FLIP`. (Requiring both is the conservative reading of "beats B1 on d".)
- `HARM_VS_B1` if the Bonferroni t upper bound of mean d is < 0. It is flagged even when the cell is also `REGIME_FLIP`.

For each band level L ∈ {50, 80}, per asset × horizon:

- `CONSISTENT_WITH_L` if the 95% ne-Wilson interval of coverage contains L/100;
- `MISCALIBRATED_ADJ_L` if the Bonferroni interval excludes L/100.

`CONSISTENT` means "not detectably miscalibrated at this power", not "proven calibrated".

## 8. Kill rules (mechanical, plan §6.1)

- **K0 INVALID.** Any of: the tape sha differs; a bar after 2026-07-31 is read; any non-admitted path is read; this pre-registration is not an ancestor of, and strictly earlier on the PR's history than, the first change that adds metric code; the `--check` re-run is not byte-identical. If K0 fires, the results are void and are not cited. The first three are enforced in code; the re-run by a test; the ancestry by the reviewer, from the pre-registration id recorded in the results.
- **K1 NO_BAR_ABOVE_CLIMATOLOGY.** Fires if no cell has `BEATS_B1` for B2 or B3. Consequence: E1 directional leans have no empirical bar beyond climatology. The F-phase default is `NO_EDGE` with null bull/bear unless a forward-validated conviction exists, and any 1–99 number shown is labelled `UNCALIBRATED`.
- **K2 14_20D_NOT_VALIDATABLE.** Fires if both per-era N_eff at `14_20d` are below 30 and the pooled k = 1 MDE is above 0.65. This is a function of N_eff alone, and from §3 (21, 28; pooled 49) it is **expected to fire**; it is stated in advance, not discovered. Consequence: 14–20d is published only as `NO_EDGE` plus a range; no 14–20d bull/bear lean is shown in any later slice until a qualified source and forward evidence exist.
- **K3 VOL_BAND_IS_THE_BAR.** Per horizon and level: fires if `VOL_L` is `CONSISTENT_WITH_L` for both BTC and ETH. Consequence: it becomes the mandatory range comparator and default range for F1/F2 at that horizon and level; any other band must beat it on interval score (as #2481 KC2).
- **K4 HARM.** Every cell with `HARM_VS_B1` is named. No display may follow that baseline in that cell.
- **K5 REGIME_FLIP.** Every cell with `REGIME_FLIP` is named. No pooled claim is made for that cell.

Nothing here is an edge claim. A positive verdict is `FORWARD_TEST` at most and needs prospective confirmation on post-registration, governed data.

## 9. Data-reuse statement and disclosure

- This is the **third** use of this tape after #2477 (ORACLE v2 walk-forward) and #2481 (ORACLE challenger v2.1). `ROUND2_TERMINAL_RESEARCH_DECISION.md` allows further use only for "a separately pre-registered hypothesis identif[ying] one or a few exact cells before outcomes are inspected". The 12 directional and 6 band cells are fixed here.
- **Disclosure.** The author has read the #2477 / #2481 aggregate results. These include weekly-Monday 14d / 21d terminal results for BTC and ETH: no-skill for the v2 path, raw baseline hit rates about 0.48–0.60, and trailing-vol band coverage. The `14_20d` O2 cells and the `14_20d` VOL bands are therefore **selection-exposed** and are not blind. The `1_3d` and `5_7d` cells and all O1 cells have not been inspected on this tape by this author.
- Maximum classification: `FORWARD_TEST`.

## 10. Choices left open by the plan, fixed conservatively here, and deviations from the plan

1. **Price instant.** The plan's census reads the bar open time as the price instant. This study uses the verified semantics (close known at open + 1h), as #2477 does. That moves each window's last issue one day later.
2. **Cohort.** The plan's N_eff (161/69/24 and 191/82/28) required only p(D) and p(D + h). O1 needs the complete hourly grid, and one shared cohort keeps O1, O2 and all baselines on identical rows (CRE gate D). The frozen N_eff is therefore 155/63/21 (ALTSEASON) and 192/82/28 (MODERN). The plan's test 3 asserts these frozen values instead.
3. **Climatology strictness.** Events must end strictly before the issue, and at least 20 non-tie events are needed; otherwise B1 abstains and d is undefined for that row (counted, not dropped).
4. **"Beats B1".** It requires both a positive adjusted mean d and a positive adjusted paired hit difference against B1, with no era flip.
5. **Band scoring.** Bands are scored on the terminal price only; O1 has no band.
6. **McNemar.** The p-value uses only the non-overlapping subsample, and it is descriptive.
7. **Bonferroni.** k = 12 per challenger family as in the plan and #2477, with a k = 24 sensitivity flag.
8. **Window start markers.** O1 and O2 run from the issue (0 → h), as the plan specifies. Whether "1–3d" means 0–72h or 24–72h is gate-A open question 1, and is not decided here.

## 11. Reproducibility and files

Five new files in `06_RESEARCH_LAB/compass_research_engine_v1/`, and nothing else:

1. `E1_CONVICTION_PREREGISTRATION_v1.md` (this file, committed first and alone);
2. `e1_conviction_baselines.py`: stdlib only, deterministic, no network, `--check` byte-identical re-run;
3. `test_e1_conviction_baselines.py`: colocated, so the existing CRE job runs it;
4. `E1_CONVICTION_RESULTS_v1.json`: canonical, sorted keys, no wall-clock time;
5. `E1_CONVICTION_RESULTS_v1.md`: every cell, including nulls.

Tests (plan §5.4): data pin and firewall refusals; look-ahead invariance and strict climatology maturity; the §3 N_eff identity; the O1 = UP / O2 = DOWN counterexample (71 hours above the reference, then below); ties and abstentions counted; byte-identical re-run; runtime under 60 s; guard-removal mutants (firewall, look-ahead, N_eff → n) must fail.

## 12. Limitations known in advance

- About 2.9 years in two bull-heavy eras. 2022–2024 (the bear market, the ETF launch) is absent.
- BTC and ETH are strongly correlated, and the horizons and outcomes are nested, so the 12 cells are not independent tests.
- Daily issues overlap heavily at 5–7d and 14–20d. The N_eff design-effect correction is conservative but approximate.
- Five-family conviction cannot be replayed: POSITIONING and REGIME are not on the tape.
- The normal-approximation power numbers are against 0.5; the real null is climatology.
