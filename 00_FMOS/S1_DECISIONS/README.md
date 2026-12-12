# S1 decisions: precedent ledger, two-key auto-resolution, owner decision queue

Status: DRAFT, not yet wired into S1. Nothing here changes S1's behaviour until the owner pastes the BOOTSTRAP addendum
in (a) during the re-chain that follows PR #2407. Until then S1 behaves exactly as today.

## Why

On 2026-11-30 S1 printed `OWNER APPROVAL REQUIRED: BRANCH_UPDATE(#2161 #2331) HIGH_IMPACT BLOCKED: NONE`, with no
recommendation, evidence or cost. Both PRs are research-only: #2161 has 1 file and is 3799 commits behind; #2331 has 6
files and is 1374 behind. The research freeze was active, so the answer was deterministic: park them as
RESEARCH_FREEZE_HOLD. The owner should never have seen it.

This folder lets S1 settle such cases itself, from the owner's own earlier decisions, without the owner and without
Claude. Only genuinely owner-only matters reach the owner. Those are printed in **bold** at the top of every S1 output,
and the banner climbs into every framework thread if the owner keeps overlooking it.

## Files

| Path | Contract | What it is |
|---|---|---|
| `00_FMOS/S1_DECISIONS/PRECEDENT_LEDGER.json` | `S1_PRECEDENT_LEDGER_v1` | Versioned owner decisions as rules, the hard lines, and owner overrides |
| `00_FMOS/S1_DECISIONS/OWNER_DECISION_QUEUE.json` | `S1_OWNER_DECISION_QUEUE_v1` | What still waits for the owner, with age, showings and level |
| `scripts/s1_decisions/route_escalation.py` | in `S1_ESCALATION_v1`, out `S1_DECISION_RECEIPT_v1` | The deterministic two-key router |
| `scripts/s1_decisions/owner_queue.py` | | Queue operations: add (a new head, recommendation or rule result refreshes a pending item and keeps its age), shown (counted up to 3), resolve (optionally "remember this"), override, reconfirm, expire, consume, settle (an auto decision retires the pending item it answers), validate; `pages` lists the #1156 pages to read, and `recover` is the reference for the bounded queue search. Every queue change compacts the queue: all pending items, at most the 20 newest resolved entries and none older than 14 days, plus up to 20 unspent executable owner answers (slim) until they are spent or 14 days old, with the dropped ones counted in `rule_stats` |
| `scripts/s1_decisions/render_banner.py` | | The bold Danish banner: owner mode, `--thread` and `--heartbeat`; `--posted` reports a recovered stale queue, `--from-seed` a queue restarted from the seed |
| `scripts/s1_decisions/precedent_health.py` | `S1_PRECEDENT_HEALTH_v1` | The learning loop: AUTO decisions and overrides per rule, CONTESTED rules, escalation rate; `--queue` adds the queue's owner-answer and expiry counters |
| `scripts/s1_decisions/precedent_ledger.py` | | Shared code: validator, hard lines, path classes, matching |
| `tests/s1_decisions/` | | Red-first tests, including today's real case |

The folder sits beside `00_FMOS/S1/`, not inside it. `tests/governance/test_s1_runtime_contract_v1.py` requires every
file in `00_FMOS/S1/` to be blob-pinned by `RUNTIME_CONTRACT.json`. `tests/governance/test_s1_reviewed_merge_lane_v1.py`
forbids subfolders there. Both are pinned through BOOTSTRAP step 3b, and PR #2407 is changing them now. A new, unpinned
sibling folder keeps this PR off every pinned path. The module that `00_FMOS/S1/decisions/queue.py` would have been is
named `owner_queue.py`, because `queue` is a standard-library module name. AGENTS.md section 0.2e item 2 treats a file
with such a name as import shadowing.

Everything is stdlib only and deterministic. The clock is always an input, never the wall clock. There is no network,
no git and no repository write. A receipt is never release authority. It only decides whether S1 asks the owner.

## How a decision is made

S1 builds an `S1_ESCALATION_v1` for anything it would otherwise put on the `OWNER APPROVAL REQUIRED` line:

```json
{"contract": "S1_ESCALATION_v1", "now_utc": "2026-11-30T13:45:00Z", "action": "BRANCH_UPDATE",
 "targets": [{"pr": 2161, "head": "<40 hex>", "state": "open", "draft": false, "labels": [], "risk_class": "LOW",
              "ahead": 1, "behind": 3799, "files": [{"path": "04_MARKET_LEARNING/macro_shadow/....md", "status": "added", "additions": 40, "deletions": 0}]}],
 "gates": {"research_freeze": true, "budget_state": "NORMAL"},
 "s1_recommendation": "PARK:RESEARCH_FREEZE_HOLD",
 "s1_evidence": ["#2161: 1 research-only file, 3799 behind", "research freeze active"],
 "cost_of_waiting": "Ingen: ...", "facts": {}}
```

`python3 scripts/s1_decisions/route_escalation.py --escalation esc.json` prints the receipt. The receipt holds:

- `decision` and `auto`;
- `matched_rule` and `matched_rules`;
- `keys`, the rule key and the S1 key;
- `hard_lines_hit`, `flags` and `reasons`;
- `owner_item`, S1's recommendation plus the rule result;
- `ledger_sha256` and `escalation_sha256`;
- `receipt_sha256`, a SHA-256 over the canonical JSON of every other field.

### The two keys

An escalation is settled **without the owner and without Claude** only when ALL of these hold:

1. **(a) Rule key.** At least one ACTIVE rule matches. It must be unexpired and uncontested, and its `condition` must
   hold. All matching rules agree, which means they share the same verb. For `PARK` the reasons may differ, for
   example R1 and R2 on a Sunday night, and S1's recommendation picks which one applies.
2. **(b) S1 key.** S1's own recommendation equals the outcome of a matching rule. A rule never overrules S1, and S1
   never overrules a rule. Both keys must turn.
3. **(c) Reversible.** Every rule that gives the outcome is marked `reversible`. S1 has not reported
   `facts.reversible: false`. S1 can lower reversibility but never raise it. An `AUTO_APPROVE` is only possible for an
   action that can be undone without a forbidden step (`CLOSE`, `PARK`, `REQUEST_REVIEW`). A branch update, a merge
   and a Pages change are never auto-approved. `PARK` and `AUTO_DENY` do nothing, so they are reversible.
4. **(d) No hard line** is hit.

Anything else is `OWNER_REQUIRED`, and the receipt gives the reasons:

- `NO_PRECEDENT`;
- `KEYS_DISAGREE`;
- `RULES_DISAGREE`;
- `RULE_REQUIRES_OWNER`;
- `RULE_CONTESTED:<id>`;
- `IRREVERSIBLE`;
- `HARD_LINE:<id>`;
- `LEDGER_INVALID`.

The owner item always carries S1's recommendation and what the rules said.

**Owner answer (key 1 is the owner).** `route_escalation.py --queue Q` also reads the resolved items of the owner
decision queue. Suppose Q holds an `OWNER_DECIDED` item with exactly this escalation's action, subject, target PRs and
target heads (each item records the heads it was raised at). Then the owner's answer is the decision: S1's
recommendation and every rule are ignored. The owner's words must be the controlled reply format: target references
(`#<pr>`, or the item's own `Q-` id) and exactly one of the action's two reply words, nothing else (accents, case,
commas, surrounding quotes and a final `.` or `!` aside), and they may name no PR set other than the item's. Any other
word leaves the answer unclear and unused, so `#7 LUK ikke` or `ANMOD kun hvis ...` is never read as `LUK` or `ANMOD`.
The reply words come from the code, never from the item.

- `PARKÉR` is `PARK:OWNER_ANSWER`, `BEHOLD` or `NEJ` is `AUTO_DENY`, and the approving word is `AUTO_APPROVE`.
- It is auto, with `matched_rule` `OWNER_ANSWER:<item id>`, only when (c) and (d) above hold. A hard line, an
  irreversible approval (`OPDATÉR`, `MERGE`, `UDGIV`) or an incomplete escalation stays `OWNER_REQUIRED`, with
  `OWNER_ANSWER_HELD:<item id>`. The owner then acts by hand, and the re-queued item says so.
- An answer is bound to the heads: a new head makes it stale, and the owner is asked again. It is single use: once S1
  has acted on it, `owner_queue.py consume --receipt <receipt>` spends it. Until then compaction keeps it, even past the
  20 newest resolved entries, for at most 14 days, and the router itself refuses an answer resolved more than 14 days
  before the escalation's clock (or after it), whether or not the queue was compacted since.
- **Delayed replies.** S1 applies an `S1_OWNER_ANSWER_v1` with `owner_queue.py resolve --item <id> --decision <words>
  --source <comment id> --answered <its created_at>`. Each item records `revised_utc`, the last change of its head,
  recommendation or rule result. A reply that is not newer than it answers a question the queue no longer asks: the CLI
  prints `STALE_REPLY`, nothing changes, and the owner answers the current question.
- **Settling.** When S1 acts on any auto receipt, `owner_queue.py settle --receipt <receipt> --escalation <escalation>`
  retires a pending item for the same action, targets and subject (`AUTO_DECIDED`). An item queued earlier that a rule
  now decides, for example a research branch update once the research freeze is on, stops asking the owner.
- Residual risk: the queue is a comment that any agent posting as Donh91 can forge. A forged answer can at most do what
  (c) and (d) allow: park, deny, or a reversible approval. It never crosses a hard line.

**Escalation contract (fail closed).** An escalation that lacks a recommendation from the outcome vocabulary, or lacks
non-empty evidence, is flagged `S1_ESCALATION_INCOMPLETE` and goes to the owner. So is one with a malformed clock,
action, target or gate, and so is a merge whose changed files lack integer `additions` and `deletions` (without them a
truncation is invisible), and so is a safety fact (`facts.reversible` or a hard-line flag) that is present but not a JSON
boolean: `"false"` is never read as false. Today's line is exactly that case. The rules are still evaluated, so the owner sees what the
precedent would have said. An action that is not a string from the vocabulary is `null` in the receipt and `UNKNOWN` in
the queue item, so the owner still sees it; an answer to an `UNKNOWN` item is never executed.

**Forgery resistance**, as in `00_FMOS/S1/STEWARD_STATES.md`. The router classifies every changed path itself. It reads
the `governance_prefixes` of `00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1.json`, the governance patterns that AGENTS.md section
0.2e item 1 names outside the manifest (`07_PROMPTS_AND_AGENTS/**` and `**/*__canonical.*`), the lane's own CI surfaces of
item 2 (`scripts/health/**`, the storage gate's code and policy, pytest configuration, `requirements*`, root-level `*.py`,
`sitecustomize.py`, `usercustomize.py`, `*.pth`, `__init__.py` under `tests/` or `scripts/`, and `conftest.py`), and the
ledger's RESEARCH prefixes. A target's
classes are the union of S1's classes and the router's. Its risk is the highest of S1's risk and the class floor, so
GOVERNANCE, CUSTODY, PRIVATE and ROUND3 all have a HIGH_IMPACT floor. A missing risk is EXTREME. The weekly window is
computed from the clock, and S1 can only add to it. An unknown fact never satisfies a predicate.

## (a) BOOTSTRAP addendum (for the owner to paste during the post-#2407 re-chain)

Add this paragraph to `00_FMOS/S1/BOOTSTRAP.txt` as step 5, in the same squash PR that re-chains the pins after #2407.
Then paste the new BOOTSTRAP into the S1 task.

BOOTSTRAP v9 says "NEVER the Python or code sandbox" for its reads, because the sandbox has no network. The router
needs none: it runs on file copies that S1 already fetched with the connector. If the owner prefers S1 not to run code
at all, the durable follow-up is to have the tick-brief workflow (`s1_tick_brief_v1.py`, a pinned path, so this comes
after #2407) attach receipts to B. S1 then only reads them.

```text
5. DECISIONS (S1_DECISIONS v1). Before you add ANY entry to the OWNER APPROVAL REQUIRED line, build one S1_ESCALATION_v1 for it (action, every target PR with head, state, draft, labels, risk_class, ahead, behind and its changed files with status, additions and deletions, the gates research_freeze and budget_state, now_utc, your own recommendation as AUTO_APPROVE, AUTO_DENY, PARK:<REASON> or OWNER_REQUIRED, your evidence as short lines, and the cost of waiting) and decide it with scripts/s1_decisions/route_escalation.py against 00_FMOS/S1_DECISIONS/PRECEDENT_LEDGER.json and 00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1.json, all read at main M with the connector's fetch_file (the router needs no network: run it on those copies; if you cannot run it, apply the two-key rule of 00_FMOS/S1_DECISIONS/README.md exactly and print ROUTER_MANUAL in that entry). An escalation without a recommendation and evidence is invalid. When the receipt says auto=true, act on its decision in this run as an ordinary S1 disposition (PARK: comment and label as STEWARD_STATES.md says), cite rule=<matched_rule> receipt=<first 12 of receipt_sha256>, and do NOT list the item for the owner; once you acted on it, run scripts/s1_decisions/owner_queue.py settle with that receipt and its escalation on the queue copy, so a pending item for the same action and targets leaves the queue (and owner_queue.py consume the receipt when its matched_rule is OWNER_ANSWER:<id>). When it says OWNER_REQUIRED, add it to the owner decision queue and list it. The live queue is the newest S1_OWNER_DECISION_QUEUE_v1 comment by Donh91 in the last 40 comments of Archive issue #1156 (a bounded read: a large connector payload can exhaust your context): fetch https://api.github.com/repos/Donh91/Investering-Framework-Archive-v1/issues/1156 for its comments count N, then its comments?per_page=10&page=<p> for each p that scripts/s1_decisions/owner_queue.py pages --comments N prints (ceil(N/10) and at most 3 earlier pages, newest first), stopping at the first page that holds one, and take the last such comment on that page. If none of those pages holds one, start from 00_FMOS/S1_DECISIONS/OWNER_DECISION_QUEUE.json at M and post it in this run even if unchanged, with recovered_from_seed=true on its first line, so a possibly lost queue is never replaced silently. If any of these reads fails, the queue is unknown: route without --queue, add and post nothing, and keep each OWNER_REQUIRED entry on the OWNER APPROVAL REQUIRED line. Run scripts/s1_decisions/owner_queue.py add on that copy, then owner_queue.py shown on it once for this run's banner (it counts showings up to 3, so it stops changing the queue), and whenever the queue changed or the queue comment is older than 20 h or not on the first two of those pages, post the whole updated queue as a new #1156 comment: first line S1_OWNER_DECISION_QUEUE_v1 contract=S1_OWNER_DECISION_QUEUE_v1, then the queue JSON in one ```json block. This comment is the only place S1 writes the queue; never write the queue file on main. Print the output of scripts/s1_decisions/render_banner.py --posted <created_at of the queue comment> (no --posted for the seed; add --from-seed when the queue started from the seed or its comment's first line has recovered_from_seed=true) as the FIRST block of every S1 output, before S1_ARM and the STATUS LINES, exactly as printed, bold lines included; with nothing pending it is the single line S1_OWNER_QUEUE: 0. The daily S1_HEARTBEAT_v1 carries the --heartbeat line. A receipt is never release authority, and no rule can resolve a hard line.
```

## (b) Framework thread preamble (add once to the ChatGPT project instructions)

```text
S1 OWNER QUEUE (every thread that does GitHub framework work). At the start of the thread, read the live queue: the newest comment on Archive issue #1156 whose first line starts with S1_OWNER_DECISION_QUEUE_v1 (GitHub connector fetch of https://api.github.com/repos/Donh91/Investering-Framework-Archive-v1/issues/1156 for its comments count N, then of its comments?per_page=10&page=<p> for p = ceil(N/10) and at most 3 earlier pages, newest first, stopping at the first page with a match; never fetch more, to keep the thread small; the queue is the JSON in its ```json block). If there is none, or it is older than 26 h, print **S1_OWNER_QUEUE: UNKNOWN (S1 queue not refreshed in 26 h)** — that itself means S1 is not running and the owner must know. If any pending item is L2 or higher (first_raised_utc 24 h or older, or times_shown 3 or more; L3 at 72 h), print the --thread banner of scripts/s1_decisions/render_banner.py FIRST, in bold, before anything else, and keep it at the top of your first answer: **⚠️ S1 AFVENTER EJERENS BESLUTNING (<n>) — ældste <age> — svar her, så skriver tråden svaret i køen**, then one bold line per item with S1's recommendation and the reply format, e.g. Svar: "#2161 PARKÉR" / "#2161 OPDATÉR". If the file cannot be read, print **S1_OWNER_QUEUE: UNKNOWN** and say why; never treat an unreadable queue as empty. When the owner answers an item in this thread, post one comment on Archive #1156: first line S1_OWNER_ANSWER_v1 item=<id>, then the owner's exact words and a link to this message (only the reply format, such as "#2161 PARKÉR", is executed: any other wording goes back to the owner); S1 applies it on its next run with scripts/s1_decisions/owner_queue.py resolve and, when it is reversible and no hard line, executes it. A remembered rule (only when the owner says to remember it) is added to PRECEDENT_LEDGER.json through the normal owner-present lane. Never resolve an item yourself, and never answer for the owner.
```

## (c) How to add a rule

A rule is an owner decision, so it needs the owner's words and a source.

- **From the queue.** Use `owner_queue.py resolve --item Q-... --decision "<owner's words>" --source <comment URL or id>
  --remember '{"outcome": "PARK:<REASON>", "predicates": {...}, "reversible": true}'`. This mints the next `R<n>` with
  that source, scoped to the item's action. It refuses atomically if the new ledger would not validate.
- **By hand.** Edit `PRECEDENT_LEDGER.json` in a PR, bump `version`, and run
  `python3 scripts/s1_decisions/owner_queue.py validate`.

**Rule fields:**
- `id`
- `source`
- `owner_decision`
- `scope`, which holds `actions` and `predicates`
- `outcome`
- `reversible`
- `created_utc`
- `expires_utc`, or `null`
- `condition`: `{"active_while": {...}}`, or `null`
- `status`: `ACTIVE` or `REVOKED`
- `reconfirmed_utc`

**Predicates:**
- `research_freeze`
- `weekly_freeze_window`
- `path_classes_subset`, a subset of RESEARCH and OTHER
- `max_risk_class`
- `target_state`
- `draft`
- `budget_state`
- `min_behind`

Any other key is rejected.

**Learning loop.** `owner_queue.py override` records an owner reversal of an AUTO decision. The rule turns `CONTESTED`
and stops auto-resolving. `owner_queue.py reconfirm` restores it. `precedent_health.py --receipts receipts.jsonl --now
... [--queue Q]` reports AUTO decisions and overrides per rule, contested rules and the escalation rate. With `--queue` it
also reports owner answers given, executed and minted into rules, and expiries. These come from the queue's `rule_stats`
plus its resolved entries, so compaction never changes them. Overrides live in the ledger, which compaction never touches.

**Seed rules:**

| Id | Scope | Outcome | Source |
|---|---|---|---|
| R1 | `BRANCH_UPDATE`, every target open and research-only, research freeze on | `PARK:RESEARCH_FREEZE_HOLD` | Owner, Claude chat 2026-11-30, recorded on Bridge #173 comment 7276646407 |
| R2 | `MERGE`, `BRANCH_UPDATE` or `PAGES_CHANGE` during Sun 20:00Z to Mon 12:00Z | `PARK:WEEKLY_FREEZE` | W49 freeze decision (Bridge handoff 2026-11-29, line 3) |
| R3 | `PAID_API`, `CAP_RAISE` | `OWNER_REQUIRED` | AGENTS.md section 0.2e item 5 (owner 2026-11-16); research freeze, no paid calls |

## (d) Hard lines

These always go to the owner, whatever any rule says. The validator also rejects a ledger whose hard-line list
differs from the code, and it rejects any rule that would auto-resolve one:

| Id | Covers |
|---|---|
| `LIVE_TRADING_OR_FUND_MOVEMENT` | Live trading, order execution or fund movement |
| `PRIVATE_DATA_PUBLICATION` | Publishing private-plane data. This includes a merge or Pages change touching a private path |
| `CREDENTIALS_SECRETS_PERMISSIONS_SETTINGS` | Credentials, secrets, permissions or repository settings. This includes a merge touching a custody path |
| `DATA_DELETION` | Deleting data, including a merge that removes, moves away (renames) or truncates a tracked file outside `scripts/` and `tests/`. A truncation is a change that only removes lines (`additions` 0, `deletions` above 0), or one S1 marks `truncated: true` |
| `WORKFLOW_PERMISSION_CHANGE` | A workflow permission change, including any merge touching `.github/workflows/` |
| `HIGH_IMPACT_MERGE` | A HIGH_IMPACT, EXTREME or unclear-risk merge. The owner must be present |

The validator applies three refusals to rules:

- It refuses any non-owner outcome for a hard-line action or for money (`PAID_API`, `CAP_RAISE`).
- It refuses any `path_classes_subset` that admits CUSTODY, PRIVATE, GOVERNANCE or ROUND3.
- It refuses any `max_risk_class` of HIGH_IMPACT or above.

## (e) Rollback

Delete `00_FMOS/S1_DECISIONS/`, `scripts/s1_decisions/` and `tests/s1_decisions/`, and drop step 5 from BOOTSTRAP in the
next owner-present re-chain. S1 then falls back to today's behaviour: it lists every entry on the
`OWNER APPROVAL REQUIRED` line. No other file reads this folder, so the deletion breaks nothing. Before the BOOTSTRAP
paste, rollback is just closing or reverting this PR.

## Decision: where the live queue is written

Decided 2026-11-30 under the owner's full mandate for this solution (Bridge #173 comment 7276646407). Option (ii): the
live queue is the newest `S1_OWNER_DECISION_QUEUE_v1` comment on Archive #1156 (contract line + one ```json block with the
same schema as `OWNER_DECISION_QUEUE.json`). Owner answers arrive as `S1_OWNER_ANSWER_v1` comments on #1156 and S1 resolves
them. Nothing here needs a merge per tick, so the loop runs without the owner and without Claude. `OWNER_DECISION_QUEUE.json`
stays as the schema and seed record (OWNER_GATED). Moving the queue to a lane-eligible file (option i) can follow after a
week of receipts. A missing queue comment for 26 h is itself surfaced as `S1_OWNER_QUEUE: UNKNOWN` in every thread. S1
reads only the last 40 comments of #1156: one issue read for the count, then at most 4 pages of 10, newest first. S1 runs
as a ChatGPT task, and an unbounded walk (about 1,620 comments, several MB) can exhaust its context. S1 re-posts the queue
before it drops off the first two of those pages, so it stays in reach. A queue found there keeps every pending item, age
and resolution, and the banner says how old it was (`render_banner.py --posted`). If no queue is in those 40 comments, S1
starts from the seed and posts it marked `recovered_from_seed=true`, and the banner says `GENOPRETTET_FRA_SEED`, so a
possibly lost queue is never replaced silently. If S1 cannot read the comments, it writes no queue at all (AGENTS.md
section 4a item 3: no silent deletion). The queue comment itself stays small. Every change keeps all pending items, but at
most the 20 newest resolved entries and none older than 14 days, whichever bound is hit first. An owner answer S1 can
still execute and has not spent stays outside that count, in a slim form (the fields the router and `consume` read), up
to 20 more, until it is spent or 14 days old: an answer is never dropped before S1 acts on it. Past 20 such answers the
oldest is void, and the owner is asked again if S1 raises the item again. Each dropped entry is first counted in
`rule_stats`, under `OWNER_ANSWER` (resolved, auto, minted), `AUTO_DECIDED` or `EXPIRED_FACTS_GONE`. This is a documented
retention rule, not a silent cut: a minted rule is in the ledger, and the counters keep the totals. The posted JSON also
stays under 60,000 characters (GitHub refuses a comment over 65,536): past that, compaction slims every resolved entry,
then drops the oldest resolved entries (history before live answers), then trims pending evidence and cost to 2 lines
of 120 characters. No pending item is ever dropped; a queue that still does not fit is refused whole
(`QueueOverBudget`), and the entry stays on S1's OWNER APPROVAL REQUIRED line.

## Dansk resumé

S1 spurgte i dag ejeren om #2161 og #2331, to forsknings-PR'er under forskningsfrysning, selvom svaret var givet:
PARKÉR. Med denne mappe afgør S1 selv den slags ud fra ejerens egne tidligere beslutninger (præcedens-reglerne i
`PRECEDENT_LEDGER.json`).

Det sker kun, når to nøgler drejer samtidig:

- en regel matcher, og reglerne er enige;
- S1's egen anbefaling er den samme som reglens.

Desuden skal beslutningen kunne gøres om, og ingen hård grænse må være ramt. Ellers går sagen til ejeren, med S1's
anbefaling, bevis og pris ved at vente.

Hårde grænser går altid til ejeren:

- live handel og pengeflytning;
- offentliggørelse af private data;
- nøgler, hemmeligheder, rettigheder og indstillinger;
- sletning af data;
- workflow-rettigheder;
- HIGH_IMPACT-merges.

Det, der venter på ejeren, står **med fed** øverst i hvert S1-output. Efter 24 timer, eller når det er vist 3 gange,
står det også øverst i alle ChatGPT-tråde om framework-arbejde. Efter 72 timer kommer der desuden en daglig linje i S1's
heartbeat. Når intet venter, står der kun `S1_OWNER_QUEUE: 0`.

Ejeren skal gøre to ting: indsætte BOOTSTRAP-afsnittet (a) ved re-chain efter #2407, og indsætte trådteksten (b) én gang
i ChatGPT-projektets instruktioner. Rollback: slet mapperne og afsnittet, så opfører S1 sig som i dag.
