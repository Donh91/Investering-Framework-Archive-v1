# ORACLE #722: source and settlement custody chain (offline, default-off)

| State | Value |
|---|---|
| IMPLEMENTED | Offline only: producer, custody verifier and tests in this PR. |
| PROPOSED | Workflow wiring: two owner-gated `.patch.txt` files, **not applied**. |
| CI | See the PR's check runs for the exact head. |
| REVIEWED | No. This PR is Claude-authored and needs a non-Claude exact-head review. |
| MERGED | No. |
| PRODUCTION | No. No real run, comment, price, admission or settlement exists for any value in the tests. |

Both switches stay the literal `'0'`. Nothing on main imports `scripts/oracle`.
Author: Claude (sole ORACLE implementation writer, Chief ACK #1156/7522354956).

## Implemented in this PR (offline)

| Path | Role |
|---|---|
| `scripts/oracle/settlement_producer_v1.py` | **Producer.** For one binding, observes the last closed Binance 1m candle `[target-60 s, target-1 ms]` per leg through the original `owner.binance_request` and `owner.parse_binance`, recomputes admission from the CN publication comment itself, and builds `FORECAST_SETTLEMENT_ORACLE_EVIDENCE_v1` bytes plus raw legs (pure). Writes them once (descriptor-bound, no symlinks, raw legs first, evidence last, identical bytes no-op, differing bytes fail closed). Batch with per-target isolation, and the `ORACLE_SETTLEMENT_PRODUCED_v1` list. Price bytes come only from an injected `KlineSource` (interface). **No production client, no network.** The `produce` CLI exits 2 with `ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED`. |
| `scripts/oracle/custody_receipt_v1.py` | **Custody.** `ORACLE_SETTLEMENT_RECEIPT_v1`: builder, strict verifier, `make_authenticated_custody` adapter, `plan`/`readback` CLI. New in this head: it verifies the **issuer Pages run** the binding names (workflow path, id and name; `main`; head equal to the binding's `site_checkout_sha`; attempt; event; completed success; publication comment inside the run window), and that every leg's **retrieval time lies inside the settlement job, before the receipt step** (`ORACLE_CUSTODY_EVIDENCE_NOT_FROM_RUN`). |
| `tests/oracle/fixtures/SYNTHETIC_ORACLE_CHAIN_v1.json` | The one chain fixture. Labelled `SYNTHETIC_TEST_ONLY_NOT_PRODUCTION` in its name and header; tests assert nothing reaches the production paths. |
| `tests/oracle/synthetic_chain_v1.py` | Chain builder (not collected). Every hop is real code; only transports are in-memory fakes. |
| `tests/oracle/test_settlement_chain_v1.py` | End to end, plus 26 typed rejections. |
| `tests/oracle/test_settlement_producer_v1.py` | Producer and writer unit tests, CLI refusal, static boundary checks. |
| `tests/oracle/test_custody_receipt_v1.py` | Verifier contract tests. |
| `tests/oracle/test_custody_wiring_patch_v1.py` | Proves the two patches on temporary copies only. |
| `tests/oracle/test_default_off_v1.py` | Default-off byte-identity proof. |

## The chain, one observation, end to end (tests)

1. **Issuer.** The original `finalize_strategic` freezes the W51 package. Synthetic Pages run `48400000101`, attempt 1, posts the `CN_MONDAY_PAGES_DELIVERY_v1` comment on #1593.
2. **Cohort.** The existing consumer's `_receipt_frozen_targets` reads that comment.
3. **Binding.** `oracle_settlement_binding(cohort, bound)`; `forecast_sha256` is the digest of the frozen forecast row.
4. **Producer.** Settlement run `48500000101`, attempt 1, job `mature`. It observes the closed minute through the owner's request and parser, and writes the evidence and raw legs once.
5. **Custody.** The `plan` CLI builds `ORACLE_SETTLEMENT_RECEIPT_v1` for that run_id / run_attempt / job. The verifier reads the comment, the run, the attempt's jobs, the issuer run and the pinned snapshot bytes.
6. **Settlement.** `read_verified_oracle_settlement` with that custody, then `settle_receipt_target` (owner call plumbed exactly as #2472 does) gives `MATURED` / `CREATED`. A rerun gives `DUPLICATE_NOOP`. ETHBTC settles from the two legs, never the direct instrument.

## Typed rejections proven

| Kind | Codes |
|---|---|
| Wrong issuer: workflow, repo, ref | `RUN_WORKFLOW_MISMATCH`, `WORKFLOW_MISMATCH`, `RUN_IDENTITY_MISMATCH`, `REPOSITORY_MISMATCH`, `RUN_NOT_MAIN`, `ISSUER_RUN_WORKFLOW_MISMATCH`, `ISSUER_RUN_NOT_MAIN`, `ISSUER_RUN_ATTEMPT_NOT_ALLOWED` |
| Observation outside the window | producer `OBSERVATION_BEFORE_TARGET`, `OBSERVATION_AFTER_AS_OF`, `NOT_DUE`; custody `EVIDENCE_NOT_FROM_RUN` |
| Wrong target or symbol | producer `SOURCE_REJECTED`, `REQUEST_MISMATCH`, `BINDING_INVALID`; custody `BINDING_MISMATCH` |
| Hash mismatch | `BINDING_MISMATCH` (forecast changed), `RAW_BLOB_MISMATCH`, `RAW_SHA_MISMATCH` |
| Reuse or replay | `RUN_ATTEMPT_MISMATCH`, `ATTEMPT_NOT_ALLOWED`, `RUN_WINDOW_INVALID`, `RECEIPT_AMBIGUOUS` |
| Missing field | `BODY_MISSING_KEY`, producer `BINDING_SCHEMA_INVALID` |
| Duplicate key | `BODY_DUPLICATE_KEY`, producer `DUPLICATE_TARGET`, manifest duplicate |

Custody codes carry the `ORACLE_CUSTODY_` prefix and producer codes `ORACLE_PRODUCER_`. In every rejection, the settlement returns `PENDING_ORIGINAL_SOURCE_ADMISSION` with that reason, and no outcome is written.

## Default-off proof

`test_default_off_v1.py` runs the **existing** entry points in a child interpreter on synthetic inputs, twice:

- once with every `scripts.oracle*` import blocked and recorded;
- once with both new modules imported first.

The entry points:

- the issuer's `assemble_weekly_package`;
- the legacy owner CLI `forecast_settlement_price_owner.main`, covering stdout and every written byte;
- the consumer CLI `strategic_compass_outcomes.main`, native and freeze-pinned, on a repo holding planted ORACLE evidence: stdout, stderr and the whole tree;
- `settle_receipt_target` and `read_verified_oracle_settlement` with no custody.

Both runs have both switches `'0'`. Records must be identical, with no blocked import attempt. Nothing settles, and nothing is written.

Two controls show the harness sees the switches: `CN_EXPERIMENTAL_STRATEGIC_V2='1'` changes the issuer bytes, and the followup switch at `'1'` changes the consumer stderr. In session, the same child also ran against a `git archive` extract of main `9a98234cac0bb15a61119312c4f08d304c22ec6a` (before) and this branch (after): the records were identical.

## Proposed wiring: owner-gated patches, not applied

- **`compass-outcomes.custody-wiring.patch.txt`**: workflow only.
  - Base: main blob `3bebec11f557`, giving `34422a8e4722`. It also applies, with offset 2, to the #2472 head blob `f386df4f052e`.
  - (A) A new step, `Produce ORACLE settlement evidence` (`id: oracle_producer`), after `Verify forecasts were not rewritten`. It is the only soft step (`continue-on-error: true`), like the existing optional research steps, so an ORACLE error never blocks original outcome maturation.
  - (B) The commit step stages only **complete** ORACLE targets: each evidence file (written last) with its own raw legs. A partial write is never staged.
  - (C) A new step, `Post ORACLE settlement custody receipts`, after the remote readback. It posts receipts only for targets the producer listed as created, then fails the job (so the existing incident opens) if the producer step failed.
  - Each new step reads its own literal `'0'` and runs no command unless it is `1`.
  - It uses the workflow's existing `contents: write` and `issues: write`. No trigger, permission, action, secret, job or existing step changes.
- **`switch-pins-test.patch.txt`**: against #2472's blob `846fdea161ea`, giving `2f4255e73c39`.
  - It turns #2472's pin test into exact `(file, step, line)` sites: one for the V2 switch, five for the followup switch (three env literals and two guards).
- **`test_custody_wiring_patch_v1.py`** checks the following on a temporary copy:
  - `git apply --check` succeeds (or the patch is already applied), and the test fails as stale otherwise;
  - YAML structure: nothing else changes;
  - step order;
  - every switch site is `'0'` or its guard, never a comment;
  - only the producer is soft, and with `'1'` a failed producer still fails the job;
  - with `'0'`, both steps run no command under bash (fake binaries) and write nothing;
  - staging picks only complete targets, never a partial write or a temp file;
  - the pin patch names exactly the wired sites.

## Production-coupling requirements (all before any switch flips)

- **R1.** #2472 merges first. Main's `test_oracle_native_workflows_do_not_enable_issuer_or_receipt_followup` forbids the switch name in any workflow, and the pin patch targets #2472's test.
- **R2.** A reviewed production `KlineSource` adapter over the owner's existing transport (`owner.fetch_bytes`):
  - GET only;
  - the exact owner URL;
  - the real receipt time.

  It replaces `_production_source`.
- **R3.** Production due targets: `(binding, publication)` pairs from the existing consumer's receipt reader (`_receipt_documents`, `_receipt_frozen_targets`, `oracle_settlement_binding`), due targets only. It replaces `_production_targets`.
- **R4.** Custody wiring: pass `make_authenticated_custody(api, snapshot, COMPASS_OUTCOMES_RECEIPTS)` through #2472's `main(authenticated_custody=)`.
  - `api` is a read-only GET client for the fixed endpoints: comment by id, index listing, run, attempt jobs, issuer run.
  - `snapshot` is a main-pinned reader plus an ancestry check.
- **R5.** A non-Claude exact-head review of this PR.
- **R6.** The owner applies both patches, rebased if the wiring test reports them stale, together with the S1 pins below, in one reviewed change.
- **R7.** Owner-present activation: flip all three followup literals together, under the existing release, #722 runtime authority and #2318 concurrence gates. There is no W50 backfill and no W51 activation in this PR.
- **R8.** The open owner decisions below are resolved.

## S1 pins needed when the workflow patch is applied

Exactly as #2472 did:

- `00_FMOS/S1/REVIEWED_MERGE_LANE.json`, `pins[".github"]`: the new `.github` tree.
- `00_FMOS/S1/RUNTIME_CONTRACT.json`, `lane_switch_blob`: the new blob of `REVIEWED_MERGE_LANE.json`.

Precomputed values hold only if nothing else in `.github` or those two files changes first:

| Base | `.github` after | lane blob after |
|---|---|---|
| #2472 head `cf7d89a1` (the intended base, R1) | `912e9fa2a9d5fe1198766f8d3f412cdd3b4d8ffa` | `249a45f9b4fd77db9cc355c43928375e06f77614` |
| main `9a98234c` (not allowed before R1) | `5127c527303b85ccdbf93c54c9ccc9f60d2c36ad` | `4e102197d435825263394dd1cc49c4416e1a8db0` |

Unchanged:

- `00_FMOS/S1_WORKFLOW_ISOLATION_V1.json`: the job-level derivation is identical with the patch.
- `BOOTSTRAP.txt`: so no BOOTSTRAP paste is needed.

Lane consequence after wiring: the derivation then counts `tests/oracle/*` (four files) as executed by a writer job, so later edits to them get a HIGH floor. `scripts/oracle/*` already has that floor: the `operate` job in `framework-learning-operations.yml` executes everything under `scripts/`.

## Residual risk: which run posted the comment

GitHub does not record which run posted an issue comment. Another workflow on main that posts an identical body inside the receipt step's window would pass the verifier; the S1 `executor_post` check documents the same residual. Narrowing measures already in place:

- the bot identity and Actions-app checks;
- the step window;
- the evidence's retrieval times inside the same job;
- the snapshot byte pins.

**Option B (owner-only, HIGH_IMPACT):** artifact attestations. The receipt step attests the produced evidence with the run's OIDC identity, and the verifier checks the attestation's workflow, ref, run_id and run_attempt. This needs the `id-token: write` and `attestations: write` permissions, which is a workflow permission change. That makes it HIGH_IMPACT, owner-present only, and not proposed in these patches. A job-log binding is the lighter alternative, but it needs authenticated log reads, which is an `actions: read` change.

## Open owner decisions

- **Index issue.** The default is 722. A dedicated issue also works: change `COMPASS_OUTCOMES_RECEIPTS.receipt_issue` and `issue=` together.
- **Admission semantics.** v1 binds admission to the exact unedited CN publication receipt. A separate ORACLE admission receipt would be a v2 policy.
- **Issuer attempt policy (new).** `issuer_attempts = {1}`. If a Pages deploy needed a re-run, that week's targets can never verify. Allowing `{1, 2}` widens replay surface; the decision is the owner's.
- **Settlement recovery.** Attempt 1 only. If the receipt step fails after the evidence reached main, the target stays pending (the reader returns None) until the owner decides. There is no automatic backfill.

## Rollback

- **Now:** delete this PR's paths. Nothing imports them, and the default-off test shows no existing output changes.
- **After the patches are applied:**
  - keep the literals `'0'`: every new step exits before any command, and staging finds nothing;
  - or revert both patches and the two pin edits together.
- **After activation:**
  - set the literals back to `'0'`;
  - produced evidence files are inert without a verifying receipt;
  - posted receipts are append-only comments, and a wrong one makes its target fail closed;
  - resolving a wrong receipt is an owner decision, never an automatic re-post.

## Lane of this PR

The S1 `path_exclusions` scan covers `.patch.txt` content too. The wiring patch necessarily contains the receipt step's job-token env line and its CLI calls, which are writer tokens, so the PR floor is **OWNER_GATED** from those two files. The Python, JSON and Markdown files carry no writer or forgery token; `test_settlement_producer_v1.py` asserts this with the scanner's own patterns. Without the patch files, the floor is HIGH, because new `scripts/oracle/*` code counts as writer-executed through `scripts/`.
