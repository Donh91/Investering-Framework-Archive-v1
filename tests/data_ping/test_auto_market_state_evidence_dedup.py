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
import runpy
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.data_ping import auto_market_state as ams

UTC = timezone.utc
HOUR_END = datetime(2026, 12, 9, 10, tzinfo=UTC)
AUTO_HOME = Path("04_MARKET_LEARNING/entry_signals/auto_market_state")
ENTRY_LATEST = Path("04_MARKET_LEARNING/entry_signals/LATEST.json")
ENTRY_STATE = Path("04_MARKET_LEARNING/entry_signals/STATE.json")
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
        self.rows.setdefault(csv_path, []).append(f"{stamp(candle_open)},{closes[0]},{closes[1]},{closes[2]},PASS")
        self.write(csv_path, "timestamp_utc,btc_close,eth_close,ethbtc_close,spot_status\n"
                   + "\n".join(self.rows[csv_path]) + "\n")

    def breadth(self, retrieved: datetime, advancers: int = 66, **aggregate) -> None:
        membership = "b" * 64
        self.write("03_DAILY_CAPTURE_LOGS/breadth_rich/LATEST.json", {
            "contract": "C5E_TOP100_BREADTH_OWNER_v1_2",
            "retrieval_timestamp": stamp(retrieved),
            "universe": {"identifier": "COINGECKO_MARKET_CAP_TOP100_FILTERED_EX_STABLECOINS_v1",
                         "version": "TOP100_FILTERED_STABLE_EXCLUSION_RICH_BREADTH_v1_2",
                         "constituent_count": 100, "membership_hash": membership},
            "aggregate": {"constituent_count": 100, "advancers": advancers, "decliners": 95 - advancers, "flat": 5,
                          "advance_ratio": advancers / 100, "membership_hash": membership, **aggregate},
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


def entry_latest_doc(identity: str, state: str = "WAIT", generated: str = "2026-12-09T09:05:00+00:00",
                     observer_state: str = "NO_PATTERN") -> dict:
    """The fields of an Entry LATEST publication that AUTO and the receipt bind."""
    return {"contract": "ENTRY_SIGNAL_LATEST_v1", "generated_at_utc": generated, "state": state,
            "observer_state": observer_state,
            "evidence_identity": {"contract": "ENTRY_SIGNAL_EVIDENCE_IDENTITY_v1", "sha256": identity},
            "authority": {"canonical_market_state": False, "portfolio_execution": False, "market_rule_change": False}}


def write_entry_latest(identity: str, state: str = "WAIT", **fields) -> bytes:
    ENTRY_LATEST.parent.mkdir(parents=True, exist_ok=True)
    ENTRY_LATEST.write_text(json.dumps(entry_latest_doc(identity, state, **fields), indent=2, sort_keys=True) + "\n")
    return ENTRY_LATEST.read_bytes()


def entry_run(identity: str, state: str = "WAIT") -> dict:
    """What Entry's main() returns for the observation it just published (or found already published)."""
    return {"status": "PUBLISHED", "evidence_identity_sha256": identity, "state": state}


def test_auto_failure_is_fail_soft_with_readable_failure_receipt(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.chdir(tmp_path)  # not a Git checkout: the real assembler fails
    entry_bytes = write_entry_latest("e" * 64)
    load_wrapper()._materialize_auto_market_state(entry_run("e" * 64))  # must not raise: Entry is never suppressed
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
    wrapper._materialize_auto_market_state(entry_run("1" * 64))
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
    wrapper._materialize_auto_market_state(entry_run("1" * 64))
    assert auto_outcome(capsys.readouterr().out)["publication_status"] == "SAME_EVIDENCE_NOOP"
    assert (AUTO_HOME / "MATERIALIZATION_RECEIPT.json").read_bytes() == stable
    assert len(packets()) == 1

    # A failed attempt is recorded against the Entry observation it failed for ...
    (repo.root / ".git").rename(repo.root / ".git-hidden")
    write_entry_latest("2" * 64)
    wrapper._materialize_auto_market_state(entry_run("2" * 64))
    failed = receipt()
    assert failed["outcome"] == "FAILED"
    assert failed["entry_evidence_identity_sha256"] == "2" * 64
    assert failed["auto_latest_packet_sha256"] == pointer["packet_sha256"]  # last good packet, not current
    # ... and the next successful attempt replaces it.
    (repo.root / ".git-hidden").rename(repo.root / ".git")
    wrapper._materialize_auto_market_state(entry_run("2" * 64))
    recovered = receipt()
    assert recovered["outcome"] == "SUCCESS"
    assert recovered["entry_evidence_identity_sha256"] == "2" * 64
    assert recovered["failure"] is None


# --- F1: AUTO binds the Entry reference this run produced, not the committed HEAD -------------
#
# The workflow runs `python scripts/entry_signal/entry_signal_ledger.py`: Entry writes its new
# LATEST into the working tree, then AUTO assembles from the committed snapshot (HEAD), and only
# afterwards does the workflow commit. These tests run that exact step in-process (runpy) on a
# real Git repository whose sources are stamped against the real clock: real Entry, real AUTO.

PRIOR_ENTRY_ID = "a" * 64
RECEIPT_PATH = AUTO_HOME / "MATERIALIZATION_RECEIPT.json"


@pytest.fixture
def live_repo(tmp_path, monkeypatch):
    """Committed: sources plus the previous Entry publication (WAIT / NO_PATTERN / PRIOR_ENTRY_ID)."""
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    root = tmp_path / "archive"
    root.mkdir()
    value = Repo(root)
    end = (datetime.now(UTC) - timedelta(minutes=10)).replace(minute=0, second=0, microsecond=0)
    # ETHBTC > 0.03, breadth >= 50% and ETH beating BTC: Entry observes the legacy pattern.
    value.hourly(end, closes=(100000.0, 3120.0, 0.0312))
    value.breadth(end - timedelta(minutes=30), btc_return_24h_pct=1.0, eth_return_24h_pct=2.5)
    value.write(ENTRY_LATEST.as_posix(), entry_latest_doc(PRIOR_ENTRY_ID, "WAIT", stamp(end - timedelta(hours=5))))
    value.write(ENTRY_STATE.as_posix(), {"contract": "ENTRY_SIGNAL_STATE_v1", "state": "WAIT",
                                         "evidence_identity_sha256": PRIOR_ENTRY_ID})
    value.commit("sources and the previous Entry publication")
    monkeypatch.chdir(root)
    return value


def entry_core():
    load_wrapper()  # puts scripts/ on sys.path exactly as the workflow step does
    return sys.modules["entry_signal.entry_signal_ledger_core"]


def run_ledger_workflow_step() -> None:
    """The workflow's `python scripts/entry_signal/entry_signal_ledger.py`, in-process."""
    runpy.run_path(str(WRAPPER_PATH), run_name="__main__")


def workflow_commit(repo: Repo) -> list[str]:
    """The workflow's commit step: stage 04_MARKET_LEARNING/entry_signals; commit only when something is staged."""
    repo.git("add", "04_MARKET_LEARNING/entry_signals")
    staged = repo.git("diff", "--cached", "--name-only").split()
    if staged:
        repo.git("commit", "--quiet", "-m", "learning: entry signal ledger")
    return staged


def json_lines(stdout: str) -> list[dict]:
    return [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]


@pytest.mark.parametrize("promotion_permits_active", [False, True], ids=["wait-new-observer-state", "wait-to-active"])
def test_entry_then_auto_binds_the_new_worktree_entry_not_the_committed_head(live_repo, monkeypatch,
                                                                              promotion_permits_active):
    if promotion_permits_active:  # the exact review scenario: committed WAIT, working tree ACTIVE
        monkeypatch.setitem(entry_core().GRADUATED_DEPLOYMENT_PROMOTION, "permits_active_state", True)
    run_ledger_workflow_step()

    committed = json.loads(live_repo.git("show", f"HEAD:{ENTRY_LATEST.as_posix()}"))
    produced = json.loads(ENTRY_LATEST.read_text())
    # A real HEAD -> working-tree transition: the new Entry observation is not committed yet.
    assert (committed["state"], committed["evidence_identity"]["sha256"]) == ("WAIT", PRIOR_ENTRY_ID)
    assert produced["evidence_identity"]["sha256"] != PRIOR_ENTRY_ID
    assert produced["state"] == ("GRADUATED_ALTCOIN_TOPUP_ACTIVE" if promotion_permits_active else "WAIT")

    value, packet = receipt(), assert_chain_verifies()
    ref = packet["normalized_state"]["entry_signal_reference"]
    assert ref["generated_at_utc"] == produced["generated_at_utc"], "AUTO bound the committed Entry, not this run's"
    assert (ref["state"], ref["observer_state"]) == (produced["state"], produced["observer_state"])
    assert ref["evidence_identity_sha256"] == produced["evidence_identity"]["sha256"]
    assert packet["source_health"]["entry_signal_reference"]["binding"] == "EXPLICIT_ENTRY_RUN_OUTPUT"
    # Receipt and packet agree on the Entry reference, its identity and the AUTO publication.
    assert value["outcome"] == "SUCCESS" and value["readback_verified"] is True
    assert value["entry_evidence_identity_sha256"] == ref["evidence_identity_sha256"]
    assert value["entry_state"] == ref["state"]
    assert value["auto_evidence_identity_sha256"] == packet["evidence_identity"]["sha256"]
    assert value["auto_latest_packet_sha256"] == packet["packet_sha256"]


def test_immediate_replay_after_the_workflow_commit_is_a_noop_with_the_same_identities(live_repo, capsys):
    run_ledger_workflow_step()
    assert workflow_commit(live_repo)  # the first run publishes Entry, AUTO and the receipt
    first, first_bytes = receipt(), RECEIPT_PATH.read_bytes()
    capsys.readouterr()

    run_ledger_workflow_step()  # watchdog / stuck-run-guard replay: market inputs unchanged, new Entry now at HEAD
    lines = json_lines(capsys.readouterr().out)
    assert next(x["entry_signal_ledger"] for x in lines if "entry_signal_ledger" in x)["status"] == "SAME_EVIDENCE_NOOP"
    assert next(x["auto_market_state"] for x in lines if "auto_market_state" in x)["publication_status"] == \
        "SAME_EVIDENCE_NOOP"
    assert workflow_commit(live_repo) == []  # nothing staged: no new observation, no receipt rewrite
    assert len(packets()) == 1
    assert RECEIPT_PATH.read_bytes() == first_bytes
    assert receipt()["auto_evidence_identity_sha256"] == first["auto_evidence_identity_sha256"]


def test_timestamp_only_entry_variation_keeps_the_auto_identity(live_repo, capsys):
    run_ledger_workflow_step()
    workflow_commit(live_repo)
    stable = RECEIPT_PATH.read_bytes()
    produced = json.loads(ENTRY_LATEST.read_text())
    # The same Entry observation re-materialized later (a retried publish): only its clock differs
    # (AUTO's own generation clock is the real one and moves on as well).
    later = (datetime.fromisoformat(produced["generated_at_utc"]) + timedelta(minutes=37)).isoformat()
    ENTRY_LATEST.write_text(json.dumps({**produced, "generated_at_utc": later}, indent=2, sort_keys=True) + "\n")
    capsys.readouterr()
    run_ledger_workflow_step()
    assert auto_outcome(capsys.readouterr().out)["publication_status"] == "SAME_EVIDENCE_NOOP"
    assert len(packets()) == 1
    assert RECEIPT_PATH.read_bytes() == stable

    # Positive control: market inputs and the Entry state unchanged, only the Entry identity differs.
    other = {**produced, "evidence_identity": {**produced["evidence_identity"], "sha256": "f" * 64}}
    ENTRY_LATEST.write_text(json.dumps(other, indent=2, sort_keys=True) + "\n")
    load_wrapper()._materialize_auto_market_state(entry_run("f" * 64, produced["state"]))
    assert auto_outcome(capsys.readouterr().out)["publication_status"] == "PUBLISHED"
    assert receipt()["auto_evidence_identity_sha256"] != json.loads(stable)["auto_evidence_identity_sha256"]
    assert assert_chain_verifies()["normalized_state"]["entry_signal_reference"]["evidence_identity_sha256"] == "f" * 64


@pytest.mark.parametrize("entry_result, reason", [
    (entry_run("2" * 64), "ENTRY_REFERENCE_IDENTITY_MISMATCH"),
    (entry_run("1" * 64, "GRADUATED_ALTCOIN_TOPUP_ACTIVE"), "ENTRY_REFERENCE_STATE_MISMATCH"),
    (None, "ENTRY_REFERENCE_MISSING"),
], ids=["identity", "state", "missing"])
def test_unbound_or_disagreeing_entry_reference_fails_closed_before_auto_writes(repo, capsys, entry_result, reason):
    write_entry_latest("1" * 64, "WAIT")  # the working-tree Entry LATEST
    load_wrapper()._materialize_auto_market_state(entry_result)  # fail-soft: never raises (#719)
    assert "DEGRADED_OPTIONAL_ASSEMBLER_FAILURE" in capsys.readouterr().err
    value = receipt()
    assert value["outcome"] == "FAILED" and value["readback_verified"] is False
    assert value["failure"]["reason"] == reason
    assert packets() == [] and not (AUTO_HOME / "LATEST.json").exists()


@pytest.mark.parametrize("binding, reason", [
    ({"entry_latest": entry_latest_doc("1" * 64), "entry_evidence_identity_sha256": "2" * 64},
     "AUTO_ENTRY_REFERENCE_IDENTITY_MISMATCH"),
    ({"entry_latest": entry_latest_doc("1" * 64)}, "AUTO_ENTRY_REFERENCE_BINDING_INCOMPLETE"),
    ({"entry_evidence_identity_sha256": "1" * 64}, "AUTO_ENTRY_REFERENCE_BINDING_INCOMPLETE"),
], ids=["identity-mismatch", "identity-missing", "reference-missing"])
def test_auto_refuses_an_incomplete_or_mismatched_entry_binding_before_any_write(repo, binding, reason):
    with pytest.raises(ams.EntryReferenceBindingError) as raised:
        ams.assemble_and_write(repo_root=repo.root, output_root=AUTO_HOME, now_utc=HOUR_END + timedelta(minutes=5),
                               **binding)
    assert raised.value.reason == reason
    assert packets() == []


def test_receipt_that_disagrees_with_the_published_packet_is_rejected(repo):
    wrapper = load_wrapper()
    write_entry_latest("1" * 64)
    wrapper._materialize_auto_market_state(entry_run("1" * 64))
    value = receipt()
    assert value["outcome"] == "SUCCESS"
    assert wrapper._receipt_packet_disagreement(value) is None
    for key, other in (("entry_evidence_identity_sha256", "2" * 64), ("entry_state", "GRADUATED_ALTCOIN_TOPUP_ACTIVE"),
                       ("auto_evidence_identity_sha256", "3" * 64), ("auto_latest_packet_sha256", "4" * 64)):
        reason = wrapper._receipt_packet_disagreement({**value, key: other})
        assert reason and reason.startswith("RECEIPT_PACKET_"), key


def test_same_evidence_noop_needs_a_packet_whose_content_recomputes_to_the_identity(repo):
    wrapper = load_wrapper()
    write_entry_latest("1" * 64)
    wrapper._materialize_auto_market_state(entry_run("1" * 64))
    pointer = json.loads(pointer_bytes())
    path = Path(pointer["packet_path"])
    packet = json.loads(path.read_text())
    # A digest-valid publication whose content no longer matches its recorded identity.
    packet["normalized_state"]["entry_signal_reference"]["evidence_identity_sha256"] = "9" * 64
    packet["packet_sha256"] = ams.h(ams.canon({k: v for k, v in packet.items() if k != "packet_sha256"}))
    path.write_bytes(ams.canon(packet))
    (AUTO_HOME / "LATEST.json").write_bytes(ams.canon({**pointer, "packet_sha256": packet["packet_sha256"]}))
    wrapper._materialize_auto_market_state(entry_run("1" * 64))
    value = receipt()
    assert value["outcome"] == "SUCCESS", value["failure"]
    republished = assert_chain_verifies()
    assert republished["packet_sha256"] != packet["packet_sha256"]
    assert republished["normalized_state"]["entry_signal_reference"]["evidence_identity_sha256"] == "1" * 64
    assert value["entry_evidence_identity_sha256"] == "1" * 64


@pytest.mark.parametrize("failure", ["replace-error", "readback-mismatch"])
def test_failed_auto_receipt_cannot_report_success_and_retry_does_not_duplicate(repo, monkeypatch, capsys, failure):
    wrapper = load_wrapper()
    write_entry_latest("1" * 64)
    real_replace = os.replace

    def receipt_boundary(source, target):
        if Path(target) != RECEIPT_PATH:
            return real_replace(source, target)
        if failure == "replace-error":
            raise OSError("receipt replace unavailable")
        real_replace(source, target)
        RECEIPT_PATH.write_text("{}\n")  # publication did not survive exact readback

    entry_bytes = ENTRY_LATEST.read_bytes()
    with monkeypatch.context() as boundary:
        boundary.setattr(wrapper.os, "replace", receipt_boundary)
        failed = wrapper._materialize_auto_market_state(entry_run("1" * 64))
    logs = capsys.readouterr()
    assert not any(row["auto_market_state"]["outcome"] == "SUCCESS"
                   for row in json_lines(logs.out) if "auto_market_state" in row)
    assert failed["outcome"] == "FAILED"
    assert failed["status"] == "RECEIPT_WRITE_FAILED"
    receipt_error = next(row["auto_market_state_receipt"] for row in json_lines(logs.err)
                         if "auto_market_state_receipt" in row)
    assert receipt_error["outcome"] == "FAILED"
    assert receipt_error["intended_outcome"] == "SUCCESS"
    assert failed["readback_verified"] is False
    assert failed["entry_signal_owner_suppressed"] is False
    assert ENTRY_LATEST.read_bytes() == entry_bytes
    assert len(packets()) == 1
    assert assert_chain_verifies()["packet_sha256"]
    assert not RECEIPT_PATH.exists() or receipt().get("outcome") != "SUCCESS"

    retried = wrapper._materialize_auto_market_state(entry_run("1" * 64))
    assert retried["outcome"] == "SUCCESS"
    assert retried["publication_status"] == "SAME_EVIDENCE_NOOP"
    assert receipt()["readback_verified"] is True
    assert receipt()["auto_latest_packet_sha256"] == assert_chain_verifies()["packet_sha256"]
    assert len(packets()) == 1
