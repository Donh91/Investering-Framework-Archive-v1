# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-04T05:29:18.287218Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 3.468 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 7.751 |
| `weekly_output` | **GREEN** | FRESH | 99.629 |
| `automation_health` | **AMBER** | AMBER | 0.06 |
| `architecture_health` | **GREEN** | GREEN | 0.021 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.05 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 2.187 |
| `remediation_maturation` | **GREEN** | FRESH | 10.859 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.488 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.468 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.533 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.606 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.411 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.314 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.435 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.209 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.05 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **39**
- OpenAI estimated cost this month: **$2.257514 from receipts**
- Pending forecast candidates: **325**
- Experiment candidates: **861**
- Experiment dispatch requests: **8**
- Codex-ready remediation tasks: **23**
- Needs-more-evidence items: **12**

## Incidents

Open incident references: **24**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 10 | $1.159964 | 0 | 10 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 1 | $0.303748 | 0 | 1 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 1 | $0.300768 | 0 | 1 | 0 |
| `SHADOW_COMPASS_V2` | 5 | $0.290882 | 0 | 5 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 10 | $0.063299 | 0 | 10 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 1 | $0.056858 | 0 | 1 | 0 |
| `DECISION_MISS_AUDIT` | 3 | $0.052184 | 0 | 3 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 3 | $0.020156 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 3 | $0.008974 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `15c28a54812ba2ba450ddf88000ad56a27aad6bbd7441630d871c68e84b9717a`
