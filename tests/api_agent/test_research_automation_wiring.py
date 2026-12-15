from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.api_agent.mcp_provider_automation import (
    aggregate_receipts,
    auth_missing_evaluation,
    compact_receipt,
)


def receipt(**overrides):
    value = {
        "official_server_verified": True,
        "auth_secret_present": True,
        "auth_secret_persisted": False,
        "tool_discovery_status": "PASS",
        "discovered_tool_count": 10,
        "allowed_read_only_tool_count": 8,
        "mcp_call_count": 1,
        "successful_mcp_call_count": 1,
        "failed_mcp_call_count": 0,
        "mutating_tool_called": False,
        "provenance_complete": True,
        "research_questions_total": 1,
        "research_questions_answered": 1,
        "unique_value_items": 2,
        "overlap_items": 1,
        "manual_intervention_count": 0,
        "production_dependency": False,
        "canonical_owner_replaced": False,
        "provider_cost_status": "UNKNOWN",
        "hard_blockers": [],
        "openai_estimated_cost_usd": 0.01,
    }
    value.update(overrides)
    return value


def test_provider_aggregate_preserves_provenance_and_sums_only_bounded_receipts():
    rows = [compact_receipt(receipt()), compact_receipt(receipt(unique_value_items=1, overlap_items=0))]
    agg = aggregate_receipts("Dune", "research/api_agent/mcp/DUNE_MCP_RESEARCH_RECOVERY_v1.json", rows)
    assert agg["research_questions_total"] == 2
    assert agg["research_questions_answered"] == 2
    assert agg["mcp_call_count"] == 2
    assert agg["successful_mcp_call_count"] == 2
    assert agg["provenance_complete"] is True
    assert agg["mutating_tool_called"] is False
    assert agg["openai_estimated_cost_usd"] == 0.02
    assert not any(agg["authority"].values())


def test_provider_aggregate_carries_hard_blocker_forward():
    rows = [compact_receipt(receipt()), compact_receipt(receipt(hard_blockers=["MUTATING_TOOL_CALLED"], mutating_tool_called=True))]
    agg = aggregate_receipts("Dune", "x.json", rows)
    assert "MUTATING_TOOL_CALLED" in agg["hard_blockers"]
    assert agg["mutating_tool_called"] is True
    assert agg["status"] == "PARTIAL"


def test_missing_specific_provider_auth_is_data_blocked_not_kill():
    evaluation = auth_missing_evaluation("Dune", Path("receipt.json"), "RESEARCH_ACTIVE")
    assert evaluation["deterministic_verdict"] == "DATA_BLOCKED"
    assert evaluation["ai_red_team_required"] is False
    assert evaluation["hard_blockers"] == ["AUTH_MISSING_EXTERNAL_DEPENDENCY"]
    assert not any(evaluation["authority"].values())


def test_automation_state_has_zero_authority_and_bounded_fairness_lane():
    state = json.loads((ROOT / "research/api_agent/coordination/LATEST_RESEARCH_AUTOMATION_STATE.json").read_text())
    assert state["contract"] == "RESEARCH_AUTOMATION_STATE_v1"
    assert state.get("last_heavy_lane") in {None, "provider_evaluation", "deep_research"}
    assert not any(state["authority"].values())


def test_high_impact_safepoint_receipt_precedes_workflow_change():
    safety = json.loads((ROOT / "research/repository_safety/2026-08-12__research-automation-wiring-safepoint-receipt.json").read_text())
    assert safety["verification_result"] == "PASS_INTERNAL_SAFEPOINT_VERIFIED"
    assert safety["source_commit_sha"] == safety["safepoint_sha"]
    assert safety["safepoint_branch"].startswith("backup-safepoint/")
    assert safety["external_vault_claimed_complete"] is False
    assert safety["deletions"] == []
    assert safety["force_operations"] is False


def test_workflow_uses_single_writer_lock_budget_guard_and_one_lane_selector():
    text = (ROOT / ".github/workflows/research-execution-coordinator.yml").read_text()
    assert "group: framework-main-writer" in text
    assert "cancel-in-progress: false" in text
    assert "research_execution_coordinator.py" in text
    assert "check_monthly_cost_guard.py" in text
    assert "--hard-stop-usd \"$(if [ \"$(date -u +%Y-%m)\" = 2026-11 ]; then printf 42; else printf 40; fi)\"" in text
    assert "--cap-usd 10.0" in text
    assert "--reserve-usd 0.25" in text
    assert "--reserve-usd 4.0" in text
    assert "run_deep_research_task.py" in text
    assert "mcp_provider_automation.py" in text
    assert "pull_request:" not in text


def test_workflow_has_no_market_or_portfolio_writer_path():
    text = (ROOT / ".github/workflows/research-execution-coordinator.yml").read_text()
    git_add_block = text.split("git add", 1)[1]
    assert "01_CORE_FRAMEWORK" not in git_add_block
    assert "02_MARKET" not in git_add_block
    assert "Cycle Navigator" not in git_add_block
    assert "portfolio" not in git_add_block.lower()
    assert "research/api_agent" in git_add_block


def test_workflow_specific_provider_secrets_are_runtime_only():
    text = (ROOT / ".github/workflows/research-execution-coordinator.yml").read_text()
    for secret_name in [
        "OPENAI_API_KEY",
        "DUNE_API_KEY",
        "LUNARCRUSH_API_KEY",
        "CMC_MCP_API_KEY",
        "THEGRAPH_GATEWAY_API_KEY",
        "ALTFINS_API_KEY",
    ]:
        assert f"secrets.{secret_name}" in text
    assert "git add .env" not in text
    assert "echo $DUNE_API_KEY" not in text


def test_november_2026_caller_hard_stop_expires_at_utc_reset():
    import subprocess

    selector = "\"$(if [ \"$(date -u +%Y-%m)\" = 2026-11 ]; then printf 42; else printf 40; fi)\""
    for month, expected in (("2026-10", "40"), ("2026-11", "42"), ("2026-12", "40"), ("2027-11", "40")):
        result = subprocess.check_output(["bash", "-c", 'date() { printf "%s" "$MOCK_MONTH"; }; printf "%s" ' + selector], env={"MOCK_MONTH": month, "PATH": "/usr/bin:/bin"}, text=True)
        assert result == expected
    assert subprocess.check_output(["bash", "-c", 'date() { return 1; }; printf "%s" ' + selector], text=True) == "40"


def test_mm_november_priority_is_limited_to_the_owner_authorized_callers():
    import subprocess
    import textwrap

    workflows = ROOT / ".github/workflows"
    selector42 = '"$(if [ "$(date -u +%Y-%m)" = 2026-11 ]; then printf 42; else printf 40; fi)"'
    selector46 = selector42.replace("printf 42", "printf 46")
    assert {p.name for p in workflows.glob("*.yml") if selector46 in p.read_text()} == {
        "shadow-admission-ai-decider.yml"
    }
    assert selector42 in (workflows / "shadow-compass-v2.yml").read_text()

    weekly = (workflows / "weekly-api-calibration-shadow.yml").read_text()
    assert selector42 not in weekly and selector46 not in weekly
    assert {p.name for p in workflows.glob("*.yml") if "monthly_hard_stop_usd=46" in p.read_text()} == {
        "weekly-api-calibration-shadow.yml"
    }
    guard = weekly.split("name: Enforce weekly calibration lane and global budgets", 1)[1]
    script = textwrap.dedent(guard.split("run: |\n", 1)[1].split("      - name:", 1)[0])
    # The lane cap is read from the real policy (owner 2026-12-15: USD 15); the gateway quote and the guards are stubbed.
    stub = """
date() { if [ "$MOCK_MONTH" = fail ]; then return 1; fi; printf '%s' "$MOCK_MONTH"; }
python() {
  if [ "$1" = -c ]; then "$REAL_PYTHON" "$@"; return; fi
  case "$*" in *--quote-only*) printf '1.23456789\n';; *) printf '%s\n' "$*";; esac
}
"""
    for month, lane, monthly in (
        ("2026-10", "15.0", "40"), ("2026-11", "5.50", "46"),
        ("2026-12", "15.0", "40"), ("2027-11", "15.0", "40"), ("fail", "15.0", "40"),
    ):
        output = subprocess.check_output(
            ["bash", "-e", "-c", stub + script],
            env={"MOCK_MONTH": month, "PATH": "/usr/bin:/bin", "REAL_PYTHON": sys.executable},
            text=True,
            cwd=ROOT,
        ).splitlines()
        assert len(output) == 2
        assert f"--task WEEKLY_CALIBRATION_SHADOW --cap-usd {lane} --reserve-usd 1.23456789" in output[0]
        assert f"--hard-stop-usd {monthly} --reserve-usd 4.0 --new-request-upper-usd 1.23456789" in output[1]
        shadow = subprocess.check_output(
            ["bash", "-e", "-c", stub + 'printf "%s" ' + selector46],
            env={"MOCK_MONTH": month, "PATH": "/usr/bin:/bin"},
            text=True,
        )
        assert shadow == ("46" if month == "2026-11" else "40")
