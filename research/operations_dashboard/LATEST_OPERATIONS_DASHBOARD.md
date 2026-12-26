# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-26T20:40:31.858183Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 2.591 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.549 |
| `weekly_output` | **GREEN** | FRESH | 138.604 |
| `automation_health` | **AMBER** | AMBER | 0.4 |
| `architecture_health` | **GREEN** | GREEN | 0.346 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.549 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 11.897 |
| `remediation_maturation` | **GREEN** | FRESH | 0.173 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.676 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.591 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.539 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.173 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.451 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.767 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.463 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.128 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 282.021 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.549 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **291**
- OpenAI estimated cost this month: **$9.671881 from receipts**
- Pending forecast candidates: **364**
- Experiment candidates: **1016**
- Experiment dispatch requests: **3**
- Codex-ready remediation tasks: **4**
- Needs-more-evidence items: **6**

## Incidents

Open incident references: **30**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 49 | $2.967114 | 0 | 49 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 102 | $0.631261 | 0 | 102 | 0 |
| `DECISION_MISS_AUDIT` | 25 | $0.456542 | 0 | 25 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 8 | $0.245585 | 0 | 8 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 4 | $0.212152 | 0 | 4 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 25 | $0.167360 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 3 | $0.076298 | 0 | 3 | 0 |
| `EVIDENCE_GAP_AUDIT` | 26 | $0.073057 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_ESCALATION` | 2 | $0.030238 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `5d2ed8c7fd2387382d11c0f854a745ca2cd98b0bed6befe0310ee91fe7f3bad6`
