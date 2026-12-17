"""D2 ratchet: no new hardcoded OpenAI model ids in scripts/**/*.py.

Offline, deterministic, stdlib only. It reads files and makes no network call.

The allowlist fixture freezes the model-id literals that each script holds today. It is frozen debt, not an endorsement.
Three rules:
  (a) a script may not contain an id that its allowlist entry does not list;
  (b) an allowlist id that no longer appears in its file is stale and must be removed, so the list only shrinks honestly;
  (c) a script with no allowlist entry may not mention gpt-5 at all.

Print the current inventory (it writes nothing):
    python tests/api_agent/test_hardcoded_model_id_ratchet.py --print-inventory
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST_PATH = ROOT / 'tests/api_agent/fixtures/hardcoded_model_ids_allowlist_v1.json'
SCAN_ROOT = 'scripts'
SCAN_GLOB = '**/*.py'
NOTE = 'frozen debt, not endorsement; adding an id requires updating this file in the same PR'

# Class ids: gpt-<major>[.<minor>]-<class>, plus an optional dated snapshot suffix. They are matched anywhere in the file
# text (code, comments, docstrings and regex sources), and a regex-escaped dot (gpt-6\.1-sol) counts too.
# The alphanumeric guards stop a match inside a longer token such as xgpt-6-luna or gpt-6-solar.
CLASS_ID_RE = re.compile(
    r'(?<![A-Za-z0-9])gpt-[0-9]+(?:\\?\.[0-9]+)?-(?:luna|terra|sol|astra)(?:-[0-9]{4}-[0-9]{2}-[0-9]{2})?(?![A-Za-z0-9])'
)
# Other OpenAI ids count only as a whole quoted string literal. Bare tokens such as o1/o3 or gpt-6 in prose and in regex
# fragments give false positives; for example scripts/governance/vault_release_readback_v1.py has "o1", "o2", "o3".
QUOTED_OTHER_ID_RE = re.compile(
    r"""(?<=['"])(?:gpt-[0-9]+(?:\.[0-9]+)?(?:-(?:mini|nano|pro|turbo|chat-latest|codex(?:-mini)?))?"""
    r"""|gpt-4o[a-z0-9-]*|gpt-4\.1[a-z0-9-]*|gpt-3\.5-turbo[a-z0-9-]*"""
    r"""|o[134]-(?:mini|pro|deep-research)(?:-[0-9]{4}-[0-9]{2}-[0-9]{2})?"""
    r"""|chatgpt-4o-latest|text-embedding-3-(?:small|large)|text-embedding-ada-002)(?=['"])"""
)
# Rule (c): any gpt-5 token in a file that has no allowlist entry (gpt-5, gpt-5.6, gpt-5-mini, gpt-5\.6-terra, ...).
LEGACY_GPT5_RE = re.compile(r'(?<![A-Za-z0-9])gpt-5(?![0-9])[A-Za-z0-9.\\-]*')


def _normalize(token: str) -> str:
    return token.replace('\\', '')


def ids_in_text(text: str) -> set[str]:
    found = {_normalize(m.group(0)) for m in CLASS_ID_RE.finditer(text)}
    found |= {m.group(0) for m in QUOTED_OTHER_ID_RE.finditer(text)}
    return found


def legacy_tokens_in_text(text: str) -> set[str]:
    return {_normalize(m.group(0)).rstrip('.-') for m in LEGACY_GPT5_RE.finditer(text)}


def _texts(root: Path):
    base = root / SCAN_ROOT
    for path in sorted(base.glob(SCAN_GLOB)):
        if path.is_file():
            yield path.relative_to(root).as_posix(), path.read_text(encoding='utf-8', errors='replace')


def inventory(root: Path) -> dict[str, list[str]]:
    out = {}
    for rel, text in _texts(root):
        ids = ids_in_text(text)
        if ids:
            out[rel] = sorted(ids)
    return out


def violations(root: Path, allowed: dict[str, list[str]]) -> list[str]:
    """Return one message per broken rule, sorted. An empty list means the tree matches the allowlist."""
    problems = []
    seen = {}
    for rel, text in _texts(root):
        seen[rel] = text
        ids = ids_in_text(text)
        if rel not in allowed:
            for token in sorted(legacy_tokens_in_text(text)):
                problems.append(f'(c) new file {rel} contains legacy gpt-5 literal {token!r}')
        for mid in sorted(ids - set(allowed.get(rel, ()))):
            problems.append(f'(a) {rel} contains model id {mid!r} that is not in its allowlist entry')
    for rel in sorted(allowed):
        if rel not in seen:
            problems.append(f'(b) allowlist entry {rel} names a file that no longer exists; remove the entry')
            continue
        ids = ids_in_text(seen[rel])
        for mid in sorted(set(allowed[rel]) - ids):
            problems.append(f'(b) stale allowlist id {mid!r} for {rel}: it no longer appears; remove it')
    return sorted(problems)


def load_allowlist() -> dict:
    return json.loads(ALLOWLIST_PATH.read_text(encoding='utf-8'))


class HardcodedModelIdRatchetTests(unittest.TestCase):
    def test_allowlist_is_well_formed_and_matches_this_scanner(self) -> None:
        doc = load_allowlist()
        self.assertEqual(doc['schema'], 'hardcoded_model_ids_allowlist_v1')
        self.assertEqual(doc['note'], NOTE)
        scan = doc['scan']
        self.assertEqual(scan['root'], SCAN_ROOT)
        self.assertEqual(scan['glob'], SCAN_GLOB)
        self.assertEqual(scan['class_id_regex'], CLASS_ID_RE.pattern)
        self.assertEqual(scan['quoted_other_id_regex'], QUOTED_OTHER_ID_RE.pattern)
        self.assertEqual(scan['legacy_gpt5_regex'], LEGACY_GPT5_RE.pattern)
        files = doc['files']
        self.assertEqual(list(files), sorted(files))
        for rel, ids in files.items():
            self.assertTrue(rel.startswith(SCAN_ROOT + '/') and rel.endswith('.py'), rel)
            self.assertTrue(ids, f'{rel}: an empty entry is not allowed; delete it')
            self.assertEqual(ids, sorted(set(ids)), f'{rel}: ids must be sorted and unique')
        counts = doc['counts']
        self.assertEqual(counts['files'], len(files))
        self.assertEqual(counts['file_id_pairs'], sum(len(v) for v in files.values()))
        per_id = {}
        for ids in files.values():
            for mid in ids:
                per_id[mid] = per_id.get(mid, 0) + 1
        self.assertEqual(counts['files_per_id'], dict(sorted(per_id.items())))

    def test_scripts_match_allowlist(self) -> None:
        problems = violations(ROOT, load_allowlist()['files'])
        self.assertEqual(problems, [], 'hardcoded model-id ratchet broken:\n' + '\n'.join(problems))

    # ------------------------------------------------------------------------------------------------- self-tests
    def _tree(self, files: dict[str, str]) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
        return root

    def test_selftest_clean_tree_passes(self) -> None:
        root = self._tree({'scripts/a.py': 'MODEL = "gpt-6-luna"\n', 'scripts/b.py': 'x = 1\n'})
        self.assertEqual(violations(root, {'scripts/a.py': ['gpt-6-luna']}), [])

    def test_selftest_rule_a_new_id_in_allowlisted_file(self) -> None:
        root = self._tree({'scripts/a.py': 'MODEL = "gpt-6-luna"\nESC = "gpt-6.1-sol"\n'})
        self.assertEqual(violations(root, {'scripts/a.py': ['gpt-6-luna']}),
                         ["(a) scripts/a.py contains model id 'gpt-6.1-sol' that is not in its allowlist entry"])

    def test_selftest_rule_a_new_file_and_escaped_and_quoted_ids(self) -> None:
        root = self._tree({'scripts/sub/new.py': 'R = r"MODEL_USED=gpt-6\\.2-terra"\nM = "gpt-4o-mini"\n'})
        self.assertEqual(violations(root, {}), [
            "(a) scripts/sub/new.py contains model id 'gpt-4o-mini' that is not in its allowlist entry",
            "(a) scripts/sub/new.py contains model id 'gpt-6.2-terra' that is not in its allowlist entry",
        ])

    def test_selftest_rule_b_stale_id_and_missing_file(self) -> None:
        root = self._tree({'scripts/a.py': 'MODEL = "gpt-6-luna"\n'})
        self.assertEqual(violations(root, {'scripts/a.py': ['gpt-5.6-luna', 'gpt-6-luna'], 'scripts/gone.py': ['gpt-6-sol']}), [
            "(b) allowlist entry scripts/gone.py names a file that no longer exists; remove the entry",
            "(b) stale allowlist id 'gpt-5.6-luna' for scripts/a.py: it no longer appears; remove it",
        ])

    def test_selftest_rule_c_gpt5_in_new_file_only(self) -> None:
        root = self._tree({
            'scripts/new.py': '# falls back to gpt-5.6 when unset\nM = "gpt-5.6-terra"\n',
            'scripts/old.py': 'M = "gpt-5.6-terra"\n',
        })
        self.assertEqual(violations(root, {'scripts/old.py': ['gpt-5.6-terra']}), [
            "(a) scripts/new.py contains model id 'gpt-5.6-terra' that is not in its allowlist entry",
            "(c) new file scripts/new.py contains legacy gpt-5 literal 'gpt-5.6'",
            "(c) new file scripts/new.py contains legacy gpt-5 literal 'gpt-5.6-terra'",
        ])

    def test_selftest_regex_boundaries(self) -> None:
        self.assertEqual(ids_in_text('gpt-6-solar xgpt-6-luna gpt-6-luna-2026-09-22 "o3" "o3-mini" gpt-6 gpt-50.1-sol'),
                         {'gpt-6-luna-2026-09-22', 'o3-mini', 'gpt-50.1-sol'})
        self.assertEqual(legacy_tokens_in_text('gpt-50 gpt-5. gpt-5-mini'), {'gpt-5', 'gpt-5-mini'})


if __name__ == '__main__':
    if sys.argv[1:] == ['--print-inventory']:
        inv = inventory(ROOT)
        print(json.dumps({'files': inv, 'file_count': len(inv), 'pair_count': sum(len(v) for v in inv.values())},
                         indent=2, sort_keys=True))
    else:
        unittest.main()
