# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-12T08:23:54.481096Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 1.858 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.137 |
| `weekly_output` | **GREEN** | FRESH | 126.624 |
| `automation_health` | **AMBER** | AMBER | 0.064 |
| `architecture_health` | **GREEN** | GREEN | 0.023 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.137 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 14.058 |
| `remediation_maturation` | **GREEN** | FRESH | 10.862 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.398 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.858 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.964 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 8.63 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.166 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 8.491 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.875 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.075 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 445.67 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.137 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **135**
- OpenAI estimated cost this month: **$6.794625 from receipts**
- Pending forecast candidates: **338**
- Experiment candidates: **913**
- Experiment dispatch requests: **4**
- Codex-ready remediation tasks: **14**
- Needs-more-evidence items: **17**

## Incidents

Open incident references: **14**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `SHADOW_COMPASS_V2` | 19 | $1.151028 | 0 | 19 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 42 | $0.261321 | 0 | 42 | 0 |
| `DECISION_MISS_AUDIT` | 11 | $0.194002 | 0 | 11 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 3 | $0.140740 | 0 | 3 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 2 | $0.109252 | 0 | 2 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 11 | $0.073398 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 11 | $0.032166 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 1 | $0.024684 | 0 | 1 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 3 | $0.001043 | 0 | 3 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `09b17cbb88a38765a7ecf3c09fd518be0f10dcc881083b2ee3e6f7a335c01da8`
