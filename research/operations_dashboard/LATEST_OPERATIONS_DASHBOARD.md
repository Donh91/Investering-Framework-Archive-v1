# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-12T19:58:45.321500Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 2.485 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 8.015 |
| `weekly_output` | **GREEN** | FRESH | 138.204 |
| `automation_health` | **AMBER** | AMBER | 0.063 |
| `architecture_health` | **AMBER** | AMBER | 0.021 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.805 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 2.981 |
| `remediation_maturation` | **GREEN** | FRESH | 11.4 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.979 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.485 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 19.545 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.211 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.768 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.072 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 19.455 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.195 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 457.251 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.805 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **140**
- OpenAI estimated cost this month: **$6.890992 from receipts**
- Pending forecast candidates: **339**
- Experiment candidates: **914**
- Experiment dispatch requests: **5**
- Codex-ready remediation tasks: **11**
- Needs-more-evidence items: **10**

## Incidents

Open incident references: **14**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 20 | $1.214104 | 0 | 20 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 43 | $0.267146 | 0 | 43 | 0 |
| `DECISION_MISS_AUDIT` | 12 | $0.212051 | 0 | 12 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 3 | $0.140740 | 0 | 3 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 2 | $0.109252 | 0 | 2 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 12 | $0.080030 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 12 | $0.034950 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 1 | $0.024684 | 0 | 1 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 3 | $0.001043 | 0 | 3 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `architecture_health` - ['OWNER_COVERAGE_DEGRADED']
- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `5eb80806e15777af36d32df05c4ba88320497b062d74e7ca8fdd651f18e8b6c8`
