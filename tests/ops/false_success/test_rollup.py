import hashlib
import json
import unittest
from datetime import date

from scripts.ops.false_success.rollup import V2, prior_day, summarize


class RollupTests(unittest.TestCase):
    def test_require_exact_hash_date_and_v2(self):
        day = date(2026, 12, 26)
        data = dict(contract=V2, authority="OPERATIONAL_OBSERVABILITY_ONLY", status="PASS",
                    census_collected_at="2026-12-26T23:59:00Z",
                    generated_at_utc="2026-12-27T00:01:00Z",
                    window=dict(local_date=str(day), timezone="Europe/Copenhagen", closed_window=True,
                                start_utc="2026-12-25T23:00:00Z", end_utc="2026-12-26T23:00:00Z"),
                    workflow_activity={"runs_created": 5020})
        data["receipt_sha256"] = hashlib.sha256(
            json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(prior_day(data, day)["runs_created"], 5020)
        with self.assertRaises(ValueError):
            prior_day(data, date(2026, 12, 25))
        for wrong in ("2001-01-01T00:00:00Z", "2099-01-01T00:00:00Z"):
            changed = dict(data, generated_at_utc=wrong, census_collected_at=wrong)
            del changed["receipt_sha256"]
            changed["receipt_sha256"] = hashlib.sha256(
                json.dumps(changed, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            with self.assertRaises(ValueError):
                prior_day(changed, day)
        data["workflow_activity"]["runs_created"] = 1000
        with self.assertRaises(ValueError):
            prior_day(data, day)

    def test_no_partial_capacity(self):
        with self.assertRaises(ValueError):
            summarize({}, [{}]*6)
        with self.assertRaises(ValueError):
            summarize({}, [{"coverage":"UNKNOWN"}]*7)
