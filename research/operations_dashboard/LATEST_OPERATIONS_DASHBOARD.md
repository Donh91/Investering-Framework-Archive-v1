# Operations Dashboard

Overall: **RED**
Generated: `2027-01-01T13:29:37.685496Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 5.119 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 10.405 |
| `weekly_output` | **AMBER** | DELAYED | 275.422 |
| `automation_health` | **RED** | RED | 0.443 |
| `architecture_health` | **RED** | RED | 0.381 |
| `experiment_lifecycle` | **GREEN** | FRESH | 10.402 |
| `experiment_receipt_sync` | **AMBER** | DELAYED | 51.897 |
| `remediation_maturation` | **GREEN** | FRESH | 0.203 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.494 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 5.119 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.222 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.72 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.242 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.599 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.18 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.106 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_NOT_SUCCESS | 418.84 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 10.402 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **7**
- OpenAI estimated cost this month: **$0.148394 from receipts**
- Pending forecast candidates: **374**
- Experiment candidates: **1056**
- Experiment dispatch requests: **14**
- Codex-ready remediation tasks: **10**
- Needs-more-evidence items: **25**

## Incidents

Open incident references: **39**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `SHADOW_COMPASS_V2` | 1 | $0.058216 | 0 | 1 | 0 |
| `DAILY_CONFLICT_REVIEW` | 1 | $0.054175 | 0 | 1 | 0 |
| `DECISION_MISS_AUDIT` | 1 | $0.019757 | 0 | 1 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 1 | $0.006529 | 0 | 0 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 1 | $0.006457 | 0 | 1 | 0 |
| `EVIDENCE_GAP_AUDIT` | 1 | $0.002599 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 1 | $0.000660 | 0 | 1 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `architecture_health` - ['WEEKLY_API_OUTPUT_STALE']
- **P0** `automation_health` - ['cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED', 'framework-learning-operations.yml:LATEST_RUN_FAILED', 'framework-learning-operations.yml:NO_REBASE_ABORT', 'shadow-registry-weekly.yml:LATEST_RUN_FAILED']
- **P1** `experiment_receipt_sync` - DELAYED
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED
- **P1** `weekly_output` - DELAYED

Dashboard SHA-256: `8cf4c0938695afc440712b52c4fb60c1d882e0cfaf154f0e4f2c8541654e9113`
