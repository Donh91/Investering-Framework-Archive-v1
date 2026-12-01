# Operations Dashboard

Overall: **RED**
Generated: `2026-12-01T23:37:24.902216Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 6.209 |
| `openai_daily_director` | **AMBER** | DELAYED | 12.486 |
| `weekly_output` | **GREEN** | FRESH | 45.764 |
| `automation_health` | **RED** | RED | 0.692 |
| `architecture_health` | **GREEN** | GREEN | 0.635 |
| `experiment_lifecycle` | **GREEN** | FRESH | 3.952 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 4.118 |
| `remediation_maturation` | **GREEN** | FRESH | 0.36 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.624 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 6.209 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 27.444 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 28.096 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.427 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 27.927 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 27.355 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.325 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 3.952 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **10**
- OpenAI estimated cost this month: **$0.330820 from receipts**
- Pending forecast candidates: **321**
- Experiment candidates: **848**
- Experiment dispatch requests: **2**
- Codex-ready remediation tasks: **14**
- Needs-more-evidence items: **27**

## Incidents

Open incident references: **40**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 2 | $0.229394 | 0 | 2 | 0 |
| `SHADOW_COMPASS_V2` | 1 | $0.060842 | 0 | 1 | 0 |
| `DECISION_MISS_AUDIT` | 1 | $0.017382 | 0 | 1 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 2 | $0.012654 | 0 | 2 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 1 | $0.006786 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 1 | $0.003082 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.000681 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `automation_health` - ['weekly-sol-adversarial-review.yml:LATEST_RUN_FAILED']
- **P1** `openai_daily_director` - DELAYED

Dashboard SHA-256: `590d9df0a928ce0a8da8831f2237c9f1e6f131d27c94dbd1b180e82feabb9179`
