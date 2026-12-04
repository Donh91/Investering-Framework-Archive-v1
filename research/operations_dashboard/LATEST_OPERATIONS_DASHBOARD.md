# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-04T23:28:18.255026Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 0.77 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 1.281 |
| `weekly_output` | **GREEN** | FRESH | 117.612 |
| `automation_health` | **AMBER** | AMBER | 0.061 |
| `architecture_health` | **GREEN** | GREEN | 0.021 |
| `experiment_lifecycle` | **GREEN** | FRESH | 1.277 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 20.17 |
| `remediation_maturation` | **GREEN** | FRESH | 17.807 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.472 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.77 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.595 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 8.373 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.253 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 8.164 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.495 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.233 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 1.277 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **51**
- OpenAI estimated cost this month: **$2.835409 from receipts**
- Pending forecast candidates: **326**
- Experiment candidates: **866**
- Experiment dispatch requests: **9**
- Codex-ready remediation tasks: **22**
- Needs-more-evidence items: **5**

## Incidents

Open incident references: **24**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 14 | $1.626838 | 0 | 14 | 0 |
| `SHADOW_COMPASS_V2` | 6 | $0.349792 | 0 | 6 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 1 | $0.303748 | 0 | 1 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 1 | $0.300768 | 0 | 1 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 14 | $0.088480 | 0 | 14 | 0 |
| `DECISION_MISS_AUDIT` | 4 | $0.069537 | 0 | 4 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 1 | $0.056858 | 0 | 1 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 4 | $0.026837 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 4 | $0.011870 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `40456e46eb0976f752440b67ec465d23d1f55b60e51725939b03d1cf9e742166`
