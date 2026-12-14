# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-14T06:40:25.016325Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 0.13 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.343 |
| `weekly_output` | **GREEN** | FRESH | 4.823 |
| `automation_health` | **AMBER** | AMBER | 0.071 |
| `architecture_health` | **GREEN** | GREEN | 0.02 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.342 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 14.519 |
| `remediation_maturation` | **GREEN** | FRESH | 11.087 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.674 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.13 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.879 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 8.698 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.179 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 8.477 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.8 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.342 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 491.945 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.342 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **153**
- OpenAI estimated cost this month: **$7.142491 from receipts**
- Pending forecast candidates: **341**
- Experiment candidates: **924**
- Experiment dispatch requests: **11**
- Codex-ready remediation tasks: **12**
- Needs-more-evidence items: **16**

## Incidents

Open incident references: **14**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 23 | $1.394920 | 0 | 23 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 50 | $0.309965 | 0 | 50 | 0 |
| `DECISION_MISS_AUDIT` | 13 | $0.230434 | 0 | 13 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 3 | $0.140740 | 0 | 3 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 2 | $0.109252 | 0 | 2 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 13 | $0.086715 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 13 | $0.037748 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 1 | $0.024684 | 0 | 1 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 3 | $0.001043 | 0 | 3 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `21b6f554a0ae13857de27b240490655b5ea26f1aed8944000ad26bd352947c2b`
