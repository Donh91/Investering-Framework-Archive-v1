# Operations Dashboard

Overall: **RED**
Generated: `2026-12-30T12:39:56.815267Z`

## Systems

| System | Status | Detail | Age hours |
|---|---:|---|---:|
| `daily_capture` | **GREEN** | FRESH | 4.717 |
| `openai_daily_director` | **AMBER** | SEMANTIC_STATUS_DEGRADED | 9.695 |
| `weekly_output` | **AMBER** | DELAYED | 226.594 |
| `automation_health` | **RED** | RED | 0.332 |
| `architecture_health` | **RED** | RED | 0.299 |
| `experiment_lifecycle` | **GREEN** | FRESH | 2.703 |
| `experiment_receipt_sync` | **GREEN** | FRESH | 3.069 |
| `remediation_maturation` | **GREEN** | FRESH | 0.248 |

## Source coverage (advisory, not producer/consumer acceptance)

| Lane | Cadence | Source state | Schedule observation | Source age (h) | Consumer |
|---|---|---|---|---:|---|
| hourly | HOURLY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.666 | UNKNOWN |
| daily_live_anchor | SIX_PER_LOCAL_DAY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 4.717 | UNKNOWN |
| settled_etf | SETTLED_SESSION_DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.893 | UNKNOWN |
| stablecoin_liquidity | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.397 | UNKNOWN |
| market_breadth | CHECKPOINT | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 1.852 | UNKNOWN |
| btc_dominance | DAILY | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 21.248 | UNKNOWN |
| news_intelligence | DAILY_DISCOVERY | MISSING_OR_DEGRADED (NEWS_DISCOVERY_NOT_VERIFIED) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 20.856 | UNKNOWN |
| entry_signals | EVENT_AND_HOURLY_FALLBACK | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | LAST_SCHEDULE_SUCCESS_NOT_COVERAGE | 0.293 | UNKNOWN |
| shadow_registry_weekly | WEEKLY_REVIEWED_PR | DELAYED_SOURCE (BEYOND_OBSERVATIONAL_AGE_WINDOW) | LAST_SCHEDULE_NOT_SUCCESS | 370.012 | UNKNOWN |
| edge_research | PROSPECTIVE_EVENT_DRIVEN | OBSERVED_SOURCE (SOURCE_ROW_PRESENT) | NATIVE_SCHEDULE_UNVERIFIED | 2.703 | UNKNOWN |

A successful schedule does not prove a complete source, verified news, point-in-time first-known, consumer readback or financial edge.

## AI and learning activity

- OpenAI receipts this month: **333**
- OpenAI estimated cost this month: **$10.370248 from receipts**
- Pending forecast candidates: **370**
- Experiment candidates: **1040**
- Experiment dispatch requests: **5**
- Codex-ready remediation tasks: **18**
- Needs-more-evidence items: **18**

## Incidents

Open incident references: **35**

### API spend by task (receipt estimates only)

| Task | Receipts | Known estimated USD | Unknown-cost receipts | Gateway PASS | Retries |
|---|---:|---:|---:|---:|---:|
| `SHADOW_COMPASS_V2` | 56 | $3.394910 | 0 | 56 | 0 |
| `DAILY_CONFLICT_REVIEW` | 26 | $2.980870 | 0 | 26 | 0 |
| `MONTHLY_LEARNING_ADVERSARIAL` | 3 | $0.918810 | 0 | 3 | 0 |
| `MONTHLY_LEARNING_ANALYST` | 3 | $0.907312 | 0 | 3 | 0 |
| `DAILY_DIRECTOR_SHADOW` | 115 | $0.714859 | 0 | 115 | 0 |
| `DECISION_MISS_AUDIT` | 29 | $0.534285 | 0 | 29 | 0 |
| `CN_INTERNAL_LONG_HORIZON_SCORER` | 8 | $0.245585 | 0 | 8 | 0 |
| `WEEKLY_ADVERSARIAL_REVIEW` | 4 | $0.212152 | 0 | 4 | 0 |
| `EVIDENCE_GAP_VALIDATION` | 29 | $0.193876 | 0 | 0 | 0 |
| `UNCLASSIFIED` | 4 | $0.100590 | 0 | 4 | 0 |
| `EVIDENCE_GAP_AUDIT` | 30 | $0.083668 | 0 | 0 | 0 |
| `AUTOMATION_ORCHESTRATOR_ESCALATION` | 5 | $0.075484 | 0 | 5 | 0 |

A gateway PASS alone is not measured downstream value or investment edge.

## Required actions

- **P0** `architecture_health` - ['WEEKLY_API_OUTPUT_STALE']
- **P0** `automation_health` - ['cycle-navigator-weekly-publication.yml:LATEST_RUN_FAILED', 'hcel-o1-independent-verify.yml:REPEATED_CONSECUTIVE_FAILURES', 'research-lab-cn-reconstructed-baseline.yml:REPEATED_CONSECUTIVE_FAILURES', 'research-lab-etf-decision-value-crosswalk.yml:REPEATED_CONSECUTIVE_FAILURES', 'research-lab-etf-pit-edge-replay.yml:REPEATED_CONSECUTIVE_FAILURES', 'research-lab-m6-episode-power.yml:REPEATED_CONSECUTIVE_FAILURES', 'research-lab-m6-spar-comparator.yml:REPEATED_CONSECUTIVE_FAILURES', 'research-lab-m6-t4-7d.yml:REPEATED_CONSECUTIVE_FAILURES', 'research-lab-sol-dispatch.yml:REPEATED_CONSECUTIVE_FAILURES', 'shadow-registry-weekly.yml:LATEST_RUN_FAILED']
- **P1** `openai_daily_director` - SEMANTIC_STATUS_DEGRADED
- **P1** `weekly_output` - DELAYED

Dashboard SHA-256: `1fed3b782aab3f3a8f5fa64a1fa4a35dc7420ed7bc3a862bef0921da07479884`
