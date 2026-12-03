# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-03T04:08:36.150899Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 5.397 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 10.377 |
| `weekly_output` | **GREEN** | FRESH | 74.284 |
| `automation_health` | **AMBER** | AMBER | 0.064 |
| `architecture_health` | **GREEN** | GREEN | 0.019 |
| `experiment_lifecycle` | **GREEN** | FRESH | 3.358 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 3.481 |
| `remediation_maturation` | **GREEN** | FRESH | 13.872 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.143 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 5.397 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 23.81 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 25.013 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 5.308 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 24.676 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 23.656 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.824 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 3.358 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **24**
- OpenAI estimated cost this month: **$1.016694 from receipts**
- Pending forecast candidates: **323**
- Experiment candidates: **853**
- Experiment dispatch requests: **4**
- Codex-ready remediation tasks: **31**
- Needs-more-evidence items: **19**

## Incidents

Open incident references: **24**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 6 | $0.693298 | 0 | 6 | 0 |
| `SHADOW_COMPASS_V2` | 3 | $0.174038 | 0 | 3 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 1 | $0.056858 | 0 | 1 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 6 | $0.037728 | 0 | 6 | 0 |
| `DECISION_MISS_AUDIT` | 2 | $0.034610 | 0 | 2 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 2 | $0.013445 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 2 | $0.006037 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `788be334c209246c4f1271d9ac39c3286c37b647f11df161b4c293d182c17dd1`
