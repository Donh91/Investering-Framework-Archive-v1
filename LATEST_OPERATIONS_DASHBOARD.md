# Operations Dashboard

Overall: **RED**
Generated: `2026-12-01T13:56:44.214115Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 4.001 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 2.808 |
| `weekly_output` | **GREEN** | FRESH | 36.086 |
| `automation_health` | **RED** | RED | 0.099 |
| `architecture_health` | **GREEN** | GREEN | 0.028 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.803 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 26.124 |
| `remediation_maturation` | **GREEN** | FRESH | 6.517 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.946 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.001 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 17.766 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 18.418 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.496 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 18.25 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 17.677 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.626 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.803 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **9**
- OpenAI estimated cost this month: **$0.330492 from receipts**
- Pending forecast candidates: **321**
- Experiment candidates: **848**
- Experiment dispatch requests: **2**
- Codex-ready remediation tasks: **17**
- Needs-more-evidence items: **12**

## Incidents

Open incident references: **39**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 2 | $0.229394 | 0 | 2 | 0 |
| `SHADOW_COMPASS_V2` | 1 | $0.060842 | 0 | 1 | 0 |
| `DECISION_MISS_AUDIT` | 1 | $0.017382 | 0 | 1 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 2 | $0.012654 | 0 | 2 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 1 | $0.006786 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 1 | $0.003082 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 1 | $0.000353 | 0 | 1 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['weekly-sol-adversarial-review.yml:LATEST_RUN_FAILED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `f43cdc519ff493502d6725564287b75f2f4d88464bba12d342eaba3eb5eadd1c`
