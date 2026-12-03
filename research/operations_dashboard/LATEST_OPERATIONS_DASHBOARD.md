# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-03T18:25:03.462865Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 2.563 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.535 |
| `weekly_output` | **GREEN** | FRESH | 88.558 |
| `automation_health` | **AMBER** | AMBER | 0.073 |
| `architecture_health` | **GREEN** | GREEN | 0.02 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.53 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 17.755 |
| `remediation_maturation` | **GREEN** | FRESH | 14.007 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.418 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.563 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 9.462 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 10.536 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.255 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 10.243 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 9.364 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.151 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.53 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **33**
- OpenAI estimated cost this month: **$2.052955 from receipts**
- Pending forecast candidates: **323**
- Experiment candidates: **859**
- Experiment dispatch requests: **6**
- Codex-ready remediation tasks: **31**
- Needs-more-evidence items: **9**

## Incidents

Open incident references: **24**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 9 | $1.047928 | 0 | 9 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 1 | $0.303748 | 0 | 1 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 1 | $0.300768 | 0 | 1 | 0 |
| `SHADOW_COMPASS_V2` | 4 | $0.231868 | 0 | 4 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 9 | $0.057013 | 0 | 9 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 1 | $0.056858 | 0 | 1 | 0 |
| `DECISION_MISS_AUDIT` | 2 | $0.034610 | 0 | 2 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 2 | $0.013445 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 2 | $0.006037 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `c3e343d3cd3661dc7edbb9c3fb999917ab6a8cdad1a590f67e0f2c656a56ac3d`
