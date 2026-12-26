import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from scripts.intraday_execution.validate_direction_confidence import (
    BENCHMARK,
    CONFIG,
    OUTCOMES,
    PREDICTIONS,
    REGISTRY,
    TEST_ID,
    ValidationError,
    validate_repository as _validate_repository,
)
from scripts.intraday_execution import shadow_direction_confidence as owner
from scripts.intraday_execution.validate_direction_confidence import registry_binding_hash


def validate_repository(root, **kwargs):
    # Explicit synthetic clock; the production CLI always uses actual UTC time.
    return _validate_repository(root, now=kwargs.pop("now", datetime(2026, 9, 1, tzinfo=timezone.utc)), **kwargs)


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def base_config() -> dict:
    return {
        "contract": "INTRADAY_EXECUTION_RESEARCH_CONFIG_v1",
        "shadow_direction_confidence": {
            "status": "SHADOW_ONLY_PROSPECTIVE",
            "registered_test_id": TEST_ID,
            "active_test_registry_path": str(REGISTRY),
            "validator_path": "scripts/intraday_execution/validate_direction_confidence.py",
            "scorer_path": "scripts/intraday_execution/shadow_direction_confidence.py",
            "benchmark": BENCHMARK,
            "forward_eligibility_rule": "POST_REGISTRATION_CANONICAL_MAIN_ONLY",
            "pre_registration_rows": "INELIGIBLE_QA_OR_INITIALIZATION_ONLY",
            "direction_horizons_hours": [1, 4, 24],
            "source_owner_required_cadence_hours": 1,
            "source_owner_required_semantics": "COMPLETED_UTC_1H_CANDLES",
            "minimum_direction_families": 4,
            "minimum_vote_margin": 2,
            "max_prediction_issue_lag_minutes": 90,
            "minimum_remaining_fraction_of_horizon": 0.5,
            "max_outcome_evidence_lag_hours": 1.5,
            "minimum_independent_calibration_samples": 20,
            "strong_calibration_samples": 50,
            "high_assurance_minimum_independent_samples": 300,
            "high_assurance_wilson_floor": 0.97,
            "probability_rule": "NO_NUMERIC_PROBABILITY_BEFORE_MINIMUM_INDEPENDENT_SAMPLE",
            "forecast_horizon_semantics": "CLOSED_1H_CANDLE_CLOSE_OBSERVATION_TO_EXACT_HORIZON_DUE",
            "outcome_evidence_rule": "EXACT_DUE_CLOSED_1H_OWNER_CANDLE_ONLY_NO_LATER_PRICE_SUBSTITUTION",
            "automatic_signal_reweighting": False,
            "microcap_direction": "NO_EDGE_UNTIL_ELIGIBLE_OWNER_EXISTS",
        },
        "authority": {
            "research_only": True,
            "portfolio_execution": False,
            "canonical_market_state": False,
            "automatic_rule_changes": False,
        },
    }


def registry_text() -> str:
    return f"""
## T12 - Intraday Direction Confidence Calibration
```yaml
test_id: {TEST_ID}
status: ACTIVE_REGISTRATION_REPAIR_WARMUP
start: FIRST_CANONICAL_MAIN_RUN_AFTER_REGISTRATION_MERGE_AND_VALIDATOR_PASS
prior_rows_status: PRE_REGISTRATION_QA_OR_INITIALIZATION_NOT_FORWARD_EVIDENCE
benchmark: {BENCHMARK}
validator_path: scripts/intraday_execution/validate_direction_confidence.py
scorer_path: scripts/intraday_execution/shadow_direction_confidence.py
authority: SHADOW_ONLY_RESEARCH_NON_CANONICAL
```
"""


def setup_root(tmp_path: Path) -> Path:
    registry = tmp_path / REGISTRY
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text(registry_text(), encoding="utf-8")
    write_json(tmp_path / CONFIG, base_config())
    return tmp_path


def prediction(direction: str = "UP", probability=None) -> dict:
    target = {
        "direction": direction,
        "start_value": 100.0,
        "evidence_agreement_pct": 66.67,
        "calibration_key": "4_of_6",
        "votes": [],
        "frozen_calibrated_probability_pct": probability,
        "confidence_status_at_issue": "WARMUP" if probability is None else "CALIBRATED",
    }
    return {
        "contract": "INTRADAY_DIRECTION_PREDICTION_v1",
        "issued_at_utc": "2026-08-31T10:10:00Z",
        "source_candle_open_utc": "2026-08-31T09:00:00Z",
        "source_price_observation_utc": "2026-08-31T10:00:00Z",
        "source_observation_semantics": "CLOSED_1H_CANDLE_CLOSE_OBSERVABLE_TIME",
        "source_lag_minutes": 10.0,
        "hourly_sequence_run_id": "fixture",
        "horizons": {
            "1H": {
                "horizon_hours": 1,
                "status": "ELIGIBLE",
                "source_cutoff_utc": "2026-08-31T10:00:00Z",
                "due_at_utc": "2026-08-31T11:00:00Z",
                "remaining_forward_hours_at_issue": 0.833333,
                "minimum_remaining_forward_hours": 0.5,
                "targets": {"BTC": dict(target), "ETH": dict(target)},
            }
        },
        "authority": {
            "shadow_only": True,
            "candidate_is_portfolio_action": False,
            "canonical_market_state": False,
            "automatic_rule_changes": False,
        },
    }


def outcome(evidence_time: str = "2026-08-31T11:00:00Z") -> dict:
    return {
        "contract": "INTRADAY_DIRECTION_OUTCOME_v1",
        "issued_at_utc": "2026-08-31T10:10:00Z",
        "source_price_observation_utc": "2026-08-31T10:00:00Z",
        "source_candle_open_utc": "2026-08-31T09:00:00Z",
        "due_at_utc": "2026-08-31T11:00:00Z",
        "measured_at_utc": "2026-08-31T11:15:00Z",
        "target": "BTC",
        "horizon_hours": 1,
        "predicted_direction": "UP",
        "calibration_key": "4_of_6",
        "calibration_group": "BTC:1H:UP:4_of_6",
        "votes": [],
        "frozen_calibrated_probability_pct": None,
        "status": "MATURED",
        "result": "HIT",
        "start_value": 100.0,
        "end_value": 101.0,
        "return_pct": 1.0,
        "actual_direction": "UP",
        "evidence_observation_utc": evidence_time,
        "evidence_candle_open_utc": "2026-08-31T10:00:00Z",
        "evidence_source_path": "03_DAILY_CAPTURE_LOGS/hourly/fixture.csv",
        "evidence_semantics": "EXACT_DUE_CLOSED_1H_OWNER_CANDLE",
        "evidence_horizon_error_hours": 0.0,
        "adjudication_delay_hours": 0.25,
        "brier_score": None,
        "miss_analysis": {"families_aligned_with_actual": [], "families_opposed_to_actual": []},
        "authority": {
            "shadow_only": True,
            "automatic_rule_changes": False,
            "portfolio_execution": False,
        },
    }


def test_registered_empty_repository_passes(tmp_path):
    root = setup_root(tmp_path)
    receipt = validate_repository(root)
    assert receipt["status"] == "PASS"
    assert receipt["registered_test_id"] == TEST_ID
    assert receipt["prediction_rows_validated"] == 0
    assert receipt["outcome_rows_validated"] == 0


def test_missing_registration_fails_closed(tmp_path):
    root = setup_root(tmp_path)
    (root / REGISTRY).write_text("# Active Test Registry\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="ACTIVE_TEST_REGISTRY_BINDING_MISSING"):
        validate_repository(root)


def test_candle_open_used_as_observation_is_rejected(tmp_path):
    root = setup_root(tmp_path)
    row = prediction()
    row["source_price_observation_utc"] = row["source_candle_open_utc"]
    row["horizons"]["1H"]["source_cutoff_utc"] = row["source_candle_open_utc"]
    row["horizons"]["1H"]["due_at_utc"] = "2026-08-31T10:00:00Z"
    write_json(root / PREDICTIONS / "2026/08/31/pred.json", row)
    with pytest.raises(ValidationError, match="PREDICTION_CANDLE_CLOSE_ANCHOR_INVALID"):
        validate_repository(root)


def test_no_edge_numeric_probability_is_rejected(tmp_path):
    root = setup_root(tmp_path)
    row = prediction(direction="NO_EDGE", probability=88.0)
    write_json(root / PREDICTIONS / "2026/08/31/pred.json", row)
    with pytest.raises(ValidationError, match="NO_EDGE_NUMERIC_PROBABILITY_FORBIDDEN"):
        validate_repository(root)


def test_later_price_cannot_substitute_for_exact_due_outcome(tmp_path):
    root = setup_root(tmp_path)
    write_json(root / OUTCOMES / "2026/08/31/outcome.json", outcome("2026-08-31T12:00:00Z"))
    with pytest.raises(ValidationError, match="OUTCOME_EVIDENCE_NOT_EXACT_DUE"):
        validate_repository(root)


def test_probability_before_minimum_calibration_sample_is_rejected(tmp_path):
    root = setup_root(tmp_path)
    write_json(
        root / "04_MARKET_LEARNING/intraday_execution/DIRECTION_CALIBRATION.json",
        {
            "contract": "INTRADAY_DIRECTION_CALIBRATION_v1",
            "generated_at_utc": "2026-08-31T10:15:00Z",
            "scored_outcome_count": 19,
            "groups": {
                "BTC:1H:UP:4_of_6": {
                    "independent_count": 19,
                    "display_probability": 0.8,
                    "maturity": "EARLY_CALIBRATION",
                    "wilson_lower_95": 0.6,
                }
            },
            "family_reliability": {},
            "governance": {
                "shadow_only": True,
                "automatic_signal_reweighting": False,
                "canonical_market_state": False,
                "portfolio_execution": False,
            },
        },
    )
    with pytest.raises(ValidationError, match="CALIBRATION_PREMATURE_PROBABILITY"):
        validate_repository(root)


def test_censored_missing_exact_due_requires_substitution_guard(tmp_path):
    root = setup_root(tmp_path)
    row = outcome()
    row = {
        key: value
        for key, value in row.items()
        if key
        not in {
            "result",
            "start_value",
            "end_value",
            "return_pct",
            "actual_direction",
            "evidence_observation_utc",
            "evidence_candle_open_utc",
            "evidence_source_path",
            "evidence_semantics",
            "evidence_horizon_error_hours",
            "adjudication_delay_hours",
            "brier_score",
            "miss_analysis",
        }
    }
    row["status"] = "CENSORED"
    row["reason"] = "EXACT_DUE_OWNER_CANDLE_MISSING_AFTER_GRACE"
    row["substitute_later_price_forbidden"] = False
    write_json(root / OUTCOMES / "2026/08/31/outcome.json", row)
    with pytest.raises(ValidationError, match="OUTCOME_LATER_PRICE_GUARD_MISSING"):
        validate_repository(root)


def complete_ledger_fixture(tmp_path, *, with_outcome=True, due_published_at="2026-08-31T11:05:00Z", due_value=101.0):
    root = setup_root(tmp_path)
    source = root / "03_DAILY_CAPTURE_LOGS/hourly/2026/08/2026-08-31.csv"
    source.parent.mkdir(parents=True, exist_ok=True)
    start_csv = "timestamp_utc,btc_close,eth_close,spot_status\n2026-08-31T09:00:00Z,100,100,PASS\n"
    source.write_text(start_csv)
    start_commit = _commit_fixture_source(root, "2026-08-31T10:05:00Z")
    context = {"repository": owner.REPOSITORY, "ref": "refs/heads/main", "event": "schedule", "run_id": "12345", "run_attempt": "1", "commit_sha": start_commit}
    registration = {
        "contract": "INTRADAY_DIRECTION_REGISTRATION_v1",
        "registered_test_id": TEST_ID,
        "registered_at_utc": "2026-08-31T10:05:00Z",
        "production_context": context,
        "registry_binding_sha256": registry_binding_hash(root),
        "configuration_sha256": owner.content_hash(base_config()["shadow_direction_confidence"]),
        "forward_eligibility": "POST_REGISTRATION_CANONICAL_MAIN_ONLY",
        "prior_rows_adopted": 0,
    }
    registration["receipt_sha256"] = owner.content_hash(registration)
    write_json(root / owner.REGISTRATION, registration)
    pred_path = root / PREDICTIONS / "2026/08/31/pred.json"
    pred = prediction()
    pred.update(registered_test_id=TEST_ID, registration_receipt_sha256=registration["receipt_sha256"], production_context=context)
    write_json(pred_path, pred)
    source.write_text(start_csv + f"2026-08-31T10:00:00Z,{due_value},{due_value},PASS\n")
    due_commit = _commit_fixture_source(root, due_published_at)
    outcome_path = root / OUTCOMES / "2026/08/31/outcome.json"
    row = outcome()
    evidence = owner._exact_hourly_close(datetime(2026, 8, 31, 11, tzinfo=timezone.utc), "BTC", root=root)
    row.update(registered_test_id=TEST_ID, registration_receipt_sha256=registration["receipt_sha256"], production_context={**context, "commit_sha": due_commit}, prediction_path=pred_path.relative_to(root).as_posix(), prediction_sha256=owner.file_hash(pred_path), evidence_source_path=evidence["source_path"], evidence_source_binding_sha256=evidence["source_binding_sha256"], evidence_source_commit_sha=due_commit, evidence_source_snapshot_utc=due_published_at, evidence_deadline_utc="2026-08-31T12:30:00Z")
    row.update(end_value=due_value, return_pct=round((due_value/100.0-1)*100, 8), actual_direction="UP" if due_value>100 else "DOWN", result="HIT" if due_value>100 else "MISS")
    if with_outcome:
        write_json(outcome_path, row)
    return root, pred_path, outcome_path, row


def test_complete_prediction_outcome_source_chain_passes(tmp_path):
    root, _, _, _ = complete_ledger_fixture(tmp_path)
    receipt = validate_repository(root)
    assert receipt["prediction_rows_validated"] == 1
    assert receipt["outcome_rows_validated"] == 1
    assert receipt["promotion_status"] == "NOT_PROMOTED_SHADOW_ONLY"


@pytest.mark.parametrize("revision", ["99,99,PASS", "100,100,FAIL"])
def test_later_source_revision_preserves_frozen_prediction_and_outcome(tmp_path, revision):
    root, pred_path, outcome_path, _ = complete_ledger_fixture(tmp_path)
    frozen = (pred_path.read_bytes(), outcome_path.read_bytes())
    source = root / owner._hourly_source_path(datetime(2026, 8, 31, 10, tzinfo=timezone.utc))
    source.write_text(source.read_text().replace("100,100,PASS", revision))
    _commit_fixture_source(root, "2026-08-31T12:05:00Z")
    receipt = validate_repository(root)
    assert receipt["prediction_rows_validated"] == 1
    assert receipt["outcome_rows_validated"] == 1
    assert (pred_path.read_bytes(), outcome_path.read_bytes()) == frozen


def test_frozen_start_cannot_be_changed_to_match_later_revision(tmp_path):
    root, pred_path, _, _ = complete_ledger_fixture(tmp_path, with_outcome=False)
    source = root / owner._hourly_source_path(datetime(2026, 8, 31, 10, tzinfo=timezone.utc))
    source.write_text(source.read_text().replace("100,100,PASS", "99,99,PASS"))
    _commit_fixture_source(root, "2026-08-31T12:05:00Z")
    pred = json.loads(pred_path.read_text())
    pred["horizons"]["1H"]["targets"]["BTC"]["start_value"] = 99.0
    write_json(pred_path, pred)
    with pytest.raises(ValidationError, match="PREDICTION_SOURCE_PRICE_UNVERIFIED"):
        validate_repository(root)


@pytest.mark.parametrize("merged", [False, True])
def test_qa_commit_is_not_a_canonical_main_source_even_after_merge(tmp_path, merged):
    import os, subprocess
    root, _, _, _ = complete_ledger_fixture(tmp_path)
    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args], cwd=root,
                                       env={**os.environ, "GIT_AUTHOR_DATE": "2026-08-31T12:05:00Z", "GIT_COMMITTER_DATE": "2026-08-31T12:05:00Z"}, text=True, stderr=subprocess.DEVNULL).strip()
    git("checkout", "-b", "qa-only")
    git("commit", "--allow-empty", "-m", "synthetic QA source, never main publication")
    qa_commit = git("rev-parse", "HEAD")
    if merged:
        git("checkout", "main")
        git("merge", "--no-ff", "qa-only", "-m", "synthetic merge into main")
        assert subprocess.run(["git", "merge-base", "--is-ancestor", qa_commit, "main"], cwd=root).returncode == 0
    with pytest.raises(RuntimeError, match="SOURCE_COMMIT_NOT_ON_CANONICAL_MAIN"):
        owner.exact_hourly_close_at_commit(root, qa_commit, datetime(2026, 8, 31, 11, tzinfo=timezone.utc), "BTC")


MAIN_SHA = "a" * 40
SOURCE_SHA = "b" * 40


def fake_git(fail_phase=None, exc=None):
    """Every git call of require_canonical_main_commit answered offline: a shallow checkout whose remote main has
    SOURCE_SHA on its first-parent history. `fail_phase` raises `exc` instead of answering."""
    import subprocess
    calls = []

    def run(cmd, **kwargs):
        phase = cmd[1]
        calls.append(phase)
        if phase == fail_phase:
            raise exc
        out = {"ls-remote": MAIN_SHA + "\trefs/heads/main\n", "rev-parse": "true\n",
               "rev-list": MAIN_SHA + "\n" + SOURCE_SHA + "\n"}.get(phase, "")
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="remote: https://token@example.invalid secret")
    return run, calls


@pytest.mark.parametrize("phase", ["ls-remote", "rev-parse", "cat-file", "fetch", "rev-list"])
@pytest.mark.parametrize("kind", ["TimeoutExpired", "FileNotFoundError"])
def test_canonical_main_git_failure_names_only_its_phase_and_kind(tmp_path, monkeypatch, capsys, phase, kind):
    import subprocess
    exc = subprocess.TimeoutExpired(["git", phase, "https://token@example.invalid"], 60) if kind == "TimeoutExpired" \
        else FileNotFoundError(2, "No such file", "/secret/path/git")
    run, calls = fake_git(phase, exc)
    monkeypatch.setattr(owner.subprocess, "run", run)
    monkeypatch.setattr(owner, "_CANONICAL_MAIN_CACHE", {})
    with pytest.raises(RuntimeError, match="^CANONICAL_MAIN_AUTHORITY_UNAVAILABLE$"):
        owner.require_canonical_main_commit(tmp_path, SOURCE_SHA)
    assert calls[-1] == phase
    err = capsys.readouterr().err
    assert err == f"CANONICAL_MAIN_GIT_FAILURE phase={phase} kind={kind}\n"   # nothing else: no stderr, URL or path


def test_canonical_main_success_and_membership_print_nothing(tmp_path, monkeypatch, capsys):
    run, calls = fake_git()
    monkeypatch.setattr(owner.subprocess, "run", run)
    monkeypatch.setattr(owner, "_CANONICAL_MAIN_CACHE", {})
    assert owner.require_canonical_main_commit(tmp_path, SOURCE_SHA) == MAIN_SHA
    assert calls == ["ls-remote", "rev-parse", "cat-file", "fetch", "rev-list"]
    monkeypatch.setattr(owner, "_CANONICAL_MAIN_CACHE", {})
    with pytest.raises(RuntimeError, match="SOURCE_COMMIT_NOT_ON_CANONICAL_MAIN"):
        owner.require_canonical_main_commit(tmp_path, "c" * 40)
    assert capsys.readouterr().err == ""


MEASURED_FULL_HISTORY_FETCH_SECONDS = 81   # depth-1 checkout -> --unshallow of main, 24,996 commits / 569 MB, 2026-12-09


def slow_history_fetch(fetch_seconds):
    """Offline git where the history fetch needs `fetch_seconds` and every other call is instant: a call whose
    timeout is shorter than its duration raises TimeoutExpired, exactly as subprocess.run would."""
    import subprocess
    run, calls = fake_git()
    timeouts = {}

    def timed(cmd, **kwargs):
        timeouts.setdefault(cmd[1], kwargs.get("timeout"))
        if cmd[1] == "fetch" and (kwargs.get("timeout") is None or kwargs["timeout"] < fetch_seconds):
            calls.append("fetch")
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))
        return run(cmd, **kwargs)
    return timed, calls, timeouts


def test_full_main_history_fetch_has_its_own_bound_and_other_git_calls_keep_60s(tmp_path, monkeypatch, capsys):
    run, calls, timeouts = slow_history_fetch(MEASURED_FULL_HISTORY_FETCH_SECONDS)
    monkeypatch.setattr(owner.subprocess, "run", run)
    monkeypatch.setattr(owner, "_CANONICAL_MAIN_CACHE", {})
    assert owner.require_canonical_main_commit(tmp_path, SOURCE_SHA) == MAIN_SHA
    assert calls == ["ls-remote", "rev-parse", "cat-file", "fetch", "rev-list"]   # same authority chain, still --unshallow
    assert {phase: t for phase, t in timeouts.items() if phase != "fetch"} == {
        "ls-remote": 60, "rev-parse": 60, "cat-file": 60, "rev-list": 60}
    assert 60 < timeouts["fetch"] <= 240   # bounded: checkout + tests + fetch + ~4 min validation fit the 10 min job
    assert capsys.readouterr().err == ""


def test_history_fetch_beyond_its_bound_still_fails_closed_with_phase_receipt(tmp_path, monkeypatch, capsys):
    run, calls, timeouts = slow_history_fetch(241)
    monkeypatch.setattr(owner.subprocess, "run", run)
    monkeypatch.setattr(owner, "_CANONICAL_MAIN_CACHE", {})
    with pytest.raises(RuntimeError, match="^CANONICAL_MAIN_AUTHORITY_UNAVAILABLE$"):
        owner.require_canonical_main_commit(tmp_path, SOURCE_SHA)
    assert calls[-1] == "fetch" and "rev-list" not in calls      # no membership answer without the history
    assert capsys.readouterr().err == "CANONICAL_MAIN_GIT_FAILURE phase=fetch kind=TimeoutExpired\n"


def test_registration_must_have_its_config_and_binding_on_main(tmp_path):
    root, pred_path, _, _ = complete_ledger_fixture(tmp_path, with_outcome=False)
    (root / REGISTRY).write_text("# No T12 registration on this source commit\n")
    unregistered = _commit_fixture_source(root, "2026-08-31T12:05:00Z")
    (root / REGISTRY).write_text(registry_text())
    registration = json.loads((root / owner.REGISTRATION).read_text())
    registration["production_context"]["commit_sha"] = unregistered
    registration["registered_at_utc"] = "2026-08-31T12:05:00Z"
    registration["receipt_sha256"] = owner.content_hash({k: v for k, v in registration.items() if k != "receipt_sha256"})
    write_json(root / owner.REGISTRATION, registration)
    pred = json.loads(pred_path.read_text())
    pred["registration_receipt_sha256"] = registration["receipt_sha256"]
    write_json(pred_path, pred)
    with pytest.raises(ValidationError, match="REGISTRATION_MAIN_SNAPSHOT_UNVERIFIED"):
        validate_repository(root)


def test_registration_cannot_be_backdated_before_main_publication(tmp_path):
    root, _, _, _ = complete_ledger_fixture(tmp_path, with_outcome=False)
    registration = json.loads((root / owner.REGISTRATION).read_text())
    registration["registered_at_utc"] = "2026-08-31T10:00:00Z"
    registration["receipt_sha256"] = owner.content_hash({k: v for k, v in registration.items() if k != "receipt_sha256"})
    write_json(root / owner.REGISTRATION, registration)
    with pytest.raises(ValidationError, match="CANONICAL_SOURCE_PUBLISHED_AFTER_REGISTRATION"):
        validate_repository(root)


def test_pr_code_change_can_read_unchanged_canonical_rows(tmp_path, monkeypatch):
    import subprocess
    from scripts.intraday_execution.validate_direction_confidence import validate_pr_ledger_boundary
    root, _, _, _ = complete_ledger_fixture(tmp_path)
    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args], cwd=root, text=True, stderr=subprocess.DEVNULL).strip()
    git("add", owner.REGISTRATION.as_posix(), PREDICTIONS.as_posix(), OUTCOMES.as_posix())
    git("commit", "-m", "synthetic canonical owner rows")
    git("update-ref", "refs/heads/main", git("rev-parse", "HEAD"))
    (root / "code.txt").write_text("synthetic code-only change\n")
    git("add", "code.txt")
    git("commit", "-m", "synthetic code PR")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_WORKSPACE", str(root))
    validate_pr_ledger_boundary(root)


def test_pr_cannot_introduce_synthetic_rows_with_real_source_context(tmp_path, monkeypatch):
    import subprocess
    root, _, _, _ = complete_ledger_fixture(tmp_path)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_WORKSPACE", str(root))
    subprocess.run(["git", "add", owner.REGISTRATION.as_posix(), PREDICTIONS.as_posix(), OUTCOMES.as_posix()], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "synthetic QA rows on branch"], cwd=root, check=True, capture_output=True)
    with pytest.raises(ValidationError, match="BRANCH_FORWARD_LEDGER_MUTATION_FORBIDDEN"):
        validate_repository(root)


def _censored_fixture_row(row):
    keep = ("contract", "registered_test_id", "registration_receipt_sha256", "production_context",
            "prediction_path", "prediction_sha256", "issued_at_utc", "source_price_observation_utc",
            "source_candle_open_utc", "due_at_utc", "evidence_deadline_utc", "target", "horizon_hours", "predicted_direction",
            "start_value", "calibration_key", "calibration_group", "votes",
            "frozen_calibrated_probability_pct", "authority")
    return {**{key: row[key] for key in keep}, "status": "CENSORED",
            "reason": "EXACT_DUE_OWNER_CANDLE_MISSING_AFTER_GRACE",
            "measured_at_utc": "2026-08-31T13:00:00Z", "evidence_wait_hours": 2.0,
            "substitute_later_price_forbidden": True}


def _commit_fixture_source(root, stamp="2026-08-31T11:05:00Z"):
    import os, subprocess
    # A real, local Git source snapshot in this synthetic fixture, never a live receipt.
    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args], cwd=root, env={**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}, stderr=subprocess.DEVNULL, text=True).strip()
    git("init", "-b", "fixture")
    git("add", "03_DAILY_CAPTURE_LOGS/hourly", CONFIG.as_posix(), REGISTRY.as_posix())
    git("commit", "--allow-empty", "-m", "synthetic source snapshot")
    commit = git("rev-parse", "HEAD")
    git("update-ref", "refs/heads/main", commit)
    git("config", "remote.origin.url", root.as_uri())
    return commit


def test_arbitrary_censor_reason_cannot_remove_a_scored_outcome(tmp_path):
    root, _, path, row = complete_ledger_fixture(tmp_path)
    censored = _censored_fixture_row(row)
    censored["reason"] = "IGNORE_UNFAVORABLE_RESULT"
    write_json(path, censored)
    with pytest.raises(ValidationError, match="OUTCOME_CENSOR_REASON_INVALID"):
        validate_repository(root)


def test_miss_with_available_exact_source_cannot_be_censored(tmp_path):
    root, _, path, row = complete_ledger_fixture(tmp_path, due_value=99.0)
    assert validate_repository(root)["outcome_rows_validated"] == 1
    censored = _censored_fixture_row(row)
    write_json(path, censored)
    with pytest.raises(ValidationError, match="OUTCOME_CENSORED_DESPITE_EXACT_SOURCE"):
        validate_repository(root)


def _late_history(tmp_path, monkeypatch, mode):
    """Two real source editions. Observe or disturb only the deadline walk, never main admission."""
    import subprocess

    root, _, _, row = complete_ledger_fixture(tmp_path, due_published_at="2026-08-31T12:30:00Z")
    due = datetime(2026, 8, 31, 11, tzinfo=timezone.utc)
    original = row["production_context"]["commit_sha"]
    source = root / owner._hourly_source_path(due)
    source.write_text(source.read_text().replace("101.0,101.0,PASS", "222.0,222.0,PASS"))
    late = _commit_fixture_source(root, "2026-08-31T12:45:00Z")
    run = subprocess.run
    walks = []

    def observe(cmd, *args, **kwargs):
        if cmd[:4] != ["git", "rev-list", "--first-parent", "--timestamp"]:
            return run(cmd, *args, **kwargs)
        assert cmd[-1] == late
        opts = cmd[4:-1]
        assert opts in ([], ["--max-count=128"])
        walks.append("prefix" if opts else "full")
        if mode == "timeout" and opts:
            raise subprocess.TimeoutExpired(cmd, 60)
        result = run(cmd, *args, **kwargs)
        assert result.returncode == 0
        if opts:
            if mode in {"short", "full_error", "full_invalid"}:
                result.stdout = result.stdout.splitlines()[0] + "\n"
            elif mode == "empty":
                result.stdout = ""
            elif mode == "prefix_error":
                result.returncode = 1  # Even a useful partial result must be rejected.
            elif mode == "invalid_id":
                result.stdout = "0 HEAD\n"
            elif mode == "invalid_time":
                result.stdout = f"missing {original}\n"
            elif mode == "extra_field":
                result.stdout = f"0 {original} x\n"
        elif mode == "full_error":
            result.returncode = 1
        elif mode == "full_invalid":
            result.stdout = "0 HEAD\n"
        return result

    monkeypatch.setattr(owner.subprocess, "run", observe)
    return root, original, late, due, walks


@pytest.mark.parametrize("mode", ["native", "empty", "short"])
def test_deadline_history_reuses_neither_the_walk_nor_a_later_revision(tmp_path, monkeypatch, mode):
    root, original, late, due, walks = _late_history(tmp_path, monkeypatch, mode)
    deadline = due.replace(hour=12, minute=30)
    for target in ("BTC", "ETH"):
        found = owner.exact_hourly_close_at_commit(root, late, due, target, available_by=deadline)
        assert found["source_commit_sha"] == original
        assert found["close"] == 101.0
    assert walks == (["prefix"] if mode == "native" else ["prefix", "full"]) * 2
    assert not owner._can_cache_immutable_git_object(("rev-list", "--first-parent", "--timestamp", "--max-count=128", late))
    # A deadline before the due edition only sees the earlier, incomplete source.
    assert owner.exact_hourly_close_at_commit(root, late, due, "BTC", available_by=deadline.replace(minute=29)) is None
    n = len(walks)
    # No deadline search when the supplied head is already eligible.
    assert owner.exact_hourly_close_at_commit(root, late, due, "BTC", available_by=deadline.replace(minute=45))["close"] == 222.0
    assert len(walks) == n


@pytest.mark.parametrize("mode", ["prefix_error", "full_error", "invalid_id", "full_invalid", "invalid_time", "extra_field", "timeout"])
def test_deadline_history_errors_cannot_turn_into_censoring(tmp_path, monkeypatch, mode):
    root, _, late, due, walks = _late_history(tmp_path, monkeypatch, mode)
    code = "CENSOR_SOURCE_HISTORY_UNAVAILABLE" if mode == "timeout" else "OUTCOME_SOURCE_HISTORY_UNREADABLE"
    with pytest.raises(RuntimeError, match=code):
        owner.exact_hourly_close_at_commit(root, late, due, "BTC", available_by=due.replace(hour=12, minute=30))
    assert walks == (["prefix", "full"] if mode.startswith("full_") else ["prefix"])


def test_valid_censor_remains_bound_to_source_before_late_backfill(tmp_path):
    root, _, path, row = complete_ledger_fixture(tmp_path, due_published_at="2026-08-31T12:45:00Z")
    source = root / owner._hourly_source_path(datetime(2026, 8, 31, 11, tzinfo=timezone.utc))
    completed = source.read_text()
    source.write_text("\n".join(completed.splitlines()[:2]) + "\n")
    censored = _censored_fixture_row(row)
    write_json(path, censored)
    frozen = path.read_bytes()
    assert validate_repository(root)["outcome_rows_validated"] == 1
    source.write_text(completed)
    assert validate_repository(root)["outcome_rows_validated"] == 1
    assert path.read_bytes() == frozen


def test_censor_validation_cannot_treat_unreadable_history_as_missing_evidence(tmp_path):
    root, _, path, row = complete_ledger_fixture(tmp_path)
    censored = _censored_fixture_row(row)
    censored["production_context"] = {**row["production_context"], "commit_sha": "a" * 40}
    write_json(path, censored)
    with pytest.raises(ValidationError, match="OUTCOME_SOURCE_HISTORY_UNVERIFIED"):
        validate_repository(root)


def test_shallow_git_can_verify_censor_snapshot_without_changing_checkout(tmp_path):
    import subprocess
    source_repo = tmp_path / "source"
    source_repo.mkdir()
    root, _, _, row = complete_ledger_fixture(source_repo, due_published_at="2026-08-31T12:45:00Z")
    due = datetime(2026, 8, 31, 11, tzinfo=timezone.utc)
    source = root / owner._hourly_source_path(due)
    completed = source.read_text()
    before_backfill = subprocess.check_output(["git", "rev-parse", "HEAD^"], cwd=root, text=True).strip()
    after_backfill = row["production_context"]["commit_sha"]
    checkout = tmp_path / "shallow"
    subprocess.run(["git", "clone", "--quiet", "--depth=1", root.as_uri(), str(checkout)], check=True)
    assert subprocess.run(["git", "cat-file", "-e", before_backfill], cwd=checkout, capture_output=True).returncode != 0
    assert owner.exact_hourly_close_at_commit(checkout, after_backfill, due, "BTC", available_by=datetime(2026, 8, 31, 12, 30, tzinfo=timezone.utc)) is None
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip() == after_backfill
    assert (checkout / owner._hourly_source_path(due)).read_text() == completed


@pytest.mark.parametrize("published,status", [
    ("2026-08-31T11:05:00Z", "MATURED"),
    ("2026-08-31T12:30:00Z", "MATURED"),
    ("2026-08-31T12:30:01Z", "CENSORED"),
    ("2026-08-31T12:45:00Z", "CENSORED"),
])
def test_outage_maturation_uses_publication_deadline_not_scheduler_time(tmp_path, monkeypatch, published, status):
    root, _, _, row = complete_ledger_fixture(tmp_path, with_outcome=False, due_published_at=published)
    monkeypatch.chdir(root)
    now = datetime(2026, 8, 31, 13, tzinfo=timezone.utc)
    owner.mature_predictions({}, base_config()["shadow_direction_confidence"], now, context=row["production_context"])
    rows = [json.loads(path.read_text()) for path in (root / OUTCOMES).rglob("*.json")]
    assert len(rows) == 2
    assert all(result["status"] == status for result in rows)
    if status == "CENSORED":
        assert all(result.get("result") is None and result.get("brier_score") is None for result in rows)
    assert validate_repository(root)["outcome_rows_validated"] == 2


def test_validator_rejects_a_scored_late_backfill(tmp_path):
    root, _, path, row = complete_ledger_fixture(tmp_path, due_published_at="2026-08-31T12:45:00Z")
    row["measured_at_utc"] = "2026-08-31T13:00:00Z"
    write_json(path, row)
    with pytest.raises(ValidationError, match="OUTCOME_SOURCE_NOT_AVAILABLE_WITHIN_GRACE"):
        validate_repository(root)


def test_source_context_cannot_come_from_after_measurement(tmp_path):
    root, _, path, row = complete_ledger_fixture(tmp_path, due_published_at="2026-08-31T13:05:00Z")
    write_json(path, _censored_fixture_row(row))
    with pytest.raises(ValidationError, match="OUTCOME_SOURCE_CONTEXT_IN_FUTURE"):
        validate_repository(root)


@pytest.mark.parametrize("change,error", [
    ({"prediction_path": "missing.json"}, "OUTCOME_FROZEN_PREDICTION_MISSING"),
    ({"measured_at_utc": "2026-08-31T10:30:00Z"}, "OUTCOME_MEASURED_BEFORE_DUE"),
    ({"actual_direction": "DOWN", "end_value": 99.0, "return_pct": -1.0, "result": "HIT"}, "OUTCOME_HIT_MISS_MISMATCH"),
    ({"return_pct": 100.0}, "OUTCOME_RETURN_MISMATCH"),
    ({"prediction_sha256": "0" * 64}, "OUTCOME_PREDICTION_HASH_MISMATCH"),
    ({"evidence_source_binding_sha256": "0" * 64}, "OUTCOME_SOURCE_BINDING_MISMATCH"),
    ({"calibration_group": "ETH:24H:DOWN:8_of_8"}, "OUTCOME_CALIBRATION_GROUP_DRIFT"),
    ({"production_context": {}}, "PRODUCTION_REPOSITORY_INVALID"),
])
def test_invalid_outcome_cannot_enter_calibration(tmp_path, change, error):
    root, _, path, row = complete_ledger_fixture(tmp_path)
    row.update(change)
    write_json(path, row)
    with pytest.raises(ValidationError, match=error):
        validate_repository(root)


def test_frozen_prediction_mutation_is_rejected(tmp_path):
    root, pred_path, _, _ = complete_ledger_fixture(tmp_path)
    pred = json.loads(pred_path.read_text())
    pred["horizons"]["1H"]["targets"]["BTC"]["calibration_key"] = "5_of_6"
    write_json(pred_path, pred)
    with pytest.raises(ValidationError, match="OUTCOME_PREDICTION_HASH_MISMATCH"):
        validate_repository(root)


def test_duplicate_source_candle_prediction_is_rejected(tmp_path):
    root, path, _, _ = complete_ledger_fixture(tmp_path, with_outcome=False)
    write_json(path.with_name("retry.json"), json.loads(path.read_text()))
    with pytest.raises(ValidationError, match="DUPLICATE_SOURCE_CANDLE_PREDICTION"):
        validate_repository(root)


def test_duplicate_outcome_is_rejected(tmp_path):
    root, _, path, row = complete_ledger_fixture(tmp_path)
    write_json(path.with_name("duplicate.json"), row)
    with pytest.raises(ValidationError, match="DUPLICATE_OUTCOME"):
        validate_repository(root)


def test_prior_registration_and_branch_qa_rows_are_rejected(tmp_path):
    root, path, _, _ = complete_ledger_fixture(tmp_path, with_outcome=False)
    row = json.loads(path.read_text())
    row["production_context"]["ref"] = "refs/heads/agent/task-fixture"
    write_json(path, row)
    with pytest.raises(ValidationError, match="PRODUCTION_MAIN_REF_REQUIRED"):
        validate_repository(root)


def test_no_registration_cannot_adopt_qa_rows(tmp_path):
    root = setup_root(tmp_path)
    write_json(root / PREDICTIONS / "qa.json", prediction())
    with pytest.raises(ValidationError, match="REGISTRATION_RECEIPT_MISSING"):
        validate_repository(root)


def test_claimed_probability_requires_observable_prior_outcomes(tmp_path):
    root, path, _, _ = complete_ledger_fixture(tmp_path, with_outcome=False)
    row = json.loads(path.read_text())
    row["horizons"]["1H"]["targets"]["BTC"].update(frozen_calibrated_probability_pct=73.0, confidence_status_at_issue="EARLY_CALIBRATION", independent_calibration_samples_at_issue=20)
    write_json(path, row)
    with pytest.raises(ValidationError, match="PREDICTION_PROBABILITY_WITHOUT_PRIOR_CALIBRATION"):
        validate_repository(root)


def test_validator_rejects_insufficient_forward_span(tmp_path):
    root, path, _, _ = complete_ledger_fixture(tmp_path, with_outcome=False)
    row = json.loads(path.read_text())
    row["issued_at_utc"] = "2026-08-31T10:40:00Z"
    write_json(path, row)
    with pytest.raises(ValidationError, match="PREDICTION_INSUFFICIENT_FORWARD_SPAN"):
        validate_repository(root)


def test_outcome_cannot_be_asserted_from_a_future_clock(tmp_path):
    root, _, _, _ = complete_ledger_fixture(tmp_path)
    with pytest.raises(ValidationError, match="OUTCOME_MEASURED_IN_FUTURE"):
        validate_repository(root, now=datetime(2026, 8, 31, 10, 30, tzinfo=timezone.utc))


def test_immutable_git_cache_preserves_frozen_source_and_new_revision(tmp_path):
    """Identical SHA-anchored reads can reuse Git objects; fresh commits cannot."""
    from scripts.intraday_execution import shadow_direction_confidence as owner
    from datetime import datetime, timezone

    root, _, _, row = complete_ledger_fixture(tmp_path)
    due = datetime(2026, 8, 31, 11, tzinfo=timezone.utc)
    source = root / owner._hourly_source_path(due)
    old_commit = row["production_context"]["commit_sha"]
    old_bytes = source.read_bytes()

    owner._immutable_git_object_read.cache_clear()
    first = owner.exact_hourly_close_at_commit(root, old_commit, due, "BTC")
    before = owner._immutable_git_object_read.cache_info()
    second = owner.exact_hourly_close_at_commit(root, old_commit, due, "ETH")
    after = owner._immutable_git_object_read.cache_info()
    assert first["close"] == second["close"] == 101.0
    assert after.hits >= before.hits + 3  # frozen timestamp, tree and blob
    assert source.read_bytes() == old_bytes  # no writer or working-tree change

    source_text = source.read_text()
    assert "101.0,101.0,PASS" in source_text  # exact fixture, not a silent no-op
    source.write_text(source_text.replace("101.0,101.0,PASS", "102.0,102.0,PASS"))
    new_commit = _commit_fixture_source(root, "2026-08-31T11:15:00Z")
    assert new_commit != old_commit
    assert owner.exact_hourly_close_at_commit(root, new_commit, due, "BTC")["close"] == 102.0
    assert owner.exact_hourly_close_at_commit(root, old_commit, due, "BTC")["close"] == 101.0


def test_immutable_git_cache_cannot_accept_mutable_refs():
    from scripts.intraday_execution import shadow_direction_confidence as owner
    sha = "a" * 40
    assert owner._can_cache_immutable_git_object(("show", "-s", "--format=%ct", sha))
    assert owner._can_cache_immutable_git_object(("ls-tree", sha, "--", "hour.csv"))
    assert owner._can_cache_immutable_git_object(("show", sha + ":hour.csv"))
    assert owner._can_cache_immutable_git_object(("cat-file", "-e", sha + "^{commit}"))
    for args in (
        ("show", "origin/main:hour.csv"),
        ("show", "HEAD:hour.csv"),
        ("show", "-s", "--format=%ct", "main"),
        ("ls-tree", "origin/main", "--", "hour.csv"),
        ("fetch", "origin", "main"),
        ("rev-list", "--first-parent", sha),
        ("ls-remote", "origin", "refs/heads/main"),
    ):
        assert not owner._can_cache_immutable_git_object(args), args


def test_immutable_git_cache_only_successful_object_existence(tmp_path):
    from scripts.intraday_execution import shadow_direction_confidence as owner

    root, _, _, row = complete_ledger_fixture(tmp_path)
    commit = row["production_context"]["commit_sha"]
    owner._immutable_git_object_read.cache_clear()
    valid = ("cat-file", "-e", commit + "^{commit}")
    invalid = ("cat-file", "-e", "f" * 40 + "^{commit}")
    assert owner._can_cache_immutable_git_object(valid)
    assert owner._can_cache_immutable_git_object(invalid)
    ok = owner._immutable_git_object_read(str(root.resolve()), valid)
    assert ok.returncode == 0
    assert owner._immutable_git_object_read(str(root.resolve()), valid).returncode == 0
    assert owner._immutable_git_object_read.cache_info().hits >= 1

    before = owner._immutable_git_object_read.cache_info()
    for _ in range(2):
        with pytest.raises(owner._GitImmutableReadUnavailable) as exc:
            owner._immutable_git_object_read(str(root.resolve()), invalid)
        assert exc.value.result.returncode != 0
    after = owner._immutable_git_object_read.cache_info()
    assert after.hits == before.hits  # never memorize a failed object lookup
    assert after.misses == before.misses + 2


@pytest.mark.parametrize("position", [128, 129, None])
def test_deadline_history_keeps_git_order_and_falls_back_beyond_prefix(position):
    from subprocess import CompletedProcess

    deadline = datetime(2026, 8, 31, 12, 30, tzinfo=timezone.utc)
    cutoff = int(deadline.timestamp())
    history = [(cutoff + 30, f"{i:040x}") for i in range(1, 131)]
    if position:
        # The older parent has a later eligible timestamp. Git order wins.
        history[position - 1] = (cutoff - 1, history[position - 1][1])
        history[position] = (cutoff, history[position][1])
    head = history[0][1]
    walks = []

    def git(*args):
        assert args[-1] == head
        if args[:3] == ("rev-list", "--first-parent", "--count"):
            walks.append(("--count",))
            return CompletedProcess(args, 0, f"{len(history)}\n")
        assert args[:3] == ("rev-list", "--first-parent", "--timestamp")
        limit = args[3:-1]
        walks.append(limit)
        rows = history[:128] if limit else history
        return CompletedProcess(args, 0, "".join(f"{t} {sha}\n" for t, sha in rows))

    expected = history[position - 1][1] if position else None
    assert owner._publication_by_deadline(git, head, deadline) == expected
    assert walks == [("--max-count=128",)] + ([("--count",)] if position == 128 else [()])


def test_deadline_history_rejects_malformed_tail_even_after_a_match():
    from subprocess import CompletedProcess

    head = "a" * 40
    deadline = datetime(2026, 8, 31, 12, 30, tzinfo=timezone.utc)

    def git(*args):
        return CompletedProcess(args, 0, f"1 {head}\nmalformed\n")

    with pytest.raises(RuntimeError, match="OUTCOME_SOURCE_HISTORY_UNREADABLE"):
        owner._publication_by_deadline(git, head, deadline)


@pytest.mark.parametrize("returncode,stdout", [(128, ""), (0, "malformed\n"), (0, "0\n"), (0, "1\n"), (0, "132\n")])
def test_deadline_prefix_refuses_unreadable_or_inconsistent_full_count(returncode, stdout):
    from subprocess import CompletedProcess

    head, parent = "a" * 40, "b" * 40
    deadline = datetime(2099, 1, 1, tzinfo=timezone.utc)

    def git(*args):
        if args[:3] == ("rev-list", "--first-parent", "--count"):
            return CompletedProcess(args, returncode, stdout)
        assert args == ("rev-list", "--first-parent", "--timestamp", "--max-count=128", head)
        return CompletedProcess(args, 0, f"2 {head}\n1 {parent}\n")

    with pytest.raises(RuntimeError, match="OUTCOME_SOURCE_HISTORY_UNREADABLE"):
        owner._publication_by_deadline(git, head, deadline)


def test_deadline_prefix_checks_old_missing_commit_object_in_real_git(tmp_path):
    import subprocess

    def git(*args, input=None, check=False):
        return subprocess.run(["git", *args], cwd=tmp_path, input=input,
                              capture_output=True, text=True, check=check)

    git("init", "-q", check=True)
    tree = git("mktree", input="", check=True).stdout.strip()
    head = None
    commits = []
    for i in range(132):
        args = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit-tree", tree, "-m", str(i)]
        if head:
            args.extend(["-p", head])
        head = git(*args, check=True).stdout.strip()
        commits.append(head)
    deadline = datetime(2099, 1, 1, tzinfo=timezone.utc)
    assert owner._publication_by_deadline(git, head, deadline) == head
    # Delete only a disposable old loose object after the successful control.
    first = commits[0]
    (tmp_path / ".git" / "objects" / first[:2] / first[2:]).unlink()
    assert git("rev-list", "--first-parent", "--timestamp", "--max-count=128", head).returncode == 0
    assert git("rev-list", "--first-parent", "--count", head).returncode != 0
    with pytest.raises(RuntimeError, match="OUTCOME_SOURCE_HISTORY_UNREADABLE"):
        owner._publication_by_deadline(git, head, deadline)


def test_deadline_prefix_accepts_only_complete_short_success():
    from subprocess import CompletedProcess

    head, parent = "a" * 40, "b" * 40
    deadline = datetime(2099, 1, 1, tzinfo=timezone.utc)

    def git(*args):
        if args[:3] == ("rev-list", "--first-parent", "--count"):
            return CompletedProcess(args, 0, "2\n")
        assert args == ("rev-list", "--first-parent", "--timestamp", "--max-count=128", head)
        return CompletedProcess(args, 0, f"2 {head}\n1 {parent}\n")

    assert owner._publication_by_deadline(git, head, deadline) == head


def _historical_cache_fixture(tmp_path, monkeypatch):
    """Keep the original real-Git source evidence; mock only extra synthetic forecast anchors."""
    from datetime import timedelta

    root, first, outcome_path, original = complete_ledger_fixture(tmp_path)
    base = json.loads(first.read_text())
    extra_commit = "e" * 40
    original_read = owner.exact_hourly_close_at_commit

    def source_read(root, commit, due, target, **kwargs):
        if commit == extra_commit:
            return {"close": 100.0}  # synthetic forecast start only, never outcome evidence
        return original_read(root, commit, due, target, **kwargs)

    monkeypatch.setattr(owner, "exact_hourly_close_at_commit", source_read)
    # First extra issue precedes the outcome's 11:15Z measurement; the following
    # two have the identical eligible outcome set. Names deliberately reverse time order.
    for name, hour in (("z-before", 11), ("b-after", 12), ("a-after", 13)):
        row = json.loads(json.dumps(base))
        close = datetime(2026, 8, 31, hour, tzinfo=timezone.utc)
        row.update(
            issued_at_utc=owner.iso(close + timedelta(minutes=10)),
            source_candle_open_utc=owner.iso(close - timedelta(hours=1)),
            source_price_observation_utc=owner.iso(close),
            production_context={**base["production_context"], "commit_sha": extra_commit},
        )
        row["horizons"]["1H"].update(
            source_cutoff_utc=owner.iso(close),
            due_at_utc=owner.iso(close + timedelta(hours=1)),
        )
        write_json(first.with_name(name + ".json"), row)
    return root, first, outcome_path, original


def test_historical_calibration_cache_reuses_only_exact_known_group(tmp_path, monkeypatch):
    root, _, _, original = _historical_cache_fixture(tmp_path, monkeypatch)
    scorer = owner.calibration_summary_from_rows
    calls = []

    def observe(rows, cfg, issued):
        assert all(owner.parse_utc(row["measured_at_utc"]) <= issued for row in rows)
        calls.append(tuple(row["prediction_sha256"] for row in rows))
        return scorer(rows, cfg, issued)

    monkeypatch.setattr(owner, "calibration_summary_from_rows", observe)
    receipt = validate_repository(root)
    assert receipt["prediction_rows_validated"] == 4
    assert receipt["outcome_rows_validated"] == 1
    assert calls == [(original["prediction_sha256"],)]
    # No cached result survives the invocation, even with identical paths and indices.
    assert validate_repository(root) == receipt
    assert calls == [(original["prediction_sha256"],)] * 2


def test_historical_calibration_cache_rejects_malformed_unused_group(tmp_path, monkeypatch):
    root, first, outcome_path, row = _historical_cache_fixture(tmp_path, monkeypatch)
    pred = json.loads(first.read_text())
    pred["horizons"]["1H"]["targets"]["BTC"]["votes"] = [None]
    write_json(first, pred)
    row["votes"] = [None]
    row["prediction_sha256"] = owner.file_hash(first)
    write_json(outcome_path, row)
    # No prediction carries a numeric probability, but every historically known
    # scored group must still be reconstructed and reject malformed input.
    with pytest.raises(AttributeError, match="has no attribute 'get'"):
        validate_repository(root)
