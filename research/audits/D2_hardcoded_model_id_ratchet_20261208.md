# D2: hardcoded model-id ratchet (2026-12-08)

Status: TEST_ONLY. It has no runtime effect, makes no API call and changes no route.
Origin: item D2 of the Bridge model-currency audit (`MODEL-CURRENCY-AUDIT-20261208`, follow-up `FRONTIER-HEALTH-REVIEW-20261208/A_model_currency.md`).
Base: `origin/main` e641258754c520a29753fb932d3813e07f9798ec.
Placement: this note lives in `research/audits/`, not `research/api_agent/`. `research/api_agent/` is a governance prefix in `00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1.json`, and a file there would make this PR OWNER_GATED (lane exclusion x1).

## What it does

`tests/api_agent/test_hardcoded_model_id_ratchet.py` is an offline stdlib `unittest`. It scans `scripts/**/*.py` and compares what it finds with `tests/api_agent/fixtures/hardcoded_model_ids_allowlist_v1.json`. That file lists, for each script path, the exact set of OpenAI model-id literals that script holds today. The test checks three rules:

| Rule | Fails when | Message prefix |
|---|---|---|
| (a) | a script contains an id that is missing from its allowlist entry. A script with no entry counts as having an empty set. | `(a) <path> contains model id ...` |
| (b) | an allowlisted id no longer appears in its file, or an allowlisted file no longer exists. The list can therefore only shrink, and must shrink when the code does. | `(b) stale allowlist id ...` |
| (c) | a script with no allowlist entry contains any `gpt-5` token: `gpt-5`, `gpt-5.6`, `gpt-5-mini`, `gpt-5\.6-terra` and so on, in code, comments or regex sources. | `(c) new file ... legacy gpt-5 literal ...` |

Self-tests build temporary trees and prove that each of (a), (b) and (c) fires with the exact expected message. They also pin the regex boundaries. A further test checks that the fixture's `scan` regexes are byte-equal to the scanner's, that its entries are sorted, unique and non-empty, and that its `counts` block matches its `files`.

This complements #2468 (`2ea5042e`), which already asserts that no registry task uses `gpt-5.*`. D2 covers the scripts that carry their own literals, including the roughly 23 transports that POST to OpenAI without going through the gateway.

## Regex (conservative)

- **Class ids, matched anywhere in the file text:**
  `(?<![A-Za-z0-9])gpt-[0-9]+(?:\\?\.[0-9]+)?-(?:luna|terra|sol|astra)(?:-[0-9]{4}-[0-9]{2}-[0-9]{2})?(?![A-Za-z0-9])`
  - A regex-escaped dot (`MODEL_USED=gpt-6\.1-sol`) counts. It is normalized to `gpt-6.1-sol`.
  - An optional dated snapshot suffix is kept as part of the id.
  - The alphanumeric guards reject `xgpt-6-luna` and `gpt-6-solar`.
- **Other OpenAI ids, matched only as a whole quoted string literal:**
  - bare or suffixed `gpt-N[.M]` (`-mini`, `-nano`, `-pro`, `-turbo`, `-chat-latest`, `-codex`);
  - `gpt-4o*`, `gpt-4.1*`, `gpt-3.5-turbo*`;
  - `o1`, `o3` and `o4` only with a `-mini`, `-pro` or `-deep-research` suffix;
  - `chatgpt-4o-latest` and `text-embedding-*`.

  Bare `o1`/`o3` are excluded on purpose: `scripts/governance/vault_release_readback_v1.py` uses `"o1"`, `"o2"` and `"o3"` as non-model labels. `chatgpt-codex-connector` (a bot login) and `codex-*` labels do not match either.
- **Rule (c):** `(?<![A-Za-z0-9])gpt-5(?![0-9])[A-Za-z0-9.\\-]*`

The count reconciles with the audit. The audit's class pattern found 93 literal occurrences in 50 files. This scanner finds 96 occurrences in the same 50 files; the 3 extra are the escaped-dot regex sources. It also finds one quoted bare id, `"gpt-5.6"` in `openai_sol_token_benchmark.py`, which brings the total to 51 files.

## Frozen-debt inventory (origin/main e6412587)

The inventory has 51 files and 72 (file, id) pairs. Files by directory:

| Directory | Files |
|---|---|
| `api_agent` | 29 |
| `research` | 10 |
| `cycle_navigator` | 4 |
| `experiments` | 4 |
| `framework_intelligence` | 3 |
| `learning` | 1 |

| Id | Files |
|---|---|
| gpt-6.1-sol | 16 |
| gpt-6-astra | 15 |
| gpt-6-luna | 9 |
| gpt-5.6-luna | 7 |
| gpt-6-sol | 5 |
| gpt-6.2-astra | 5 |
| gpt-6.2-sol | 5 |
| gpt-5.6-terra | 3 |
| gpt-5.6-sol | 3 |
| gpt-6.1-terra | 3 |
| gpt-5.6 | 1 |

Legacy `gpt-5.*` debt is in 9 files:
- `api_agent/api_gateway.py`, `meme_alpha_runtime.py` and `pdlt_gateway.py`, in price and profile tables;
- `check_director_freshness.py`, the NOOP label `gpt-5.6-luna`;
- `openai_sol_token_benchmark.py`, a default;
- four `experiments/ai_*_e2*.py`.

This is frozen debt, not endorsement. D5 (moving transports to the registry) and D6 (label hygiene) should shrink it, and rule (b) forces the fixture to shrink in the same PR.

## Updating

- **To remove debt:** delete the literal from the script, then delete it from the fixture and adjust `counts`. Rule (b) fails until both are done.
- **To add an id (discouraged):** add it to the fixture in the same PR so a reviewer sees it.
- **To see the current inventory:** `python tests/api_agent/test_hardcoded_model_id_ratchet.py --print-inventory`. It only prints and writes nothing.

## Limits

- Only `scripts/**/*.py` is scanned. Workflows (`.github/workflows/*.yml`, 17 literals) and tests are out of scope.
- A model id assembled at runtime (`f"gpt-{n}-sol"`) or read from an environment variable is not seen. The registry test from #2468 and the planned D3 admission guard cover those.
- No existing workflow runs this file. `api-agent-gateway-gate.yml` triggers on `tests/api_agent/**` but runs a fixed file list. Wiring the test into CI is a separate step owned by the workflow owner; this PR does not touch `.github/`.

## Rollback

Delete these three files:
- `tests/api_agent/test_hardcoded_model_id_ratchet.py`
- `tests/api_agent/fixtures/hardcoded_model_ids_allowlist_v1.json`
- `research/audits/D2_hardcoded_model_id_ratchet_20261208.md`

Nothing else depends on them.
