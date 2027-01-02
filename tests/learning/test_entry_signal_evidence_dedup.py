"""Entry Signal: consumer-side evidence identity and same-evidence no-op (#1156/7530683488).

Runs the real ``main``/``update_outcomes``/``build_summary`` against a tmp dir.
Only the source reader (``latest_market``) and the wall clock are injected,
exactly as the existing Entry integrity tests do.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest

from scripts.entry_signal import entry_signal_ledger_core as ledger

START = datetime(2026, 12, 9, 9, tzinfo=timezone.utc)


def market(hour=START, price=100.0, advance_ratio=0.7, run_id='HOURLY_A'):
    """The shape latest_market() returns, including its wall-clock and publication-id fields."""
    return {
        'captured_at_utc': ledger.now_utc().isoformat(),
        'price_observation_utc': hour.isoformat(),
        'price_timestamp_semantics': 'EXPLICIT_SOURCE_OBSERVATION_UTC',
        'hourly_row_open_utc': (hour - timedelta(hours=1)).isoformat(),
        'hourly_sequence_run_id': run_id,
        'price_source': 'GITHUB_HOURLY_SEQUENCE_DIRECT_CLOSES',
        'btc_usdt': price, 'eth_usdt': price, 'ethbtc': 0.03 * price / 100,
        'constituents': {'a': price}, 'top100_advance_ratio': advance_ratio,
        'btc_return_24h_pct': 1, 'eth_return_24h_pct': 2,
        'ethbtc_evidence_semantics': {'availability': 'AVAILABLE', 'source_run_id': run_id,
                                      'source_run_path': f'03_DAILY_CAPTURE_LOGS/hourly/runs/{run_id}.json',
                                      'eth_leads_btc_hours': 10},
    }


class Clock:
    def __init__(self, value):
        self.value = value

    def __call__(self):
        return self.value


@pytest.fixture
def clock(monkeypatch):
    value = Clock(START + timedelta(minutes=5))
    monkeypatch.setattr(ledger, 'now_utc', value)
    return value


@pytest.fixture
def root(tmp_path, monkeypatch, clock):
    assert ledger.main.__globals__ is vars(ledger)
    for name, path in {'EVENTS': 'events', 'OUTCOMES': 'outcomes', 'STATE': 'STATE.json',
                       'LATEST': 'LATEST.json', 'SUMMARY': 'SUMMARY.json'}.items():
        monkeypatch.setattr(ledger, name, tmp_path / path)
    monkeypatch.setattr(ledger, 'latest_market', market)
    return tmp_path


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob('*')) if p.is_file()}


def test_same_evidence_replay_writes_nothing_and_logs_explicit_noop(root, capsys, clock):
    ledger.main()
    before = files(root)
    capsys.readouterr()
    clock.value = START + timedelta(minutes=50)  # watchdog / stuck-run-guard replay
    ledger.main()
    assert files(root) == before
    out = json.loads(capsys.readouterr().out)
    assert out['entry_signal_ledger']['status'] == 'SAME_EVIDENCE_NOOP'
    assert out['entry_signal_ledger']['evidence_identity_sha256'] == \
        ledger.read_json(ledger.LATEST)['evidence_identity']['sha256']


def test_republished_hourly_run_with_identical_content_is_same_evidence(root, monkeypatch, clock):
    ledger.main()
    before = files(root)
    clock.value = START + timedelta(minutes=30)
    monkeypatch.setattr(ledger, 'latest_market', lambda: market(run_id='HOURLY_B'))
    ledger.main()
    assert files(root) == before


def test_new_hourly_observation_is_published(root, monkeypatch, clock):
    ledger.main()
    first = ledger.read_json(ledger.LATEST)
    clock.value = START + timedelta(hours=1, minutes=5)
    monkeypatch.setattr(ledger, 'latest_market', lambda: market(START + timedelta(hours=1), 101.0))
    ledger.main()
    second = ledger.read_json(ledger.LATEST)
    assert second['evidence_identity']['sha256'] != first['evidence_identity']['sha256']
    assert second['generated_at_utc'] != first['generated_at_utc']
    assert second['market_snapshot']['btc_usdt'] == 101.0
    assert ledger.read_json(ledger.STATE)['evidence_identity_sha256'] == second['evidence_identity']['sha256']


def test_same_hour_breadth_recovery_is_published(root, monkeypatch, clock):
    ledger.main()
    first = ledger.read_json(ledger.LATEST)
    clock.value = START + timedelta(minutes=25)
    monkeypatch.setattr(ledger, 'latest_market', lambda: market(advance_ratio=0.55))
    ledger.main()
    second = ledger.read_json(ledger.LATEST)
    assert second['evidence_identity']['sha256'] != first['evidence_identity']['sha256']
    assert second['market_snapshot']['top100_advance_ratio'] == 0.55


def test_retry_after_failed_publish_is_not_a_noop(root, clock):
    ledger.SUMMARY.mkdir()  # the publication fails part-way (summary cannot be written)
    with pytest.raises(OSError):
        ledger.main()
    assert not ledger.LATEST.exists()  # LATEST is the completion marker, written last
    ledger.SUMMARY.rmdir()
    clock.value = START + timedelta(minutes=6)
    ledger.main()
    latest = ledger.read_json(ledger.LATEST)
    assert latest['evidence_identity']['sha256'] == ledger.read_json(ledger.STATE)['evidence_identity_sha256']
    assert ledger.SUMMARY.is_file()
    assert [ledger.read_json(p)['event_type'] for p in ledger.EVENTS.glob('*.json')] == ['INITIAL_STATE']


def test_unreadable_latest_is_repaired_not_treated_as_same_evidence(root, clock):
    ledger.main()
    ledger.LATEST.write_text('{')
    clock.value = START + timedelta(minutes=40)
    ledger.main()
    assert ledger.read_json(ledger.LATEST)['contract'] == 'ENTRY_SIGNAL_LATEST_v1'


def test_identity_is_source_content_not_wall_clock():
    a = ledger.evidence_identity({**market(), 'captured_at_utc': '2026-12-09T09:05:00+00:00'})
    b = ledger.evidence_identity({**market(), 'captured_at_utc': '2026-12-09T09:55:00+00:00'})
    c = ledger.evidence_identity(market(price=100.5))
    assert a['sha256'] == b['sha256'] != c['sha256']
    assert a['contract'] == 'ENTRY_SIGNAL_EVIDENCE_IDENTITY_v1'
    assert a['hourly_row_open_utc'] == (START - timedelta(hours=1)).isoformat()


def test_source_endpoint_maturation_is_not_lost_to_same_evidence_replay(root, monkeypatch, clock):
    """The 24h endpoint must mature on the first run that sees it, not on a later wall-clock replay."""
    event_time = START + timedelta(minutes=10)  # Entry runs a few minutes after the source close
    ledger.write_json(ledger.STATE, {'contract': 'ENTRY_SIGNAL_STATE_v1', 'state': 'WAIT'})
    ledger.write_json(ledger.EVENTS / 'fixture.json', {
        'contract': 'ENTRY_SIGNAL_EVENT_v1', 'event_type': 'ACTIVATION', 'event_id': 'fixture',
        'event_time_utc': event_time.isoformat(), 'market_snapshot': market()})
    endpoint = START + timedelta(hours=24)
    monkeypatch.setattr(ledger, 'latest_market', lambda: market(endpoint, 110.0))
    clock.value = endpoint + timedelta(minutes=5)  # wall age 23h55m since the event
    ledger.main()
    clock.value = endpoint + timedelta(minutes=50)  # same-evidence replay
    ledger.main()
    row = ledger.read_json(ledger.OUTCOMES / 'fixture.json')['horizons']['24h']
    assert row['measurement']['status'] == 'VALID_EXACT_SOURCE_HORIZON'
    assert row['btc_return_since_signal_pct'] == pytest.approx(10)
