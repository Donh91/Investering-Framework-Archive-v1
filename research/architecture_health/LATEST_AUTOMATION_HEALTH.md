# Automation Production Health
Status: **RED**
Generated: `2027-01-01T13:03:01.301427Z`
Workflows: 208 local / 237 registered
Scheduled: 58
Writers: 68
GREEN / AMBER / RED: 178 / 27 / 3

## Workflow matrix
| Workflow | Lifecycle | Schedule | Writer | Last conclusion | Last run | Status | Findings |
|---|---|---:|---:|---|---|---|---|
| `adaptive-decision-miss-validation.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T03:58:30Z | **AMBER** | NO_REBASE_ABORT |
| `adaptive-evidence-gap-gate.yml` | `ACTIVE` | no | no | success | 2026-11-28T02:22:52Z | **GREEN** | None |
| `adaptive-evidence-gap.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T03:18:52Z | **GREEN** | None |
| `adaptive-gap-validation-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T10:50:12Z | **GREEN** | None |
| `adaptive-rotation-cadence.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T11:08:06Z | **GREEN** | None |
| `alpha-arc-live-replay.yml` | `ACTIVE` | no | no | success | 2026-09-16T19:33:35Z | **GREEN** | None |
| `alpha-e3-launch-window-shadow.yml` | `ACTIVE` | no | no | none | none | **GREEN** | None |
| `alpha-proof-supervisor.yml` | `ACTIVE` | no | no | success | 2026-12-27T20:56:43Z | **GREEN** | None |
| `alpha-shadow04-prospective.yml` | `ACTIVE` | yes | no | success | 2026-12-27T18:54:50Z | **AMBER** | SCHEDULE_STALE, WORKFLOW_NOT_ACTIVE |
| `api-agent-gateway-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T13:37:36Z | **GREEN** | None |
| `askr-forensic-replay.yml` | `ACTIVE` | no | no | skipped | 2026-12-09T08:20:20Z | **GREEN** | None |
| `askr-launch-sentinel.yml` | `RETIRED` | no | no | cancelled | 2026-09-18T19:11:54Z | **GREEN** | None |
| `astra-landing-zone-gate.yml` | `ACTIVE` | no | no | success | 2026-10-15T21:04:57Z | **GREEN** | None |
| `auto-trading-e2-candidate-selection-v4.yml` | `ACTIVE` | no | no | success | 2026-09-14T14:33:03Z | **GREEN** | None |
| `auto-trading-e2-candidate-selection.yml` | `ACTIVE` | no | no | success | 2026-09-14T12:58:08Z | **GREEN** | None |
| `auto-trading-e2-compiler-reliability.yml` | `ACTIVE` | no | no | success | 2026-09-14T10:39:09Z | **GREEN** | None |
| `auto-trading-e2-reproducibility.yml` | `ACTIVE` | no | no | success | 2026-09-13T22:46:04Z | **GREEN** | None |
| `automation-health-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-12-26T17:40:47Z | **GREEN** | None |
| `automation-production-health-gate.yml` | `ACTIVE` | no | no | in_progress | 2027-01-01T12:59:15Z | **GREEN** | None |
| `automation-production-health.yml` | `ACTIVE` | yes | yes | in_progress | 2027-01-01T13:00:37Z | **GREEN** | None |
| `autonomous-research-governance-gate.yml` | `ACTIVE` | no | no | success | 2026-12-03T16:24:21Z | **GREEN** | None |
| `autonomous-research-governance-loop.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T14:45:47Z | **AMBER** | SCHEDULE_STALE |
| `backtest-engine-foundation.yml` | `ACTIVE` | no | no | success | 2026-12-22T17:13:46Z | **GREEN** | None |
| `backtest-readiness-contracts.yml` | `ACTIVE` | no | no | success | 2026-12-13T19:16:10Z | **GREEN** | None |
| `backtest-wave1-2-foundation.yml` | `ACTIVE` | no | no | success | 2026-12-22T17:13:46Z | **GREEN** | None |
| `backtest-wave1-3-authority-lineage.yml` | `ACTIVE` | no | no | success | 2026-07-28T16:15:15Z | **GREEN** | None |
| `backtest-wave1-4-prospective.yml` | `ACTIVE` | yes | no | success | 2026-12-31T22:06:37Z | **GREEN** | None |
| `binance-spot-owner-manual.yml` | `ACTIVE` | no | no | success | 2026-08-01T19:31:36Z | **GREEN** | None |
| `binance-usdm-owner-manual.yml` | `ACTIVE` | no | no | success | 2026-07-31T20:51:59Z | **GREEN** | None |
| `buildwithclaude-shadow-evidence-ledger.yml` | `ACTIVE` | no | no | success | 2026-09-02T16:22:23Z | **GREEN** | None |
| `buildwithclaude-shadow-prospective-observer.yml` | `ACTIVE` | no | no | success | 2026-09-04T23:29:35Z | **GREEN** | None |
| `buildwithclaude-shadow-round1.yml` | `ACTIVE` | no | no | success | 2026-09-02T16:22:23Z | **GREEN** | None |
| `cfgi-recovery-launch-once.yml` | `ACTIVE` | no | no | success | 2026-08-23T07:25:36Z | **GREEN** | None |
| `cfgi-recovery-launch-trigger.yml` | `RETIRED` | no | no | cancelled | 2026-10-01T09:54:58Z | **GREEN** | None |
| `cfgi-v3-launch-receipt-publish.yml` | `ACTIVE` | no | yes | success | 2026-08-23T07:24:14Z | **GREEN** | None |
| `cn-precision-learning-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-12-30T13:37:09Z | **GREEN** | None |
| `cn-site-v2-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T12:44:26Z | **GREEN** | None |
| `cn-v2-edge-freeze-ci.yml` | `ACTIVE` | no | no | success | 2026-12-30T12:44:26Z | **GREEN** | None |
| `codex-intake-dispatch.yml` | `ACTIVE` | no | no | success | 2026-12-08T14:11:37Z | **GREEN** | None |
| `compass-event-refresh.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T12:22:39Z | **GREEN** | None |
| `compass-outcomes.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T11:37:17Z | **GREEN** | None |
| `compass-production-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-12-26T13:53:10Z | **GREEN** | None |
| `compass-schedule-watchdog.yml` | `ACTIVE` | yes | no | success | 2027-01-01T00:50:45Z | **AMBER** | SCHEDULE_STALE |
| `continuity-learning-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T14:58:52Z | **GREEN** | None |
| `continuity-learning-maintenance.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T03:15:05Z | **GREEN** | None |
| `cowork-historical-altseason-bundle-gate.yml` | `ACTIVE` | no | no | success | 2026-08-21T09:47:00Z | **GREEN** | None |
| `cowork-historical-altseason-bundle-receipt.yml` | `ACTIVE` | no | yes | success | 2026-08-21T09:47:59Z | **GREEN** | None |
| `cowork-historical-altseason-bundle.yml` | `ACTIVE` | no | no | success | 2026-08-21T09:47:47Z | **GREEN** | None |
| `cre-shadow-tests.yml` | `ACTIVE` | no | no | success | 2026-12-27T10:25:54Z | **GREEN** | None |
| `cross-repo-agent-context-gate.yml` | `ACTIVE` | no | no | success | 2026-12-04T09:51:56Z | **GREEN** | None |
| `cycle-navigator-autonomous-calibration-gate.yml` | `ACTIVE` | no | no | success | 2026-12-03T16:24:21Z | **GREEN** | None |
| `cycle-navigator-autonomous-calibration-loop.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T17:56:19Z | **GREEN** | None |
| `cycle-navigator-internal-precision.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T20:02:31Z | **GREEN** | None |
| `cycle-navigator-pages.yml` | `ACTIVE` | no | no | success | 2027-01-01T12:28:59Z | **GREEN** | None |
| `cycle-navigator-precision-hardening-once.yml` | `ACTIVE` | no | no | failure | 2026-09-14T14:33:59Z | **GREEN** | None |
| `cycle-navigator-precision-hardening-v2-once.yml` | `ACTIVE` | no | no | failure | 2026-09-14T14:36:54Z | **GREEN** | None |
| `cycle-navigator-precision-hardening-v3-once.yml` | `ACTIVE` | no | no | success | 2026-09-14T14:38:47Z | **GREEN** | None |
| `cycle-navigator-precision-learning-supervisor.yml` | `ACTIVE` | yes | yes | success | 2026-12-30T13:37:18Z | **GREEN** | None |
| `cycle-navigator-public-contract-gate.yml` | `ACTIVE` | no | no | success | 2027-01-01T12:08:01Z | **GREEN** | None |
| `cycle-navigator-weekly-publication.yml` | `ACTIVE` | yes | yes | failure | 2026-12-28T18:52:55Z | **RED** | LATEST_RUN_FAILED |
| `daily-capture-architecture-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T13:37:36Z | **GREEN** | None |
| `daily-compass.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T12:26:49Z | **AMBER** | SCHEDULE_STALE |
| `daily-director-shadow.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T03:02:57Z | **AMBER** | SCHEDULE_STALE |
| `daily-machine-throughput-gate.yml` | `ACTIVE` | no | no | success | 2026-12-12T19:00:43Z | **GREEN** | None |
| `daily-machine-throughput.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T04:06:20Z | **GREEN** | None |
| `daily-raw-owner-capture.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T08:20:26Z | **GREEN** | None |
| `daily-settled-etf-calibration.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T15:13:11Z | **GREEN** | None |
| `daily-slow-cycle-shadow.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T13:26:34Z | **AMBER** | SCHEDULE_STALE |
| `daily-stablecoin-liquidity.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T14:44:24Z | **AMBER** | SCHEDULE_STALE |
| `data-architecture-gate.yml` | `ACTIVE` | no | no | success | 2027-01-01T12:59:15Z | **GREEN** | None |
| `data-terminal-shadow-manual.yml` | `ACTIVE` | no | no | success | 2026-12-22T14:01:13Z | **GREEN** | None |
| `dataset-registry-gate.yml` | `ACTIVE` | no | no | success | 2026-09-04T23:12:36Z | **GREEN** | None |
| `edge001-t2-registry.yml` | `ACTIVE` | no | yes | success | 2026-10-07T19:38:36Z | **AMBER** | RECOVERING_AFTER_RECENT_FAILURES |
| `entry-signal-ledger-gate.yml` | `ACTIVE` | no | no | success | 2026-12-27T13:07:25Z | **GREEN** | None |
| `entry-signal-ledger.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T12:11:34Z | **GREEN** | None |
| `ethbtc-persistence-lifecycle.yml` | `ACTIVE` | no | yes | success | 2027-01-01T03:06:07Z | **GREEN** | None |
| `evidence-closure-gate.yml` | `ACTIVE` | no | no | success | 2026-12-12T20:35:41Z | **GREEN** | None |
| `evidence-lifecycle-observability-gate.yml` | `ACTIVE` | no | no | success | 2026-09-19T09:41:34Z | **GREEN** | None |
| `evidence-lifecycle-store-health.yml` | `ACTIVE` | yes | no | success | 2027-01-01T12:51:40Z | **GREEN** | None |
| `experiment-lifecycle-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T13:37:36Z | **GREEN** | None |
| `experiment-receipt-sync-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-12-30T11:53:49Z | **GREEN** | None |
| `external-alpha-registry-gate.yml` | `ACTIVE` | yes | no | success | 2026-12-28T16:31:32Z | **GREEN** | None |
| `fetch_btc_d_cmc_free.yml` | `ACTIVE` | no | no | success | 2026-07-12T00:09:38Z | **GREEN** | None |
| `forecast-exact-settlement-owner-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T10:50:12Z | **GREEN** | None |
| `forecast-materialization-census-gate.yml` | `ACTIVE` | no | no | success | 2026-09-18T13:21:03Z | **GREEN** | None |
| `forecast-outcome-supersession-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T10:50:12Z | **GREEN** | None |
| `forecast-ratification-throughput-gate.yml` | `ACTIVE` | no | no | success | 2026-09-18T13:21:03Z | **GREEN** | None |
| `forecast-settlement-accountability-gate.yml` | `ACTIVE` | no | no | success | 2026-11-15T10:21:17Z | **GREEN** | None |
| `forecast-skill-study-v132-gate.yml` | `ACTIVE` | no | no | success | 2026-11-15T10:21:17Z | **GREEN** | None |
| `forecast-source-temporal-provenance-gate.yml` | `ACTIVE` | no | no | success | 2026-12-25T18:25:36Z | **GREEN** | None |
| `framework-intelligence-phase1-live-shadow.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T19:13:35Z | **GREEN** | None |
| `framework-learning-operations.yml` | `ACTIVE` | yes | yes | failure | 2027-01-01T09:53:47Z | **RED** | LATEST_RUN_FAILED, NO_REBASE_ABORT |
| `framework-learning-supervisor.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T11:44:58Z | **GREEN** | None |
| `framework-metronome.yml` | `ACTIVE` | yes | no | waiting | 2027-01-01T13:00:53Z | **GREEN** | None |
| `full-architecture-1to7-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T14:58:52Z | **GREEN** | None |
| `hcel-o1-independent-verify.yml` | `ACTIVE` | no | yes | pending | 2027-01-01T13:04:11Z | **GREEN** | None |
| `historical-altseason-cfgi-enrichment.yml` | `RETIRED` | no | no | failure | 2026-08-23T05:18:07Z | **GREEN** | None |
| `historical-altseason-cfgi-publish.yml` | `ACTIVE` | no | yes | success | 2026-08-21T08:08:20Z | **GREEN** | None |
| `historical-altseason-cfgi-reservation.yml` | `RETIRED` | no | no | success | 2026-12-20T21:54:45Z | **GREEN** | None |
| `historical-altseason-cfgi-run-audit.yml` | `ACTIVE` | no | yes | success | 2026-12-20T21:39:37Z | **GREEN** | None |
| `historical-altseason-cfgi-terminal-finalize.yml` | `ACTIVE` | no | no | success | 2026-08-21T13:55:43Z | **GREEN** | None |
| `historical-altseason-cfgi-terminal-publish.yml` | `ACTIVE` | no | yes | success | 2026-08-21T13:55:57Z | **GREEN** | None |
| `historical-altseason-free-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-12-20T21:39:37Z | **GREEN** | None |
| `historical-altseason-free-publish-regression-gate.yml` | `ACTIVE` | no | no | success | 2026-08-21T13:54:37Z | **GREEN** | None |
| `historical-altseason-free-publish.yml` | `ACTIVE` | no | yes | success | 2026-12-20T21:53:02Z | **GREEN** | None |
| `historical-altseason-lab-gate.yml` | `ACTIVE` | no | no | success | 2026-12-20T21:38:54Z | **GREEN** | None |
| `historical-altseason-throughput-gate.yml` | `ACTIVE` | no | no | success | 2026-08-27T15:43:00Z | **GREEN** | None |
| `historical-research-vault-gate.yml` | `ACTIVE` | no | no | failure | 2026-11-07T16:01:22Z | **GREEN** | None |
| `hourly-sequence-capture.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T12:08:36Z | **AMBER** | HOURLY_SCHEDULE_EVENT_CREATION_GAP_24H |
| `intraday-execution-gate.yml` | `ACTIVE` | no | no | success | 2026-12-25T21:58:19Z | **GREEN** | None |
| `intraday-execution-research.yml` | `ACTIVE` | no | yes | success | 2026-08-31T00:03:54Z | **GREEN** | None |
| `ironflow-task2-source-pilot.yml` | `ACTIVE` | no | no | success | 2026-11-11T12:44:41Z | **GREEN** | None |
| `legacy-knowledge-bootstrap-gate.yml` | `ACTIVE` | no | no | success | 2026-08-04T19:08:35Z | **GREEN** | None |
| `mar_wp04c4_gate.yml` | `ACTIVE` | no | no | success | 2026-07-31T01:41:02Z | **GREEN** | None |
| `market-owner-chain-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-12-10T10:37:12Z | **GREEN** | None |
| `master-monday-precision-repair-once.yml` | `ACTIVE` | no | no | success | 2026-09-14T14:30:57Z | **GREEN** | None |
| `master-monday-preflight-gate.yml` | `ACTIVE` | no | no | success | 2026-12-30T13:37:36Z | **GREEN** | None |
| `master-monday-remaining-gaps.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T15:06:44Z | **GREEN** | None |
| `meme-alpha-clean-g3-core.yml` | `ACTIVE` | no | no | success | 2026-10-21T07:33:07Z | **GREEN** | None |
| `meme-alpha-ian-g2g3-research.yml` | `ACTIVE` | no | no | success | 2026-09-15T19:12:27Z | **GREEN** | None |
| `meme-alpha-moonshot-cohort-gate.yml` | `ACTIVE` | no | no | success | 2026-09-16T13:06:33Z | **GREEN** | None |
| `meme-alpha-moonshot-gate.yml` | `ACTIVE` | no | no | success | 2026-10-03T07:51:57Z | **GREEN** | None |
| `meme-alpha-red-causal-pair-replay.yml` | `ACTIVE` | no | no | success | 2026-09-15T20:43:39Z | **GREEN** | None |
| `meme-alpha-red-cohort-schema.yml` | `ACTIVE` | no | no | success | 2026-09-15T20:17:19Z | **GREEN** | None |
| `meme-alpha-red-detector-semantics.yml` | `ACTIVE` | no | no | success | 2026-09-15T20:39:00Z | **GREEN** | None |
| `meme-alpha-red-earliest-first-buy.yml` | `ACTIVE` | no | no | success | 2026-09-15T23:25:24Z | **GREEN** | None |
| `meme-alpha-red-first10-first-buy.yml` | `ACTIVE` | no | no | success | 2026-09-16T10:04:02Z | **GREEN** | None |
| `meme-alpha-red-scale-census.yml` | `ACTIVE` | no | no | success | 2026-09-16T01:35:46Z | **GREEN** | None |
| `meme-alpha-red-sellability-outcomes.yml` | `ACTIVE` | no | no | success | 2026-09-16T01:28:17Z | **GREEN** | None |
| `meme-alpha-red-trade-event-decode.yml` | `ACTIVE` | no | no | success | 2026-09-15T20:51:14Z | **GREEN** | None |
| `meme-alpha-red-tx-reconstruction.yml` | `ACTIVE` | no | no | success | 2026-09-15T20:31:11Z | **GREEN** | None |
| `meme-alpha-runtime-gate.yml` | `ACTIVE` | no | no | success | 2026-12-08T18:34:09Z | **GREEN** | None |
| `meme-alpha-trenches-point-in-time.yml` | `ACTIVE` | no | no | success | 2026-11-08T10:33:23Z | **GREEN** | None |
| `monthly-ai-learning-council-bootstrap-once.yml` | `ACTIVE` | no | no | success | 2026-09-03T06:03:59Z | **GREEN** | None |
| `monthly-ai-learning-council-gate.yml` | `ACTIVE` | no | no | success | 2026-12-19T23:27:59Z | **GREEN** | None |
| `monthly-ai-learning-council.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T13:08:00Z | **AMBER** | SCHEDULE_STALE |
| `native-handlekompas.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T12:22:37Z | **GREEN** | None |
| `native-market-recovery.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T13:00:03Z | **GREEN** | None |
| `native-ota-research-readback.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T08:55:26Z | **GREEN** | None |
| `okx-swap-owner-manual.yml` | `ACTIVE` | no | no | success | 2026-07-31T20:51:59Z | **GREEN** | None |
| `operations-dashboard-gate.yml` | `ACTIVE` | no | no | success | 2026-12-26T16:56:17Z | **GREEN** | None |
| `operations-dashboard.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T22:28:38Z | **AMBER** | SCHEDULE_STALE |
| `operations-recovery-launch-once.yml` | `ACTIVE` | no | no | success | 2026-08-31T16:26:39Z | **GREEN** | None |
| `owner-astra-maeve-task2-20261117.yml` | `ACTIVE` | no | no | skipped | 2027-01-01T13:04:11Z | **GREEN** | None |
| `owner-astra-mission.yml` | `ACTIVE` | no | no | skipped | 2027-01-01T13:04:11Z | **GREEN** | None |
| `owner-astra-research-program-20261116.yml` | `ACTIVE` | no | no | skipped | 2027-01-01T13:04:11Z | **GREEN** | None |
| `owner-bound-daily-director-manual.yml` | `ACTIVE` | no | no | skipped | 2027-01-01T13:04:11Z | **GREEN** | None |
| `pdf-inspector-ingestion.yml` | `ACTIVE` | no | no | success | 2026-08-02T18:16:02Z | **GREEN** | None |
| `pdlt-bootstrap-once.yml` | `EXPECTED_BLOCK` | no | no | skipped | 2026-08-10T15:36:07Z | **AMBER** | EXPECTED_BLOCK |
| `pdlt-daily-census.yml` | `EXPECTED_BLOCK` | no | no | success | 2026-09-01T23:35:24Z | **AMBER** | EXPECTED_BLOCK |
| `pdlt-discovery-once.yml` | `EXPECTED_BLOCK` | no | no | failure | 2026-08-09T19:58:23Z | **AMBER** | EXPECTED_BLOCK |
| `pdlt-maturation.yml` | `EXPECTED_BLOCK` | no | no | success | 2026-09-02T00:19:38Z | **AMBER** | EXPECTED_BLOCK |
| `pdlt-runtime-gate.yml` | `ACTIVE` | no | no | success | 2026-12-08T18:34:09Z | **GREEN** | None |
| `pdlt-v1-1.yml` | `ACTIVE` | no | no | success | 2026-12-08T18:34:09Z | **GREEN** | None |
| `phase4-no-hindsight-replay.yml` | `ACTIVE` | no | no | success | 2026-08-23T17:53:27Z | **GREEN** | None |
| `provider-budget-readback.yml` | `ACTIVE` | no | yes | success | 2027-01-01T08:22:48Z | **GREEN** | None |
| `pullback-learning-gate.yml` | `ACTIVE` | no | no | failure | 2026-09-13T09:52:24Z | **GREEN** | None |
| `pullback-learning-ledger.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T11:53:50Z | **GREEN** | None |
| `remediation-maturation-gate.yml` | `ACTIVE` | no | no | success | 2026-12-18T18:54:57Z | **GREEN** | None |
| `remediation-maturation.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T22:11:44Z | **AMBER** | SCHEDULE_STALE |
| `research-execution-coordinator.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T01:20:40Z | **GREEN** | None |
| `research-governance-smoke.yml` | `ACTIVE` | no | no | skipped | 2027-01-01T13:04:11Z | **GREEN** | None |
| `research-lab-cn-reconstructed-baseline.yml` | `ACTIVE` | no | yes | pending | 2027-01-01T13:04:11Z | **GREEN** | None |
| `research-lab-etf-decision-value-crosswalk.yml` | `ACTIVE` | no | yes | pending | 2027-01-01T13:04:11Z | **GREEN** | None |
| `research-lab-etf-pit-edge-replay.yml` | `ACTIVE` | no | yes | pending | 2027-01-01T13:04:11Z | **GREEN** | None |
| `research-lab-m6-episode-power.yml` | `ACTIVE` | no | yes | pending | 2027-01-01T13:04:11Z | **GREEN** | None |
| `research-lab-m6-spar-comparator.yml` | `ACTIVE` | no | yes | pending | 2027-01-01T13:04:11Z | **GREEN** | None |
| `research-lab-m6-t4-7d.yml` | `ACTIVE` | no | yes | pending | 2027-01-01T13:04:11Z | **GREEN** | None |
| `research-lab-sol-dispatch.yml` | `ACTIVE` | no | yes | pending | 2027-01-01T13:04:11Z | **GREEN** | None |
| `research-owner-breadth-daily.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T14:33:40Z | **AMBER** | SCHEDULE_STALE |
| `research-owner-btcd-daily.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T14:51:33Z | **AMBER** | SCHEDULE_STALE |
| `research-parallel-lanes-skill-ci.yml` | `ACTIVE` | no | no | success | 2026-11-30T11:38:08Z | **GREEN** | None |
| `research-s5-derivatives-crowding-v1.yml` | `ACTIVE` | no | no | success | 2026-11-05T11:01:27Z | **GREEN** | None |
| `rich-breadth-checkpoint.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T07:17:23Z | **AMBER** | SCHEDULE_STALE |
| `round3-contract-freeze-gate.yml` | `ACTIVE` | no | no | success | 2026-09-13T09:52:24Z | **GREEN** | None |
| `round3-v2-materialization.yml` | `ACTIVE` | no | no | success | 2026-08-23T13:17:33Z | **GREEN** | None |
| `s1-executor.yml` | `ACTIVE` | no | no | success | 2027-01-01T13:02:00Z | **GREEN** | None |
| `s1-tick-brief.yml` | `ACTIVE` | yes | no | success | 2027-01-01T13:01:46Z | **AMBER** | SCHEDULE_WITHOUT_EXPLICIT_TIMEZONE |
| `sequential-research-queue.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T15:28:41Z | **GREEN** | None |
| `shadow-admission-ai-decider.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T07:27:47Z | **GREEN** | None |
| `shadow-compass-v2-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-12-08T10:35:33Z | **GREEN** | None |
| `shadow-compass-v2.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T00:49:43Z | **AMBER** | SCHEDULE_STALE |
| `shadow-registry-autonomous-portfolio-gate.yml` | `ACTIVE` | no | no | success | 2026-08-22T19:41:03Z | **GREEN** | None |
| `shadow-registry-autonomous-portfolio-loop.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T18:12:21Z | **GREEN** | None |
| `shadow-registry-gate.yml` | `ACTIVE` | no | no | action_required | 2026-12-28T17:15:19Z | **GREEN** | None |
| `shadow-registry-weekly.yml` | `ACTIVE` | yes | no | failure | 2026-12-28T17:13:02Z | **RED** | LATEST_RUN_FAILED |
| `shared-row-prospective-evidence-loop.yml` | `ACTIVE` | yes | yes | success | 2027-01-01T04:04:11Z | **AMBER** | SCHEDULE_STALE |
| `shared-row-tournament-research-gate.yml` | `ACTIVE` | no | no | success | 2026-12-19T23:07:16Z | **GREEN** | None |
| `shared-row-tournament-weekly.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T17:48:45Z | **GREEN** | None |
| `situation-room-daily-static.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T15:17:10Z | **GREEN** | None |
| `situation-room-owner-live-gate.yml` | `ACTIVE` | no | no | failure | 2026-12-10T18:05:19Z | **GREEN** | None |
| `situation-room-shadow-bridge.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T15:40:04Z | **GREEN** | None |
| `situation-room-static-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-11-14T10:28:02Z | **GREEN** | None |
| `source-provenance-recovery-gate.yml` | `ACTIVE` | no | no | success | 2026-08-23T11:29:50Z | **GREEN** | None |
| `source-provenance-recovery-loop.yml` | `ACTIVE` | yes | yes | success | 2026-12-31T14:08:06Z | **AMBER** | SCHEDULE_STALE |
| `specialist-architecture-gate.yml` | `ACTIVE` | no | no | success | 2026-08-23T11:29:50Z | **GREEN** | None |
| `storage-health-gate.yml` | `ACTIVE` | no | no | success | 2027-01-01T12:59:15Z | **GREEN** | None |
| `sunday-market-close-and-cfgi.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T07:55:30Z | **AMBER** | RECOVERING_AFTER_RECENT_FAILURES |
| `top100-breadth-owner-manual.yml` | `ACTIVE` | no | no | success | 2026-12-12T20:35:41Z | **GREEN** | None |
| `typesafe_jev_alpha_blind_replay.yml` | `ACTIVE` | no | no | success | 2026-09-19T12:49:17Z | **GREEN** | None |
| `typesafe_jev_sanitized_smoke.yml` | `ACTIVE` | no | no | success | 2026-09-19T10:13:02Z | **GREEN** | None |
| `typesafe_jev_stress_token_benchmark.yml` | `ACTIVE` | no | no | success | 2026-09-24T21:59:23Z | **GREEN** | None |
| `unified-experimental-lifecycle-adjudication.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T18:44:56Z | **GREEN** | None |
| `validate_m3_forward_ledger.yml` | `ACTIVE` | no | no | none | none | **GREEN** | None |
| `vault-recovery-attest.yml` | `ACTIVE` | no | no | in_progress | 2027-01-01T13:06:38Z | **GREEN** | None |
| `weekly-api-calibration-shadow.yml` | `ACTIVE` | yes | yes | success | 2026-12-21T07:48:24Z | **AMBER** | NO_EMPTY_COMMIT_GUARD, NO_REBASE_ABORT, SCHEDULE_STALE |
| `weekly-raw-calibration-bridge.yml` | `ACTIVE` | yes | yes | success | 2026-12-28T08:26:45Z | **GREEN** | None |
| `weekly-sol-adversarial-review.yml` | `ACTIVE` | yes | yes | success | 2026-12-21T11:44:24Z | **AMBER** | SCHEDULE_STALE, WORKFLOW_NOT_ACTIVE |

## Blockers
- cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED
- framework-learning-operations.yml:LATEST_RUN_FAILED
- framework-learning-operations.yml:NO_REBASE_ABORT
- shadow-registry-weekly.yml:LATEST_RUN_FAILED

## Warnings
- REGISTERED_WITHOUT_LOCAL_FILE:2026-10-08-compass-source-scoped-release.yml
- REGISTERED_WITHOUT_LOCAL_FILE:_temporary-automation-health-diagnostic.yml
- REGISTERED_WITHOUT_LOCAL_FILE:_temporary-repair-one-time-writer-triggers.yml
- REGISTERED_WITHOUT_LOCAL_FILE:agent-tool-shadow-round2.yml
- REGISTERED_WITHOUT_LOCAL_FILE:cfgi-full-profile-smoke-temp.yml
- REGISTERED_WITHOUT_LOCAL_FILE:cfgi-live-smoke-temp.yml
- REGISTERED_WITHOUT_LOCAL_FILE:cn-internal-precision-bootstrap-20260914.yml
- REGISTERED_WITHOUT_LOCAL_FILE:cn-internal-precision-bootstrap-v2-20260914.yml
- REGISTERED_WITHOUT_LOCAL_FILE:cn-internal-precision-engine-once.yml
- REGISTERED_WITHOUT_LOCAL_FILE:cn-internal-precision-v2-branch-test.yml
- REGISTERED_WITHOUT_LOCAL_FILE:cn-mm-semantic-regression.yml
- REGISTERED_WITHOUT_LOCAL_FILE:cn-vnext-preview-check.yml
- REGISTERED_WITHOUT_LOCAL_FILE:cn26-refresh-once-20260914.yml
- REGISTERED_WITHOUT_LOCAL_FILE:complete-kompas.yml
- REGISTERED_WITHOUT_LOCAL_FILE:e2-artifact-byte-exact-correction.yml
- REGISTERED_WITHOUT_LOCAL_FILE:edgeonchain-e0-identity-probe-once.yml
- REGISTERED_WITHOUT_LOCAL_FILE:edgeonchain-e1-ledger-capture-once.yml
- REGISTERED_WITHOUT_LOCAL_FILE:edgeonchain-e1-retain-on-branch-once.yml
- REGISTERED_WITHOUT_LOCAL_FILE:fmos-mission-loop-sol-audit.yml
- REGISTERED_WITHOUT_LOCAL_FILE:forecast-skill-admission-gate.yml
- REGISTERED_WITHOUT_LOCAL_FILE:harness-redteam-p0-remediation-gate.yml
- REGISTERED_WITHOUT_LOCAL_FILE:historical-shadow-validation-stage1-manifest.yml
- REGISTERED_WITHOUT_LOCAL_FILE:memes-alpha-research-gate.yml
- REGISTERED_WITHOUT_LOCAL_FILE:native-market-recovery-v1-1.yml
- REGISTERED_WITHOUT_LOCAL_FILE:one-shot-cfgi-w36-rebuild.yml
- REGISTERED_WITHOUT_LOCAL_FILE:persistent-agent-runtime-readiness-gate.yml
- REGISTERED_WITHOUT_LOCAL_FILE:s1-release-control-pr.yml
- REGISTERED_WITHOUT_LOCAL_FILE:t4-microstructure-live-readback.yml
- REGISTERED_WITHOUT_LOCAL_FILE:zero-manual-feed-graduation.yml
- adaptive-decision-miss-validation.yml:NO_REBASE_ABORT
- alpha-shadow04-prospective.yml:SCHEDULE_STALE
- alpha-shadow04-prospective.yml:WORKFLOW_NOT_ACTIVE
- autonomous-research-governance-loop.yml:SCHEDULE_STALE
- compass-schedule-watchdog.yml:SCHEDULE_STALE
- daily-compass.yml:SCHEDULE_STALE
- daily-director-shadow.yml:SCHEDULE_STALE
- daily-slow-cycle-shadow.yml:SCHEDULE_STALE
- daily-stablecoin-liquidity.yml:SCHEDULE_STALE
- edge001-t2-registry.yml:RECOVERING_AFTER_RECENT_FAILURES
- hourly-sequence-capture.yml:HOURLY_SCHEDULE_EVENT_CREATION_GAP_24H
- monthly-ai-learning-council.yml:SCHEDULE_STALE
- operations-dashboard.yml:SCHEDULE_STALE
- pdlt-bootstrap-once.yml:EXPECTED_BLOCK
- pdlt-daily-census.yml:EXPECTED_BLOCK
- pdlt-discovery-once.yml:EXPECTED_BLOCK
- pdlt-maturation.yml:EXPECTED_BLOCK
- remediation-maturation.yml:SCHEDULE_STALE
- research-owner-breadth-daily.yml:SCHEDULE_STALE
- research-owner-btcd-daily.yml:SCHEDULE_STALE
- rich-breadth-checkpoint.yml:SCHEDULE_STALE
- s1-tick-brief.yml:SCHEDULE_WITHOUT_EXPLICIT_TIMEZONE
- shadow-compass-v2.yml:SCHEDULE_STALE
- shared-row-prospective-evidence-loop.yml:SCHEDULE_STALE
- source-provenance-recovery-loop.yml:SCHEDULE_STALE
- sunday-market-close-and-cfgi.yml:RECOVERING_AFTER_RECENT_FAILURES
- weekly-api-calibration-shadow.yml:NO_EMPTY_COMMIT_GUARD
- weekly-api-calibration-shadow.yml:NO_REBASE_ABORT
- weekly-api-calibration-shadow.yml:SCHEDULE_STALE
- weekly-sol-adversarial-review.yml:SCHEDULE_STALE
- weekly-sol-adversarial-review.yml:WORKFLOW_NOT_ACTIVE
