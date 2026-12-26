# ORACLE #722: source and settlement custody chain (default-off)

| State | Value |
|---|---|
| IMPLEMENTED | Producer, custody verifier, the R2/R3/R4 production adapters and tests in this PR. The R2/R3 caller (the `produce` CLI) and the R4 consumer custody (the consumer's own script entrypoint) are reachable only behind `CN_ORACLE_RECEIPT_FOLLOWUP` exactly `1` inside the exact `mature` job on main, attempt 1; the switch is `'0'` on main. |
| PROPOSED | Workflow wiring: two owner-gated `.patch.txt` files, **not applied**. |
| CI | See the PR's check runs for the exact head. |
| REVIEWED | No. This PR is Claude-authored and needs a non-Claude exact-head review. |
| MERGED | No. |
| PRODUCTION | No. No real run, comment, price, admission or settlement exists for any value in the tests. |

Both switches stay the literal `'0'`. With the switch off nothing imports `scripts/oracle`; the consumer's only reference is one lazy import inside `_native_cli_custody` (tested: no `scripts.oracle` module is loaded by the default-off script).
Author: Claude (sole ORACLE implementation writer, Chief ACK #1156/7522354956).

## Implemented in this PR (default-off)

| Path | Role |
|---|---|
| `scripts/oracle/settlement_producer_v1.py` | **Producer.** For one binding, observes the last closed Binance 1m candle `[target-60 s, target-1 ms]` per leg through the original `owner.binance_request` and `owner.parse_binance`, recomputes admission from the CN publication comment itself, and builds `FORECAST_SETTLEMENT_ORACLE_EVIDENCE_v1` bytes plus raw legs (pure). Writes them once (descriptor-bound, no symlinks, raw legs first, evidence last, identical bytes no-op, differing bytes fail closed). Batch with per-target isolation, and the `ORACLE_SETTLEMENT_PRODUCED_v1` list, bound to its run id and attempt. Stored evidence counts as `ALREADY_PRESENT` only when its stored bytes verify (CP037); otherwise the target fails `ORACLE_PRODUCER_EXISTING_EVIDENCE_INVALID` with no fetch and no rewrite. An optional `AcquisitionClock` (CP036) bounds a live read after the due cutoff; replay without it is unchanged. Price bytes come only from an injected `KlineSource` (interface). No production client and no network in this module. The `produce` CLI exits 2 with `ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED` unless the switch is exactly `1`; then it delegates to `production_runner_v1.run`. |
| `scripts/oracle/production_runner_v1.py` | **R2/R3 caller** (Chief candidate #2479/7814720341, integrated). Accepts only the exact local Actions context of the `mature` job of `Official Compass Outcomes` on `refs/heads/main` (workflow ref, job, event, run id, attempt 1, workspace equal to `--repo-root`), an absolute `--produced` named `oracle-settlement-produced-<run>-<attempt>.json` directly in `RUNNER_TEMP` that does not exist yet (dangling symlinks included), and an aware cutoff not in the future. Then, in order: `LocalMainSnapshot` against the event SHA, the consumer's own complete bounded receipt census (any failure is `ORACLE_PRODUCER_RECEIPT_CENSUS_FAILED`, never partial), `produce_from_receipts` with one `AcquisitionClock`, and the run-bound list written with exclusive create (never overwritten). Partial success writes the exact created list and exits 2. The local context is a precondition, not authenticated custody: the receipt verifier still checks the run independently. |
| `scripts/oracle/custody_receipt_v1.py` | **Custody.** `ORACLE_SETTLEMENT_RECEIPT_v1`: builder, strict verifier, `make_authenticated_custody` adapter, `plan`/`stage`/`readback` CLI. `stage` (for the owner-gated commit step) adds exactly the paths of the targets this run attempt created, or nothing: see "Staging" below. New in this head: it verifies the **issuer Pages run** the binding names (workflow path, id and name; `main`; head equal to the binding's `site_checkout_sha`; attempt; event; completed success; publication comment inside the run window), and that every leg's **retrieval time lies inside the settlement job, before the receipt step** (`ORACLE_CUSTODY_EVIDENCE_NOT_FROM_RUN`). |
| `scripts/oracle/owner_kline_source_v1.py` | **R2 adapter**, reached only through the caller above. `OwnerKlineSource`: the production `KlineSource` over the owner's own `owner.fetch_bytes` (GET, owner headers, 20 s timeout, no credential). It accepts only the exact `owner.binance_request` URLs of verified due bindings, allows one fetch per (binding, leg) and spends it before the fetch (no retry, no other URL), stamps the receipt time with the run's `AcquisitionClock` after the bytes arrive, and bounds the returned bytes to the producer's raw limit. |
| `scripts/oracle/receipt_targets_v1.py` | **R3 adapter**, reached only through the caller above. Due `(binding, publication)` pairs composed read-only from the consumer's own `_receipt_frozen_targets`, `_oracle_time` and `oracle_settlement_binding`; the consumer is not edited. Its selection equals the consumer's `receipt_followup` selection, stderr included. Per target, isolated: binding validation, due check, admission v1 recomputed from the comment, stored evidence. Every due key lands in exactly one bucket (selected, already present, deferred, error); see "Capacity" below. `produce_from_receipts` composes R3 + R2 + the producer batch. |
| `scripts/oracle/custody_readers_v1.py` | **R4 adapters.** The consumer's script entrypoint builds `consumer_custody` only behind the switch (see the next row); the R2/R3 caller uses `LocalMainSnapshot` only as a precondition. `LocalMainSnapshot` (pinned commit of the job's checkout: HEAD equal to the tracking ref of main and to the run's event SHA; exact regular blobs of custody's own paths only, size before read, blob id recomputed; replacement refs and inherited VCS variables ignored), `CustodyReadApi` (GET only on custody's fixed endpoints, same host, headers, timeout and 4 MB cap as the consumer's transport, no credential, no redirect, no retry, strict JSON, hard read budget 1..60), `CountedCustody` (explicit tally), and `consumer_custody`, which builds them for `strategic_compass_outcomes.main(authenticated_custody=...)`. |
| `tests/oracle/test_owner_kline_source_v1.py`, `test_receipt_targets_v1.py`, `test_custody_readers_v1.py` | Adapter tests: fake urlopen and opener, a real temporary repository built offline, network tripwired. Includes the parity test on the five CP040 collections plus a cross-week shared-key case, an end-to-end run to `MATURED`, and the default-off proof again with the three adapters imported. |
| `tests/oracle/test_production_runner_v1.py` | Caller controls on a real temporary filesystem: switch off or missing, each wrong context value, attempt 2, bool or zero ids, workspace and output-path checks, naive or future cutoff, stale manifest and dangling symlink (no census), snapshot before census, census failures with their own code, partial success, output race, invalid result, and the real `main()` entry with the switch on, off and in a wrong job. Census, snapshot and batch are mocked; no network. |
| `scripts/learning/strategic_compass_outcomes.py` | **Consumer, R4 entrypoint only.** Adds `_native_cli_custody` and `main(native_cli=False)`; the script entrypoint passes `native_cli=True`. The mirrored R3 selection functions are unchanged and still hash-pinned. Switch off: same output as before, no new import. |
| `tests/oracle/test_native_cli_custody_v1.py` | R4 entrypoint controls: exact factory call, default-off equality with the imported path, each wrong context field, `workflow_dispatch`, snapshot refusal and factory errors without census or payload leak, real temporary Git repositories (hermetic `fast-import` builder) for event drift, tracking drift and a valid pin, the actual script entrypoint under a socket tripwire, a future cutoff, an unknown flag value, and a subprocess proof that the default-off script loads no `scripts.oracle` module. |
| `tests/oracle/fixtures/SYNTHETIC_ORACLE_CHAIN_v1.json` | The one chain fixture. Labelled `SYNTHETIC_TEST_ONLY_NOT_PRODUCTION` in its name and header; tests assert nothing reaches the production paths. |
| `tests/oracle/synthetic_chain_v1.py` | Chain builder (not collected). Every hop is real code; only transports are in-memory fakes. |
| `tests/oracle/test_settlement_chain_v1.py` | End to end, plus 26 typed rejections. |
| `tests/oracle/test_settlement_producer_v1.py` | Producer and writer unit tests, CLI refusal, static boundary checks. |
| `tests/oracle/test_custody_receipt_v1.py` | Verifier contract tests. |
| `tests/oracle/test_custody_wiring_patch_v1.py` | Proves the two patches on temporary copies only. |
| `tests/oracle/test_custody_staging_v1.py` | Runs the patched commit step for real (bash, a real index, a disposable local bare origin) and the `stage` function. |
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

`test_default_off_v1.py` itself is unchanged at this head. `test_custody_readers_v1.py` reruns the same child with the three adapter modules imported first and asserts they were loaded: the records are again identical to the blocked run. No existing module imports an adapter, and no flag or variable selects one.

Two controls show the harness sees the switches: `CN_EXPERIMENTAL_STRATEGIC_V2='1'` changes the issuer bytes, and the followup switch at `'1'` changes the consumer stderr. In session, the same child also ran against a `git archive` extract of main `9a98234cac0bb15a61119312c4f08d304c22ec6a` (before) and this branch (after): the records were identical.

## Proposed wiring: owner-gated patches, not applied

- **`compass-outcomes.custody-wiring.patch.txt`**: workflow only.
  - Base: main blob `f386df4f052e` (#2472 merged; main `44401bed`), giving `071a111642da`. Additions only.
  - (0) A new first step, `Record monotonic budget origin for optional Oracle work` (soft). It writes the whole seconds of `/proc/uptime` to `ORACLE_JOB_STARTED_UPTIME`. It runs with the switch off too, and nothing outside the ORACLE producer step reads the value.
  - (A) A new step, `Produce ORACLE settlement evidence` (`id: oracle_producer`), after `Verify forecasts were not rewritten`. It is soft (`continue-on-error: true`), like the existing optional research steps, so an ORACLE error never blocks original outcome maturation. It first clears the run-local produced list `$RUNNER_TEMP/oracle-settlement-produced-<run_id>-<run_attempt>.json`, then the producer writes it, bound to that run id and attempt.
    - **Deadline (Codex P2 4991922651, NEXUS #2479/7921485138).** Self-tests and producer share one process deadline: `min(90, 720 - elapsed - 210)` seconds, where 720 s is the job timeout and 210 s is reserved for the legacy commit, push and readback (180 s) plus runner margin (30 s). A missing, malformed or reversed clock, or no time left, starts no process. A timeout or any failure removes the produced list, so staging adds nothing and the legacy commit still runs. The 90 s cap is a proposal: recent native runs of the whole job took about 2 to 4 minutes, but the enabled producer has no native latency yet. Files a killed producer already wrote stay untracked in that runner and are never staged.
    - **Self-test isolation (Codex P2 4991922649).** The self-test command alone runs with the switch at `0`; the producer keeps the step's literal. The default-off CLI test also no longer reads the caller's environment.
  - (B) The existing commit step gains its own literal `'0'` and one ORACLE sub-block (see "Staging" below). The outcome staging, commit, push and readback lines are unchanged and never read the switch.
  - (C) A new step, `Post ORACLE settlement custody receipts`, after the remote readback. It first fails the job if any ORACLE path was left out of that push (a refused staging), then posts receipts only for targets the run-bound list names, and fails the job (so the existing incident opens) if the producer step failed.
  - Each ORACLE site reads its own step's literal `'0'` and runs no command unless it is exactly `1`.
  - It uses the workflow's existing `contents: write` and `issues: write`. No trigger, permission, action, secret or job changes.
- **`switch-pins-test.patch.txt`**: against main blob `846fdea161ea`, giving `7c8b959e6c45`.
  - It turns #2472's pin test into exact `(file, step, line)` sites: one for the V2 switch, eight for the followup switch (four env literals, three guards and the self-test command's own `0`).
- **`test_custody_wiring_patch_v1.py`** checks the following on a temporary copy:
  - `git apply --check` succeeds (or the patch is already applied), and the test fails as stale otherwise;
  - YAML structure: nothing else changes;
  - step order;
  - every switch site is `'0'`, its guard or the self-test's own `0`, never a comment;
  - with `'1'` and a fixture clock: bounded success, the exact deadline at its edges, a refused clock, an exhausted budget, a real timeout and a failed self-test;
  - only the producer and its clock are soft, and with `'1'` a failed producer still fails the job;
  - with `'0'`, the producer step, the receipt step and the staging sub-block run no command under bash (fake binaries) and write nothing;
  - one run-local produced list, never a fixed `/tmp` path;
  - with both patches applied, the real pin test passes on the patched workflow.

### Staging (CP035, #2479/7539150426)

On `5dd039cc` the staging block had no guard and added every ORACLE JSON it found. Run for real (bash, a real index, a local bare origin), it pushed 3 planted paths with the switch `'0'`, 1 for evidence without legs, 2 for an ETHBTC target missing a leg, 4 with an extra raw JSON, and 5 with a target the run never produced (`test_custody_staging_v1.py`, red on `5dd039cc`).

Now, with the literal exactly `'1'`, the sub-block calls `custody_receipt_v1.py stage`, which is all or nothing:

1. the attempt is within policy (attempt 1, as `plan`);
2. the run-local produced list exists and names this run id and attempt (`PRODUCED_RUN_MISMATCH`, `STAGE_MANIFEST_MISSING`);
3. the ORACLE part of the tree is exactly the untracked files of the listed targets: no staged, modified, deleted or ignored ORACLE path (`STAGE_TREE_NOT_CLEAN`), no unlisted path such as planted evidence, an unrelated target, an extra or temp file (`STAGE_UNLISTED_PATH`), no listed path missing (`STAGE_EVIDENCE_MISSING`, `STAGE_LEG_MISSING`) or already tracked (`STAGE_NOT_CREATED_THIS_RUN`);
4. each listed target verifies with the same reader as `plan` (exact leg set, regular files, strict schema and digest, raw SHA-256 and length) and was observed at or after its target time (`STAGE_NOT_DUE`);
5. then one `add` of the exact paths, with literal pathspecs.

A refusal prints its typed code, adds nothing, resets any ORACLE path in the index to the checked-out state, and never blocks the outcome commit. The receipt step then fails the job after the push (`ORACLE_SETTLEMENT_EVIDENCE_NOT_ON_MAIN`), so the existing incident opens. Planted evidence plus a planted list written by an earlier step of the same job remains possible in principle; the verifier's job-window check (g) still refuses evidence observed outside the settlement job.

## Production-coupling requirements (all before any switch flips)

- **R1.** Done: #2472 merged as `4d127819`. Both patches apply-check against main `44401bed`.
- **R2.** A reviewed production `KlineSource` adapter over the owner's existing transport (`owner.fetch_bytes`):
  - GET only;
  - the exact owner URL;
  - the real receipt time.

  It replaces `_production_source`, and the live runner passes one `AcquisitionClock` (CP036) so a truthful receipt time after the cutoff is accepted. **Adapter in this PR** (`owner_kline_source_v1.py`, from CP039), constructed by `produce_from_receipts`; the runner `production_runner_v1.py` (Chief candidate #2479/7814720341) calls it from the `produce` CLI with one `AcquisitionClock`, only behind the switch. Still to do: the reviewed workflow wiring and its release.
- **R3.** Production due targets: `(binding, publication)` pairs from the existing consumer's receipt reader (`_receipt_documents`, `_receipt_frozen_targets`, `oracle_settlement_binding`), due targets only. It replaces `_production_targets`. **Adapter in this PR** (`receipt_targets_v1.py`, from CP040, without the consumer edit); the runner passes the consumer's own complete bounded census (`_receipt_documents`) as `comments`, and a failed census is `ORACLE_PRODUCER_RECEIPT_CENSUS_FAILED` with no target produced.
- **R4.** Custody wiring: pass `make_authenticated_custody(api, snapshot, COMPASS_OUTCOMES_RECEIPTS)` through #2472's `main(authenticated_custody=)`.
  - `api` is a read-only GET client for the fixed endpoints: comment by id, index listing, run, attempt jobs, issuer run.
  - `snapshot` is a main-pinned reader plus an ancestry check.
  - **Adapters in this PR** (`custody_readers_v1.py`, from CP041 and CP042): `consumer_custody(repo, event_sha=..., max_reads=...)`. Caller in this PR (Chief candidate #2479/7815265184): `strategic_compass_outcomes.py` run as a script calls `main(native_cli=True)`, and with the switch exactly `1` in the exact job (repository, workflow, workflow ref, ref, job, event, attempt 1, run id, event SHA, workspace equal to `--repo-root`, cutoff not in the future) builds `consumer_custody(repo, event_sha=GITHUB_SHA, max_reads=60)`. A refused snapshot or any construction error skips the ORACLE receipt follow-up with a typed stderr line and leaves legacy maturity unchanged; imported callers keep the explicit `authenticated_custody=` seam. Still open: the capacity decision below (a fixed 60-read ceiling; native rotation now spreads first attempts, but gives no coverage guarantee) and the runtime pin policy (`ref: main` versus the event SHA, CP041).

## Capacity and read budget

- **Producer side (solved here).** Stored evidence that verifies is `ALREADY_PRESENT` before the `MAX_TARGETS = 64` cap, so history never takes a slot. The rest go oldest first, at most 64, and every key past the cap is returned as `DEFERRED` with counts (`due`, `selected`, `already_present`, `deferred`, `failed`). Nothing is dropped silently.
- **Consumer side (explicit, not solved).** Custody reads are per target and are not cached: one listing page per page of the receipt index, plus five GETs when a receipt is found (readback, run, attempt jobs, publication, issuer run). That is 6 reads at one listing page, or 1 when there is no receipt yet. A read past `max_reads` (at most 60) is not made; the target gets the typed reason `ORACLE_CUSTODY_API_BUDGET_EXHAUSTED` (pending, nothing written) and counts as `deferred` in `CountedCustody.summary()`.
- **Starvation risk (activation blocker).** The consumer's `settle_receipt_target` previews with empty evidence, so it calls custody for every due key on every run, including keys already matured (those end as a duplicate no-op). It walks weeks oldest first. With 6 reads per receipted key, at most 10 keys verify per run. A week has 12 keys (3 assets x 4 horizons), so once more than 10 receipted keys are due, the newest keys are deferred on every run, visibly but permanently. The options all need a decision and none is in this PR:
  - (a) a per-invocation memo of identical GETs in `CustodyReadApi`: the listing, run, jobs and issuer run are shared by all keys of one settlement run;
  - (b) skip custody for keys whose outcome is already stored, which is a consumer change;
  - (c) a larger budget.
- **Native rotation (Chief #2479/7833326987, applied).** The native hourly entrypoint now passes `rotation_slot = UTC hour` to `receipt_followup`. The due keys are selected exactly as before; only the order of first attempts rotates, by a stride coprime to the cohort size and at most 10. For a fixed cohort on consecutive hourly slots, every key starts a fresh read budget within N slots, so later keys are no longer permanently behind the same prefix. Every attempt still goes through the original custody verifier and owner, including an already matured target, and the results keep the original report order. Imported callers keep the unrotated order (no `rotation_slot`), and both switches stay OFF. This is stateless fair scheduling, not authenticated prior coverage: missed slots, a changing cohort, remote rate limits or outages, the index-page cap and snapshot drift can still leave a key unattempted, and nothing records or claims that a key was inspected. Options (a)–(c) remain open; CP053 stays the offline tool if provable continuation becomes mandatory. The R3 parity pin of `receipt_followup` was updated to the new source after the parity tests passed.

## Adapter residuals (not solved here)

- **Owner transport.** `owner.fetch_bytes` follows redirects and reads the whole body before the adapter's size check. The adapter does not claim redirect pinning; a separate source policy would.
- **No issuer check at production time.** R3 drops CP040's callback, so evidence can be produced for a target whose issuer run later fails custody. Such evidence is inert: the target stays pending with a typed reason, and nothing settles.
- **Two reads of the publication index.** The producer runner and the consumer each take their own census. Sharing one census needs a runner design.
- **Inputs a runner must supply.** The run's event SHA (`consumer_custody`), the comments (`produce_from_receipts`) and a fixed `max_reads`. An invalid `max_reads` is refused with `ORACLE_CUSTODY_ARGUMENT_INVALID` before any read.
- **Local is not remote.** The snapshot proves the checkout's bytes and its tracking ref of main, not that the tracking ref is the remote main.
- **R5.** A non-Claude exact-head review of this PR.
- **R6.** The owner applies both patches, rebased if the wiring test reports them stale, together with the S1 pins below, in one reviewed change.
- **R7.** Owner-present activation: flip all four followup literals together, under the existing release, #722 runtime authority and #2318 concurrence gates. There is no W50 backfill and no W51 activation in this PR.
- **R8.** The open owner decisions below are resolved.

## S1 pins needed when the workflow patch is applied

Exactly as #2472 did:

- `00_FMOS/S1/REVIEWED_MERGE_LANE.json`, `pins[".github"]`: the new `.github` tree.
- `00_FMOS/S1/RUNTIME_CONTRACT.json`, `lane_switch_blob`: the new blob of `REVIEWED_MERGE_LANE.json`.

Compute both on the tree they are released on. Earlier precomputed values (base main `44401bed`) are removed: `.github` and the wiring patch have both changed since.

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

## Review inputs at this head

| Input | Decision |
|---|---|
| CP035 #2479/7539150426 (staging) | Applied, own implementation: run-bound list, all-or-nothing, reset on refusal, receipt-step surfacing. The CP038 staging helper was not used: it accepts a missing list silently, reads an unbound list, and checks evidence only against its own embedded binding. |
| CP036 #2479/7539288487 (live clock) | Applied: the CP038 producer delta, unchanged, apply-checked against producer blob `5bdb5f21`. Not wired: the CLI still refuses. |
| CP037 #2479/7539357905 (stored evidence) | Applied: the same CP038 delta; twelve corrupt cases were `ALREADY_PRESENT` on `5dd039cc` and now fail typed. |
| CP039 #2479/7539773920 (R2 adapter) | Adapted as `owner_kline_source_v1.py`. Kept: the owner transport, a URL allowlist built before any fetch, the post-fetch receipt time, the byte bound. Changed: built from bindings that the owner's own validator accepts, not from caller-supplied `(target, symbols)` pairs; the run's `AcquisitionClock` (CP036) instead of a bare callable; one fetch per (binding, leg), spent before the fetch, so a failed or repeated request is never fetched again (`ORACLE_PRODUCER_REQUEST_REPEATED`; the candidate's set allowed repeats); every transport exception typed as `SOURCE_UNAVAILABLE`; typed refusals for duplicate and too many targets. Not wired: `_production_source` still refuses. |
| CP040 #2479/7539856981 (R3 discovery) | Adapted as `receipt_targets_v1.py`, **without** the candidate's edit of `strategic_compass_outcomes.py`: the consumer's selection is mirrored step for step, its source is pinned by hash (a consumer change fails the pin test), and parity is tested against the real `receipt_followup` on the five collections plus a cross-week shared-key case. Dropped: the caller-supplied `verify_issuer` callback (no authority from a callback; custody re-checks the issuer run at settlement, see "Adapter residuals"). Added: admission against the expected custody contract, already-present before the cap, oldest first, explicit deferral, per-target error isolation. Not wired: `_production_targets` still refuses. |
| CP041 #2479/7540126578 (local main snapshot) | Adapted as `LocalMainSnapshot`. Kept: HEAD = tracking ref of main = event SHA, `ls-tree` single regular blob, size before read, blob id recomputed, `--no-replace-objects`, exit codes 0/1 for ancestry. Changed: separate typed codes (`SNAPSHOT_NOT_MAIN`, `SNAPSHOT_EVENT_DRIFT`, `SNAPSHOT_PATH_INVALID`); the path allowlist comes from custody's own path functions instead of copied patterns; the root must be the checkout's top level; inherited VCS variables are dropped from the child environment (the candidate inherited them, so a stray directory override would redirect every read); listing over the full tree. |
| CP042 #2479/7540203378 (read API, capacity) | Adapted as `CustodyReadApi` + `CountedCustody`. Kept: GET only on custody's fixed paths, the consumer transport's host, headers, 8 s timeout and 4 MB cap, redirect refusal, status 200 and same-URL checks, bounded read, strict JSON, budget 1..60, no retry. Changed: the listing is allowed only for the contract's receipt issue and page limit (the candidate also allowed #1593 and 20 pages); a read past the budget is its own code, `API_BUDGET_EXHAUSTED`, counted as `deferred` (the candidate reported it as `API_UNAVAILABLE`, indistinguishable from an outage); a bad response is `API_RESPONSE_INVALID`. Not done: the candidate's suggested invocation-local census sharing; the capacity concern stands (see "Capacity"). |
| Chief #2479/7814720341 (R2/R3 caller) | Applied as sent (3 files, raw diff sha256 `b42c84fc…`, apply-checked on producer blob `8b12d8a3`), plus one change: every census failure is its own typed code `ORACLE_PRODUCER_RECEIPT_CENSUS_FAILED` (before, a page error read as `ARGUMENT_INVALID` and a transport error as `WRITE_FAILED`); red first. Docstrings and this README no longer say the CLI refuses unconditionally. Default-off CLI output is byte-equal to the previous head in script and `-m` mode. |
| Chief #2479/7815265184 (R4 native entrypoint) | Applied (raw diff sha256 `68039d8a…`, apply-checked on consumer blob `afa49667`), with two test changes and no code change: the test's temporary repositories are built with this PR's hermetic `fast-import` builder instead of `commit` calls under the user's git configuration (the S1 lane scanner counted three of those lines as writer tokens), and a subprocess test proves the default-off script loads no `scripts.oracle` module. The boundary test now allows exactly the one lazy import inside `_native_cli_custody` (and the producer's one lazy import of the R2/R3 caller), nothing else. Not solved here, as the candidate states: runtime pin policy (CP041), the 60-read capacity, R5–R8. |

## Rollback

- **Now:** delete this PR's paths. Nothing imports them, and the default-off test shows no existing output changes.
- **After the patches are applied:**
  - keep the literals `'0'`: every new step and the staging sub-block run no command;
  - or revert both patches and the two pin edits together.
- **After activation:**
  - set the literals back to `'0'`;
  - produced evidence files are inert without a verifying receipt;
  - posted receipts are append-only comments, and a wrong one makes its target fail closed;
  - resolving a wrong receipt is an owner decision, never an automatic re-post.

## Lane of this PR

The S1 `path_exclusions` scan covers `.patch.txt` content too. The wiring patch necessarily contains the receipt step's job-token env line and its CLI calls, which are writer tokens, so the PR floor is **OWNER_GATED** from those two files. The Python, JSON and Markdown files carry no writer or forgery token, with one exception: the REST base constant of the read-only custody client in `custody_readers_v1.py` (GET only, no credential) matches the scanner's API-host pattern, an x10 hit. `test_settlement_producer_v1.py` asserts this with the scanner's own patterns and allows exactly that one line, so any other hit still fails.

**Lane change at this head:** before the adapters, the floor without the patch files was HIGH, because new `scripts/oracle/*` code counts as writer-executed through `scripts/`. It is now **OWNER_GATED** from that line alone. The PR's overall floor is unchanged (OWNER_GATED from the patch files).
