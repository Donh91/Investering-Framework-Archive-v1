# ORACLE #722 custody transport A: owner-gated rollout

Status: **PATCH_DRAFT, not applied. No activation.** Both ORACLE switches stay the literal `'0'`.
Author: Claude (sole ORACLE implementation writer, Chief ACK #1156/7522354956). Independent
non-Claude review is required before any merge.

## What exists after this PR (inert)

| Path | Role |
|---|---|
| `scripts/oracle/custody_receipt_v1.py` | `ORACLE_SETTLEMENT_RECEIPT_v1` contract: pure builder, strict verifier, `make_authenticated_custody` adapter, and a `plan`/`readback` CLI used by the drafted step. No network, no credential, nothing imports it. |
| `tests/oracle/test_custody_receipt_v1.py` | Offline unittest suite (socket tripwire), including the real `read_verified_oracle_settlement` integration. |
| `compass-outcomes.receipt-step.patch.txt` | The owner-gated workflow change below. Not applied. A unified diff with a `.txt` suffix, because the S1 diff scan allowlists text suffixes only. |

## The patch

Made with a real diff against #2472 head `cf7d89a1ff64fa5af00b44b226605a7920a8f346`
(base blobs: `compass-outcomes.yml` `f386df4f052e`, `test_weekly_publication_resilience.py`
`846fdea161ea`). It applies with `git apply compass-outcomes.receipt-step.patch.txt` on that
head; rebase it if #2472 changes.

- Adds ONE step, `Post ORACLE settlement custody receipts`, to the existing `mature` job,
  directly after `Commit mature outcomes with remote readback` (so it only runs once this run's
  evidence is pushed and read back on main).
- Uses the workflow's existing `issues: write`. No change to triggers, the permission block,
  actions, secrets, variables or concurrency.
- Guarded by its own literal `CN_ORACLE_RECEIPT_FOLLOWUP: '0'`: the run script exits at once
  unless that literal is `1`. It also no-ops when the producer listed nothing, and fails (opens
  the existing incident) if ORACLE evidence in the tree is not committed.
- Updates #2472's switch-pin test to exact `(file, step, line)` triples: the switch may appear in
  exactly these two steps, and the receipt step may only read its own literal.
- Steps when on: run the custody tests; list existing comments on the index issue; `plan`
  (canonical bodies; an identical bot receipt is skipped, a different one fails closed; attempt
  must be 1); post each body with the GitHub CLI; read it back by id; `readback` prints
  `ORACLE_SETTLEMENT_RECEIPT_POSTED_v1 <comment_id> <body_sha256>` to the job log.

## Rollout order (each line is a separate owner or S1 decision; nothing here authorizes one)

1. #2472 (switch plumbing) merges under its own gates.
2. This PR (inert module and tests) merges after independent non-Claude exact-head review.
3. **Producer (missing, see below)** merges.
4. The owner applies this patch, rebased on main, and updates the S1 pins the same way #2472 did
   (`.github` tree pin in `00_FMOS/S1/REVIEWED_MERGE_LANE.json`, `lane_switch_blob` in
   `00_FMOS/S1/RUNTIME_CONTRACT.json`).
5. Wiring, in the files #2472 owns: pass
   `make_authenticated_custody(api, snapshot, COMPASS_OUTCOMES_RECEIPTS)` as
   `main(authenticated_custody=...)`. `api` is a read-only GET client for the four fixed
   endpoints; `snapshot` is a `ReaderSnapshot` over a reader pinned to `refs/heads/main` (the
   `truth_integrity` GitHubObject reader pattern) plus an ancestry check from the same store.
6. Owner-present activation: flip every `CN_ORACLE_RECEIPT_FOLLOWUP` literal together, under the
   existing release, #722 runtime authority and #2318 concurrence gates.

## Producer contract this transport expects (not built here)

- Writes `research/framework_memory/settlement_evidence/oracle/<target_key>.json` and
  `research/framework_memory/settlement_raw/oracle/<target_key>/<SYMBOL>.json` once, in the
  existing owner format that `read_verified_oracle_settlement` reads.
- Sets `admission = {"receipt_id": binding.receipt_id, "receipt_sha256": sha256(utf-8 body of
  that CN_MONDAY_PAGES_DELIVERY_v1 comment)}`. The evidence must carry `admission` before the
  settlement receipt can exist, so admission cannot be the settlement receipt itself.
- Writes `/tmp/oracle-settlement-produced.json` =
  `{"contract": "ORACLE_SETTLEMENT_PRODUCED_v1", "created": [<target_key>, ...]}` listing only
  targets whose evidence it CREATED in this run.
- The existing commit step must also stage the two ORACLE evidence directories (an owner-gated
  workflow edit that belongs with the producer).

## Open owner decisions

- **Index issue.** Default 722 (closed, unlocked; a comment does not edit the issue). A dedicated
  index issue also works: change `COMPASS_OUTCOMES_RECEIPTS.receipt_issue` and `issue=` together.
- **Admission semantics.** v1 binds admission to the exact unedited CN publication receipt the
  binding names. A separate owner-approved ORACLE admission receipt would be a v2 policy.
- **Recovery.** Attempt 1 only, and any rerun invalidates the receipt (the run readback is the
  latest attempt). If the step fails after the evidence reached main, the target stays pending
  (the reader returns None) until the owner decides; there is no automatic backfill.

## What the verifier proves, and what it does not

Proves, fail closed with typed `ORACLE_CUSTODY_*` codes:
- the comment is the Actions bot's (login, id, type, posted through the Actions app), unedited,
  on the index issue, and identical when read back by id;
- the body is the exact canonical rendering of the strict schema;
- the run: workflow path, id and name; head on `main`; head SHA; latest attempt equals the
  receipt's attempt (1 by default); event `schedule` or `workflow_dispatch`; completed success;
  same repository;
- that attempt's `mature` job and the receipt step succeeded, and the comment was created inside
  the step's window (120 s slack);
- the run head is an ancestor of the pinned main snapshot, and the evidence and raw bytes at that
  snapshot recompute to the receipt's git blob ids and SHA-256;
- the evidence's binding, admission and leg hashes agree with the receipt, and admission is the
  SHA-256 of the exact CN publication comment for the binding's week.

Does not prove:
- **Which run posted the comment.** GitHub does not record it. Another workflow on main that
  posts inside the step window would pass; the S1 `executor_post` check documents the same
  residual. A job-log binding (as `vault_release_readback_v1` uses) needs authenticated log reads,
  that is an `actions: read` permission change; Option B (artifact attestations) closes it fully
  and needs `id-token` and `attestations` (HIGH_IMPACT, owner-only).
- That the price is right. Custody says which run wrote which bytes; the owner reader still
  re-validates the exact candle, legs, clocks and bytes.

## Rollback

- Before the patch is applied: delete the three paths of this PR. Nothing imports them.
- After the patch is applied: leave the literal `'0'` (no step behaviour), or revert the patch.
- Posted receipts are append-only comments. A wrong receipt makes its target fail closed
  (conflict or ambiguity); resolving it is an owner decision, never an automatic re-post.
