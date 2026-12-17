import hashlib
import json
import shutil
from importlib import import_module
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from backtest_engine import readiness
from backtest_engine.package_audit import audit_zip
from tools.backtest_readiness import validate_contracts as contracts


class FinalMasterGateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "synthetic.zip"
        self.make_zip()

    def make_zip(self, entries=513, members=513, duplicate=False, mismatch=False):
        digest = hashlib.sha256(b"x").hexdigest()
        with zipfile.ZipFile(self.path, "w") as archive:
            for i in range(members):
                archive.writestr(f"p{i}", b"x")
            if entries:
                targets = [f"p{i}" for i in range(entries)]
                if duplicate:
                    targets[-1] = targets[0]
                if mismatch:
                    digest = "0" * 64
                archive.writestr("CHECKSUMS.sha256", "".join(f"{digest}  {t}\n" for t in targets))

    def run_gate(self):
        with patch.object(readiness, "replay_w30", return_value={"status": "PASS", "checks": []}):
            result = readiness.run_engineering_gates(self.root, self.path, final_master=self.path)
        self.assertEqual(result["readiness_gate_G20"], "NO")
        self.assertIs(result["economic_backtest_executed"], False)
        return result["final_master_byte_gate"]

    def test_predecessor_and_renamed_substitute(self):
        self.assertEqual(self.run_gate(), "FAIL")
        renamed = self.root / "DATA_PING_BACKTEST_HISTORY_PACK_FINAL_20260727T183529Z.zip"
        self.path.rename(renamed)
        self.path = renamed
        self.assertEqual(self.run_gate(), "FAIL")

    def test_structure_using_synthetic_identity_only(self):
        for options, expected in [
            ({}, "PASS"), ({"entries": 0}, "FAIL"), ({"entries": 512}, "FAIL"),
            ({"duplicate": True}, "FAIL"), ({"members": 514}, "FAIL"),
            ({"mismatch": True}, "FAIL"), ({"members": 512}, "FAIL"),
        ]:
            with self.subTest(options=options):
                self.make_zip(**options)
                identity = (self.path.name, self.path.stat().st_size, hashlib.sha256(self.path.read_bytes()).hexdigest())
                with patch.object(readiness, "_confirmed_final_identity", return_value=identity):
                    self.assertEqual(self.run_gate(), expected)
                if options == {"entries": 0}:
                    self.assertEqual(audit_zip(self.path).status, "PASS")

    def test_missing_or_changed_source_record(self):
        program = import_module(
            "04_MARKET_LEARNING.backtests.framework_backtest_readiness_build_v1."
            "research.global_liquidity_causal_chain_v1.validate_program"
        )
        receipt = program.load(program.G02_DELTA)
        with patch.object(program, "load", side_effect=FileNotFoundError):
            self.assertEqual(self.run_gate(), "BLOCKED")
        receipt["source_owner_binding"]["approver"] = "fixture writer"
        with patch.object(program, "load", return_value=receipt):
            self.assertEqual(self.run_gate(), "BLOCKED")

    def test_outer_digest_and_crc_fail_independently(self):
        size = self.path.stat().st_size
        with patch.object(readiness, "_confirmed_final_identity", return_value=(self.path.name, size, "0" * 64)):
            self.assertEqual(self.run_gate(), "FAIL")
        data = bytearray(self.path.read_bytes())
        # First stored member has a 30-byte local header, a two-byte name and no extra field.
        self.assertEqual(data[32:33], b"x")
        data[32] = ord("y")
        self.path.write_bytes(data)
        identity = (self.path.name, size, hashlib.sha256(data).hexdigest())
        # Keep the unrelated W30 package readable while the actual final archive has a bad CRC.
        w30 = self.root / "w30.zip"
        with zipfile.ZipFile(w30, "w") as archive:
            archive.writestr("fixture", "ok")
        with patch.object(readiness, "_confirmed_final_identity", return_value=identity):
            with patch.object(readiness, "replay_w30", return_value={"status": "PASS", "checks": []}):
                result = readiness.run_engineering_gates(self.root, w30, final_master=self.path)
        self.assertEqual(result["final_master_byte_gate"], "FAIL")

    def test_formal_pass_requires_separate_proof(self):
        gate = contracts.load_json(contracts.GATE_PATH)
        row = next(r for r in gate["mandatory_gates"] if r["gate"].startswith("G02_"))
        row["status"] = "PASS"
        self.assertTrue(contracts.validate_gate(gate).ok)
        register = contracts.G02_REGISTER
        names = ("G02_BYTE_ACCEPTANCE_20261213.json", "ACQUISITION_DELTA_G02_20261213.json",
                 "SOURCE_CONTRACTS_v1.json")
        row["audit_receipt"] = contracts.load_json(register / names[0])
        with patch.object(contracts, "G02_REGISTER", self.root):
            for name in names:
                shutil.copyfile(register / name, self.root / name)
            for name in names:
                path = self.root / name
                original = path.read_bytes()
                with self.subTest(missing=name):
                    path.unlink()
                    self.assertFalse(contracts.validate_gate(gate).ok)
                with self.subTest(altered=name):
                    altered = json.loads(original)
                    if name == names[0]:
                        altered["owner_acceptance"]["decision"] = "PENDING"
                    elif name == names[1]:
                        altered["sha256"] = "0" * 64
                    else:
                        bound = next(r for r in altered["contracts"] if r["contract_id"] == "BACKTEST_EXACT_FINAL_MASTER")
                        bound["substitution_allowed"] = True
                    path.write_text(json.dumps(altered))
                    self.assertFalse(contracts.validate_gate(gate).ok)
                path.write_bytes(original)
