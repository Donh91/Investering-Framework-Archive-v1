# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-13T19:48:07.330707Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 2.138 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 10.023 |
| `weekly_output` | **GREEN** | FRESH | 162.027 |
| `automation_health` | **AMBER** | AMBER | 0.472 |
| `architecture_health` | **GREEN** | GREEN | 0.434 |
| `experiment_lifecycle` | **GREEN** | FRESH | 3.461 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 3.648 |
| `remediation_maturation` | **GREEN** | FRESH | 0.215 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.802 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.138 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.751 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.286 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.587 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.109 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.686 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.456 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 481.074 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 3.461 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **149**
- OpenAI estimated cost this month: **$7.058542 from receipts**
- Pending forecast candidates: **341**
- Experiment candidates: **919**
- Experiment dispatch requests: **8**
- Codex-ready remediation tasks: **12**
- Needs-more-evidence items: **16**

## Incidents

Open incident references: **14**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 22 | $1.329256 | 0 | 22 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 47 | $0.291679 | 0 | 47 | 0 |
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

Dashboard SHA-256: `ec25549790daacbac916942b2fc47c7e98aeda482e381aad1452341e3445616e`
