import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("_oracle_test_pinned_issuer", ROOT / "06_RESEARCH_LAB/oracle_v2_walkforward_v1/pinned_issuer.py")
loader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(loader)
BindingError, git_blob, load_modules, read_sources = loader.BindingError, loader.git_blob, loader.load_modules, loader.read_sources

I = 'scripts.cycle_navigator.weekly_offline_issuer'
D = 'scripts.cycle_navigator.daily_price_journey'
P = 'scripts.cycle_navigator.price_input_attestation'

class HistoricalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'test')
        self.original = {
            I: b'from scripts.cycle_navigator.daily_price_journey import MARK\nfrom scripts.cycle_navigator.price_input_attestation import Proof\ndef result(): return Proof(MARK).value\n',
            D: b'MARK = 7\n',
            P: b'from dataclasses import dataclass\n@dataclass\nclass Proof:\n    value: int\n',
        }
        for name, raw in self.original.items():
            path = self.root / (name.replace('.', '/') + '.py')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.git('add', '.')
        self.git('commit', '-qm', 'historical source')
        self.commit = self.git('rev-parse', 'HEAD').strip().decode()
        self.pins = {name: git_blob(raw) for name, raw in self.original.items()}

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args])

    def test_exact_pins(self):
        self.assertEqual(read_sources(self.root, self.commit, self.pins), self.original)

    def test_live_source_can_evolve(self):
        path = self.root / (D.replace('.', '/') + '.py')
        path.write_text('MARK = 99\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'production evolution')
        modules, sources = load_modules(self.root, self.commit, self.pins)
        self.assertEqual(modules[I].result(), 7)
        self.assertEqual(sources, self.original)
        self.assertEqual(path.read_text(), 'MARK = 99\n')

    def test_missing_commit_fails_closed(self):
        with self.assertRaises(BindingError):
            read_sources(self.root, '0'*40, self.pins)

    def test_mutable_ref_rejected(self):
        with self.assertRaises(BindingError):
            read_sources(self.root, 'HEAD', self.pins)

    def test_wrong_issuer_blob_fails_closed(self):
        with self.assertRaises(BindingError):
            load_modules(self.root, self.commit, {**self.pins, I:'0'*40})

    def test_wrong_dependency_fails_closed(self):
        with self.assertRaises(BindingError):
            load_modules(self.root, self.commit, {**self.pins, D:'0'*40})

    def test_live_modules_neither_used_nor_replaced(self):
        live = ModuleType(D)
        live.MARK = 999
        with patch.dict(sys.modules, {D:live}):
            modules, _ = load_modules(self.root, self.commit, self.pins)
            self.assertEqual(modules[I].result(), 7)
            self.assertIs(sys.modules[D], live)
            self.assertIsNot(modules[D], live)

    def test_unpinned_dependency_never_falls_back_to_live(self):
        live = ModuleType(D)
        live.MARK = 999
        with patch.dict(sys.modules, {D:live}):
            with self.assertRaises(BindingError):
                load_modules(self.root, self.commit, {I:self.pins[I], P:self.pins[P]})
            self.assertIs(sys.modules[D], live)

if __name__ == '__main__':
    unittest.main()
