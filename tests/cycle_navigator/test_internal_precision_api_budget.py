"""Offline regression of optional Cycle Navigator long-horizon paid API cost path."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2] / "scripts/cycle_navigator/build_internal_precision.py"
SPEC = importlib.util.spec_from_file_location("cn_internal_precision_budget", SRC)
assert SPEC and SPEC.loader
cn = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cn)


class Response:
    def __init__(self, data):
        self.body = json.dumps(data).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


class CNLongHorizonApiBudgetTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name)
        policy = self.root / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json"
        policy.parent.mkdir(parents=True)
        policy.write_text(json.dumps({
            "status": "ACTIVE_SHADOW_ONLY",
            "monthly_hard_stop_usd": 50,
            "global_reserve_usd": 4,
            "lane_caps_usd": {"CN_INTERNAL_LONG_HORIZON_SCORER": 1},
        }))
        (self.root / "research/api_agent/outputs").mkdir(parents=True)
        self.claims = [{"claim_id": "CN29-test-frozen-2w"}]
        self.evidence = [{"week": "2026-W41", "status": "FINAL"}]
        # Existing scorer tests target API response and independent budget
        # admission. GitHub persistence is tested explicitly below instead
        # of accidentally causing real remote writes in these offline cases.
        self.reservation_patcher = patch.object(cn, "_reserve_cn_api_attempt_before_post")
        self.reservation_call = self.reservation_patcher.start()
        self.addCleanup(self.reservation_patcher.stop)
        self.good = {
            "id": "resp_cn_budget_test",
            "status": "completed",
            "usage": {"input_tokens": 600, "output_tokens": 200},
            "output_text": json.dumps({
                "scores": [{"claim_id": self.claims[0]["claim_id"], "status": "SUPPORTED",
                            "score": 100, "evidence": "synthetic",
                            "self_critique": "not a market assertion"}]
            }),
        }

    def call(self, **kwargs):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-not-real"}, clear=False):
            return cn.score_long_horizon_via_api(
                "gpt-5.6-terra", self.claims, self.evidence,
                kwargs.get("limit", 5000), repo=self.root
            )

    def receipt(self):
        return cn._cn_cost_receipt_path(self.root, self.claims)

    def test_oversized_first_claim_does_not_starve_later_due_claim(self):
        claims = [{"claim_id": "big"}, {"claim_id": "small"}]
        accepted = [{"claim_id": "small", "status": "SUPPORTED", "score": 100,
                     "evidence": "synthetic", "self_critique": "synthetic"}]
        with patch.object(cn, "evidence_for_long_claims", return_value=[{"status": "AVAILABLE"}]), \
             patch.object(cn, "score_long_horizon_via_api", side_effect=[
                 RuntimeError("CN_API_CONTEXT_SIZE_OUT_OF_BOUNDS"), accepted,
             ]) as paid:
            scores, blocked = cn.score_matured_claims_bounded(self.root, claims, "gpt-5.6-terra", 5000)
            self.assertEqual(scores, accepted)
            self.assertEqual(blocked, ["big"])
            self.assertEqual(paid.call_count, 2)
            self.assertEqual(paid.call_args_list[0].args[1], [claims[0]])
            self.assertEqual(paid.call_args_list[1].args[1], [claims[1]])

    def test_paid_or_ambiguous_failure_stops_before_following_claim(self):
        claims = [{"claim_id": "first"}, {"claim_id": "second"}]
        with patch.object(cn, "evidence_for_long_claims", return_value=[{"status": "AVAILABLE"}]), \
             patch.object(cn, "score_long_horizon_via_api", side_effect=RuntimeError("CN_API_COST_USAGE_UNKNOWN")) as paid:
            scores, blocked = cn.score_matured_claims_bounded(self.root, claims, "gpt-5.6-terra", 5000)
            self.assertEqual((scores, blocked), ([], []))
            paid.assert_called_once()

    def test_one_successful_paid_call_maximum_per_run(self):
        claims = [{"claim_id": "a"}, {"claim_id": "b"}]
        result = [{"claim_id": "a", "status": "MIXED", "score": 50,
                   "evidence": "synthetic", "self_critique": "synthetic"}]
        with patch.object(cn, "evidence_for_long_claims", return_value=[{"status": "AVAILABLE"}]), \
             patch.object(cn, "score_long_horizon_via_api", return_value=result) as paid:
            scores, blocked = cn.score_matured_claims_bounded(self.root, claims, "gpt-5.6-terra", 5000)
            self.assertEqual(scores, result)
            self.assertFalse(blocked)
            paid.assert_called_once()

    def test_missing_final_week_is_not_evaluable_without_payment(self):
        claim = {"claim_id": "missing"}
        with patch.object(cn, "evidence_for_long_claims", return_value=[{"status": "MISSING"}]), \
             patch.object(cn, "score_long_horizon_via_api") as paid:
            scores, blocked = cn.score_matured_claims_bounded(self.root, [claim], "gpt-5.6-terra", 5000)
            self.assertEqual(scores[0]["status"], "NOT_EVALUABLE")
            self.assertIsNone(scores[0]["score"])
            self.assertFalse(blocked)
            paid.assert_not_called()

    def test_no_due_claims_is_strictly_no_spend(self):
        with patch("urllib.request.urlopen") as http:
            self.assertEqual(cn.score_long_horizon_via_api(
                "gpt-5.6-terra", [], [], 5000, repo=self.root), [])
            http.assert_not_called()

    def test_no_repo_authority_must_not_call_http(self):
        with patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_REPO_ROOT_REQUIRED"):
                cn.score_long_horizon_via_api("gpt-5.6-terra", self.claims, self.evidence, 5000)
            http.assert_not_called()

    def test_preflight_blocks_unaffordable_without_http(self):
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1)), \
             patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_GLOBAL_BUDGET_BLOCKED"):
                self.call()
            http.assert_not_called()
            self.assertFalse(self.receipt().exists())

    def test_original_policy_fifty_keeps_cn_stricter_forty_and_one(self):
        # Use the ACTUAL policy file, not only a hand-written synthetic
        # fixture. Owner-approved account cap USD50 must not disable CN.
        source = Path(__file__).resolve().parents[2] / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json"
        policy = json.loads(source.read_text())
        self.assertEqual(policy["monthly_hard_stop_usd"], 50)
        self.assertEqual(policy["global_reserve_usd"], 4)
        self.assertEqual(policy["lane_caps_usd"]["CN_INTERNAL_LONG_HORIZON_SCORER"], 1)
        dest = self.root / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json"
        dest.write_bytes(source.read_bytes())
        with patch("subprocess.run",return_value=subprocess.CompletedProcess([],0)) as guard, patch("urllib.request.urlopen") as api:
            cn._cost_preflight(self.root, "gpt-5.6-terra", b"offline source-bound prompt", 5000)
            api.assert_not_called()
            self.assertEqual(guard.call_count, 2)
            cmd1,cmd2=[c.args[0] for c in guard.call_args_list]
            self.assertEqual(cmd1[cmd1.index("--hard-stop-usd")+1], "40")
            self.assertEqual(cmd2[cmd2.index("--cap-usd")+1], "1")
            self.assertIn("--reserve-usd",cmd1)

    def test_old_account_policy_forty_is_stale_and_fails_closed(self):
        path = self.root / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json"
        policy = json.loads(path.read_text())
        policy["monthly_hard_stop_usd"]=40
        path.write_text(json.dumps(policy))
        with patch("subprocess.run") as guard, patch("urllib.request.urlopen") as api:
            with self.assertRaisesRegex(RuntimeError,"CN_API_POLICY_UNVERIFIED"):
                self.call()
            guard.assert_not_called()
            api.assert_not_called()

    def test_source_budget_policy_must_match_governed_contract(self):
        path = self.root / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json"
        policy = json.loads(path.read_text())
        policy["monthly_hard_stop_usd"] = 80
        path.write_text(json.dumps(policy))
        with patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_POLICY_UNVERIFIED"):
                self.call()
            http.assert_not_called()

    def test_missing_specific_lane_cap_fails_closed_before_payment(self):
        path = self.root / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json"
        policy = json.loads(path.read_text())
        policy["lane_caps_usd"].pop("CN_INTERNAL_LONG_HORIZON_SCORER")
        path.write_text(json.dumps(policy))
        with patch("subprocess.run") as guard, patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_LANE_CAP_UNVERIFIED_NO_SPEND"):
                self.call()
            guard.assert_not_called()
            http.assert_not_called()

    def test_lane_budget_denial_fails_before_post_without_receipt(self):
        with patch("subprocess.run", side_effect=[
            subprocess.CompletedProcess([], 0),
            subprocess.CompletedProcess([], 1),
        ]) as guard, patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_LANE_BUDGET_BLOCKED"):
                self.call()
            self.assertEqual(guard.call_count, 2)
            http.assert_not_called()
            self.assertFalse(self.receipt().exists())

    def test_lane_budget_unavailable_fails_closed(self):
        with patch("subprocess.run", side_effect=[
            subprocess.CompletedProcess([], 0),
            OSError("lane validator unavailable"),
        ]) as guard, patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_LANE_BUDGET_CHECK_UNAVAILABLE"):
                self.call()
            self.assertEqual(guard.call_count, 2)
            http.assert_not_called()

    def test_missing_budget_policy_is_no_spend_and_weekly_can_continue(self):
        (self.root / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json").unlink()
        with patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_POLICY_UNREADABLE_NO_SPEND"):
                self.call()
            http.assert_not_called()
            self.assertFalse(self.receipt().exists())

    def test_policy_list_is_no_spend(self):
        (self.root / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json").write_text("[]")
        with patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_POLICY_INVALID_SHAPE_NO_SPEND"):
                self.call()
            http.assert_not_called()

    def test_malformed_policy_is_no_spend(self):
        (self.root / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json").write_text("{broken")
        with patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_POLICY_UNREADABLE_NO_SPEND"):
                self.call()
            http.assert_not_called()

    def test_durable_reservation_requires_existing_github_actions_context(self):
        self.reservation_patcher.stop()
        with patch.dict(os.environ, {
                "OPENAI_API_KEY": "fake-not-a-secret", "GH_TOKEN": "",
                "GITHUB_ACTIONS": "false", "GITHUB_REPOSITORY": cn.CN_REPOSITORY}, clear=False), \
             patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)), \
             patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_DURABLE_RESERVATION_AUTH_REQUIRED_NO_SPEND"):
                self.call()
            http.assert_not_called()
            self.assertFalse(self.receipt().exists())

    def test_reservation_requires_remote_write_and_matching_main_readback(self):
        self.reservation_patcher.stop()
        with patch.dict(os.environ, {
                "GH_TOKEN": "offline-test-only", "GITHUB_ACTIONS": "true",
                "GITHUB_REPOSITORY": cn.CN_REPOSITORY}, clear=False):
            calls = []
            written = []
            def fake_api(path, *, fields=None, allow_not_found=False):
                calls.append((path, fields))
                if fields:
                    written.append(fields)
                    return {"content": {"sha": "test"}}
                return None
            with patch.object(cn, "_cn_gh_api", side_effect=fake_api), \
                 patch.object(cn, "_cn_gh_file", return_value=None):
                with self.assertRaisesRegex(RuntimeError, "CN_API_RESERVATION_MAIN_READBACK_FAILED_NO_SPEND"):
                    cn._reserve_cn_api_attempt_before_post(
                        self.root, ["frozen-A"], "a" * 64, "gpt-5.6-terra", 0.10)
            self.assertEqual(len(written), 1)
            self.assertEqual(written[0]["branch"], cn.CN_RESERVATION_BRANCH)
            self.assertTrue(any("contents/" in path for path, fields in calls if fields))

    def test_existing_global_cost_guard_counts_real_reserved_liability(self):
        from datetime import datetime, timezone
        ledger = self.root / "runtime/api-cost-ledger/cn_internal_precision_reservations"
        ledger.mkdir(parents=True)
        reservation = {
            "contract": "CN_PAID_API_PREPOST_RESERVATION_v1",
            "task": "CN_INTERNAL_LONG_HORIZON_SCORER",
            "model": "gpt-5.6-terra",
            "claim_ids": ["claim-real-guard"],
            "request_hash": "a" * 64,
            "estimated_cost_usd": 0.12,
            "created_unix": int(datetime.now(timezone.utc).timestamp()),
        }
        (ledger / ("a" * 64 + ".json")).write_text(json.dumps(reservation))
        # The global guard MUST include BOTH actual, still-unknown native
        # POST exposures even in a CN-only fixture. A syntactically valid
        # empty ledger is a forbidden undercount, never an isolation shortcut.
        isolated_risk = self.root / "fixture-global-api-risk.json"
        frozen_old = ("41870364609", "41949497953", "42204120988")
        isolated_risk.write_text(json.dumps({
            "contract": "API_PENDING_BILLING_RISK_V1",
            "no_retry_original_ids": True,
            "requires_reconciliation_before_releasing_reserve": True,
            "unresolved": [{
                "run_id": rid, "created_month_utc": "2026-11",
                "status": "POST_OUTCOME_UNKNOWN",
                "lower_usd": 0, "upper_usd": 3,
                "source": ("https://github.com/Donh91/"
                           "Investering-Framework-Archive-v1/actions/runs/" + rid),
                "basis": "Source-pinned native USD3 one-use claim, unknown provider bill; no replay.",
            } for rid in frozen_old],
        }))
        guard = Path(__file__).resolve().parents[2] / "scripts/api_agent/check_monthly_cost_guard.py"
        base_cmd = [
            os.sys.executable, str(guard),
            "--receipt-root", str(self.root / "research/api_agent/outputs"),
            "--pending-ledger-root", str(self.root / "runtime/api-cost-ledger"),
            "--liability-ledger", str(isolated_risk),
        ]
        allowed = subprocess.run(base_cmd + [
            "--hard-stop-usd", "9.4", "--reserve-usd", "0.1"
        ], capture_output=True, text=True)
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertEqual(json.loads(allowed.stdout)["spent_usd"], 0.12)
        self.assertEqual(json.loads(allowed.stdout)["pending_liability_upper_usd"], 9)
        self.assertEqual(json.loads(allowed.stdout)["exposure_range_max_usd"], 9.12)
        blocked = subprocess.run(base_cmd + [
            "--hard-stop-usd", "9.2", "--reserve-usd", "0.1"
        ], capture_output=True, text=True)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertEqual(json.loads(blocked.stdout)["status"], "BLOCKED")
        self.assertEqual(json.loads(blocked.stdout)["spent_usd"], 0.12)

    def test_reservation_persists_counted_cost_and_verifies_main_bytes(self):
        import base64
        self.reservation_patcher.stop()
        stored = {}
        def fake_api(path, *, fields=None, allow_not_found=False):
            if fields is not None:
                self.assertEqual(fields["branch"], cn.CN_RESERVATION_BRANCH)
                stored["file_path"] = path
                stored["body"] = base64.b64decode(fields["content"])
                return {"commit": {"sha": "test"}} 
            if path == f"contents/{cn.CN_RESERVATION_ROOT}?ref={cn.CN_RESERVATION_BRANCH}":
                return None  # no historical reservations before this PUT
            if "contents/" in path and path.endswith(f"?ref={cn.CN_RESERVATION_BRANCH}"):
                return {"encoding": "base64",
                        "content": base64.b64encode(stored["body"]).decode()}
            return None
        with patch.dict(os.environ, {
                "GH_TOKEN": "offline-test-only", "GITHUB_ACTIONS": "true",
                "GITHUB_REPOSITORY": cn.CN_REPOSITORY}, clear=False), \
             patch.object(cn, "_cn_gh_api", side_effect=fake_api):
            cn._reserve_cn_api_attempt_before_post(
                self.root, ["frozen-A"], "a" * 64, "gpt-5.6-terra", 0.10)
        row = json.loads(stored["body"])
        self.assertEqual(row["contract"], "CN_PAID_API_PREPOST_RESERVATION_v1")
        self.assertEqual(row["estimated_cost_usd"], 0.10)
        self.assertTrue(type(row["created_unix"]) is int and row["created_unix"] > 0)
        self.assertTrue(row["no_automatic_paid_retry"])
        self.assertEqual(row["claim_ids"], ["frozen-A"])

    def test_reservation_rejects_invalid_max_cost_before_github(self):
        self.reservation_patcher.stop()
        with patch.dict(os.environ, {
                "GH_TOKEN": "offline-test-only", "GITHUB_ACTIONS": "true",
                "GITHUB_REPOSITORY": cn.CN_REPOSITORY}, clear=False), \
             patch.object(cn, "_cn_gh_api") as gh:
            with self.assertRaisesRegex(RuntimeError, "CN_API_DURABLE_RESERVATION_COST_INVALID"):
                cn._reserve_cn_api_attempt_before_post(
                    self.root, ["frozen-A"], "a" * 64, "gpt-5.6-terra", float("nan"))
            gh.assert_not_called()

    def test_unresolved_previous_reservation_blocks_paid_retry(self):
        self.reservation_patcher.stop()
        old_digest = "b" * 64
        old_path = f"{cn.CN_RESERVATION_ROOT}/{old_digest}.json"
        previous = {"contract": "CN_PAID_API_PREPOST_RESERVATION_v1",
                    "task": "CN_INTERNAL_LONG_HORIZON_SCORER",
                    "claim_ids": ["prior-A"],
                    "receipt_path": "research/api_agent/outputs/cn_internal_precision/" + ("c" * 64) + "/receipt.json"}
        with patch.dict(os.environ, {
                "GH_TOKEN": "offline-test-only", "GITHUB_ACTIONS": "true",
                "GITHUB_REPOSITORY": cn.CN_REPOSITORY}, clear=False), \
             patch.object(cn, "_cn_gh_api", return_value=[{
                 "name": old_digest + ".json", "path": old_path, "type": "file"}]), \
             patch.object(cn, "_cn_gh_file", side_effect=[
                 cn.canonical_bytes(previous), None]) as source:
            with self.assertRaisesRegex(RuntimeError, "CN_API_PREVIOUS_UNRECONCILED_PAID_ATTEMPT"):
                cn._reserve_cn_api_attempt_before_post(
                    self.root, ["new-B"], "a" * 64, "gpt-5.6-terra", 0.10)
            self.assertEqual(source.call_count, 2)

    def test_durable_liability_never_reconciles_partial_or_contradictory_paid_receipts(self):
        reservation = {
            "contract": "CN_PAID_API_PREPOST_RESERVATION_v1",
            "task": "CN_INTERNAL_LONG_HORIZON_SCORER",
            "model": "gpt-5.6-terra",
            "claim_ids": ["frozen-A"],
            "request_hash": "a" * 64,
            "created_unix": int(time.time()) - 5,
            "max_estimated_cost_usd": 0.10,
        }
        valid = {
            "contract": "API_AGENT_RECEIPT_v3",
            "task": "CN_INTERNAL_LONG_HORIZON_SCORER",
            "authority": cn.AUTHORITY,
            "claim_ids": ["frozen-A"],
            "request_hash": "a" * 64,
            "model": "gpt-5.6-terra",
            "reasoning_effort": "medium",
            "attempt_count": 1,
            "status": "PASS",
            "created_unix": int(time.time()),
            "context_hash": "b" * 64,
            "output_hash": "c" * 64,
            "input_tokens": 600,
            "output_tokens": 200,
            "estimated_cost_usd": 0.0036,
            "error": None,
        }
        self.assertTrue(cn._valid_cn_prior_paid_receipt(valid, reservation))
        # Valid token amounts do not authenticate a forged lower billed cost.
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            {**valid, "estimated_cost_usd": 0.000001}, reservation))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            {**valid, "estimated_cost_usd": 0.01}, reservation))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            {**valid, "model": "unknown-pricing-model"}, {**reservation, "model": "unknown-pricing-model"}))
        for field, bad in (
            ("model", None), ("created_unix", None), ("status", None),
            ("input_tokens", None), ("output_tokens", -2),
            ("estimated_cost_usd", float("nan")),
            ("estimated_cost_usd", float("inf")),
            ("estimated_cost_usd", -1),
            ("authority", "PORTFOLIO_ACTION"), ("attempt_count", True),
            ("context_hash", "bad"), ("output_hash", None),
            ("request_hash", "d" * 64), ("claim_ids", ["another"]),
            ("reasoning_effort", None), ("status", "BLOCKED"),
            ("usage_reconciliation_required", True),
        ):
            with self.subTest(field=field, bad=bad):
                candidate = {**valid, field: bad}
                self.assertFalse(cn._valid_cn_prior_paid_receipt(candidate, reservation))
        for removed in ("model", "created_unix", "status", "input_tokens",
                        "output_tokens", "attempt_count", "context_hash",
                        "estimated_cost_usd", "authority", "reasoning_effort"):
            with self.subTest(removed=removed):
                candidate = {**valid}
                candidate.pop(removed)
                self.assertFalse(cn._valid_cn_prior_paid_receipt(candidate, reservation))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            {**valid, "status": "API_OUTPUT_INVALID", "error": None}, reservation))
        self.assertTrue(cn._valid_cn_prior_paid_receipt(
            {**valid, "status": "API_OUTPUT_INVALID", "output_hash": None,
             "error": "INVALID_STRUCTURED_OUTPUT:ValueError"}, reservation))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(valid,
                         {**reservation, "model": None}))
        # Both reservation and receipt carry the same charge month/clock
        # lineage. Earlier-month backdating cannot lower this month's spend.
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            {**valid, "created_unix": reservation["created_unix"] - 1}, reservation))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            {**valid, "created_unix": int(time.time()) + 3600}, reservation))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            valid, {**reservation, "created_unix": int(time.time()) + 3600}))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            valid, {key: val for key, val in reservation.items() if key != "created_unix"}))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            {**valid, "estimated_cost_usd": 0.11}, reservation))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            valid, {**reservation, "max_estimated_cost_usd": float("nan")}))
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            valid, {key: val for key, val in reservation.items() if key != "max_estimated_cost_usd"}))
        # Midnight: even chronologically valid receipts cannot move a charge
        # into the following month's guard without owner reconciliation.
        from datetime import datetime, timezone, timedelta
        month_start=datetime.now(timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
        pre_midnight=int((month_start-timedelta(seconds=2)).timestamp())
        after_midnight=int(month_start.timestamp())+2
        self.assertFalse(cn._valid_cn_prior_paid_receipt(
            {**valid, "created_unix": after_midnight},
            {**reservation, "created_unix": pre_midnight}))



    def test_month_shards_keep_prior_claims_in_global_no_retry_census(self):
        self.reservation_patcher.stop()
        old_hash = "b" * 64
        old_path = f"{cn.CN_RESERVATION_ROOT}/2026-09/{old_hash}.json"
        old_row = {
            "contract": "CN_PAID_API_PREPOST_RESERVATION_v1",
            "task": "CN_INTERNAL_LONG_HORIZON_SCORER",
            "claim_ids": ["frozen-A"],
            "model": "gpt-5.6-terra",
            "request_hash": old_hash,
            "receipt_path": f"research/api_agent/outputs/cn_internal_precision/{'c' * 64}/receipt.json",
        }
        def fake_api(path, *, fields=None, allow_not_found=False):
            if path == f"contents/{cn.CN_RESERVATION_ROOT}?ref={cn.CN_RESERVATION_BRANCH}":
                return [{"type": "dir", "name": "2026-09",
                         "path": f"{cn.CN_RESERVATION_ROOT}/2026-09"}]
            if path == f"contents/{cn.CN_RESERVATION_ROOT}/2026-09?ref={cn.CN_RESERVATION_BRANCH}":
                return [{"type": "file", "name": old_hash + ".json", "path": old_path}]
            self.fail("unexpected GitHub API operation: " + path)
        with patch.dict(os.environ, {"GH_TOKEN": "offline-only",
                                       "GITHUB_ACTIONS": "true",
                                       "GITHUB_REPOSITORY": cn.CN_REPOSITORY}, clear=False), \
             patch.object(cn, "_cn_gh_api", side_effect=fake_api), \
             patch.object(cn, "_cn_gh_file", return_value=cn.canonical_bytes(old_row)), \
             patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_CLAIM_ALREADY_RESERVED_NO_RETRY"):
                cn._reserve_cn_api_attempt_before_post(
                    self.root, ["frozen-A"], "a" * 64, "gpt-5.6-terra", 0.10)
            http.assert_not_called()

    def test_month_shard_untrusted_directory_and_full_census_fail_closed(self):
        self.reservation_patcher.stop()
        for listing in ([{"type": "dir", "name": "../unsafe"}],
                        [{"type": "dir", "name": "2026-09"}]):
            with self.subTest(listing=listing):
                def fake_api(path, *, fields=None, allow_not_found=False):
                    if path == f"contents/{cn.CN_RESERVATION_ROOT}?ref={cn.CN_RESERVATION_BRANCH}":
                        return listing
                    return [{"type": "file", "name": "a" * 64 + ".json",
                             "path": f"{cn.CN_RESERVATION_ROOT}/2026-09/" + "a" * 64 + ".json"}] * 100
                with patch.dict(os.environ, {"GH_TOKEN": "offline-only",
                                             "GITHUB_ACTIONS": "true",
                                             "GITHUB_REPOSITORY": cn.CN_REPOSITORY}, clear=False), \
                     patch.object(cn, "_cn_gh_api", side_effect=fake_api), \
                     patch("urllib.request.urlopen") as http:
                    with self.assertRaisesRegex(RuntimeError,
                            "CN_API_DURABLE_RESERVATION_UNTRUSTED_FILE|CN_API_DURABLE_RESERVATION_CENSUS_INCOMPLETE"):
                        cn._reserve_cn_api_attempt_before_post(
                            self.root, ["new-A"], "a" * 64, "gpt-5.6-terra", 0.10)
                    http.assert_not_called()

    def test_valid_call_has_exact_receipt_and_cannot_repeat(self):
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)) as guard, \
             patch("urllib.request.urlopen", return_value=Response(self.good)) as http:
            rows = self.call()
            self.assertEqual(rows[0]["score"], 100)
            receipt = json.loads(self.receipt().read_text())
            self.assertEqual(receipt["status"], "PASS")
            self.assertEqual(receipt["contract"], "API_AGENT_RECEIPT_v3")
            self.assertEqual(receipt["task"], "CN_INTERNAL_LONG_HORIZON_SCORER")
            self.assertEqual(receipt["response_id"], "resp_cn_budget_test")
            self.assertEqual(receipt["input_tokens"], 600)
            self.assertEqual(receipt["output_tokens"], 200)
            self.assertGreater(receipt["estimated_cost_usd"], 0)
            self.assertEqual(guard.call_count, 2, "both the global and task-specific gates must run")
            monthly_command = guard.call_args_list[0].args[0]
            lane_command = guard.call_args_list[1].args[0]
            self.assertIn("check_monthly_cost_guard.py", " ".join(monthly_command))
            self.assertIn("--pending-ledger-root", monthly_command)
            self.assertIn("--reserve-usd", monthly_command)
            self.assertIn("check_api_lane_budget.py", " ".join(lane_command))
            self.assertEqual(lane_command[lane_command.index("--task") + 1], "CN_INTERNAL_LONG_HORIZON_SCORER")
            self.assertEqual(lane_command[lane_command.index("--cap-usd") + 1], "1")
            self.assertIn("--reserve-usd", lane_command)
            with self.assertRaisesRegex(RuntimeError, "COHORT_ALREADY_ATTEMPTED"):
                self.call()
            http.assert_called_once()

    def test_missing_usage_after_http_is_cost_unknown_and_blocks_reuse(self):
        no_usage = {**self.good}
        no_usage.pop("usage")
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)), \
             patch("urllib.request.urlopen", return_value=Response(no_usage)) as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_COST_USAGE_UNKNOWN"):
                self.call()
            receipt = json.loads(self.receipt().read_text())
            self.assertNotIn("estimated_cost_usd", receipt)
            self.assertTrue(receipt["usage_reconciliation_required"])
            self.assertEqual(receipt["status"], "API_OUTPUT_INVALID")
            with self.assertRaisesRegex(RuntimeError, "COHORT_ALREADY_ATTEMPTED"):
                self.call()
            http.assert_called_once()

    def test_paid_claim_in_changed_cohort_must_not_pay_again(self):
        failed = {**self.good, "output_text": json.dumps({"scores": []})}
        first_id = self.claims[0]["claim_id"]
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)), \
             patch("urllib.request.urlopen", return_value=Response(failed)) as http:
            with self.assertRaisesRegex(RuntimeError, "INVALID_STRUCTURED_OUTPUT"):
                self.call()
            self.assertTrue(self.receipt().exists())
            self.claims = [{"claim_id": first_id}, {"claim_id": "CN-next-due"}]
            new_due = cn._fresh_unattempted_long_claims(self.root, self.claims)
            self.assertEqual([claim["claim_id"] for claim in new_due], ["CN-next-due"])
            with self.assertRaisesRegex(RuntimeError, "CN_API_CLAIM_ALREADY_ATTEMPTED"):
                self.call()
            http.assert_called_once()

        self.claims = [{"claim_id": "CN-next-due"}]
        second = {**self.good, "id": "resp_other_only"}
        second["output_text"] = json.dumps({"scores": [{
            "claim_id": "CN-next-due", "status": "SUPPORTED", "score": 100,
            "evidence": "synthetic only", "self_critique": "not a historical prediction"}]})
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)), \
             patch("urllib.request.urlopen", return_value=Response(second)) as http:
            self.assertEqual(self.call()[0]["claim_id"], "CN-next-due")
            http.assert_called_once()

    def test_malformed_previous_paid_receipt_blocks_new_cohort_no_http(self):
        older = self.root / "research/api_agent/outputs/cn_internal_precision" / "synthetic-old"
        older.mkdir(parents=True)
        (older / "receipt.json").write_text("{broken")
        with patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_PREVIOUS_RECEIPT_UNREADABLE"):
                cn._fresh_unattempted_long_claims(self.root, self.claims)
            with self.assertRaisesRegex(RuntimeError, "CN_API_PREVIOUS_RECEIPT_UNREADABLE"):
                self.call()
            http.assert_not_called()

    def test_duplicate_model_rows_cannot_reduce_pending_count_or_double_score(self):
        one = json.loads(self.good["output_text"])["scores"][0]
        duplicated = {**self.good, "output_text": json.dumps({"scores": [one, one]})}
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)), \
             patch("urllib.request.urlopen", return_value=Response(duplicated)) as paid:
            with self.assertRaisesRegex(RuntimeError, "INVALID_STRUCTURED_OUTPUT"):
                self.call()
            receipt = json.loads(self.receipt().read_text())
            self.assertEqual(receipt["status"], "API_OUTPUT_INVALID")
            self.assertEqual(receipt["claim_ids"], [self.claims[0]["claim_id"]])
            with self.assertRaisesRegex(RuntimeError, "COHORT_ALREADY_ATTEMPTED"):
                self.call()
            paid.assert_called_once()

    def test_invalid_model_output_retains_charge_and_skips_scoring(self):
        invalid = {**self.good, "output_text": json.dumps({"scores": []})}
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)), \
             patch("urllib.request.urlopen", return_value=Response(invalid)):
            with self.assertRaisesRegex(RuntimeError, "INVALID_STRUCTURED_OUTPUT"):
                self.call()
            receipt = json.loads(self.receipt().read_text())
            self.assertEqual(receipt["status"], "API_OUTPUT_INVALID")
            self.assertGreater(receipt["estimated_cost_usd"], 0)

    def test_post_timeout_unknown_usage_not_silently_free(self):
        from urllib.error import URLError
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)), \
             patch("urllib.request.urlopen", side_effect=URLError("test timeout")):
            with self.assertRaisesRegex(RuntimeError, "CN_API_COST_USAGE_UNKNOWN"):
                self.call()
            self.assertTrue(json.loads(self.receipt().read_text())["usage_reconciliation_required"])

    def test_invalid_output_token_limit_does_not_call_http(self):
        with patch("urllib.request.urlopen") as http:
            with self.assertRaisesRegex(RuntimeError, "CN_API_MODEL_OR_OUTPUT_LIMIT_NOT_APPROVED"):
                self.call(limit=10000)
            http.assert_not_called()



class W46SameMondayInternalPrecisionAmendmentTests(unittest.TestCase):
    """Real committed W46 fixture plus adversarial fail-closed mutations."""

    def setUp(self):
        import shutil
        self.repo_source = Path(__file__).resolve().parents[2]
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.repo = Path(self.t.name)
        self.root = self.repo / "05_CYCLE_NAVIGATOR/weekly/2026/W46"
        origin = self.repo_source / "05_CYCLE_NAVIGATOR/weekly/2026/W46"
        self.root.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(origin, self.root)
        self.public_path = self.root / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
        self.machine_path = self.root / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
        self.internal_path = self.root / "CYCLE_NAVIGATOR_INTERNAL_PRECISION_FREEZE.json"
        self.internal = json.loads(self.internal_path.read_text())
        self.original_internal_bytes = self.internal_path.read_bytes()

    def allowed(self, **overrides):
        return cn.authorized_w46_reissue_preserving_original_claims(
            overrides.get("repo", self.repo),
            overrides.get("root", self.root),
            overrides.get("internal", self.internal),
            overrides.get("public_path", self.public_path),
            overrides.get("machine_path", self.machine_path),
        )

    def test_real_w46_owner_approved_amendment_accepts_only_existing_claims(self):
        self.assertTrue(self.allowed())
        self.assertEqual(self.internal_path.read_bytes(), self.original_internal_bytes)
        self.assertEqual(self.internal["source_public_freeze_sha256"],
                         "990d518786ad841d52c5fe41fe267b4c823c996b468383b3d0d356350ff6243b")

    def test_generalized_or_wrong_week_would_fail_closed(self):
        fake = self.repo / "05_CYCLE_NAVIGATOR/weekly/2026/W47"
        self.assertFalse(self.allowed(root=fake))

    def test_missing_archived_original_is_not_authorized(self):
        (self.root / "revisions/2026-11-09-first-unavailable/CYCLE_NAVIGATOR_FORECAST_FREEZE.json").unlink()
        self.assertFalse(self.allowed())

    def test_modified_amended_daily_path_cannot_gain_revised_claim_authority(self):
        f = json.loads(self.public_path.read_text())
        f["daily_price_path"]["BTC"]["points"][0]["expected_close"] += 100
        self.public_path.write_text(json.dumps(f, sort_keys=True))
        self.assertFalse(self.allowed())

    def test_coordinated_current_source_and_manifest_rewrite_cannot_forge_amendment(self):
        # A later producer can alter its current public bytes and manifest,
        # but not inherit the BEFORE archive's already pinned after-hash.
        import hashlib
        f = json.loads(self.public_path.read_text())
        f["daily_price_path"]["BTC"]["points"][0]["expected_close"] += 125
        self.public_path.write_text(json.dumps(f, sort_keys=True))
        mpath = self.root / "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json"
        m = json.loads(mpath.read_text())
        m["owner_approved_same_day_revision"]["after_forecast_sha256"] = hashlib.sha256(
            self.public_path.read_bytes()
        ).hexdigest()
        mpath.write_text(json.dumps(m))
        self.assertFalse(self.allowed())

    def test_triple_coordinated_public_source_and_archive_rewrite_is_rejected(self):
        # Adversarial provenance case from independent Claude review #2104:
        # synchronized edits to the public freeze, current source manifest and
        # BEFORE archive manifest must never authorize a hindsight daily path.
        import hashlib
        public = json.loads(self.public_path.read_text())
        public["daily_price_path"]["BTC"]["points"][0]["expected_close"] += 5000
        self.public_path.write_text(json.dumps(public, sort_keys=True))
        rewritten = hashlib.sha256(self.public_path.read_bytes()).hexdigest()
        current_manifest = self.root / "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json"
        current = json.loads(current_manifest.read_text())
        current["owner_approved_same_day_revision"]["after_forecast_sha256"] = rewritten
        current_manifest.write_text(json.dumps(current))
        before_manifest = self.root / "revisions/2026-11-09-first-unavailable/BEFORE_INTEGRITY_MANIFEST.json"
        before = json.loads(before_manifest.read_text())
        before["amendment"]["after_forecast_sha256"] = rewritten
        before_manifest.write_text(json.dumps(before))
        self.assertFalse(self.allowed())

    def test_modified_archived_original_cannot_be_relabelled_owner_approved(self):
        f = self.root / "revisions/2026-11-09-first-unavailable/CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
        f.write_text("{}")
        self.assertFalse(self.allowed())

    def test_changed_original_internal_claim_binding_is_rejected(self):
        tampered = json.loads(json.dumps(self.internal))
        tampered["claims"][0]["source_public_freeze_sha256"] = "0" * 64
        self.assertFalse(self.allowed(internal=tampered))

    def test_changed_original_machine_horizon_text_is_rejected(self):
        m = json.loads(self.machine_path.read_text())
        m["base_case_2_3_weeks"] = "post-outcome hindsight text"
        self.machine_path.write_text(json.dumps(m))
        self.assertFalse(self.allowed())

    def test_original_authorization_timestamp_cannot_be_rewritten(self):
        p = self.root / "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json"
        m = json.loads(p.read_text())
        m["owner_approved_same_day_revision"]["after_issued_utc"] = "2026-11-13T08:00:00Z"
        p.write_text(json.dumps(m))
        self.assertFalse(self.allowed())

    def test_extra_duplicate_internal_claims_cannot_be_silently_scored(self):
        tampered = json.loads(json.dumps(self.internal))
        tampered["claims"].append(dict(tampered["claims"][0]))
        self.assertFalse(self.allowed(internal=tampered))

    def test_forged_original_claim_text_cannot_keep_first_issue_authority(self):
        tampered = json.loads(json.dumps(self.internal))
        tampered["claims"][0]["forecast"] = "fabricated after market outcome"
        self.assertFalse(self.allowed(internal=tampered))

    def test_direct_workflow_validator_entrypoint_can_import_original_claim_builder(self):
        # No PYTHONPATH setup, executed as GitHub Actions actually invokes it.
        # The minimal fixture deliberately has no W45 history; reaching that
        # explicit later missing-history gate proves the W46 import/guard ran.
        ptr = self.repo / "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json"
        ptr.write_text(json.dumps({
            "iso_year": 2026, "iso_week": 46, "completed_source_year": 2026, "completed_source_week": 45,
            "issue_number": 34,
            "week_dir": "05_CYCLE_NAVIGATOR/weekly/2026/W46",
        }))
        script = self.repo_source / "scripts/cycle_navigator/validate_internal_precision.py"
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        run = subprocess.run(
            [sys.executable, str(script), "--repo-root", str(self.repo)],
            cwd=self.repo, env=env, text=True, capture_output=True, timeout=20,
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("INTERNAL_PRECISION_PRIOR_FREEZE_MISSING", run.stderr)
        self.assertNotIn("ModuleNotFoundError", run.stderr)

    def test_tampered_owner_scope_cannot_trigger_amendment(self):
        p = self.root / "W46_OWNER_REISSUE_REQUEST.json"
        m = json.loads(p.read_text())
        m["owner_scope"] = "2026-W47"
        p.write_text(json.dumps(m))
        self.assertFalse(self.allowed())


class W53UnissuedPrecisionTest(unittest.TestCase):
    """No weekly settlement without an issue. W01 still freezes prospective claims."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.base = self.repo / "05_CYCLE_NAVIGATOR"
        self.root = self.base / "weekly/2027/W01"
        self.root.mkdir(parents=True)
        old = Path("05_CYCLE_NAVIGATOR/weekly/2026/W52/CYCLE_NAVIGATOR_FORECAST_FREEZE.json")
        (self.repo / old).parent.mkdir(parents=True)
        (self.repo / old).write_bytes((SRC.parents[2] / old).read_bytes())
        self.ledgers = [self.base / "track_record" / f"CN_INTERNAL_{kind}_LEDGER.jsonl"
                        for kind in ("PRECISION", "PARAMETER")]
        self.ledgers[0].parent.mkdir()
        for item in self.ledgers:
            item.write_bytes(b"")
        self.cal = self.base / "self_calibration/2026/W53.json"
        ref = {"contract": "CN_WEEKLY_SELF_CALIBRATION_v1", "status": "UNAVAILABLE"}
        cn.write_json(self.cal, {**ref, "scored_week": "2026-W53", "reason": "PRIOR_FREEZE_WEEK_MISMATCH"})
        completed = {"completed_iso_year": 2026, "completed_iso_week": 53}
        sp = self.root / "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json"
        cn.write_json(sp, {**completed, "contract": "CYCLE_NAVIGATOR_SOURCE_MANIFEST_v1",
                           "target_iso_year": 2027, "target_iso_week": 1, "previous_issue_number": 40,
                           "weekly_self_calibration": {**ref, "path": self.cal.relative_to(self.repo).as_posix(),
                                                       "sha256": cn.sha256_path(self.cal)}})
        self.fp = self.root / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
        freeze = {"btc_range_low": 1, "btc_range_high": 2, "daily_price_path": {"forecast_week": "2027-W01"}}
        cn.write_json(self.fp, freeze)
        audit_rows = [{"parameter_id": k, "status": "NOT_EVALUABLE", "score": None}
                      for k in cn.expected_parameter_ids(cn.read_json(self.repo / old))]
        ev = {"parameter_scores": audit_rows, "parameter_coverage_pct": 0, "score_status": "UNAVAILABLE",
              "price_range_score": None, "public_continuity_score": None, "structural_score": None,
              "decision_utility_score": None}
        self.score = self.root / "CYCLE_NAVIGATOR_SCORECARD.json"
        cn.write_json(self.score, {**ev, **completed, "contract": "CYCLE_NAVIGATOR_SCORECARD_v1",
                                   "issue_scored": None})
        mp = self.root / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
        cn.write_json(mp, {"contract": "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1", "issue_number": 41,
                           "public_issue_number": 40, "previous_issue_number": 40, "forecast_freeze": freeze,
                           "source_manifest_sha256": cn.sha256_path(sp), "evaluation": ev})
        self.ptr = {"contract": "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1", "iso_year": 2027, "iso_week": 1,
                    "completed_source_year": 2026, "completed_source_week": 53, "issue_number": 41,
                    "public_issue_number": 40, "week_dir": self.root.relative_to(self.repo).as_posix(),
                    "forecast_freeze_sha256": cn.sha256_path(self.fp), "machine_package_sha256": cn.sha256_path(mp)}
        cn.write_json(self.base / "LATEST_CYCLE_NAVIGATOR_POINTER.json", self.ptr)

    def test_freeze_without_grade_or_api_and_idempotent_validation(self):
        from scripts.cycle_navigator import validate_internal_precision as validator
        with patch.object(sys, "argv", ["test", "--repo-root", str(self.repo)]), \
                patch.object(cn, "matured_unscored_long_horizon", return_value=[{"claim_id": "pending"}]), \
                patch.object(cn, "_fresh_unattempted_long_claims", side_effect=AssertionError("paid lane")):
            cn.main()
            validator.main()
            state = {p: p.read_bytes() for p in self.root.iterdir()}
            cn.main()
            validator.main()
            self.assertEqual(state, {p: p.read_bytes() for p in self.root.iterdir()})
            self.assertEqual([p.read_bytes() for p in self.ledgers], [b"", b""])
            path = self.root / "CYCLE_NAVIGATOR_INTERNAL_PRECISION_SCORECARD.json"
            out = cn.read_json(path)
            self.assertEqual(out["score_status"], "UNAVAILABLE")
            self.assertIsNone(out["issue_scored"])
            self.assertIsNone(out["mature_coverage_pct"])
            self.assertEqual(out["current_frozen_claim_count"], 1)
            self.assertEqual(out["mature_long_horizon_awaiting_score_count"], 1)
            cn.write_json(path, {**out, "mature_coverage_pct": 100})
            with self.assertRaisesRegex(SystemExit, "W53_INVALID_UNAVAILABLE"):
                validator.main()

    def test_no_missing_file_shortcut(self):
        def valid():
            return cn.verified_w53_gap(self.repo, self.root, self.ptr)

        self.assertTrue(valid())
        for path, key, wrong in ((self.score, "issue_scored", 40), (self.score, "price_range_score", 0),
                                 (self.cal, "reason", "UNVERIFIED"), (self.fp, "btc_range_low", 0)):
            original = path.read_bytes()
            cn.write_json(path, {**cn.read_json(path), key: wrong})
            self.assertFalse(valid(), key)
            path.write_bytes(original)
        (self.base / "weekly/2026/W53").mkdir()
        self.assertFalse(valid())


if __name__ == "__main__":
    unittest.main()
