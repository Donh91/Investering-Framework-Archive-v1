# Active Test Registry

**Dato:** 2026-07-11  
**Last updated:** 2026-08-31
**Status:** CANONICAL  
**Område:** forward tests / active evidence production  
**Primary folder:** `06_RESEARCH_LAB/forward_tests/`  
**Depends on:** GPT-5.6 Fresh Eyes Audit Implementation; Rule and Evidence Registry; Sensor Relationship & Incremental Value Standard  
**New-engine freeze:** ACTIVE through 2026-08-09

---

## Registry contract

This is the only active test navigation list during the 30-day engine freeze.

Every test must expose:

```text
test_id
question
status
start_time
required_fields
rows_total
valid_source_rows
valid_outcome_rows
divergence_days
benchmark
blocked_by
next_review
promotion_condition
kill_condition
owner
```

No new test may be added unless it replaces, merges or directly repairs one listed here.

The 2026-07-22 sensor relationship integration repairs T4, T6 and T8 only. It creates no new test ID and no new engine.

---

## T1 - FRLP v0.1 Range Forward Ledger

```yaml
test_id: FRLP_V0_1
status: ACTIVE_FORWARD_TEST
question: Does the official CN range or human adjustment beat DUMB_1_5 and DUMB_2_0 on forward verified rows?
start: CN_15
required_fields: [frozen_official_range, frozen_dumb_1_5_range, frozen_dumb_2_0_range, independently_verified_actual_high_low, winkler_scores, adjustment_alpha]
rows_total: PENDING_REGISTRY_SYNC
valid_source_rows: PENDING_REGISTRY_SYNC
valid_outcome_rows: PENDING_REGISTRY_SYNC
benchmark: DUMB_1_5_AND_DUMB_2_0
blocked_by: NONE_FOR_NEW_FORWARD_ROWS
next_review: WEEKLY
promotion_condition: sustained baseline outperformance under FRLP rules
kill_condition: apply existing K1_K8; suspend human adjustment if it continues to lose
owner: CYCLE_NAVIGATOR_RESEARCH_LAB
```

## T2 - BTC Partial versus WAIT

```yaml
test_id: GATE_BTC_PARTIAL_FT_1
status: ACTIVE_NEEDS_ROWS
question: Does partial BTC permission improve opportunity-cost-adjusted performance versus full WAIT without unacceptable drawdown?
required_fields: [timestamped_framework_state, WAIT_action, BTC_partial_action, actual_decision_divergence, return, max_adverse_excursion, max_favorable_excursion, drawdown, opportunity_cost, false_permission_cost]
rows_total: 1_INITIALIZATION_ROW
valid_source_rows: 0_AT_AUDIT
valid_outcome_rows: 0_AT_AUDIT
divergence_days: 0_AT_AUDIT
benchmark: WAIT
blocked_by: NONE_FOR_BTC_ONLY_ROWS
next_review: DAILY_ROW_CAPTURE_WEEKLY_REVIEW
promotion_condition: repeated valid divergence with superior risk-adjusted outcome
kill_condition: suspend if no decision divergence during the fixed observation window or if drawdown cost dominates
owner: GOVERNANCE_RESEARCH_LAB
```

## T3 - Graduated Alt Deployment

```yaml
test_id: GRADUATED_DEPLOYMENT_V1_1
status: DATA_BLOCKED
question: Can staged alt deployment reduce false negatives without materially increasing fake-rotation loss?
required_fields: [breadth, BTC_D, ETHBTC, stablecoin_deployment, alt_proxy, fake_rotation_density]
rows_total: 0_VALID
valid_source_rows: 0
valid_outcome_rows: 0
benchmark: WAIT_AND_BTC_ONLY
blocked_by: [INCOMPLETE_BREADTH, INCOMPLETE_BTC_D, INCOMPLETE_DEPLOYMENT]
next_review: WHEN_REQUIRED_FIELDS_EXIST
promotion_condition: valid divergence rows and superior outcome
kill_condition: no pseudo-rows while blocked; suspend if data cannot become production-grade
owner: GOVERNANCE_RESEARCH_LAB
```

## T4 - Pullback Edge Event Outcomes

```yaml
test_id: PULLBACK_EDGE_20260708_01_OUTCOMES
status: ACTIVE
question: Did the edge detector provide market-stress value and/or tactical trim execution value, and did the state survive long enough to add information beyond the initial alert?
required_fields:
  - framework_approved_anchor
  - event_start_utc
  - event_age_hours
  - time_since_last_downgrade
  - state_survived_to_24H
  - state_survived_to_72H
  - state_survived_to_7D
  - recovery_attempt_count
  - right_censored
  - 24H_outcome
  - 72H_outcome
  - 7D_outcome
  - event_close_outcome
  - action_counterfactual
rows_total: 1_MATURED_24H_PLUS_EVENT_PATH
valid_source_rows: 1_MATURED_24H
valid_outcome_rows: 1_MATURED_24H
benchmark: NO_TRIM_HOLD_CORE
blocked_by: [72H_NOT_YET_RECONCILED, 7D_NOT_YET_MATURED_OR_RECONCILED, EVENT_CLOSE_PENDING]
next_review: AT_EACH_MATURITY
promotion_condition: main-framework ratification after sufficient maturity and evidence that duration information adds value beyond the initial alert
kill_condition: close event and stop collection after formal event close plus final row; remove duration fields if they never affect interpretation or calibration
owner: DATA_PING_GOVERNANCE
```

T4 repair rule:

```text
TIME_IN_STATE is explanatory and calibration evidence.
It does not create new pullback bands or mechanical portfolio authority.
```

## T5 - Cumulative FNP Ledger

```yaml
test_id: FNP_CUMULATIVE
status: ACTIVE_NEEDS_ROWS
question: Which locks are correct restraint and which create genuine missed opportunity?
required_fields: [frozen_horizon, asset_tier, blocked_action, benchmark_action, actual_cost, drawdown_avoided, missed_upside, final_classification]
rows_total: INSUFFICIENT
valid_source_rows: INSUFFICIENT
valid_outcome_rows: INSUFFICIENT
benchmark: WAIT_OR_EXISTING_PERMISSION
blocked_by: ROW_PRODUCTION
next_review: WEEKLY
promotion_condition: repeated source-backed divergence and stable loss function
kill_condition: redesign if horizons are not frozen or classifications are retrospective
owner: GOVERNANCE_RESEARCH_LAB
```

## T6 - Rotation Survival Forward Row

```yaml
test_id: ROTATION_SURVIVAL_FORWARD
status: QUEUED_DATA_DEPENDENT
question: Does explicit time in state and survival across ETHBTC, breadth, BTC_D, deployment and flow outperform first-cross logic after delay cost and redundancy are considered?
required_fields:
  - sequence_id
  - sequence_start_utc
  - time_in_state_days
  - right_censored
  - ETHBTC_hold_days
  - breadth_state
  - breadth_survival_days
  - BTC_D_state
  - BTC_D_survival_days
  - deployment_state
  - deployment_survival_days
  - flow_congruence
  - flow_congruence_days
  - relationship_classification
  - incremental_value_vs_first_cross
  - delay_cost
  - failure_outcome
  - exit_side_outcome
rows_total: 0_FORWARD_CONFIRMED
valid_source_rows: 0
valid_outcome_rows: 0
benchmark: FIRST_ETHBTC_CROSS
blocked_by: MULTI_AXIS_DATA_COMPLETENESS
next_review: WHEN_FIELDS_AVAILABLE
promotion_condition: lower fake rate, positive incremental value and acceptable delay in forward rows
kill_condition: kill axes with no incremental value; collapse redundant axes to one primary plus optional validation; retire test if data remains unavailable
owner: RESEARCH_LAB
```

T6 repair rules:

```text
FIRST_CROSS remains the explicit baseline.
The same named state at day 1 and day 10 is not assumed equivalent.
Right-censored active sequences remain valid source rows but not completed outcome rows.
No historical proxy percentage becomes a live threshold.
```

## T7 - TechDev Claim and Revision Ledger

```yaml
test_id: TECHDEV_CLAIM_LEDGER
status: ACTIVE_SOURCE_IMPORT_COMPLETE_BATCH_2_CONTINUATION_OPEN
question: How accurate are TechDev roadmap, timing, range and trade claims when scored separately?
source_scope:
  historical_paid_archive_batch_1: 2021-11-04_TO_2025-10-13
  historical_paid_archive_batch_2: 2022-03-06_TO_2025-02-09
  later_issue_sequence: ISSUES_81_TO_95
  topping_signal_sequence: UPDATES_1_2_3_4_6_7_8
source_documents_accounted_for: 141
exact_duplicate_upload_copies_ignored: 72
required_fields: [claim_id, issue_date, original_claim, target, time_window, invalidation, revision, final_outcome, timing_error, range_error, trade_result_if_applicable, framework_action_impact]
rows_total: 186_SOURCE_BACKED_CLAIM_ROWS_PLUS_7_HISTORICAL_SIGNAL_SNAPSHOTS
valid_source_rows: 186_UNSCORED
valid_outcome_rows: 0
scored_rows: 0
benchmark: CATEGORY_SPECIFIC_SIMPLE_TIME_RANGE_AND_ACTION_BASELINES
blocked_by: [VERIFIED_ACTUALS_METHOD_NOT_FROZEN, CATEGORY_SCORING_METHOD_NOT_FROZEN]
next_review: NEW_SOURCE_BATCH_OR_SCORING_PROTOCOL_FREEZE
promotion_condition: enough original-source rows and verified outcomes for category-specific calibration
kill_condition: none for archive continuity; reduce framework weight if calibrated results are poor
owner: RESEARCH_LAB
source_manifests:
  - 08_SOURCE_MATERIAL/techdev/2026-07-11__techdev-historical-paid-archive-batch-1__source-manifest.md
  - 08_SOURCE_MATERIAL/techdev/2026-07-11__techdev-historical-paid-archive-batch-2__source-manifest.md
continuation_handoff: 00_ARCHIVE_CONTROL/2026-07-11__techdev-historical-archive-continuation-handoff-batch-2.md
```

Rules for T7:

```text
Roadmap, timing, range, trade and framework-action impact remain separate.
Original claims and later revisions remain side by side.
Historical source ingestion does not change live gates or portfolio action.
Invalidation drift, analogy flexibility and correlated confluence are metadata flags, not scores.
Author-reported backtests remain unverified until independently reproduced.
Mechanical signal outcomes and discretionary overrides must be separated.
```

## T8 - Multi-Ping Aggregation Value

```yaml
test_id: MULTI_PING_AGGREGATION_VALUE
status: QUEUED
question: Does 3-4 ping aggregation reduce false flips versus latest ping alone while adding unique information and avoiding excessive delay?
required_fields:
  - latest_ping_state
  - aggregation_state
  - eventual_framework_state
  - dependency_to_latest_ping
  - redundancy_class
  - unique_information_gain
  - false_flip_count
  - false_flip_reduction
  - delay_minutes
  - delay_cost
rows_total: 0
valid_source_rows: 0
valid_outcome_rows: 0
benchmark: LATEST_PING_ONLY
blocked_by: ROW_INSTRUMENTATION
next_review: AFTER_10_ELIGIBLE_STATE_CHANGES
promotion_condition: meaningful false-flip reduction, demonstrable incremental value and acceptable delay
kill_condition: no improvement, no unique information gain, primarily redundant output or unacceptable delay
owner: DATA_PING_RESEARCH_LAB
```

T8 repair rule:

```text
Aggregation agreement is not independent confirmation.
The feature survives only if it improves the latest-ping baseline after delay cost.
```

## T9 - Chief Reproducibility

```yaml
test_id: CHIEF_REPRODUCIBILITY
status: QUEUED_RECEIPT_VALIDATOR_AVAILABLE
question: Does the same ratified framework input produce the same action class across repeated runs/models?
required_fields: [input_packet_sha256, input_binding_status, canonical_commit_sha, receipt_id, three_lane_actions, lane_3_state, lane_3_warning, rationale_tags, data_quality_tags, producer_model, interpreted_at_utc]
rows_total: 0
valid_source_rows: 0
valid_outcome_rows: 0
benchmark: EXACT_MATCH_AND_ALLOWED_VARIANCE
blocked_by: CONTROLLED_REPLAY_FIXTURES_NOT_CREATED
next_review: AFTER_10_PACKETS
promotion_condition: stable action class with bounded wording variation
kill_condition: merge Chief into deterministic mapping if reproducibility is poor
owner: GOVERNANCE_RESEARCH_LAB
```

T9 uses the Action Compass receipt shape and validator, but controlled reproducibility replays remain a separate future fixture procedure. Real-world duplicate packets, `DUPLICATE_NOOP` events and `NOT_PERSISTED` interpretations are not new decision rows. This does not create a second receipt type, new test ID, market score, warning-to-action mapping or portfolio authority.

## T10 - Archive Lineage Integrity

```yaml
test_id: ARCHIVE_LINEAGE_INTEGRITY
status: ACTIVE
question: Can every official forecast be traced from source Master Monday through ratification, CN handoff, actual and score?
required_fields: [forecast_id, source_master_monday, ratification_receipt, CN_handoff, verified_actual, score_row]
rows_total: W28_GAP_DETECTED
valid_source_rows: PENDING_REPAIR
valid_outcome_rows: PENDING_REPAIR
benchmark: COMPLETE_LINEAGE
blocked_by: W28_RATIFIED_SOURCE_UNRESOLVED
next_review: IMMEDIATE_AND_WEEKLY
promotion_condition: 100_percent lineage for official scored rows
kill_condition: none; incomplete rows remain unscored
owner: ARCHIVE_MASTER_MONDAY_GOVERNANCE
```

## T11 - Shared Row Model Tournament

```yaml
test_id: SHARED_ROW_MODEL_TOURNAMENT_V1
status: QUARANTINED_P0_REPAIR
question: Which frozen candidate stack preserves the most incremental decision information on identical prospective rows after dependence, tail-risk, robustness and complexity accounting?
canonical_exception: EXISTING_RESEARCH_TEST_REGISTRATION_REPAIR_APPROVED_2026_08_23
start: PENDING_NEW_POST_REPAIR_ELIGIBILITY_FLOOR
prior_floor: 2026-08-23T04:50:00Z
prior_floor_status: QUARANTINED_NO_ELIGIBLE_ROWS_CREATED
required_fields:
  - identical observation_timestamp_utc and information_cutoff_utc
  - immutable row-time source bindings and content hashes
  - exact owner, provider, contract and transform versions
  - complete 168-hour ETHBTC continuity
  - point-in-time breadth membership and owner receipt
  - three distinct chronological settled BTC.D prints
  - immutable candidate decisions
  - prospective context block and catalyst tags
  - row-time baseline and append-only outcome bindings
  - explicit missingness, event clustering and effective n
rows_total: 0
valid_source_rows: 0
valid_outcome_rows: 0
divergence_days: 0
benchmark: C07_SIMPLE_3_ON_MATCHED_POST_ACTIVATION_ROWS
blocked_by:
  - P0_BREADTH_OWNER_BOUNDARY
  - P0_SAME_CUTOFF_ENFORCEMENT
  - P0_CORE_TRANSFORM_COVERAGE
  - P0_ROW_TIME_OUTCOME_BINDING
  - P0_CONTEXT_ROBUSTNESS_REACHABILITY
next_review: AFTER_P0_IMPLEMENTATION_AND_NEGATIVE_CONTROL_PASS
promotion_condition: separate governance review after sufficient independent matched prospective evidence, uncertainty, holdouts and tail accounting
kill_condition: keep quarantined if source bindings, causal timing, matched candidate eligibility or outcome immutability cannot be made reproducible
owner: RESEARCH_LAB_GOVERNANCE
research_root: 06_RESEARCH_LAB/shared_row_model_tournament_v1
authority: RESEARCH_ONLY_NON_CANONICAL
```

T11 registration repairs the missing Active Test Registry binding for an already implemented research-only test. It does not create a new engine, change market semantics, authorize portfolio action or validate the tournament. The first valid row requires a separately merged P0 implementation, passing negative controls and a new future eligibility floor after post-repair owner evidence exists.

## T12 - Intraday Direction Confidence Calibration

```yaml
test_id: INTRADAY_DIRECTION_CONFIDENCE_V1
status: ACTIVE_REGISTRATION_REPAIR_WARMUP
question: Can frozen shadow UP/DOWN/NO_EDGE forecasts for BTC and ETH at 1H, 4H and 24H become empirically calibrated and beat a no-skill probability baseline without look-ahead, false precision or portfolio authority?
canonical_exception: EXISTING_INTRADAY_RESEARCH_OWNER_REGISTRATION_REPAIR_APPROVED_2026_08_31
start: FIRST_CANONICAL_MAIN_RUN_AFTER_REGISTRATION_MERGE_AND_VALIDATOR_PASS
prior_rows_status: PRE_REGISTRATION_QA_OR_INITIALIZATION_NOT_FORWARD_EVIDENCE
required_fields:
  - issued_at_utc
  - source_candle_open_utc
  - source_price_observation_utc
  - source_observation_semantics
  - horizon_hours
  - due_at_utc
  - target
  - frozen_direction
  - start_value
  - evidence_agreement_pct
  - calibration_key
  - frozen_calibrated_probability_pct
  - exact_due_end_value
  - actual_direction
  - result
  - brier_score_when_probability_exists
  - exact_due_evidence_source
  - authority_shadow_only
rows_total: 0_POST_REGISTRATION
valid_source_rows: 0
valid_outcome_rows: 0
divergence_days: 0
benchmark: NO_SKILL_DIRECTION_PROBABILITY_0_50_BRIER_0_25
blocked_by: WARMUP_AND_POST_REGISTRATION_FORWARD_ROWS
next_review: AFTER_20_INDEPENDENT_SCORED_OUTCOMES_OR_WEEKLY_STATUS
promotion_condition: no automatic promotion; separate governance review only after sufficient independent prospective evidence shows calibration and Brier improvement versus the no-skill baseline across relevant target/horizon groups, with no causal-timing, lineage or authority failures; 99 percent wording remains separately gated by the owner high-assurance contract
kill_condition: immediately suspend affected rows or the test on look-ahead, candle-open-as-observation leakage, later-price substitution, unregistered prospective rows, frozen-field mutation, probability display before its calibration gate, automatic signal reweighting or portfolio authority; retire or redesign groups that remain no-skill after strong prospective calibration maturity
owner: INTRADAY_EXECUTION_RESEARCH_GOVERNANCE
ledger_owner: 04_MARKET_LEARNING/intraday_execution/config.json
prediction_ledger: 04_MARKET_LEARNING/intraday_execution/direction_predictions/
outcome_ledger: 04_MARKET_LEARNING/intraday_execution/direction_outcomes/
validator_path: scripts/intraday_execution/validate_direction_confidence.py
scorer_path: scripts/intraday_execution/shadow_direction_confidence.py
authority: SHADOW_ONLY_RESEARCH_NON_CANONICAL
```

T12 is a registration repair for the already implemented intraday execution research owner. It does not create a new engine, sensor, market state, action vocabulary, signal weight or portfolio authority. No branch-era QA artifact counts as prospective evidence. The first eligible row must be produced on canonical main after this registration and its validator are merged. `NO_EDGE` is an allowed abstention and is not counted as a directional hit. Evidence agreement is descriptive and may not be presented as calibrated probability.


## T13 - Alpha Lab Prospective Edge Experiments E1/E3/E4

```yaml
test_id: ALPHA_LAB_PROSPECTIVE_EDGE_V1
status: ACTIVE_REGISTRATION_REPAIR_PENDING_AUTOMATION
canonical_exception: EXISTING_ALPHA_LAB_EXECUTION_PACKET_1134_REGISTRATION_REPAIR_APPROVED_2026_09_19
question: Can the already-created Alpha Lab E1 disclosed-address/deployer, E3 delta-publish and E4 dev-buy OOS challengers survive prospective, leakage-safe falsification without creating a parallel scanner, scorer or ledger engine?
parent_owner: ISSUE_1087
execution_packet: ISSUE_1134
required_fields:
  - exact preregistration identity and spec hash
  - frozen start/end before outcome
  - source/code/eligibility/metric/benchmark/kill hashes
  - provider identity plus requested/returned coverage and data health
  - append-only eligibility/exclusion and observation identity
  - exact private commit/path/hash binding for restricted rows
  - machine verdict with UNKNOWN distinct from zero/absence
rows_total: 0_POST_REGISTRATION
valid_source_rows: 0
valid_outcome_rows: 0
divergence_days: 0
benchmark: EXPERIMENT_SPECIFIC_FROZEN_BASELINE
blocked_by:
  - REGISTRATION_PR_NOT_MERGED
  - PROOF_SUPERVISOR_V2_NOT_MERGED
  - E1_E3_E4_PREREGISTRATIONS_NOT_YET_FROZEN
next_review: AFTER_FIRST_VALID_ROW_AND_AT_EACH_MAJOR_GATE
promotion_condition: no automatic promotion; each sub-experiment must satisfy its frozen prospective gate and then survive separate Research Lab red-team/governance review
kill_condition: kill affected evidence on hindsight, frozen-field mutation, cohort-selection leakage, denominator mismatch, missing-to-zero conversion, unproven coverage or lineage break; E3 additionally kills VERIFIED-before-public after >=30 eligible rows when median delta_publish is worse than the frozen external-edge budget; E4 cannot promote from discovery sample and requires fresh OOS lift >=1.5x with uncertainty and healthy data
owner: MEME_ALPHA_SUPERVISOR_WITH_PROSPECTIVE_EVIDENCE_LEDGER
ledger_contract: 06_RESEARCH_LAB/alpha_lab/ALPHA_LAB_PROSPECTIVE_EDGE_EXPERIMENTS_v1.json
validator_path: 06_RESEARCH_LAB/alpha_lab/tools/validate_alpha_prospective_edge_v1.py
private_ledger_root: Donh91/secrets/private_research/memes_alpha/prospective_edge_v1/
public_receipt_root: 06_RESEARCH_LAB/alpha_lab/prospective_edge_v1/receipts/
authority: RESEARCH_ONLY_NO_PORTFOLIO_NO_TRADING_NO_AUTO_PROMOTION
```

T13 is a registration repair for the already-open #1134 child execution packet of #1087. It creates no new market engine, scanner, scorer, wallet sensor, forecast owner or portfolio authority. E2 remains HOLD. The public control plane stores only contracts and provider-value-free provenance receipts; restricted observation values remain in `Donh91/secrets`. A valid row is not proof of edge.

## T14 - Kompas Live Path Retrospective Calibration

```yaml
test_id: KOMPAS_LIVE_PATH_CALIBRATION_V1
status: REGISTERED_RETROSPECTIVE_CALIBRATION
canonical_exception: OWNER_DECISION_2026_11_30_SCORE_LIVE_BRIDGE_173_COMMENT_7285143735_AGENTS_SECTION_4
question: Does the remembered Kompas live path's day direction (Challenger B p_up per target day) beat a no-skill 0.25 Brier, and does it beat the frozen weekly forecast's day direction on the same asset-days?
start: FIRST_MEMORY_SNAPSHOT_AT_OR_AFTER_THE_REGISTRATION_FLOOR_NO_BACKFILL
registration_floor: written once by the first scoring run on main after this entry is merged (eligible_from_utc is that run's real clock); memory rows issued earlier are never scored
prior_rows_status: MEMORY_ROWS_ISSUED_BEFORE_THE_REGISTRATION_FLOOR_ARE_NEVER_SCORED
unit: one remembered live snapshot x one target UTC day x one asset (BTC, ETH); outcome 1[close at the target day end > snapshot P0]; scored from the first full hour after issue with a full hourly census of at least 6 bars (Challenger A/B registered day rules)
required_fields:
  - snapshot row_sha256, issue_hour_utc and issued_at_utc from KOMPAS_LIVE_WEEK_MEMORY_v1
  - target_end_utc and scored_from_utc
  - scored_at_utc (writer clock at append)
  - realized close, low and high from the verified hourly census
  - up and brier (Challenger B scorer), interval_score and range_covered (Challenger A functions)
  - frozen weekly comparison where the freeze exists, with its sha256
rows_total: 0_POST_REGISTRATION
valid_source_rows: 0
valid_outcome_rows: 0
divergence_days: 0
metric: asset-day Brier of the remembered Challenger B p_up against 1[close > P0], computed by the imported Challenger B scorer; descriptive interval score of the remembered live frame (Challenger A range family, q 0.5) at alpha 0.5 normalized by P0, and its range coverage against nominal 0.5, where the frame exists
benchmark: NO_SKILL_DIRECTION_PROBABILITY_0_50_BRIER_0_25
secondary_benchmark: FROZEN_WEEKLY_FORECAST_DAY_DIRECTION_SAME_ASSET_DAY
secondary_benchmark_rule: where CYCLE_NAVIGATOR_FORECAST_FREEZE exists for the target day's ISO week, its daily_price_path expected_close against the same snapshot P0 as a hard 0/1 direction, Brier on the same asset-day outcome, and its daily_range_plan band at the same alpha for the interval score; compared only when the freeze passes Challenger A's first_in_main proof (single unchanged first-parent introduction on main, working bytes equal) and that first-main clock precedes the scored window; otherwise not compared, never imputed
point_in_time_rules:
  - only snapshots issued before their target day's close are scored
  - a target day is scored only after it has fully closed, from bars closed by the scoring clock
  - each snapshot x target day is scored exactly once; the score ledger is append-only and hash-chained
  - a score is written within 48 hours of the target close (Challenger A first-maturity grace) or never; after that the row is an abstention that carries no number
  - abstentions are mechanical (short first day, missing model probability, close tie, grace window missed); an abstention before the grace window ends is refused
  - late, duplicate, premature, out-of-order or tampered rows and any broken memory or score chain are refused and nothing is appended
  - work resumes from ledger state, not a clock window: a memory week stays open until every key is scored or mechanically abstained, and only then is it recorded in an append-only settlement log; settlement claims are re-proven at every projection
min_n_before_any_claim: 8 matured (closed at the projection clock) ISO week clusters and 100 distinct scored target asset-days inside them; hourly re-issuances overlap heavily, so snapshot-level counts are descriptive only and the claim unit is the equal-weight mean per target asset-day, clustered by ISO week
round3_exclusion: NOT_APPLICABLE_INPUTS_ARE_PUBLIC_HOURLY_SPOT_AND_THE_VERIFIED_OFFICIAL_COMPASS_POINTER; any Round 3 input voids the affected rows
blocked_by: [REGISTRATION_PR_NOT_MERGED, HOURLY_WRITER_PR_2421_NOT_MERGED]
next_review: AFTER_8_MATURED_WEEK_CLUSTERS_OR_WEEKLY_STATUS
promotion_condition: none; no automatic promotion and no decision, trading or promotion authority at any N; after the minimum N a result may only inform a separate governance review
kill_condition: suspend scoring and void the affected rows on any point-in-time violation above, a recomputed instead of remembered probability, a frozen-field mutation, or any live number or score reaching a decision, trading or promotion lane (that also voids the AGENTS.md section 4 Kompas live exception); after the minimum N, if the live mean Brier by target day is not below 0.25 in at least 7 of the first 8 non-tied matured week clusters (the Challenger B one-sided sign rule), record LIVE_DIRECTION_UNPROVEN and keep the live tilt described as untested; if it is above 0.25 in 6 or more of those 8 clusters, recommend removing the tilt from the live display
owner: KOMPAS_LIVE_RESEARCH_DISPLAY (scripts/cycle_navigator/build_kompas_live_path.py)
memory_ledger: 05_CYCLE_NAVIGATOR/kompas_live_week_memory/
score_ledger: 05_CYCLE_NAVIGATOR/kompas_live_week_memory/calibration/
validator_path: scripts/cycle_navigator/kompas_live_calibration.py
scorer_path: scripts/research/task2_challenger_b_kompas_tilt_v1.py
interval_scorer_path: scripts/research/task2_challenger_a_sqrt_t_vol_band_v1.py
public_projection: kompas-live-week.json score block, aggregates only, labelled research calibration, not authority
authority: RESEARCH_CALIBRATION_ONLY_NO_DECISION_NO_TRADING_NO_PROMOTION
```

T14 implements the owner decision of 2026-11-30 (Bridge #173, comment 7285143735: "Ja, scor live"). It scores what the registered Kompas live display already issued and remembered. It creates no new forecast, engine, scorer or ledger owner, and it reuses the Challenger B and Challenger A scorers by import. It is kept strictly apart from Challenger B's single confirmatory 8-week analysis: overlapping hourly re-issuances are calibration evidence, never a second confirmatory test. The frozen weekly forecast is unchanged. No live number, and no score of one, may reach a trade or decision authority.


---

## Review cadence for relationship learning

```text
NEW_SENSOR_OR_NEW_WEIGHT:
  mandatory relationship and incremental-value audit

20_TO_30_NEW_ELIGIBLE_OUTCOME_ROWS:
  relationship, survival and baseline review

MATERIAL_REGIME_SHIFT:
  family-specific drift review

QUARTERLY:
  latent-factor compression and simplification review

WEEKLY_MASTER_MONDAY:
  status and new flags only, not a mandatory full mathematical rerun
```

---

## Freeze enforcement

```text
NEW_TEST_WITHOUT_REGISTRY_ENTRY: FORBIDDEN
DATA_BLOCKED_PSEUDO_ROW: FORBIDDEN
SCHEMA_CREATION_COUNTED_AS_VALID_ROW: FORBIDDEN
RETROSPECTIVE_STORY_COUNTED_AS_FORWARD_TEST: FORBIDDEN
SOURCE_ROW_COUNTED_AS_OUTCOME_ROW: FORBIDDEN
LOW_LINEAR_CORRELATION_COUNTED_AS_INDEPENDENCE: FORBIDDEN
ALIGNED_SENSOR_COUNT_COUNTED_AS_UNIQUE_CONFIRMATION: FORBIDDEN
```

## Rolling14 daily width observation, supplemental to T14, CN and #1553

```yaml
test_id: ROLLING14_WIDTH_OBSERVATION_V1
status: PASSIVE_DESCRIPTIVE_ONLY
question: Does a prior daily volatility observation reduce native interval loss and boundary error without reducing path coverage?
owner: Official Compass Rolling14 research, research/pullback_forensics/daily_shadow.py
start_time: first immutable daily Rolling14 report on main containing this version after registration
required_fields: [generated_at_utc, fingerprints, first_main_commit_clock, original_issued_at, verified_matured_owner_outcome]
rows_total: 0_AT_REGISTRATION
valid_source_rows: 0_AT_REGISTRATION
valid_outcome_rows: 0_AT_REGISTRATION
divergence_days: 0_AT_REGISTRATION
benchmark: same issued centre and band, 90 percent of width, RV7h, RV30, Deribit public volatility index
blocked_by: [NO_PRIOR_MATCHING_INPUT, SOURCE_DRIFT, UNVERIFIED_OR_IMMATURE_OWNER_OUTCOME]
next_review: after eight closed weeks and 100 distinct paired target asset-days at earliest
promotion_condition: none
kill_condition: abstain on leakage, changed prior receipt or missing validation. Suspend on any authority change.
```

This is a repeated diagnostic inside daily Rolling14, never another forecast, experiment dispatch, score ledger or decision input. The T14 block and its registration binding above remain unchanged. Its retrospective interval breakdown uses only already admitted, matured T14 scores, validator and registered Challenger A scorer. No value is sent to any other decision or scoring system. CN uses the prior two completed ISO weeks, matching original weekly self-calibration input hashes only. T14 uses targets ending within 14 days. The overlapping reports must never be added together. Existing owner results, thresholds, display, portfolio and test conclusions remain unchanged.

On the daily reporting clock, use the preceding whole UTC hour boundary minus one hour. Commit only fingerprints of public hourly DVOL and price controls. RV7h and RV30 use the #2550 annualized RMS of 168 hourly and 30 daily log returns. At analysis require unchanged inputs from a single-introduction main report committed strictly before issuance, with bar age at most 30 hours. No missing-value replacement. This slower daily cadence is distinct from historical hourly replay. Neither Git nor collector timestamps prove first provider availability or screen delivery.

Hold the midpoint fixed. Average the original halfwidth with P0 × annual volatility × sqrt(hours from issue to target close / 8760). Use T14 snapshot P0 or the precommitted spot for CN, normalizing by T14 P0 or CN prior week close. Compare on identical rows, with a second separately paired price-only panel. Use original alpha 0.5 for T14 and 0.2 for CN. Average per asset and target date before pooling. Separate close and full path coverage, breach returning inside, width and mean absolute boundary error. Hours bins are right-closed at 12, 24, 72, 168 and 336. No winner selection, tuning, claim or automatic promotion.

Radar is a separate ex-post sensitivity within the existing timebox. First source-qualified issue per UTC 12h block, greedily drop overlap per horizon before looking at outcomes. Compare the original review band to its 5 percent price control and review with decreasing consecutive 6h BTC returns (#2550, extra hour lag). On a second common sample requiring both precommitted BTC inputs, compare review restricted to DVOL above RV30 against unrestricted review and the same price control. Report missed events, false alerts and median lead. Archive and public pilot coverage are metadata only. No private, Round 3 or substitute inputs.

Additional archive coverage only. Reuse Rebound Quality v0 on the latest 168 whole UTC hours, including exclusions. For each existing 6h, 12h and 24h grouping report the number of episodes and availability of 6h, 24h, 72h follow-up from the first candidate in that group. These are rolling, overlapping hindsight counts. No new event ledger, unique-episode claim, success rate or directional model. Show the existing entry ledger's activation and maturity counts separately from readiness.

## Rolling14 seven-day interval protocol, amendment to #2551 and #2555

**R14-7D-1, locked before collection.** This repairs the missing prospective comparison inside ROLLING14_WIDTH_OBSERVATION_V1. Keep the original descriptive panels and their separate fingerprints intact. Only the existing T14 retrospective calibration may supply admitted outcomes. No new test ID, scheduler, feed, forecast, alert, live score or decision authority. Historical development stops at registration. In particular 163 and 488 of 625 concern possible coverage on different official clocks. They contribute zero observations.

**Cohort and clocks.** Start at the first whole ISO target week whose first conditioning midnight H is strictly after the first scheduled Rolling14 report on main containing this version following approved release. Count every scheduled BTC and ETH slot, including missed reports. Each UTC midnight H selects the unique original T14 memory row with issue_hour_utc = H. Use its actual writer I = issued_at_utc in [H,H+90 min], verified row_sha256, P0 and original days[].lo/hi at exactly T = H + 168 h. Never use another issue, rounded headline, nearest bar or reconstructed snapshot. Record I, H, T and effective hours (T−I). The target date is the UTC day ending at T, grouped by the ISO week of T−1 day. Date × asset is the unit. Bind original source commit, memory introduction before T and native outcome by (row_sha256, asset, T). Require unique unaltered history and the native registered floor. All clocks UTC.

**Before any outcome.** Use only the dedicated normalized model widths frozen in the existing scheduled Rolling14 report generated at R for the next strictly future H. Select the latest scheduled report with H−24h ≤ R < H by generation before quality checks. An ambiguous tie, late or failed report or absent input is an abstention, never a fallback. Check sole first-parent main introductions, immutable report bytes, run checkout, receipt hashes and scheduled provenance for the report and dated public pilot run. Both publication seconds plus one second must precede H and the report must be present in the original issue checkout. No later quote, reconstruction, re-fetch or backfill is admissible. Preserve request time, observed time, completed-read upper bound and commit separately. Git time alone cannot establish vendor first availability. Require all used evidence known before H. No restricted inputs. Source edits, clock violations and duplicate identities quarantine the affected slots. Suspend the comparison for broken custody, method drift or a changed authority.

**Four arms, one target.** Keep the original interval [L,U] unchanged. For the other three arms fix its midpoint and set halfwidth to ((U−L)/2 + P0 × q × sqrt((T−I)/168h))/2. Reject a missing, nonfinite or nonpositive price, volatility, lower endpoint or width. q is the frozen seven-day volatility scale sigma × sqrt(168/8760), computed before H. No centre shift, clipping, fitting or horizon selection.

1. RV30 uses the existing 31 consecutive daily closes at 24 h spacing through C = floor_hour(R) − 1 h, age H−C ≤ 30 h. Require passed original market rows with valid batch ends by R. sigma is the RMS of 30 log returns times sqrt(365).
2. The negative control uses existing public DVOL closing exactly at H−168 h, divided by 100. Require a unique completed hourly OHLC bar from the already requested tape, no nearest match. This control is a persistence challenge, not an independence assumption.
3. Use only the existing normalized public PFR pilot at the report checkout. Require its latest pointer, exact archived bytes and hash, two successful bound source receipts per asset, original observation A ≤ R and 0 ≤ H−A ≤ 24 h. Use #2555 identity and consistency validation. Select nearest common BTC/ETH expirations E1 < T < E2 before leg quality checks. Each distance must be <168 h and the whole gap ≤168 h. No extrapolation, substitution or search past a failed leg. Both expiries of both assets require put and call moneyness within 0.02 inclusive of 0.90 and 1.10 respectively. For each asset Vj = ((put_IVj/100)^2 + (call_IVj/100)^2)/2. Interpolate total variance, not IV. For w = (T−E1)/(E2−E1), sigma² = ((1−w)(E1−H)V1 + w(E2−H)V2)/168h. This is a fixed two-wing proxy, not ATM volatility. Freeze model outputs, clocks and source digests only. Never copy a raw chain or provider tape.

**Outcome and denominator.** Reuse original T14 read_memory, read_scores and verified SCORED status. Require exact final close with the full 24 hourly bars of the target UTC day and original score within the native 48 h grace. Retain native abstentions, missing sources and stale or invalid evidence by reason. Repeated reports never add observations. Full cohort reports scheduled slots, original issues, matured, pending, arm availability, exclusions, abstentions, common count and fraction, distinct UTC target dates, weeks and asset-days. Show per-arm available-case descriptive statistics with their own denominators and separately repeat on the exact four-arm intersection. Break both panels down by UTC weekday, asset and missing source. Use mean close coverage, mean (upper−lower)/P0 and mean interval score. Target-day range coverage is secondary and is not full-week path coverage.

**One blinded stop.** No access to comparative results before stopping. Inspect blinded counts only at complete target-week boundaries after every included slot has a final receipt or its 48 h grace has expired. Stop at the first such boundary with at least eight closed target weeks, 100 distinct mature common asset-days, 50 unique paired calendar dates, at least 70% common coverage of all scheduled slots, at least 60% per asset and every weekday represented for each asset. No more than 12 scheduled target weeks. Until ready, or at expiry without all gates, report INSUFFICIENT_EVIDENCE. No outcome-dependent extension or second look.

**Single primary decision.** Use Challenger A interval_score at alpha 0.5 divided by snapshot P0 for the exact target close, cross-checking the unchanged arm against native loss. Lower is better. Average equally over common asset-days. Against each of original, RV30 and lagged DVOL, reduction = 1 − mean(candidate)/mean(comparator). Require ≥2% reduction against each. For uncertainty resample 10,000 replicates, each drawing circular moving blocks of 14 consecutive UTC dates until the original calendar length is reached, truncating only the last block. Use Python Random(15532555), uniform start indices in ascending calendar order, the same sampled dates for every arm, both assets and all missing slots together. Report paired percentile 95% intervals and require each one-sided Bonferroni lower bound at 0.05/3 strictly above zero. Use sorted zero-based rank floor(p × 10000). Empty replicates, nonpositive comparator means, failed integrity or unverifiable inference imply INSUFFICIENT_EVIDENCE. With valid evidence, failure of any comparison, including the lag control, yields NO_INCREMENTAL_VALUE under this rule. Otherwise QUALIFIED_FOR_REVIEW recommends independent review only. Few time blocks limit precision. No automatic promotion, weight change or trading authority. No tuning on this cohort.
