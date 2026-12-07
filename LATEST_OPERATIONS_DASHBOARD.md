# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-07T15:58:59.743022Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 3.423 |
| `openai_daily_director` | **AMBER** | DELAYED | 12.217 |
| `weekly_output` | **GREEN** | FRESH | 14.208 |
| `automation_health` | **AMBER** | AMBER | 0.075 |
| `architecture_health` | **GREEN** | GREEN | 0.024 |
| `experiment_lifecycle` | **GREEN** | FRESH | 4.11 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 4.25 |
| `remediation_maturation` | **GREEN** | FRESH | 16.887 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.983 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.423 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 23.637 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 24.15 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.76 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 24.039 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 23.595 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.664 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 4.11 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **88**
- OpenAI estimated cost this month: **$5.042430 from receipts**
- Pending forecast candidates: **332**
- Experiment candidates: **884**
- Experiment dispatch requests: **11**
- Codex-ready remediation tasks: **9**
- Needs-more-evidence items: **4**

## Incidents

Open incident references: **13**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 23 | $2.648296 | 0 | 23 | 0 |
| `SHADOW_COMPASS_V2` | 11 | $0.653084 | 0 | 11 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 2 | $0.613486 | 0 | 2 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 2 | $0.600788 | 0 | 2 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 23 | $0.145008 | 0 | 23 | 0 |
| `DECISION_MISS_AUDIT` | 7 | $0.122602 | 0 | 7 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 2 | $0.109252 | 0 | 2 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 1 | $0.056730 | 0 | 1 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 7 | $0.046855 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 1 | $0.024684 | 0 | 1 | 0 |
| `EVIDENCE_GAP_AUDIT` | 7 | $0.020966 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - DELAYED

Dashboard SHA-256: `103e2804263aba4a729cfcc07bbb7bcd85522aafa4f3675f90c0634b461b7bce`
