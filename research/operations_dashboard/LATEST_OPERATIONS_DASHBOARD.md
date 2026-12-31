# Operations Dashboard

Overall: **RED**
Generated: `2026-12-31T12:57:28.695870Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 4.976 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 9.966 |
| `weekly_output` | **AMBER** | DELAYED | 250.887 |
| `automation_health` | **RED** | RED | 0.366 |
| `architecture_health` | **RED** | RED | 0.319 |
| `experiment_lifecycle` | **GREEN** | FRESH | 9.965 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 27.361 |
| `remediation_maturation` | **GREEN** | FRESH | 0.171 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.958 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.976 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.921 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.387 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.947 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.258 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.744 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.688 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_NOT_SUCCESS | 394.304 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 9.965 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **346**
- OpenAI estimated cost this month: **$10.563065 from receipts**
- Pending forecast candidates: **372**
- Experiment candidates: **1048**
- Experiment dispatch requests: **7**
- Codex-ready remediation tasks: **10**
- Needs-more-evidence items: **24**

## Incidents

Open incident references: **37**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `SHADOW_COMPASS_V2` | 58 | $3.517442 | 0 | 58 | 0 |
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 119 | $0.739972 | 0 | 119 | 0 |
| `DECISION_MISS_AUDIT` | 30 | $0.554239 | 0 | 30 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 8 | $0.245585 | 0 | 8 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 4 | $0.212152 | 0 | 4 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 30 | $0.200483 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 4 | $0.100590 | 0 | 4 | 0 |
| `AUTOMATION_ORCHESTRATOR_ESCALATION` | 6 | $0.089910 | 0 | 6 | 0 |
| `EVIDENCE_GAP_AUDIT` | 31 | $0.086501 | 0 | 0 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `architecture_health` - ['WEEKLY_API_OUTPUT_STALE']
- **P0** `automation_health` - ['cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED', 'shadow-registry-weekly.yml:LATEST_RUN_FAILED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED
- **P1** `weekly_output` - DELAYED

Dashboard SHA-256: `89e31c0ffce6bdbb56d0f12970862b3cf8531f1af35d0c1e965c824ecde4f1cf`
