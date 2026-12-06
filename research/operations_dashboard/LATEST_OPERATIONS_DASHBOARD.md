# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-06T13:52:29.333376Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 3.121 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 10.451 |
| `weekly_output` | **GREEN** | FRESH | 156.015 |
| `automation_health` | **AMBER** | AMBER | 0.081 |
| `architecture_health` | **GREEN** | GREEN | 0.023 |
| `experiment_lifecycle` | **GREEN** | FRESH | 3.15 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 3.351 |
| `remediation_maturation` | **GREEN** | FRESH | 14.895 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.875 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.121 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.547 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.071 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.912 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.957 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.494 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.535 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 3.15 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **72**
- OpenAI estimated cost this month: **$4.286786 from receipts**
- Pending forecast candidates: **330**
- Experiment candidates: **876**
- Experiment dispatch requests: **6**
- Codex-ready remediation tasks: **9**
- Needs-more-evidence items: **4**

## Incidents

Open incident references: **13**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 19 | $2.196992 | 0 | 19 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 2 | $0.613486 | 0 | 2 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 2 | $0.600788 | 0 | 2 | 0 |
| `SHADOW_COMPASS_V2` | 9 | $0.535330 | 0 | 9 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 19 | $0.119670 | 0 | 19 | 0 |
| `DECISION_MISS_AUDIT` | 6 | $0.104915 | 0 | 6 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 1 | $0.056858 | 0 | 1 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 6 | $0.040213 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 6 | $0.017854 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P1** `automation_health` - SEMANTIC_STATUS_AMBER
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED

Dashboard SHA-256: `5765d28b95282141ec651ce2518a1d4a31a0b83b027161940565ad375f13301b`
