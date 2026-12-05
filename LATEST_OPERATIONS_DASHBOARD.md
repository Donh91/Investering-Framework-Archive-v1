# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-05T13:38:49.534503Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 1.125 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 9.864 |
| `weekly_output` | **GREEN** | FRESH | 131.787 |
| `automation_health` | **AMBER** | AMBER | 0.08 |
| `architecture_health` | **GREEN** | GREEN | 0.019 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.572 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 2.77 |
| `remediation_maturation` | **GREEN** | FRESH | 14.016 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.647 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.125 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.77 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.548 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.423 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.339 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.67 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.322 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.572 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **57**
- OpenAI estimated cost this month: **$3.040130 from receipts**
- Pending forecast candidates: **328**
- Experiment candidates: **868**
- Experiment dispatch requests: **9**
- Codex-ready remediation tasks: **11**
- Needs-more-evidence items: **4**

## Incidents

Open incident references: **24**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 15 | $1.739500 | 0 | 15 | 0 |
| `SHADOW_COMPASS_V2` | 7 | $0.408386 | 0 | 7 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 1 | $0.303748 | 0 | 1 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 1 | $0.300768 | 0 | 1 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 15 | $0.094504 | 0 | 15 | 0 |
| `DECISION_MISS_AUDIT` | 5 | $0.087271 | 0 | 5 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 1 | $0.056858 | 0 | 1 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 5 | $0.033526 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 5 | $0.014889 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `72a2e6183d49a65cd5a284a6603e040f2cb387469f0fb3821f8e2fd8888a593c`
