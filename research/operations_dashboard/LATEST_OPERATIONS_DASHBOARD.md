# Operations Dashboard

Overall: **RED**
Generated: `2026-12-02T14:05:44.020887Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 2.311 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.412 |
| `weekly_output` | **GREEN** | FRESH | 60.236 |
| `automation_health` | **RED** | RED | 0.091 |
| `architecture_health` | **GREEN** | GREEN | 0.022 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.408 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 18.59 |
| `remediation_maturation` | **GREEN** | FRESH | 14.832 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.096 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.311 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 9.762 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 10.965 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 5.809 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 10.628 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 9.608 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.826 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.408 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **17**
- OpenAI estimated cost this month: **$0.756505 from receipts**
- Pending forecast candidates: **321**
- Experiment candidates: **851**
- Experiment dispatch requests: **3**
- Codex-ready remediation tasks: **14**
- Needs-more-evidence items: **27**

## Incidents

Open incident references: **41**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 5 | $0.578680 | 0 | 5 | 0 |
| `SHADOW_COMPASS_V2` | 2 | $0.118398 | 0 | 2 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 5 | $0.031497 | 0 | 5 | 0 |
| `DECISION_MISS_AUDIT` | 1 | $0.017382 | 0 | 1 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 1 | $0.006786 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 1 | $0.003082 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['weekly-sol-adversarial-review.yml:LATEST_RUN_FAILED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `bdc30d1ca06b45264e5090631944b501acfd59e5ac0f2c93d0254cd6525e0754`
