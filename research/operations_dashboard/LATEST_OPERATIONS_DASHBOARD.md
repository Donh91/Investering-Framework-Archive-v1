# Operations Dashboard

Overall: **RED**
Generated: `2027-01-02T11:46:29.658746Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 3.995 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 8.885 |
| `weekly_output` | **AMBER** | DELAYED | 297.704 |
| `automation_health` | **RED** | RED | 0.088 |
| `architecture_health` | **RED** | RED | 0.037 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.345 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 2.465 |
| `remediation_maturation` | **GREEN** | FRESH | 13.274 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.775 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.995 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 19.974 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.57 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 3.887 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.418 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 19.922 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.287 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_NOT_SUCCESS | 441.121 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.345 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **21**
- OpenAI estimated cost this month: **$0.536512 from receipts**
- Pending forecast candidates: **375**
- Experiment candidates: **1063**
- Experiment dispatch requests: **20**
- Codex-ready remediation tasks: **7**
- Needs-more-evidence items: **13**

## Incidents

Open incident references: **41**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `DAILY_CONFLICT_REVIEW` | 5 | $0.275633 | 0 | 5 | 0 |
| `SHADOW_COMPASS_V2` | 3 | $0.169392 | 0 | 3 | 0 |
| `DECISION_MISS_AUDIT` | 2 | $0.039839 | 0 | 2 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 5 | $0.032103 | 0 | 5 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 2 | $0.013010 | 0 | 0 | 0 |
| `EVIDENCE_GAP_AUDIT` | 2 | $0.005265 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_TRIAGE` | 2 | $0.001269 | 0 | 2 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `architecture_health` - ['WEEKLY_API_OUTPUT_STALE']
- **P0** `automation_health` - ['cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED', 'shadow-registry-weekly.yml:LATEST_RUN_FAILED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED
- **P1** `weekly_output` - DELAYED

Dashboard SHA-256: `de2969780d73fe5701535466b4910e6904a362f048faa0e3884de1d6d4725931`
