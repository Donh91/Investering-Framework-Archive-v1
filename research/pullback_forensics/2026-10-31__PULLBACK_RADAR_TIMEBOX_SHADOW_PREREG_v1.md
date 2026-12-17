# Pullback Radar 2.0: Time-boxed Warning Accountability, SHADOW v1

31 October 2026. Owners: existing #1553 Risk-to-Action, #1596 Task 2, #1827 source clock integrity. Scope: additive read-only experiment inside existing Official Compass rolling 14d / Sunday full-history research output. No new cron, model owner, risk thresholds, trade signal, buy, sell or budget. This protocol was informed by reviewed October data. It is DEVELOPMENT, NOT an untouched historical holdout or proven predictive edge.

## Pre-specified research labels

| Horizon from original warning issuance | Candidate BTC full-post-issuance hourly-close downside |
| - | - |
| 12 hours | At least 1.5% |
| 24 hours | At least 2.5% |
| 72 hours | At least 4.0% |

These research decline barriers are not new official risk levels. They must not be retrospectively optimized to October. Credit applies ONLY inside the declared window. A price decline on day 4, day 30 or six months later cannot validate a 72-hour warning.

## One fresh warning, one expiry

A fresh warning requires a qualified recent prior NORMAL/BUILDING transitioning to ELEVATED/HIGH/CONFIRMED within 24 hours. A new HIGH/CONFIRMED escalation can open a separately labelled correlated warning ONLY if it exceeds the peak risk rank so far within the currently open 72-hour episode. A NEW_WARNING/ESCALATION following transient NORMAL/ELEVATED or ELEVATED/HIGH flapping during this episode, without a new severity peak, is RETRIGGER_WITHIN_OPEN_WINDOW_NOT_SCORED: it gets ZERO new hit/false-alarm denominator and does not reset the original expiry. Repeated unchanged ELEVATED/HIGH never creates a fresh alert or extends expiry. Each fresh episode's clock starts at the original accepted issuance, and a separate eligible event can start after the 72-hour episode expires. Candidate escalations inside the same episode are correlated, not independent observations for inference. Initial ELEVATED without a trustworthy prior is LEFT_CENSORED, not a successful alert. Degraded or missing status breaks transition proof.

The baseline price is the first FULLY post-issue completed hourly BTC close, not a tradeable quote. The partly overlapping issue-hour low is excluded to prevent hindsight. For each horizon, only the correctly bounded fully completed hourly-close grid can yield a hit or false alarm. Missing hours yield UNKNOWN. Undue horizons yield PENDING. Since this conservative construction omits the partially overlapping first hour, it cannot claim precise early-warning sensitivity or executable protection. Source availability at original provider first-known time remains UNKNOWN.

## Prior work and limits

Existing M6_WARNING_EVENT_OUTCOME_v1 follows 24h, 72h, 7d, 14d and 30d warning-related market paths, but 14d/30d descriptive outcomes must not be scored as short-horizon forecast success. Existing Task 2 R1 first-known admission 0/11 remains. Existing #1850 rebound quality is separate from downside warning detection. The published 14d audit showed 143/149 ELEVATED risk states and 10/24 directional 12h wins, exactly matching simple frozen BTC momentum on matched clocks, but this cannot establish a time-boxed warning edge.

The new script scripts/learning/pullback_warning_timeliness_shadow.py is a read-only evaluator. It is included in the existing scripts/learning/compass_rolling_14d_audit.py output under pullback_warning_timebox_shadow, with three independent time-box outcome fields, transparency around PENDING/UNKNOWN and repeated states, original file SHA256 lineage, and null certified predictive skill. Original issued freezes, market prices, new model weights, alarm displays and portfolio actions are not modified.

## Forward scientific promotion requirements

1. Verify each original source first-known, immutable issuance, consumer delivery time and valid no-hindsight signal eligibility BEFORE using it for a prospective forecast score.
2. Freeze an untouched future cohort after reviewer-accepted experiment specification. Test 6-8 weeks or longer if not enough independent warnings are issued. Avoid claiming success from a small number of events.
3. Compare same-clock alert budgets against persistence, permanently ELEVATED, independent no-alert slots and matched naive control. Count misses, all non-warning market periods, false alarms per 30d, time-to-event, lead time, and warning expiry. Do not cherry-pick only actual alert rows.
4. Purge episode overlap within at least 72 hours; distinguish multiple alerts for one shock, portfolio horizon and ETH/BTC dependent inputs. Count all attempted variations, including null results.
5. Evaluate pre-specified decision utility net of executable spread, fees and missed rebounds. WAIT for new entries is not a protective SELL on existing holdings.
6. Run an independent review before any effect on official HIGH 4/5, distribution risk, trader notifications, thresholds, Master Monday, Cycle Navigator or portfolio execution. No automatic reweighting.

## Fail-closed invariants

Historical descriptive hit rate is NOT a calibrated probability or certified economic edge. First-known and true delivery are unverified. A long-lived ELEVATED state cannot get an unlimited-duration success label. Optional report execution cannot block original official outcome maturation. New alerts, external notifications, sell/buy instructions and portfolio automation are out of scope. Unknown or censored data must not be treated as absence of a market event.

## Grok Bridge #113 independent adversarial P1 disposition

Grok reproduced 72 apparent NEW_WARNING triggers across six days of alternating NORMAL/ELEVATED for one later BTC drop, plus 40 repeated HIGH/ELEVATED escalation candidates. These synthetic cases proved the original 33/33 test run did not establish proper episode-level deduplication. The researcher now retains a monotonic per-72h episode peak, suppresses within-window retriggers, and tests the exact negative permutations, a genuine higher-severity escalation, expiry and a truly new later episode. This repair changes only research outcome accounting, not the original risk classifier or any trading instruction. A green test still does not establish prospective, actionable edge.

## Addendum, 2 December 2026: STORMWATCH SW1 (admission repair and shadow PROTECT REVIEW band)

Owners unchanged: #1553, #1596, #1827. The price comparator belongs to the existing M6 warning-event outcomes (`scripts/learning/m6_warning_event_outcomes.py`). Research only. No new cron, classifier, threshold, alert display, sell rule or trade authority. The original text above is not edited.

**Admission repair.** The rule above says "Degraded or missing status breaks transition proof". The evaluator checked the tracker's `data_quality` but not the freeze's own top-level `data_status`. It now requires `data_status == "OK"`, the same rule M6 `eligible_freezes` already uses. On the published 2 December rolling report (window 18 November to 2 December, 224 issuances) this moves 13 ELEVATED issuances that the producer had marked DEGRADED from admitted to unqualified (unqualified 7 to 20). No new warning existed before or after; old published reports are not rewritten.

**Shadow PROTECT REVIEW band.** A human-facing action band laid over the unchanged canonical risk state, written to the same research output under `protect_review_action_band_shadow`. It spans ELEVATED to HIGH and ends before CONFIRMED:

| Canonical state at issue | Band state |
|---|---|
| NORMAL, BUILDING | NOT_IN_BAND, whatever the price did |
| ELEVATED, price not 5% below the prior 24h peak | IN_BAND_WATCH |
| ELEVATED, price context unknown or not collected by issuance | ABSTAIN_EVIDENCE_GAP |
| ELEVATED, price at least 5% below the prior 24h peak | PROTECT_REVIEW |
| HIGH | PROTECT_REVIEW |
| CONFIRMED | PAST_BAND_CONFIRMED (the Protection Tracker's re-entry lane, never a buy signal) |

The only numeric rule is the existing M6 price-only 5% comparator in its bounded prior-24h form, with the collector clock not later than issuance. One review episode lasts the existing 72 hours; repeats inside it are counted, not re-scored, and do not move the reassessment time. An escalation from ELEVATED to HIGH inside an open review is shown as its own correlated row and does not move the time either. A canonical downgrade does not close or re-arm an episode (flapping earns nothing); only the 72 hours do.

**What is frozen and what is not.** Every PROTECT_REVIEW issuance gets an id derived from that one issuance's at-issue inputs: its freeze and the closes collected by its clock. Later prices can fill in the outcome block but cannot change the decision or its id, and the id is the same in every report that contains the issuance. Which issuance opens an episode is not frozen in the same way: it depends on the rows a report covers, so a rolling 14-day report can group the same issuances differently from the report three days later. Each report labels its grouping as its own, lists the ids of the repeats under each row, and the full-history output (scope `all`) is the reference grouping for any episode count. The decision mirrors the SELL Assessment state (currently UNAVAILABLE: no governed sell owner is bound) and the Protection Tracker re-entry state. It names no size, price or instruction: it is a prompt for a manual review.

**Evidence status.** This band was defined after reading the 18 November to 2 December window, so that window is DEVELOPMENT, not a holdout. On it (first admitted issuance per fixed UTC 12h slot, 28 slots): 12h matured 27, downside 11, band flagged 3 (2 followed by downside, 1 not), 9 downsides not flagged; 24h matured 26, downside 11, flagged 3 (3, 0), 8 not flagged; 72h matured 22, downside 10, flagged 3 (1, 2), 9 not flagged. Every flag came from the price rule on an inherited ELEVATED state, so on this window the band equals the price-only baseline and shows no added skill. Slots overlap and are not independent events. Forward evaluation starts with the first issuance after this change is on main, counts episodes from the full-history output, and joins reports by decision id. Promotion to any displayed or acted-on signal needs a separate reviewed owner decision, an executable cost model and comparison with always-HOLD and the price-only baseline on untouched forward episodes.
