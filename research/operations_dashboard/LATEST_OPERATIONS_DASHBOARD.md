# Operations Dashboard

Overall: **RED**
Generated: `2027-01-01T22:38:31.000236Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 1.759 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.135 |
| `weekly_output` | **AMBER** | DELAYED | 284.571 |
| `automation_health` | **RED** | RED | 0.235 |
| `architecture_health` | **RED** | RED | 0.196 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.131 |
| `experiment_receipt_sync` | **AMBER** | DELAYED | 61.045 |
| `remediation_maturation` | **GREEN** | FRESH | 0.141 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.642 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.759 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.841 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.438 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.384 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.285 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.789 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.346 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_NOT_SUCCESS | 427.988 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.131 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **15**
- OpenAI estimated cost this month: **$0.391005 from receipts**
- Pending forecast candidates: **374**
- Experiment candidates: **1062**
- Experiment dispatch requests: **20**
- Codex-ready remediation tasks: **7**
- Needs-more-evidence items: **13**

## Incidents

Open incident references: **40**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 4 | $0.220267 | 0 | 4 | 0 |
| `SHADOW_COMPASS_V2` | 2 | $0.114888 | 0 | 2 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 4 | $0.025695 | 0 | 4 | 0 |
| `DECISION_MISS_AUDIT` | 1 | $0.019757 | 0 | 1 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 1 | $0.006529 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 1 | $0.002599 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.001269 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `architecture_health` - ['WEEKLY_API_OUTPUT_STALE']
- **P0** `automation_health` - ['cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED', 'framework-learning-operations.yml:LATEST_RUN_FAILED', 'framework-learning-operations.yml:NO_REBASE_ABORT', 'shadow-registry-weekly.yml:LATEST_RUN_FAILED']
- **P1** `experiment_receipt_sync` - DELAYED
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED
- **P1** `weekly_output` - DELAYED

Dashboard SHA-256: `680e07e43a89dd5b7294cbfc8d71bd315d4cadce40dfd00a88f6d5d498f34fd8`
