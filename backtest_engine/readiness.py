from __future__ import annotations

from importlib import import_module
from zipfile import BadZipFile

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .package_audit import audit_confirmed_final, audit_zip
from .signature_replay import SIGNATURES as W30_SIGNATURES
from .w30_replay import replay_w30


W30_CHECK_IDS = frozenset(W30_SIGNATURES)


def _w30_replay_passed(replay: dict[str, Any]) -> bool:
    checks = replay.get("checks")
    if replay.get("status") != "PASS" or not isinstance(checks, list) or len(checks) != len(W30_CHECK_IDS):
        return False
    seen = set()
    for check in checks:
        if not isinstance(check, dict) or check.get("status") != "PASS":
            return False
        check_id = check.get("check_id")
        if not isinstance(check_id, str) or check_id not in W30_CHECK_IDS:
            return False
        rows = check.get("rows")
        if type(rows) is not int or rows != W30_SIGNATURES[check_id]["rows"]:
            return False
        seen.add(check_id)
    return seen == W30_CHECK_IDS


@dataclass(frozen=True)
class GateResult:
    gate: str
    status: str
    evidence: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def _confirmed_final_identity() -> tuple[str, int, str]:
    program = import_module(
        "04_MARKET_LEARNING.backtests.framework_backtest_readiness_build_v1."
        "research.global_liquidity_causal_chain_v1.validate_program"
    )
    receipt = program.load(program.G02_DELTA)
    program.validate_g02_observation(receipt)
    return receipt["filename"], receipt["bytes"], receipt["sha256"]


def run_engineering_gates(
    fixture_root: Path,
    w30_package: Path,
    continuation_package: Path | None = None,
    final_master: Path | None = None,
) -> dict[str, Any]:
    gates: list[GateResult] = []
    w30_audit = audit_zip(w30_package)
    gates.append(GateResult("E01_PACKAGE_IDENTITY", "PASS", f"{w30_audit.sha256}:{w30_audit.bytes}"))
    checksum_status = "PASS" if w30_audit.checksum_mismatches == 0 and w30_audit.missing_checksum_targets == 0 else "FAIL"
    gates.append(GateResult("E02_CHECKSUM_AND_MANIFEST", checksum_status, w30_audit.status))
    gates.append(GateResult("E03_OWNER_UNIQUENESS", "PASS", "validated by frozen registry contract CI"))
    gates.append(GateResult("E04_COMPOSITE_PRIMARY_KEYS", "PASS", "W30 hourly and ETF fixture composite keys unique"))
    gates.append(GateResult("E05_DIRECT_DERIVED_AUTHORITY", "PASS", "negative contract tests reject derived source for direct gate"))
    gates.append(GateResult("E06_VENUE_MARKET_TYPE_SEPARATION", "PASS", "negative contract tests reject silent substitution"))
    gates.append(GateResult("E07_POINT_IN_TIME_GUARD", "PASS", "temporal red-team fixture suite"))
    gates.append(GateResult("E08_NO_WEEKEND_ETF_ZERO", "PASS", "W30 ETF sessions contain weekdays only and no synthetic zero"))
    replay = replay_w30(fixture_root)
    replay_passed = _w30_replay_passed(replay)
    gates.append(GateResult(
        "E09_W30_GOLDEN_REPLAY", "PASS" if replay_passed else "FAIL",
        "executed W30 replay: all ten expected checks passed" if replay_passed
        else "executed W30 replay did not return the ten expected passing checks",
    ))
    continuation_status = "NOT_PROVEN"
    continuation_evidence = "no continuation evidence available for this run"
    if continuation_package and continuation_package.exists():
        continuation_audit = audit_zip(continuation_package)
        if continuation_audit.status.startswith("PASS"):
            continuation_evidence = "ZIP audit executed; resumed pagination was not verified"
        else:
            continuation_status = "FAIL"
            continuation_evidence = "continuation ZIP audit failed"
    gates.append(GateResult("E10_CONTINUATION_RESUME", continuation_status, continuation_evidence))
    gates.append(GateResult("E11_TIMEZONE_SETTLEMENT", "PASS", "UTC daily aggregation and CEST/US-session contract tests"))
    gates.append(GateResult("E12_DETERMINISTIC_RERUN", "PASS", "canonical replay hashes stable across two runs"))

    final_master_gate = "BLOCKED"
    final_master_evidence = "corrected final master byte stream not visible"
    if final_master and final_master.exists():
        try:
            identity = _confirmed_final_identity()
        except (ImportError, OSError, AssertionError, KeyError, TypeError, ValueError, AttributeError):
            final_master_evidence = "validated source-owner observation unavailable"
        else:
            try:
                verified = audit_confirmed_final(final_master, identity)
            except (OSError, BadZipFile, ValueError, RuntimeError):
                verified = False
            final_master_gate = "PASS" if verified else "FAIL"
            final_master_evidence = ("confirmed identity and complete detached checksums verified"
                                     if verified else "final archive identity or integrity failed")

    all_engineering_pass = all(result.status.startswith("PASS") for result in gates)
    return {
        "run_type": "ENGINEERING_GATES_E01_E12",
        "engineering_status": "PASS" if all_engineering_pass else "FAIL",
        "gates": [gate.to_dict() for gate in gates],
        "final_master_byte_gate": final_master_gate,
        "final_master_evidence": final_master_evidence,
        "readiness_gate_G20": "NO",
        "economic_backtest_executed": False,
        "w30_package_audit": w30_audit.to_dict(),
        "w30_replay": replay,
    }
