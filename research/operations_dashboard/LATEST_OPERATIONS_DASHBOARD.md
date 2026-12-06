# Operations Dashboard

Overall: **AMBER**
Generated: `2026-12-06T14:16:19.982883Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 3.519 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 10.848 |
| `weekly_output` | **GREEN** | FRESH | 156.413 |
| `automation_health` | **AMBER** | AMBER | 0.478 |
| `architecture_health` | **GREEN** | GREEN | 0.42 |
| `experiment_lifecycle` | **GREEN** | FRESH | 3.547 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 3.749 |
| `remediation_maturation` | **GREEN** | FRESH | 0.202 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.272 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.519 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.944 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.468 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 2.309 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 22.355 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.892 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.933 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 3.547 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **72**
- OpenAI estimated cost this month: **$4.286786 from receipts**
- Pending forecast candidates: **330**
- Experiment candidates: **876**
- Experiment dispatch requests: **6**
- Codex-ready remediation tasks: **12**
- Needs-more-evidence items: **19**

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

Dashboard SHA-256: `4ee8ee3b81800b3f3c4cd1003a9bb22a2306bc6d37560498f69ffadc2351b174`
