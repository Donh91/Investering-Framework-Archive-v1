# Operations Dashboard

Overall: **RED**
Generated: `2026-12-29T22:38:12.073541Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 0.041 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.055 |
| `weekly_output` | **AMBER** | DELAYED | 212.565 |
| `automation_health` | **RED** | RED | 0.311 |
| `architecture_health` | **AMBER** | AMBER | 0.274 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.054 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 12.782 |
| `remediation_maturation` | **GREEN** | FRESH | 0.134 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.637 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.041 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.864 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.368 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.758 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.219 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.826 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.244 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_NOT_SUCCESS | 355.983 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.054 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **326**
- OpenAI estimated cost this month: **$10.273422 from receipts**
- Pending forecast candidates: **368**
- Experiment candidates: **1038**
- Experiment dispatch requests: **5**
- Codex-ready remediation tasks: **9**
- Needs-more-evidence items: **9**

## Incidents

Open incident references: **34**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `SHADOW_COMPASS_V2` | 55 | $3.334180 | 0 | 55 | 0 |
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 114 | $0.708512 | 0 | 114 | 0 |
| `DECISION_MISS_AUDIT` | 28 | $0.514742 | 0 | 28 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 8 | $0.245585 | 0 | 8 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 4 | $0.212152 | 0 | 4 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 28 | $0.187233 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 4 | $0.100590 | 0 | 4 | 0 |
| `EVIDENCE_GAP_AUDIT` | 29 | $0.081038 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_ESCALATION` | 5 | $0.075484 | 0 | 5 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['cycle-navigator-pages.yml:REPEATED_CONSECUTIVE_FAILURES', 'cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED', 'provider-budget-readback.yml:REPEATED_CONSECUTIVE_FAILURES', 'shadow-registry-weekly.yml:LATEST_RUN_FAILED']
- **P1** `architecture_health` - ['OWNER_COVERAGE_DEGRADED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED
- **P1** `weekly_output` - DELAYED

Dashboard SHA-256: `d213f305ae962473dee6d5e338b6b851dee91c44300d9742942d1ac7b410705b`
