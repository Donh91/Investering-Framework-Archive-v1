"""AUTO market-state: consumer-side evidence identity, same-evidence no-op and
explicit materialization outcome (#1156/7530683488, #1156/7530891967, #1827/7530891138).

Every test runs the real assembler/writer against a real temporary Git
repository. Nothing in the code under test is mocked; the wall clock is the
only injected input (``now_utc``), exactly as the CLI's ``--now-utc``.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.data_ping import auto_market_state as ams

UTC = timezone.utc
HOUR_END = datetime(2026, 12, 9, 10, tzinfo=UTC)
AUTO_HOME = Path("04_MARKET_LEARNING/entry_signals/auto_market_state")
ENTRY_LATEST = Path("04_MARKET_LEARNING/entry_signals/LATEST.json")
WRAPPER_PATH = Path(__file__).resolve().parents[2] / "scripts" / "entry_signal" / "entry_signal_ledger.py"


def stamp(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class Repo:
    """A minimal Archive-shaped repository: hourly owner chain, CSV row and breadth owner."""

    def __init__(self, root: Path):
        self.root = root
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
                        GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid")
        self.git("init", "--quiet")
        self.rows: dict[str, list[str]] = {}

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, *args], cwd=self.root,
                              env=self.env, check=True, capture_output=True, text=True).stdout

    def write(self, rel: str, value) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value, indent=2, sort_keys=True))

    def commit(self, message: str) -> str:
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD").strip()

    def hourly(self, end: datetime, closes=(100000.0, 3000.0, 0.03)) -> None:
        run_id = f"HOURLY_SEQUENCE_{end:%Y%m%dT%H%M%SZ}_fixture"
        run_path = f"03_DAILY_CAPTURE_LOGS/hourly/runs/{end:%Y/%m/%d}/{run_id}.json"
        common = {"status": "COMPLETE", "run_id": run_id, "window_start_utc": stamp(end - timedelta(hours=24)),
                  "window_end_utc": stamp(end), "retrieved_at_utc": stamp(end + timedelta(minutes=2))}
        self.write(run_path, {"contract": "HOURLY_SEQUENCE_CAPTURE_v2_2", **common})
        self.write("03_DAILY_CAPTURE_LOGS/hourly/LATEST.json",
                   {"contract": "HOURLY_SEQUENCE_LATEST_POINTER_v2_2", "run_path": run_path, **common})
        candle_open = end - timedelta(hours=1)
        csv_path = f"03_DAILY_CAPTURE_LOGS/hourly/{candle_open:%Y/%m/%Y-%m-%d}.csv"
        self.rows.setdefault(csv_path, []).append(f"{stamp(candle_open)},{closes[0]},{closes[1]},{closes[2]}")
        self.write(csv_path, "timestamp_utc,btc_close,eth_close,ethbtc_close\n" + "\n".join(self.rows[csv_path]) + "\n")

    def breadth(self, retrieved: datetime, advancers: int = 66) -> None:
        membership = "b" * 64
        self.write("03_DAILY_CAPTURE_LOGS/breadth_rich/LATEST.json", {
            "contract": "C5E_TOP100_BREADTH_OWNER_v1_2",
            "retrieval_timestamp": stamp(retrieved),
            "universe": {"identifier": "COINGECKO_MARKET_CAP_TOP100_FILTERED_EX_STABLECOINS_v1",
                         "version": "TOP100_FILTERED_STABLE_EXCLUSION_RICH_BREADTH_v1_2",
                         "constituent_count": 100, "membership_hash": membership},
            "aggregate": {"constituent_count": 100, "advancers": advancers, "decliners": 95 - advancers, "flat": 5,
                          "advance_ratio": advancers / 100, "membership_hash": membership},
            "evidence_semantics": {"evidence_role": "PROXY_ONLY", "canonical_compatible": False,
                                   "canonical_large_cap_breadth": "UNCONFIRMED",
                                   "canonical_broad_alt_breadth": "UNCONFIRMED"},
        })


@pytest.fixture
def repo(tmp_path, monkeypatch):
    # Git discovery must never escape the fixture into an enclosing checkout.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    root = tmp_path / "archive"
    root.mkdir()
    value = Repo(root)
    value.hourly(HOUR_END)
    value.breadth(HOUR_END - timedelta(minutes=30))
    value.commit("sources")
    # Production runs from the checkout root with a relative output root.
    monkeypatch.chdir(root)
    return value


def run(repo: Repo, now: datetime) -> dict:
    return ams.assemble_and_write(repo_root=repo.root, output_root=AUTO_HOME, now_utc=now)


def packets() -> list[Path]:
    runs = AUTO_HOME / "runs"
    return sorted(runs.rglob("*.json")) if runs.exists() else []


def pointer_bytes() -> bytes:
    return (AUTO_HOME / "LATEST.json").read_bytes()


def assert_chain_verifies() -> dict:
    pointer = json.loads(pointer_bytes())
    packet = json.loads(Path(pointer["packet_path"]).read_text())
    assert packet["packet_sha256"] == pointer["packet_sha256"]
    assert ams.h(ams.canon({k: v for k, v in packet.items() if k != "packet_sha256"})) == packet["packet_sha256"]
    return packet


def test_same_evidence_replay_writes_no_second_packet_and_does_not_move_latest(repo):
    first = run(repo, HOUR_END + timedelta(minutes=5))
    repo.commit("learning: entry signal ledger 1")  # whole-repo HEAD moves, as after every real publish
    before = pointer_bytes()
    second = run(repo, HOUR_END + timedelta(minutes=50))  # watchdog / stuck-run-guard replay, same evidence
    assert len(packets()) == 1
    assert pointer_bytes() == before
    assert second["publication_status"] == "SAME_EVIDENCE_NOOP"
    assert second["packet_sha256"] == first["packet_sha256"]
    assert second["evidence_identity_sha256"] == first["evidence_identity_sha256"]
    assert second["readback_verified"] is True


def test_identity_ignores_generation_clock_repo_head_and_predecessor(repo):
    first = ams.assemble(repo.root, HOUR_END + timedelta(minutes=5))
    run(repo, HOUR_END + timedelta(minutes=5))
    repo.commit("publish")
    second = ams.assemble(repo.root, HOUR_END + timedelta(minutes=45))
    assert first["packet_generated_at_utc"] != second["packet_generated_at_utc"]
    assert first["source_snapshot"]["exact_commit_sha"] != second["source_snapshot"]["exact_commit_sha"]
    assert first["predecessor"] != second["predecessor"]
    assert first["packet_sha256"] != second["packet_sha256"]
    assert first["evidence_identity"]["sha256"] == second["evidence_identity"]["sha256"]


def test_new_hourly_observation_is_accepted(repo):
    first = run(repo, HOUR_END + timedelta(minutes=5))
    repo.commit("publish")
    repo.hourly(HOUR_END + timedelta(hours=1), closes=(101000.0, 3050.0, 0.0302))
    repo.commit("hourly")
    second = run(repo, HOUR_END + timedelta(hours=1, minutes=5))
    assert second["publication_status"] == "PUBLISHED"
    assert second["evidence_identity_sha256"] != first["evidence_identity_sha256"]
    assert len(packets()) == 2
    assert assert_chain_verifies()["normalized_state"]["live_market"]["observation_open_utc"] == stamp(HOUR_END)


def test_same_hour_breadth_recovery_is_accepted(repo):
    first = run(repo, HOUR_END + timedelta(minutes=5))
    repo.commit("publish")
    repo.breadth(HOUR_END + timedelta(minutes=20), advancers=71)  # same hourly row, new breadth owner
    repo.commit("breadth recovery")
    second = run(repo, HOUR_END + timedelta(minutes=25))
    assert second["publication_status"] == "PUBLISHED"
    assert second["evidence_identity_sha256"] != first["evidence_identity_sha256"]
    assert len(packets()) == 2
    assert assert_chain_verifies()["normalized_state"]["breadth"]["aggregate"]["advancers"] == 71


def test_freshness_degradation_of_unchanged_sources_is_accepted_once(repo):
    first = run(repo, HOUR_END + timedelta(minutes=5))
    repo.commit("publish")
    degraded = run(repo, HOUR_END + timedelta(hours=3, minutes=10))  # hourly owner older than its 3h policy
    assert degraded["publication_status"] == "PUBLISHED"
    assert degraded["evidence_identity_sha256"] != first["evidence_identity_sha256"]
    assert assert_chain_verifies()["source_health"]["hourly_market"]["status"] == "DEGRADED"
    repo.commit("publish degraded")
    replay = run(repo, HOUR_END + timedelta(hours=3, minutes=40))
    assert replay["publication_status"] == "SAME_EVIDENCE_NOOP"
    assert len(packets()) == 2


def test_failed_publish_leaves_no_orphan_packet_and_retry_publishes(repo):
    (AUTO_HOME / "LATEST.json").mkdir(parents=True)  # the pointer cannot be written
    with pytest.raises(OSError):
        run(repo, HOUR_END + timedelta(minutes=5))
    assert packets() == []
    (AUTO_HOME / "LATEST.json").rmdir()
    retry = run(repo, HOUR_END + timedelta(minutes=6))
    assert retry["publication_status"] == "PUBLISHED"
    assert len(packets()) == 1
    assert_chain_verifies()


def test_partial_earlier_write_is_retried_not_treated_as_same_evidence(repo):
    first = run(repo, HOUR_END + timedelta(minutes=5))
    Path(first["packet_path"]).write_bytes(b'{"contract": "AUTO_MARKET_STATE_PACKET_v1"')  # truncated packet
    retry = run(repo, HOUR_END + timedelta(minutes=50))
    assert retry["publication_status"] == "PUBLISHED"
    assert retry["evidence_identity_sha256"] == first["evidence_identity_sha256"]
    assert assert_chain_verifies()["packet_sha256"] == retry["packet_sha256"]


def test_pointer_and_packet_carry_identity_additively(repo):
    result = run(repo, HOUR_END + timedelta(minutes=5))
    pointer = json.loads(pointer_bytes())
    packet = assert_chain_verifies()
    assert pointer["contract"] == "AUTO_MARKET_STATE_LATEST_POINTER_v1"
    assert packet["contract"] == "AUTO_MARKET_STATE_PACKET_v1"
    assert pointer["evidence_identity_sha256"] == packet["evidence_identity"]["sha256"] == result["evidence_identity_sha256"]
    for key in ("packet_path", "packet_sha256", "packet_generated_at_utc", "source_snapshot_commit_sha",
                "validation_status", "decision_context_status", "manual_input_residual_pct", "authority"):
        assert key in pointer


# --- Entry wrapper: explicit, read-back AUTO outcome (fail-soft per merged #719) -------------

def load_wrapper():
    spec = importlib.util.spec_from_file_location("entry_signal_ledger_wrapper_under_test", WRAPPER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def auto_outcome(stdout: str) -> dict:
    lines = [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]
    return next(line["auto_market_state"] for line in lines if "auto_market_state" in line)


def receipt() -> dict:
    return json.loads((AUTO_HOME / "MATERIALIZATION_RECEIPT.json").read_text())


def write_entry_latest(identity: str) -> bytes:
    ENTRY_LATEST.parent.mkdir(parents=True, exist_ok=True)
    ENTRY_LATEST.write_text(json.dumps({"contract": "ENTRY_SIGNAL_LATEST_v1",
                                        "evidence_identity": {"sha256": identity}}))
    return ENTRY_LATEST.read_bytes()


def test_auto_failure_is_fail_soft_with_readable_failure_receipt(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.chdir(tmp_path)  # not a Git checkout: the real assembler fails
    entry_bytes = write_entry_latest("e" * 64)
    load_wrapper()._materialize_auto_market_state()  # must not raise: Entry is never suppressed
    assert "DEGRADED_OPTIONAL_ASSEMBLER_FAILURE" in capsys.readouterr().err
    value = receipt()
    assert value["contract"] == "AUTO_MARKET_STATE_MATERIALIZATION_RECEIPT_v1"
    assert value["outcome"] == "FAILED"
    assert value["readback_verified"] is False
    assert value["entry_evidence_identity_sha256"] == "e" * 64
    assert value["entry_signal_owner_suppressed"] is False
    assert value["failure"]["status"] == "DEGRADED_OPTIONAL_ASSEMBLER_FAILURE"
    assert ENTRY_LATEST.read_bytes() == entry_bytes


def test_auto_success_receipt_binds_entry_and_verified_pointer_then_recovers_after_failure(repo, capsys):
    wrapper = load_wrapper()
    write_entry_latest("1" * 64)
    wrapper._materialize_auto_market_state()
    value = receipt()
    pointer = json.loads(pointer_bytes())
    assert value["outcome"] == "SUCCESS"
    assert value["readback_verified"] is True
    assert value["entry_evidence_identity_sha256"] == "1" * 64
    assert value["auto_latest_packet_sha256"] == pointer["packet_sha256"]
    assert value["auto_evidence_identity_sha256"] == pointer["evidence_identity_sha256"]
    assert auto_outcome(capsys.readouterr().out)["publication_status"] == "PUBLISHED"

    # Same Entry observation, same AUTO evidence: nothing is rewritten.
    stable = (AUTO_HOME / "MATERIALIZATION_RECEIPT.json").read_bytes()
    wrapper._materialize_auto_market_state()
    assert auto_outcome(capsys.readouterr().out)["publication_status"] == "SAME_EVIDENCE_NOOP"
    assert (AUTO_HOME / "MATERIALIZATION_RECEIPT.json").read_bytes() == stable
    assert len(packets()) == 1

    # A failed attempt is recorded against the Entry observation it failed for ...
    (repo.root / ".git").rename(repo.root / ".git-hidden")
    write_entry_latest("2" * 64)
    wrapper._materialize_auto_market_state()
    failed = receipt()
    assert failed["outcome"] == "FAILED"
    assert failed["entry_evidence_identity_sha256"] == "2" * 64
    assert failed["auto_latest_packet_sha256"] == pointer["packet_sha256"]  # last good packet, not current
    # ... and the next successful attempt replaces it.
    (repo.root / ".git-hidden").rename(repo.root / ".git")
    wrapper._materialize_auto_market_state()
    recovered = receipt()
    assert recovered["outcome"] == "SUCCESS"
    assert recovered["entry_evidence_identity_sha256"] == "2" * 64
    assert recovered["failure"] is None
