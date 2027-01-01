"""Hermetic coverage for the separately invoked H.15 annotation."""
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

import pytest

from scripts.learning import shadow_compass_v2 as shadow
from scripts.research import h15_treasury_reserve_v1 as side

UTC_AT = "2026-12-20T15:22:00Z"


@pytest.fixture
def specimen():
    def series(maturity, ident, value, instrument="TCMNOM"):
        return (f'<k:Series CURRENCY="NA" FREQ="9" INSTRUMENT="{instrument}" MATURITY="{maturity}" '
                f'SERIES_NAME="{ident}" UNIT="Percent:_Per_Year" UNIT_MULT="1">'
                f'<f:Obs TIME_PERIOD="2026-12-17" OBS_STATUS="A" OBS_VALUE="{value}"/></k:Series>')

    def make_archive(rates=None):
        rates = rates if rates is not None else (
            series("Y2", "RIFLGFCY02_N.B", "4.81"),
            series("Y10", "RIFLGFCY10_N.B", "4.99"),
        )
        xml = ('<?xml version="1.0" encoding="UTF-8"?>'
               f'<m:MessageGroup xmlns:m="{side.MSG[1:-1]}" xmlns:f="{side.FRB[1:-1]}" '
               f'xmlns:k="{side.SER[1:].split("}")[0]}">'
               '<m:Header><m:ID>H15</m:ID><m:Test>false</m:Test>'
               '<m:Prepared>2026-12-18T16:40:02</m:Prepared><m:Sender id="FRB"/></m:Header>'
               f'<f:DataSet id="H15">{"".join(rates)}</f:DataSet></m:MessageGroup>')
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("H15_data.xml", xml)
        data = buffer.getvalue()
        return data, {"source_url": side.URL, "final_url": side.URL, "http_status": 200,
                      "sha256": hashlib.sha256(data).hexdigest(),
                      "received_at_utc": "2026-12-20T14:59:24.104Z"}

    c5 = {"status": "UNAVAILABLE", "reason": "FRED_CAPTURE_FAILED", "scoring_allowed": False,
          "authority": "CONTEXT_ONLY_NOT_DECISION_OR_SCORING"}
    c5["context_sha256"] = hashlib.sha256(json.dumps(c5, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    anchor = {"contract": "DAILY_LIVE_ANCHOR_INDEX_v3", "capture_lane": "LIVE_POINT_IN_TIME_ANCHOR",
              "authority": "SHADOW_OBSERVATION_ONLY", "canonical_data_ping": False,
              "captured_at_utc": "2026-12-20T10:46:35Z", "run_id": "gh-1-1",
              "owners": [{"owner_id": "fred_macro", "status": "FAIL", "collector_exit_code": 2, "file_count": 0}],
              "market_metrics": {"macro": {}}, "c5_vix_context": c5}
    return archive_inputs(make_archive, anchor, series)


def archive_inputs(make_archive, anchor, series):
    digest = hashlib.sha256(side.canonical_sidecar(anchor)).hexdigest()

    def invoke(archive_args=None, cutoff=UTC_AT, expected="2026-12-17", native=None, anchor_sha=digest):
        raw, receipt = archive_args if archive_args is not None else make_archive()
        return side.build_h15_annotation(raw, receipt, cutoff_utc=cutoff, expected_date=expected,
                                         anchor=anchor if native is None else native, anchor_sha256=anchor_sha)

    return invoke, make_archive, anchor, series


def test_separate_provenance_note(specimen):
    invoke, _, _, _ = specimen
    note = invoke()
    assert note["native_anchor"]["fred_status"] == "FAIL"
    assert note["native_anchor"]["macro_status"] == note["native_anchor"]["c5_status"] == "UNAVAILABLE"
    h = note["h15"]
    assert (h["nominal_2y_pct"], h["nominal_10y_pct"], h["ten_minus_two_bp"]) == ("4.81", "4.99", "18.00")
    assert h["source_id"] == "FED_BOARD_H15_RESERVE"
    assert h["publisher_prepared_date"] == "2026-12-18"
    assert h["publisher_publication_at_utc"] is h["source_first_known_at_utc"] is None
    assert h["market_freshness"] == "NOT_ASSERTED"
    assert all(note[k] is False for k in ("model_input", "scoring", "forecast", "portfolio_execution"))


@pytest.mark.parametrize("cutoff,expected,reason", [
    ("2026-12-20T14:59:24.103Z", "2026-12-17", "NOT_AVAILABLE_AT_CUTOFF"),
    (UTC_AT, "2026-12-18", "EXPECTED_OBSERVATION_DATE_MISMATCH"),
    ("2026-12-22T15:00:00Z", "2026-12-17", "STALE_PUBLISHER_VINTAGE"),
])
def test_cutoff_and_exact_observation_guard(specimen, cutoff, expected, reason):
    invoke, _, _, _ = specimen
    with pytest.raises(ValueError, match=reason):
        invoke(cutoff=cutoff, expected=expected)


def test_wrong_rates_duplicate_and_partial_refused(specimen):
    invoke, make, _, series = specimen
    two = series("Y2", "RIFLGFCY02_N.B", "4.81")
    ten = series("Y10", "RIFLGFCY10_N.B", "4.99")
    for rows, reason in [
        ([two, ten, two], "DUPLICATE_SERIES"),
        ([two], "MISSING_OR_AMBIGUOUS_NOMINAL_RELEASE"),
        ([two, series("Y10", "RIFLGFCY10_N.B", "4.99", "TCMII")], "WRONG_SERIES_CONVENTION"),
    ]:
        with pytest.raises(ValueError, match=reason):
            invoke(make(rows))


def test_changed_anchor_digest_and_affirmative_fred_rejected(specimen):
    invoke, _, anchor, _ = specimen
    changed = {**anchor, "owners": [{**anchor["owners"][0], "status": "PASS"}]}
    with pytest.raises(ValueError, match="ANCHOR_DIGEST_MISMATCH"):
        invoke(native=changed)
    sha = hashlib.sha256(side.canonical_sidecar(changed)).hexdigest()
    with pytest.raises(ValueError, match="NATIVE_FRED_FAILURE_NOT_VERIFIED"):
        invoke(native=changed, anchor_sha=sha)

def test_separate_note_leaves_model_and_repeat_boundary_identical(specimen, monkeypatch, tmp_path, capsys):
    invoke, _, _, _ = specimen
    issued = datetime.fromisoformat(UTC_AT.replace("Z", "+00:00"))
    state = {"packet_sha256": "a" * 64, "normalized_state": {"macro_risk": None}}
    pointer, binding, path = {"packet_sha256": "a" * 64}, {"status": "UNAVAILABLE"}, Path("fixture.json")
    row = {"direction": "DOWN", "expected_path": "retest -> reassess", "supporting_evidence": ["breadth"],
           "contradicting_evidence": ["flow"], "missing_evidence": [], "pullback_risk": "BUILDING",
           "transmission_state": "DETERIORATING", "confidence": "MEDIUM", "falsification_conditions": ["reclaim"]}
    result = {"contract": shadow.MODEL_OUTPUT_CONTRACT,
              "horizons": {"12h": dict(row), "72h": dict(row), "168h": {**row, "direction": "MIXED"}},
              "cross_horizon_summary": "Synthetic fixture.", "global_missing_evidence": []}

    def bomb(*_args, **_kwargs):
        pytest.fail("model or forecast write boundary crossed")

    def snapshot():
        i = shadow.build_input(state, auto_pointer=pointer, auto_packet_path=path, cn_package=None,
                               cn_binding=binding, issued_at=issued)
        p = shadow.build_model_payload(i, model=shadow.MODEL_DEFAULT)
        f = shadow.build_forecast(i, result, {}, model=shadow.MODEL_DEFAULT)
        latest = tmp_path / shadow.OUTPUT_ROOT / "LATEST.json"
        latest.parent.mkdir(parents=True, exist_ok=True)
        latest.write_bytes(shadow.canonical({"source_fingerprint": f["source_fingerprint"], "forecast_id": f["forecast_id"]}))
        shadow.main()
        noop = json.loads(capsys.readouterr().out)
        assert noop["status"] == "NOOP_SAME_SOURCES"
        return i, p, f, noop

    monkeypatch.setattr(shadow, "governed_task_config", lambda _: {})
    monkeypatch.setattr(shadow, "load_auto_state_bundle", lambda *_: (pointer, state, path))
    monkeypatch.setattr(shadow, "load_cn_context", lambda *_: (None, binding))
    monkeypatch.setattr(shadow, "call_model", bomb)
    monkeypatch.setattr(shadow, "write_forecast", bomb)
    monkeypatch.setattr(sys, "argv", ["probe", "--repo-root", str(tmp_path), "--call-api", "--now-utc", UTC_AT])
    before = snapshot()
    state["h15_descriptive_note"] = invoke()
    assert tuple(map(shadow.canonical, snapshot())) == tuple(map(shadow.canonical, before))
    del state["h15_descriptive_note"]
    with pytest.raises(ValueError, match="NOT_AVAILABLE_AT_CUTOFF"):
        invoke(cutoff="2026-12-20T14:59:24.103Z")
    assert tuple(map(shadow.canonical, snapshot())) == tuple(map(shadow.canonical, before))
    before[0]["market"]["macro"] = {"DGS2": {"value": 4.81}, "DGS10": {"value": 4.99}}
    assert shadow.canonical(shadow.build_model_payload(before[0], model=shadow.MODEL_DEFAULT)) != shadow.canonical(before[1])
