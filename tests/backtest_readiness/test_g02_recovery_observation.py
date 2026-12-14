import runpy
import unittest
from pathlib import Path


PACKAGE = (
    Path(__file__).resolve().parents[2]
    / "04_MARKET_LEARNING/backtests/framework_backtest_readiness_build_v1"
    / "research/global_liquidity_causal_chain_v1"
)
program = runpy.run_path(str(PACKAGE / "validate_program.py"))


def observation():
    return program["load"](program["G02_DELTA"])


class TestG02Observation(unittest.TestCase):
    def test_owner_confirmed_proposal(self):
        receipt = observation()
        program["validate_g02_observation"](receipt)
        self.assertEqual(receipt["source_owner_binding"]["approver"], "Morten")
        self.assertEqual(receipt["status"], "SOURCE_CONFIRMED_REGISTRATION_PROPOSED")

    def test_substitutions_fail_closed(self):
        for field, value in (
            ("filename", "predecessor.zip"),
            ("sha256", "0" * 64),
            ("bytes", 1438639),
            ("source_owner_binding", {"source_thread": "different", "role": "writer"}),
            ("status", "ADMITTED"),
        ):
            with self.subTest(field=field):
                receipt = observation()
                receipt[field] = value
                with self.assertRaises(AssertionError):
                    program["validate_g02_observation"](receipt)

    def test_missing_binding_field_fails_closed(self):
        receipt = observation()
        del receipt["source_owner_binding"]
        with self.assertRaises(AssertionError):
            program["validate_g02_observation"](receipt)


    def test_owner_binding_mutations_fail_closed(self):
        for field, value in (
            ("approver", "writer"),
            ("source_thread_title", "different delivery"),
            ("scope", "G02_PASS"),
            ("content_identity", {}),
        ):
            with self.subTest(field=field):
                receipt = observation()
                receipt["source_owner_binding"][field] = value
                with self.assertRaises(AssertionError):
                    program["validate_g02_observation"](receipt)
