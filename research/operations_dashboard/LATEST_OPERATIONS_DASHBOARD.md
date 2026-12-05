# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-05T23:00:12.694519Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 1.436 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 0.987 |
| `weekly_output` | **GREEN** | FRESH | 141.144 |
| `automation_health` | **AMBER** | AMBER | 0.246 |
| `architecture_health` | **GREEN** | GREEN | 0.207 |
| `experiment_lifecycle` | **GREEN** | FRESH | 0.982 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 12.126 |
| `remediation_maturation` | **GREEN** | FRESH | 0.024 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.004 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.436 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.676 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.2 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.826 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 7.086 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.623 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.624 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 0.982 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **66**
- OpenAI estimated cost this month: **$4.072537 from receipts**
- Pending forecast candidates: **328**
- Experiment candidates: **874**
- Experiment dispatch requests: **4**
- Codex-ready remediation tasks: **9**
- Needs-more-evidence items: **4**

## Incidents

Open incident references: **13**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 18 | $2.082588 | 0 | 18 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 2 | $0.613486 | 0 | 2 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 2 | $0.600788 | 0 | 2 | 0 |
| `SHADOW_COMPASS_V2` | 8 | $0.469050 | 0 | 8 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 18 | $0.113401 | 0 | 18 | 0 |
| `DECISION_MISS_AUDIT` | 5 | $0.087271 | 0 | 5 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 1 | $0.056858 | 0 | 1 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 5 | $0.033526 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 5 | $0.014889 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `a407cbc422676f45725001a4c63e902868735c8333d9cbbd68014d808f3345dd`
