# Operations Dashboard

Overall: **RED**
Generated: `2026-12-22T11:59:18.521180Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 2.364 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 8.498 |
| `weekly_output` | **GREEN** | FRESH | 33.917 |
| `automation_health` | **RED** | RED | 0.082 |
| `architecture_health` | **AMBER** | AMBER | 0.035 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.62 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 2.873 |
| `remediation_maturation` | **GREEN** | FRESH | 12.435 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_NOT_SUCCESS | 0.988 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.364 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_NOT_SUCCESS | 138.052 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.135 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.805 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 19.861 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 19.042 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.589 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 177.334 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.62 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **250**
- OpenAI estimated cost this month: **$8.865564 from receipts**
- Pending forecast candidates: **357**
- Experiment candidates: **983**
- Experiment dispatch requests: **8**
- Codex-ready remediation tasks: **7**
- Needs-more-evidence items: **9**

## Incidents

Open incident references: **37**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 40 | $2.411440 | 0 | 40 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 83 | $0.510758 | 0 | 83 | 0 |
| `DECISION_MISS_AUDIT` | 21 | $0.379982 | 0 | 21 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 8 | $0.245585 | 0 | 8 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 4 | $0.212152 | 0 | 4 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 21 | $0.140660 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 3 | $0.076298 | 0 | 3 | 0 |
| `EVIDENCE_GAP_AUDIT` | 22 | $0.062505 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_ESCALATION` | 1 | $0.013912 | 0 | 1 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['daily-settled-etf-calibration.yml:LATEST_RUN_FAILED', 'daily-settled-etf-calibration.yml:REPEATED_CONSECUTIVE_FAILURES', 'daily-slow-cycle-shadow.yml:LATEST_RUN_FAILED', 'daily-slow-cycle-shadow.yml:REPEATED_CONSECUTIVE_FAILURES', 'daily-slow-cycle-shadow.yml:SCHEDULE_STALE']
- **P1** `architecture_health` - ['ETF_OWNER_DEGRADED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `62f7b38ec02d11d36820bf886b178b32b5bc238de2970cfb6859044c9cbc3153`
