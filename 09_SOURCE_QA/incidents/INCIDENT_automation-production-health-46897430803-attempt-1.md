# Automation Production Health
Status: **RED**
Generated: `2026-12-02T14:00:15.986049Z`
Workflows: 207 local / 236 registered
Scheduled: 58
Writers: 68
GREEN / AMBER / RED: 163 / 43 / 1

## Workflow matrix
| Workflow | Lifecycle | Schedule | Writer | Last conclusion | Last run | Status | Findings |
|---|---|---:|---:|---|---|---|---|
| `adaptive-decision-miss-validation.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T12:07:08Z | **AMBER** | SCHEDULE_STALE |
| `adaptive-evidence-gap-gate.yml` | `ACTIVE` | no | no | success | 2026-11-28T02:22:52Z | **GREEN** | None |
| `adaptive-evidence-gap.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T11:15:27Z | **AMBER** | RECOVERING_AFTER_RECENT_FAILURES, SCHEDULE_STALE |
| `adaptive-gap-validation-gate.yml` | `ACTIVE` | no | no | success | 2026-11-28T02:22:52Z | **GREEN** | None |
| `adaptive-rotation-cadence.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T04:30:20Z | **AMBER** | SCHEDULE_STALE |
| `alpha-arc-live-replay.yml` | `ACTIVE` | no | no | success | 2026-09-16T19:33:35Z | **GREEN** | None |
| `alpha-e3-launch-window-shadow.yml` | `ACTIVE` | no | no | none | none | **GREEN** | None |
| `alpha-proof-supervisor.yml` | `ACTIVE` | no | no | success | 2026-12-01T23:24:11Z | **GREEN** | None |
| `alpha-shadow04-prospective.yml` | `ACTIVE` | yes | no | success | 2026-12-01T21:23:04Z | **AMBER** | SCHEDULE_STALE |
| `api-agent-gateway-gate.yml` | `ACTIVE` | no | no | success | 2026-11-28T20:48:23Z | **GREEN** | None |
| `askr-forensic-replay.yml` | `ACTIVE` | no | no | skipped | 2026-11-30T08:54:50Z | **GREEN** | None |
| `askr-launch-sentinel.yml` | `RETIRED` | no | no | cancelled | 2026-09-18T19:11:54Z | **GREEN** | None |
| `astra-landing-zone-gate.yml` | `ACTIVE` | no | no | success | 2026-10-15T21:04:57Z | **GREEN** | None |
| `auto-trading-e2-candidate-selection-v4.yml` | `ACTIVE` | no | no | success | 2026-09-14T14:33:03Z | **GREEN** | None |
| `auto-trading-e2-candidate-selection.yml` | `ACTIVE` | no | no | success | 2026-09-14T12:58:08Z | **GREEN** | None |
| `auto-trading-e2-compiler-reliability.yml` | `ACTIVE` | no | no | success | 2026-09-14T10:39:09Z | **GREEN** | None |
| `auto-trading-e2-reproducibility.yml` | `ACTIVE` | no | no | success | 2026-09-13T22:46:04Z | **GREEN** | None |
| `automation-health-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-12-01T13:49:38Z | **GREEN** | None |
| `automation-production-health-gate.yml` | `ACTIVE` | no | no | success | 2026-12-02T10:47:33Z | **GREEN** | None |
| `automation-production-health.yml` | `ACTIVE` | yes | yes | in_progress | 2026-12-02T13:59:12Z | **GREEN** | None |
| `autonomous-research-governance-gate.yml` | `ACTIVE` | no | no | success | 2026-11-27T18:04:21Z | **GREEN** | None |
| `autonomous-research-governance-loop.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T03:12:41Z | **AMBER** | SCHEDULE_STALE |
| `backtest-engine-foundation.yml` | `ACTIVE` | no | no | success | 2026-10-31T20:14:02Z | **GREEN** | None |
| `backtest-readiness-contracts.yml` | `ACTIVE` | no | no | success | 2026-09-05T20:39:59Z | **GREEN** | None |
| `backtest-wave1-2-foundation.yml` | `ACTIVE` | no | no | success | 2026-10-31T20:14:02Z | **GREEN** | None |
| `backtest-wave1-3-authority-lineage.yml` | `ACTIVE` | no | no | success | 2026-07-28T16:15:15Z | **GREEN** | None |
| `backtest-wave1-4-prospective.yml` | `ACTIVE` | yes | no | success | 2026-12-01T07:13:09Z | **AMBER** | SCHEDULE_STALE |
| `binance-spot-owner-manual.yml` | `ACTIVE` | no | no | success | 2026-08-01T19:31:36Z | **GREEN** | None |
| `binance-usdm-owner-manual.yml` | `ACTIVE` | no | no | success | 2026-07-31T20:51:59Z | **GREEN** | None |
| `buildwithclaude-shadow-evidence-ledger.yml` | `ACTIVE` | no | no | success | 2026-09-02T16:22:23Z | **GREEN** | None |
| `buildwithclaude-shadow-prospective-observer.yml` | `ACTIVE` | no | no | success | 2026-09-04T23:29:35Z | **GREEN** | None |
| `buildwithclaude-shadow-round1.yml` | `ACTIVE` | no | no | success | 2026-09-02T16:22:23Z | **GREEN** | None |
| `cfgi-recovery-launch-once.yml` | `ACTIVE` | no | no | success | 2026-08-23T07:25:36Z | **GREEN** | None |
| `cfgi-recovery-launch-trigger.yml` | `RETIRED` | no | no | skipped | 2026-10-02T06:26:39Z | **GREEN** | None |
| `cfgi-v3-launch-receipt-publish.yml` | `ACTIVE` | no | yes | success | 2026-08-23T07:24:14Z | **GREEN** | None |
| `cn-precision-learning-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-11-28T08:39:57Z | **GREEN** | None |
| `cn-site-v2-gate.yml` | `ACTIVE` | no | no | success | 2026-12-02T10:47:33Z | **GREEN** | None |
| `cn-v2-edge-freeze-ci.yml` | `ACTIVE` | no | no | success | 2026-11-28T20:14:54Z | **GREEN** | None |
| `codex-intake-dispatch.yml` | `ACTIVE` | no | no | success | 2026-11-20T17:32:11Z | **GREEN** | None |
| `compass-event-refresh.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T13:16:23Z | **AMBER** | SCHEDULE_STALE |
| `compass-outcomes.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T04:49:22Z | **AMBER** | SCHEDULE_STALE |
| `compass-production-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-11-28T16:31:51Z | **GREEN** | None |
| `compass-schedule-watchdog.yml` | `ACTIVE` | yes | no | success | 2026-12-02T04:54:11Z | **AMBER** | SCHEDULE_STALE |
| `continuity-learning-gate.yml` | `ACTIVE` | no | no | success | 2026-11-28T21:31:25Z | **GREEN** | None |
| `continuity-learning-maintenance.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T11:12:08Z | **AMBER** | SCHEDULE_STALE |
| `cowork-historical-altseason-bundle-gate.yml` | `ACTIVE` | no | no | success | 2026-08-21T09:47:00Z | **GREEN** | None |
| `cowork-historical-altseason-bundle-receipt.yml` | `ACTIVE` | no | yes | success | 2026-08-21T09:47:59Z | **GREEN** | None |
| `cowork-historical-altseason-bundle.yml` | `ACTIVE` | no | no | success | 2026-08-21T09:47:47Z | **GREEN** | None |
| `cre-shadow-tests.yml` | `ACTIVE` | no | no | success | 2026-11-26T18:04:56Z | **GREEN** | None |
| `cross-repo-agent-context-gate.yml` | `ACTIVE` | no | no | success | 2026-12-02T09:31:42Z | **GREEN** | None |
| `cycle-navigator-autonomous-calibration-gate.yml` | `ACTIVE` | no | no | success | 2026-11-27T18:04:21Z | **GREEN** | None |
| `cycle-navigator-autonomous-calibration-loop.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T20:21:39Z | **GREEN** | None |
| `cycle-navigator-internal-precision.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T22:37:52Z | **GREEN** | None |
| `cycle-navigator-pages.yml` | `ACTIVE` | no | no | success | 2026-12-02T13:17:24Z | **GREEN** | None |
| `cycle-navigator-precision-hardening-once.yml` | `ACTIVE` | no | no | failure | 2026-09-14T14:33:59Z | **GREEN** | None |
| `cycle-navigator-precision-hardening-v2-once.yml` | `ACTIVE` | no | no | failure | 2026-09-14T14:36:54Z | **GREEN** | None |
| `cycle-navigator-precision-hardening-v3-once.yml` | `ACTIVE` | no | no | success | 2026-09-14T14:38:47Z | **GREEN** | None |
| `cycle-navigator-precision-learning-supervisor.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T22:53:53Z | **GREEN** | None |
| `cycle-navigator-public-contract-gate.yml` | `ACTIVE` | no | no | success | 2026-12-02T10:47:33Z | **GREEN** | None |
| `cycle-navigator-weekly-publication.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T21:12:57Z | **GREEN** | None |
| `daily-capture-architecture-gate.yml` | `ACTIVE` | no | no | success | 2026-12-01T06:09:14Z | **GREEN** | None |
| `daily-compass.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T12:16:46Z | **AMBER** | SCHEDULE_STALE |
| `daily-director-shadow.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T12:39:55Z | **GREEN** | None |
| `daily-machine-throughput-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `daily-machine-throughput.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T12:21:43Z | **AMBER** | SCHEDULE_STALE |
| `daily-raw-owner-capture.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T11:45:59Z | **GREEN** | None |
| `daily-settled-etf-calibration.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T04:17:58Z | **AMBER** | SCHEDULE_STALE |
| `daily-slow-cycle-shadow.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T00:16:43Z | **AMBER** | SCHEDULE_STALE |
| `daily-stablecoin-liquidity.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T03:06:47Z | **AMBER** | SCHEDULE_STALE |
| `data-architecture-gate.yml` | `ACTIVE` | no | no | success | 2026-12-02T10:47:33Z | **GREEN** | None |
| `data-terminal-shadow-manual.yml` | `ACTIVE` | no | no | success | 2026-11-28T21:37:46Z | **GREEN** | None |
| `dataset-registry-gate.yml` | `ACTIVE` | no | no | success | 2026-09-04T23:12:36Z | **GREEN** | None |
| `edge001-t2-registry.yml` | `ACTIVE` | no | yes | success | 2026-10-07T19:38:36Z | **AMBER** | RECOVERING_AFTER_RECENT_FAILURES |
| `entry-signal-ledger-gate.yml` | `ACTIVE` | no | no | success | 2026-11-19T22:08:29Z | **GREEN** | None |
| `entry-signal-ledger.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T13:09:30Z | **AMBER** | SCHEDULE_STALE |
| `ethbtc-persistence-lifecycle.yml` | `ACTIVE` | no | yes | success | 2026-12-02T12:41:58Z | **GREEN** | None |
| `evidence-closure-gate.yml` | `ACTIVE` | no | no | success | 2026-11-19T09:58:36Z | **GREEN** | None |
| `evidence-lifecycle-observability-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `evidence-lifecycle-store-health.yml` | `ACTIVE` | yes | no | success | 2026-12-01T22:40:29Z | **AMBER** | SCHEDULE_STALE |
| `experiment-lifecycle-gate.yml` | `ACTIVE` | no | no | success | 2026-11-28T20:14:54Z | **GREEN** | None |
| `experiment-receipt-sync-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-11-17T11:52:23Z | **GREEN** | None |
| `external-alpha-registry-gate.yml` | `ACTIVE` | yes | no | success | 2026-11-30T19:05:57Z | **GREEN** | None |
| `fetch_btc_d_cmc_free.yml` | `ACTIVE` | no | no | success | 2026-07-12T00:09:38Z | **GREEN** | None |
| `forecast-exact-settlement-owner-gate.yml` | `ACTIVE` | no | no | success | 2026-11-27T14:45:12Z | **GREEN** | None |
| `forecast-materialization-census-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `forecast-outcome-supersession-gate.yml` | `ACTIVE` | no | no | success | 2026-11-17T10:50:33Z | **GREEN** | None |
| `forecast-ratification-throughput-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `forecast-settlement-accountability-gate.yml` | `ACTIVE` | no | no | success | 2026-11-15T10:21:17Z | **GREEN** | None |
| `forecast-skill-study-v132-gate.yml` | `ACTIVE` | no | no | success | 2026-11-15T10:21:17Z | **GREEN** | None |
| `forecast-source-temporal-provenance-gate.yml` | `ACTIVE` | no | no | success | 2026-11-28T02:22:52Z | **GREEN** | None |
| `framework-intelligence-phase1-live-shadow.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T21:30:05Z | **GREEN** | None |
| `framework-learning-operations.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T19:29:50Z | **AMBER** | SCHEDULE_STALE |
| `framework-learning-supervisor.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T22:59:37Z | **AMBER** | SCHEDULE_STALE |
| `framework-metronome.yml` | `ACTIVE` | yes | no | waiting | 2026-12-02T14:00:53Z | **AMBER** | SCHEDULE_STALE |
| `full-architecture-1to7-gate.yml` | `ACTIVE` | no | no | success | 2026-12-02T10:46:10Z | **GREEN** | None |
| `hcel-o1-independent-verify.yml` | `ACTIVE` | no | yes | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `historical-altseason-cfgi-enrichment.yml` | `RETIRED` | no | no | failure | 2026-08-23T05:18:07Z | **GREEN** | None |
| `historical-altseason-cfgi-publish.yml` | `ACTIVE` | no | yes | success | 2026-08-21T08:08:20Z | **GREEN** | None |
| `historical-altseason-cfgi-reservation.yml` | `RETIRED` | no | no | success | 2026-10-02T07:07:51Z | **GREEN** | None |
| `historical-altseason-cfgi-run-audit.yml` | `ACTIVE` | no | yes | success | 2026-10-02T06:50:41Z | **GREEN** | None |
| `historical-altseason-cfgi-terminal-finalize.yml` | `ACTIVE` | no | no | success | 2026-08-21T13:55:43Z | **GREEN** | None |
| `historical-altseason-cfgi-terminal-publish.yml` | `ACTIVE` | no | yes | success | 2026-08-21T13:55:57Z | **GREEN** | None |
| `historical-altseason-free-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:50:41Z | **GREEN** | None |
| `historical-altseason-free-publish-regression-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `historical-altseason-free-publish.yml` | `ACTIVE` | no | yes | success | 2026-10-02T07:07:24Z | **GREEN** | None |
| `historical-altseason-lab-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:50:18Z | **GREEN** | None |
| `historical-altseason-throughput-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `historical-research-vault-gate.yml` | `ACTIVE` | no | no | failure | 2026-11-07T16:01:22Z | **GREEN** | None |
| `hourly-sequence-capture.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T13:08:13Z | **AMBER** | HOURLY_SCHEDULE_EVENT_CREATION_GAP_24H, SCHEDULE_STALE |
| `intraday-execution-gate.yml` | `ACTIVE` | no | no | success | 2026-12-01T06:09:14Z | **GREEN** | None |
| `intraday-execution-research.yml` | `ACTIVE` | no | yes | success | 2026-08-31T00:03:54Z | **GREEN** | None |
| `ironflow-task2-source-pilot.yml` | `ACTIVE` | no | no | success | 2026-11-11T12:44:41Z | **GREEN** | None |
| `legacy-knowledge-bootstrap-gate.yml` | `ACTIVE` | no | no | success | 2026-08-04T19:08:35Z | **GREEN** | None |
| `mar_wp04c4_gate.yml` | `ACTIVE` | no | no | success | 2026-07-31T01:41:02Z | **GREEN** | None |
| `market-owner-chain-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-12-01T06:55:30Z | **GREEN** | None |
| `master-monday-precision-repair-once.yml` | `ACTIVE` | no | no | success | 2026-09-14T14:30:57Z | **GREEN** | None |
| `master-monday-preflight-gate.yml` | `ACTIVE` | no | no | success | 2026-12-02T09:31:42Z | **GREEN** | None |
| `master-monday-remaining-gaps.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T17:47:21Z | **GREEN** | None |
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
| `meme-alpha-runtime-gate.yml` | `ACTIVE` | no | no | success | 2026-11-08T10:33:23Z | **GREEN** | None |
| `meme-alpha-trenches-point-in-time.yml` | `ACTIVE` | no | no | success | 2026-11-08T10:33:23Z | **GREEN** | None |
| `monthly-ai-learning-council-bootstrap-once.yml` | `ACTIVE` | no | no | success | 2026-09-03T06:03:59Z | **GREEN** | None |
| `monthly-ai-learning-council-gate.yml` | `ACTIVE` | no | no | success | 2026-11-28T20:48:23Z | **GREEN** | None |
| `monthly-ai-learning-council.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T23:53:36Z | **AMBER** | SCHEDULE_STALE |
| `native-handlekompas.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T13:16:20Z | **GREEN** | None |
| `native-market-recovery.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T13:29:19Z | **AMBER** | SCHEDULE_STALE |
| `native-ota-research-readback.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T18:07:10Z | **AMBER** | SCHEDULE_STALE |
| `okx-swap-owner-manual.yml` | `ACTIVE` | no | no | success | 2026-07-31T20:51:59Z | **GREEN** | None |
| `operations-dashboard-gate.yml` | `ACTIVE` | no | no | success | 2026-12-01T13:30:22Z | **GREEN** | None |
| `operations-dashboard.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T23:36:19Z | **AMBER** | SCHEDULE_STALE |
| `operations-recovery-launch-once.yml` | `ACTIVE` | no | no | success | 2026-08-31T16:26:39Z | **GREEN** | None |
| `owner-astra-maeve-task2-20261117.yml` | `ACTIVE` | no | no | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `owner-astra-mission.yml` | `ACTIVE` | no | no | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `owner-astra-research-program-20261116.yml` | `ACTIVE` | no | no | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `owner-bound-daily-director-manual.yml` | `ACTIVE` | no | no | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `pdf-inspector-ingestion.yml` | `ACTIVE` | no | no | success | 2026-08-02T18:16:02Z | **GREEN** | None |
| `pdlt-bootstrap-once.yml` | `EXPECTED_BLOCK` | no | no | skipped | 2026-08-10T15:36:07Z | **AMBER** | EXPECTED_BLOCK |
| `pdlt-daily-census.yml` | `EXPECTED_BLOCK` | no | no | success | 2026-09-01T23:35:24Z | **AMBER** | EXPECTED_BLOCK |
| `pdlt-discovery-once.yml` | `EXPECTED_BLOCK` | no | no | failure | 2026-08-09T19:58:23Z | **AMBER** | EXPECTED_BLOCK |
| `pdlt-maturation.yml` | `EXPECTED_BLOCK` | no | no | success | 2026-09-02T00:19:38Z | **AMBER** | EXPECTED_BLOCK |
| `pdlt-runtime-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `pdlt-v1-1.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `phase4-no-hindsight-replay.yml` | `ACTIVE` | no | no | success | 2026-08-23T17:53:27Z | **GREEN** | None |
| `provider-budget-readback.yml` | `ACTIVE` | no | yes | success | 2026-12-02T11:47:36Z | **GREEN** | None |
| `pullback-learning-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `pullback-learning-ledger.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T05:01:39Z | **AMBER** | SCHEDULE_STALE |
| `remediation-maturation-gate.yml` | `ACTIVE` | no | no | success | 2026-11-30T21:35:38Z | **GREEN** | None |
| `remediation-maturation.yml` | `ACTIVE` | yes | yes | success | 2026-12-01T23:13:59Z | **AMBER** | SCHEDULE_STALE |
| `research-execution-coordinator.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T05:40:57Z | **AMBER** | RECOVERING_AFTER_RECENT_FAILURES |
| `research-governance-smoke.yml` | `ACTIVE` | no | no | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `research-lab-cn-reconstructed-baseline.yml` | `ACTIVE` | no | yes | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `research-lab-etf-decision-value-crosswalk.yml` | `ACTIVE` | no | yes | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `research-lab-etf-pit-edge-replay.yml` | `ACTIVE` | no | yes | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `research-lab-m6-episode-power.yml` | `ACTIVE` | no | yes | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `research-lab-m6-spar-comparator.yml` | `ACTIVE` | no | yes | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `research-lab-m6-t4-7d.yml` | `ACTIVE` | no | yes | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `research-lab-sol-dispatch.yml` | `ACTIVE` | no | yes | skipped | 2026-12-02T13:21:09Z | **GREEN** | None |
| `research-owner-breadth-daily.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T02:33:13Z | **AMBER** | SCHEDULE_STALE |
| `research-owner-btcd-daily.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T03:27:19Z | **AMBER** | SCHEDULE_STALE |
| `research-parallel-lanes-skill-ci.yml` | `ACTIVE` | no | no | success | 2026-11-30T11:38:08Z | **GREEN** | None |
| `research-s5-derivatives-crowding-v1.yml` | `ACTIVE` | no | no | success | 2026-11-05T11:01:27Z | **GREEN** | None |
| `rich-breadth-checkpoint.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T08:16:10Z | **AMBER** | SCHEDULE_STALE |
| `round3-contract-freeze-gate.yml` | `ACTIVE` | no | no | success | 2026-09-13T09:52:24Z | **GREEN** | None |
| `round3-v2-materialization.yml` | `ACTIVE` | no | no | success | 2026-08-23T13:17:33Z | **GREEN** | None |
| `s1-executor.yml` | `ACTIVE` | no | no | success | 2026-12-02T13:39:55Z | **GREEN** | None |
| `s1-tick-brief.yml` | `ACTIVE` | yes | no | success | 2026-12-02T13:29:21Z | **AMBER** | SCHEDULE_STALE, SCHEDULE_WITHOUT_EXPLICIT_TIMEZONE |
| `sequential-research-queue.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T04:41:45Z | **AMBER** | SCHEDULE_STALE |
| `shadow-admission-ai-decider.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T09:03:29Z | **GREEN** | None |
| `shadow-compass-v2-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-11-28T08:39:56Z | **GREEN** | None |
| `shadow-compass-v2.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T04:44:00Z | **AMBER** | SCHEDULE_STALE |
| `shadow-registry-autonomous-portfolio-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `shadow-registry-autonomous-portfolio-loop.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T20:31:12Z | **GREEN** | None |
| `shadow-registry-gate.yml` | `ACTIVE` | no | no | action_required | 2026-11-30T19:43:15Z | **GREEN** | None |
| `shadow-registry-weekly.yml` | `ACTIVE` | yes | no | success | 2026-11-30T19:41:49Z | **GREEN** | None |
| `shared-row-prospective-evidence-loop.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T09:28:31Z | **GREEN** | None |
| `shared-row-tournament-research-gate.yml` | `ACTIVE` | no | no | success | 2026-11-25T19:18:15Z | **GREEN** | None |
| `shared-row-tournament-weekly.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T20:13:59Z | **GREEN** | None |
| `situation-room-daily-static.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T04:28:30Z | **AMBER** | SCHEDULE_STALE |
| `situation-room-owner-live-gate.yml` | `ACTIVE` | no | no | success | 2026-11-28T21:37:46Z | **GREEN** | None |
| `situation-room-shadow-bridge.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T04:54:47Z | **AMBER** | SCHEDULE_STALE |
| `situation-room-static-bootstrap.yml` | `ACTIVE` | no | no | success | 2026-11-14T10:28:02Z | **GREEN** | None |
| `source-provenance-recovery-gate.yml` | `ACTIVE` | no | no | success | 2026-10-02T06:48:23Z | **GREEN** | None |
| `source-provenance-recovery-loop.yml` | `ACTIVE` | yes | yes | success | 2026-12-02T01:46:35Z | **AMBER** | SCHEDULE_STALE |
| `specialist-architecture-gate.yml` | `ACTIVE` | no | no | success | 2026-08-23T11:29:50Z | **GREEN** | None |
| `storage-health-gate.yml` | `ACTIVE` | no | no | success | 2026-12-02T10:47:33Z | **GREEN** | None |
| `sunday-market-close-and-cfgi.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T09:42:40Z | **AMBER** | RECOVERING_AFTER_RECENT_FAILURES |
| `top100-breadth-owner-manual.yml` | `ACTIVE` | no | no | success | 2026-11-19T09:58:36Z | **GREEN** | None |
| `typesafe_jev_alpha_blind_replay.yml` | `ACTIVE` | no | no | success | 2026-09-19T12:49:17Z | **GREEN** | None |
| `typesafe_jev_sanitized_smoke.yml` | `ACTIVE` | no | no | success | 2026-09-19T10:13:02Z | **GREEN** | None |
| `typesafe_jev_stress_token_benchmark.yml` | `ACTIVE` | no | no | success | 2026-09-24T21:59:23Z | **GREEN** | None |
| `unified-experimental-lifecycle-adjudication.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T20:57:53Z | **GREEN** | None |
| `validate_m3_forward_ledger.yml` | `ACTIVE` | no | no | none | none | **GREEN** | None |
| `weekly-api-calibration-shadow.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T10:30:57Z | **GREEN** | None |
| `weekly-raw-calibration-bridge.yml` | `ACTIVE` | yes | yes | success | 2026-11-30T10:05:04Z | **GREEN** | None |
| `weekly-sol-adversarial-review.yml` | `ACTIVE` | yes | yes | failure | 2026-11-30T15:19:38Z | **RED** | LATEST_RUN_FAILED |

## Blockers
- weekly-sol-adversarial-review.yml:LATEST_RUN_FAILED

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
- adaptive-decision-miss-validation.yml:SCHEDULE_STALE
- adaptive-evidence-gap.yml:RECOVERING_AFTER_RECENT_FAILURES
- adaptive-evidence-gap.yml:SCHEDULE_STALE
- adaptive-rotation-cadence.yml:SCHEDULE_STALE
- alpha-shadow04-prospective.yml:SCHEDULE_STALE
- autonomous-research-governance-loop.yml:SCHEDULE_STALE
- backtest-wave1-4-prospective.yml:SCHEDULE_STALE
- compass-event-refresh.yml:SCHEDULE_STALE
- compass-outcomes.yml:SCHEDULE_STALE
- compass-schedule-watchdog.yml:SCHEDULE_STALE
- continuity-learning-maintenance.yml:SCHEDULE_STALE
- daily-compass.yml:SCHEDULE_STALE
- daily-machine-throughput.yml:SCHEDULE_STALE
- daily-settled-etf-calibration.yml:SCHEDULE_STALE
- daily-slow-cycle-shadow.yml:SCHEDULE_STALE
- daily-stablecoin-liquidity.yml:SCHEDULE_STALE
- edge001-t2-registry.yml:RECOVERING_AFTER_RECENT_FAILURES
- entry-signal-ledger.yml:SCHEDULE_STALE
- evidence-lifecycle-store-health.yml:SCHEDULE_STALE
- framework-learning-operations.yml:SCHEDULE_STALE
- framework-learning-supervisor.yml:SCHEDULE_STALE
- framework-metronome.yml:SCHEDULE_STALE
- hourly-sequence-capture.yml:HOURLY_SCHEDULE_EVENT_CREATION_GAP_24H
- hourly-sequence-capture.yml:SCHEDULE_STALE
- monthly-ai-learning-council.yml:SCHEDULE_STALE
- native-market-recovery.yml:SCHEDULE_STALE
- native-ota-research-readback.yml:SCHEDULE_STALE
- operations-dashboard.yml:SCHEDULE_STALE
- pdlt-bootstrap-once.yml:EXPECTED_BLOCK
- pdlt-daily-census.yml:EXPECTED_BLOCK
- pdlt-discovery-once.yml:EXPECTED_BLOCK
- pdlt-maturation.yml:EXPECTED_BLOCK
- pullback-learning-ledger.yml:SCHEDULE_STALE
- remediation-maturation.yml:SCHEDULE_STALE
- research-execution-coordinator.yml:RECOVERING_AFTER_RECENT_FAILURES
- research-owner-breadth-daily.yml:SCHEDULE_STALE
- research-owner-btcd-daily.yml:SCHEDULE_STALE
- rich-breadth-checkpoint.yml:SCHEDULE_STALE
- s1-tick-brief.yml:SCHEDULE_STALE
- s1-tick-brief.yml:SCHEDULE_WITHOUT_EXPLICIT_TIMEZONE
- sequential-research-queue.yml:SCHEDULE_STALE
- shadow-compass-v2.yml:SCHEDULE_STALE
- situation-room-daily-static.yml:SCHEDULE_STALE
- situation-room-shadow-bridge.yml:SCHEDULE_STALE
- source-provenance-recovery-loop.yml:SCHEDULE_STALE
- sunday-market-close-and-cfgi.yml:RECOVERING_AFTER_RECENT_FAILURES
