# Operations Dashboard

Overall: **RED**
Generated: `2026-12-20T10:22:26.363256Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 3.544 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 9.028 |
| `weekly_output` | **GREEN** | FRESH | 152.523 |
| `automation_health` | **RED** | RED | 0.066 |
| `architecture_health` | **AMBER** | AMBER | 0.035 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.745 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 2.037 |
| `remediation_maturation` | **GREEN** | FRESH | 14.349 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.374 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.544 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_NOT_SUCCESS | 88.437 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.797 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.757 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.622 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.109 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.974 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 127.72 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.745 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **227**
- OpenAI estimated cost this month: **$8.404449 from receipts**
- Pending forecast candidates: **353**
- Experiment candidates: **967**
- Experiment dispatch requests: **6**
- Codex-ready remediation tasks: **5**
- Needs-more-evidence items: **5**

## Incidents

Open incident references: **31**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 36 | $2.179068 | 0 | 36 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 75 | $0.462378 | 0 | 75 | 0 |
| `DECISION_MISS_AUDIT` | 19 | $0.342287 | 0 | 19 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 6 | $0.199794 | 0 | 6 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 3 | $0.160926 | 0 | 3 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 19 | $0.127264 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 20 | $0.056902 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 2 | $0.049970 | 0 | 2 | 0 |
| `AUTOMATION_ORCHESTRATOR_ESCALATION` | 1 | $0.013912 | 0 | 1 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED', 'daily-settled-etf-calibration.yml:LATEST_RUN_FAILED', 'daily-settled-etf-calibration.yml:REPEATED_CONSECUTIVE_FAILURES', 'daily-slow-cycle-shadow.yml:LATEST_RUN_FAILED']
- **P1** `architecture_health` - ['OWNER_COVERAGE_DEGRADED', 'ETF_OWNER_DEGRADED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `ab18c2478097359021297b33cbbaf4f0c914f526f6697b1272315f1174836e94`
