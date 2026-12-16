# Operations Dashboard

Overall: **RED**
Generated: `2026-12-16T08:04:19.385009Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 1.522 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 0.874 |
| `weekly_output` | **GREEN** | FRESH | 54.221 |
| `automation_health` | **RED** | RED | 0.312 |
| `architecture_health` | **GREEN** | GREEN | 0.273 |
| `experiment_lifecycle` | **GREEN** | FRESH | 0.874 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 10.235 |
| `remediation_maturation` | **GREEN** | FRESH | 0.233 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.072 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.522 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 5.131 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 5.568 | UNKNOWN |
| market_breadth | CHECKPOINT | MISSING_OR_DEGRADED (OWNER_CONTRACT_MISMATCH) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | - | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 5.442 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 5.108 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.768 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 541.344 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 0.874 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **178**
- OpenAI estimated cost this month: **$7.593156 from receipts**
- Pending forecast candidates: **344**
- Experiment candidates: **938**
- Experiment dispatch requests: **7**
- Codex-ready remediation tasks: **12**
- Needs-more-evidence items: **10**

## Incidents

Open incident references: **18**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 27 | $1.629198 | 0 | 27 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 58 | $0.358182 | 0 | 58 | 0 |
| `DECISION_MISS_AUDIT` | 14 | $0.249068 | 0 | 14 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 6 | $0.199794 | 0 | 6 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 3 | $0.160926 | 0 | 3 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 14 | $0.093522 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 2 | $0.049970 | 0 | 2 | 0 |
| `EVIDENCE_GAP_AUDIT` | 15 | $0.043166 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 7 | $0.002338 | 0 | 7 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['adaptive-decision-miss-validation.yml:LATEST_RUN_FAILED', 'adaptive-decision-miss-validation.yml:SCHEDULE_STALE', 'cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `98fe0b9947417710132f6472c953350786beaa9bbfd3305b04f4f26e55647580`
