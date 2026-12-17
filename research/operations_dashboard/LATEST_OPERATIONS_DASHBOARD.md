# Operations Dashboard

Overall: **RED**
Generated: `2026-12-17T21:02:55.601836Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 0.424 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.71 |
| `weekly_output` | **GREEN** | FRESH | 91.198 |
| `automation_health` | **RED** | RED | 0.35 |
| `architecture_health` | **AMBER** | AMBER | 0.317 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.71 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 12.477 |
| `remediation_maturation` | **GREEN** | FRESH | 0.069 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.049 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.424 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_NOT_SUCCESS | 27.112 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.519 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.528 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.321 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.656 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.629 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 578.32 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.71 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **198**
- OpenAI estimated cost this month: **$7.944397 from receipts**
- Pending forecast candidates: **348**
- Experiment candidates: **952**
- Experiment dispatch requests: **7**
- Codex-ready remediation tasks: **4**
- Needs-more-evidence items: **7**

## Incidents

Open incident references: **24**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 31 | $1.874918 | 0 | 31 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 66 | $0.407049 | 0 | 66 | 0 |
| `DECISION_MISS_AUDIT` | 16 | $0.285860 | 0 | 16 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 6 | $0.199794 | 0 | 6 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 3 | $0.160926 | 0 | 3 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 16 | $0.107155 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 2 | $0.049970 | 0 | 2 | 0 |
| `EVIDENCE_GAP_AUDIT` | 17 | $0.048699 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 9 | $0.003034 | 0 | 9 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED', 'daily-settled-etf-calibration.yml:LATEST_RUN_FAILED']
- **P1** `architecture_health` - ['OWNER_COVERAGE_DEGRADED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `6dde025ef94aa2f3d30bac3bbc26cf0cc0580bc67dffc3d854a42524166eeaba`
