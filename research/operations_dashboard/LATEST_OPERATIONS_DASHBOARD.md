# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-27T21:16:54.450112Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 2.784 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 2.11 |
| `weekly_output` | **GREEN** | FRESH | 163.21 |
| `automation_health` | **AMBER** | AMBER | 0.413 |
| `architecture_health` | **GREEN** | GREEN | 0.365 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.109 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 12.308 |
| `remediation_maturation` | **GREEN** | FRESH | 0.223 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.282 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.784 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.788 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.585 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.861 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.336 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.665 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.386 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 306.628 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.109 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **300**
- OpenAI estimated cost this month: **$9.847952 from receipts**
- Pending forecast candidates: **365**
- Experiment candidates: **1023**
- Experiment dispatch requests: **10**
- Codex-ready remediation tasks: **4**
- Needs-more-evidence items: **4**

## Incidents

Open incident references: **30**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `SHADOW_COMPASS_V2` | 51 | $3.088374 | 0 | 51 | 0 |
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 106 | $0.657461 | 0 | 106 | 0 |
| `DECISION_MISS_AUDIT` | 26 | $0.475861 | 0 | 26 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 8 | $0.245585 | 0 | 8 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 4 | $0.212152 | 0 | 4 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 26 | $0.174021 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 3 | $0.076298 | 0 | 3 | 0 |
| `EVIDENCE_GAP_AUDIT` | 27 | $0.075689 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_ESCALATION` | 2 | $0.030238 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `6b37bcde562c1f69165844d8d81e3e264b97cc22bdfb99c2f6f77ac9c6bcd5b6`
