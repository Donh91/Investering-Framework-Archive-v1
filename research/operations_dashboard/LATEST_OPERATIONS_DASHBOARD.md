# Operations Dashboard

Overall: **RED**
Generated: `2026-12-18T11:03:46.561464Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 2.341 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 9.372 |
| `weekly_output` | **GREEN** | FRESH | 105.212 |
| `automation_health` | **RED** | RED | 0.359 |
| `architecture_health` | **AMBER** | AMBER | 0.315 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.385 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 2.623 |
| `remediation_maturation` | **GREEN** | FRESH | 0.034 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.063 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.341 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_NOT_SUCCESS | 41.126 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.533 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.392 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.335 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.67 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.669 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 592.334 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.385 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **204**
- OpenAI estimated cost this month: **$8.041372 from receipts**
- Pending forecast candidates: **349**
- Experiment candidates: **953**
- Experiment dispatch requests: **8**
- Codex-ready remediation tasks: **4**
- Needs-more-evidence items: **7**

## Incidents

Open incident references: **25**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 32 | $1.936902 | 0 | 32 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 67 | $0.413323 | 0 | 67 | 0 |
| `DECISION_MISS_AUDIT` | 17 | $0.304687 | 0 | 17 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 6 | $0.199794 | 0 | 6 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 3 | $0.160926 | 0 | 3 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 17 | $0.113882 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 18 | $0.051425 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 2 | $0.049970 | 0 | 2 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 10 | $0.003471 | 0 | 10 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED', 'daily-settled-etf-calibration.yml:LATEST_RUN_FAILED']
- **P1** `architecture_health` - ['OWNER_COVERAGE_DEGRADED', 'ETF_OWNER_DEGRADED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `38b67fe1eaca10c65f6afb1fde5bf1b3fb9e1c61966aae60b4e1f4d141a01ff1`
