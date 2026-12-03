# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-03T18:39:15.701123Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 2.8 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.772 |
| `weekly_output` | **GREEN** | FRESH | 88.795 |
| `automation_health` | **AMBER** | AMBER | 0.31 |
| `architecture_health` | **GREEN** | GREEN | 0.257 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.766 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 17.992 |
| `remediation_maturation` | **GREEN** | FRESH | 0.025 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.654 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.8 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 9.699 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 10.772 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.491 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 10.48 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 9.601 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.387 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.766 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **33**
- OpenAI estimated cost this month: **$2.052955 from receipts**
- Pending forecast candidates: **323**
- Experiment candidates: **859**
- Experiment dispatch requests: **6**
- Codex-ready remediation tasks: **23**
- Needs-more-evidence items: **12**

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

Dashboard SHA-256: `5fca2bf0824d52d50a0b57da2998ac8fb183aeaa9ce1f285c5dd44cc56c89a32`
