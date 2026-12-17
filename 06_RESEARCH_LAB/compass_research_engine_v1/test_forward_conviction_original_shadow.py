"""Original public Shadow input regression, no model call or outcome read."""
import copy
from datetime import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest
from forward_conviction_shadow_contract import CONTRACT, extension_schema, input_context, project

# Exact original pointer bytes, public and immutable at 96815303... . Do not use LATEST today.
POINTER = b'{"authority":{"binding":false,"canonical_acceptance":false,"canonical_market_state":false,"market_threshold_change":false,"model_weight_change":false,"portfolio_action":false,"purpose":"AUTOMATED_NON_BINDING_STATE_ASSEMBLY_AND_QA","state_change":false},"contract":"AUTO_MARKET_STATE_LATEST_POINTER_v1","decision_context_status":"DEGRADED","manual_input_residual_pct":0.0,"packet_generated_at_utc":"2026-12-06T16:18:59Z","packet_path":"04_MARKET_LEARNING/entry_signals/auto_market_state/runs/2026/12/06/161859_43b1328023fe.json","packet_sha256":"43b1328023fe6d0bd78a56e6666f70e5ad6ecd291bd5af0d29502308d22629f5","source_snapshot_commit_sha":"fe6caeb9e60cdcc044e1fccf3343dbf80a6b1218","validation_status":"DEGRADED"}\n'
FORECAST = "04_MARKET_LEARNING/handlekompas/shadow_v2/forecasts/2026/12/06/SCV2-20261206-163009-eb3afd2abf32.json"
WEEKLY = "05_CYCLE_NAVIGATOR/weekly/2026/W49/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
EXPECTED_INPUT = "b667caff6a7bd1dc9addc64bf2494a8f0f310467a30034b7cdc3a6972dcd0589"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class OriginalShadowInputTest(unittest.TestCase):
    def test_exact_input_and_original_schema(self):
        root = Path(__file__).resolve().parents[2]
        if not (root / "00_ARCHIVE_CONTROL").is_dir():
            self.skipTest("repository source files unavailable in detached run")
        spec = importlib.util.spec_from_file_location("original_shadow_module", root / "scripts/learning/shadow_compass_v2.py")
        original = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(original)
        forecast = json.loads((root / FORECAST).read_bytes())
        pointer = json.loads(POINTER)
        ap = Path(pointer["packet_path"])
        packet = json.loads((root / ap).read_bytes())
        raw = (root / WEEKLY).read_bytes()
        cn = json.loads(raw)
        binding = forecast["source_bindings"]["cycle_navigator"]
        self.assertEqual(digest(POINTER), forecast["source_bindings"]["auto_market_state"]["pointer_sha256"])
        self.assertEqual(digest(raw), binding["machine_package_sha256"])
        self.assertEqual(packet["packet_sha256"], pointer["packet_sha256"])
        self.assertEqual(cn["issue_number"], binding["issue_number"])
        inp = original.build_input(packet, auto_pointer=pointer, auto_packet_path=ap,
                                   cn_package=cn, cn_binding={**binding,"machine_package":{"content_sha256":digest(raw)}},
                                   issued_at=datetime.fromisoformat(forecast["issued_at_utc"].replace("Z", "+00:00")))
        self.assertEqual(inp["input_sha256"], EXPECTED_INPUT)
        self.assertEqual(inp["input_sha256"], forecast["input_sha256"])
        self.assertEqual(inp["source_bindings"], forecast["source_bindings"])
        _, eligible, health = input_context(inp, EXPECTED_INPUT)
        self.assertEqual(health, "DEGRADED")
        self.assertIn("PRICE", eligible)
        self.assertIn("PARTICIPATION", eligible)
        self.assertIn("LIQUIDITY", eligible)
        schema = original.model_schema()
        extended = extension_schema(schema)
        self.assertEqual(extended["properties"]["horizons"], schema["properties"]["horizons"])
        original.validate_model_output(forecast["model_output"])
        with self.assertRaises(ValueError):
            project(inp, EXPECTED_INPUT, forecast["model_output"])
        # Synthetic abstention appended only in this test, never a historic issuance.
        fixture = copy.deepcopy(forecast["model_output"])
        fixture["contract"] = CONTRACT
        fixture["forward_conviction"] = {h:{"state":"NO_EDGE","bull":None,"confidence":"LOW",
            "families":[],"countercase":"synthetic abstention","falsifier":"synthetic test"} for h in ("72h","168h")}
        result = project(inp, EXPECTED_INPUT, fixture)
        self.assertTrue(all(x["bull"] is None for x in result["rows"].values()))
        self.assertFalse(result["scientific_admission"])
        self.assertFalse(result["first_known_authenticated"])

if __name__ == "__main__":
    unittest.main()
