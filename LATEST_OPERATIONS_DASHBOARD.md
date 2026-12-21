# Operations Dashboard

Overall: **RED**
Generated: `2026-12-21T12:13:07.785197Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 1.619 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 10.684 |
| `weekly_output` | **GREEN** | FRESH | 10.148 |
| `automation_health` | **RED** | RED | 0.086 |
| `architecture_health` | **AMBER** | AMBER | 0.036 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.879 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 3.112 |
| `remediation_maturation` | **GREEN** | FRESH | 15.67 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.219 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.619 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_NOT_SUCCESS | 114.282 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 23.539 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.823 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 23.38 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.864 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.775 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 153.565 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.879 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **240**
- OpenAI estimated cost this month: **$8.679654 from receipts**
- Pending forecast candidates: **355**
- Experiment candidates: **975**
- Experiment dispatch requests: **4**
- Codex-ready remediation tasks: **5**
- Needs-more-evidence items: **5**

## Incidents

Open incident references: **34**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 38 | $2.292806 | 0 | 38 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 79 | $0.486662 | 0 | 79 | 0 |
| `DECISION_MISS_AUDIT` | 20 | $0.361091 | 0 | 20 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 7 | $0.230664 | 0 | 7 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 4 | $0.212152 | 0 | 4 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 20 | $0.133981 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 3 | $0.076298 | 0 | 3 | 0 |
| `EVIDENCE_GAP_AUDIT` | 21 | $0.059815 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_ESCALATION` | 1 | $0.013912 | 0 | 1 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['daily-settled-etf-calibration.yml:LATEST_RUN_FAILED', 'daily-settled-etf-calibration.yml:REPEATED_CONSECUTIVE_FAILURES', 'daily-slow-cycle-shadow.yml:LATEST_RUN_FAILED', 'daily-slow-cycle-shadow.yml:REPEATED_CONSECUTIVE_FAILURES', 'daily-slow-cycle-shadow.yml:SCHEDULE_STALE']
- **P1** `architecture_health` - ['OWNER_COVERAGE_DEGRADED', 'ETF_OWNER_DEGRADED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `9b9e34fb7e8f59aeeb3d74acffda38d69c1e5e696c2641c1a3849be178c5d967`
