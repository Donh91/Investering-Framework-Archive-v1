"""Adversarial original-source admission tests, all synthetic/offline.

No historical market values, provider keys, model calls, GitHub API or network.
"""
import copy
import csv
import hashlib
import io
import json
import zipfile
import pytest
import urllib.request
from scripts.cycle_navigator.price_input_attestation import NoCrossHostBearerRedirect, PriceEvidenceError
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.cycle_navigator.price_input_attestation import attest_completed_week
from scripts.cycle_navigator.daily_path_recovery import _source_gate, reject_unverified_initial_daily_quotes

UTC = timezone.utc
MON = datetime(2026, 11, 2, tzinfo=UTC)
ISSUED = datetime(2026, 11, 9, 10, tzinfo=UTC)
COLS = ("open", "high", "low", "close")


def iso(at):
    return at.isoformat().replace("+00:00", "Z")


def candle(asset, at):
    index = int((at - MON).total_seconds() // 3600)
    base = (80000 if asset == "BTC" else 2000) + index
    return [str(base), str(base + 5), str(base - 5), str(base + 1)]


def fixture(tmp_path):
    repo = tmp_path
    out = repo / "03_DAILY_CAPTURE_LOGS/weekly/2026/W45/WEEKLY_HOURLY_ENRICHED.csv"
    out.parent.mkdir(parents=True)
    with out.open("w", newline="") as stream:
        fields = ["timestamp_utc", "spot_status"] + [
            f"{asset}_{key}" for asset in ("btc", "eth") for key in COLS]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for i in range(168):
            at = MON + timedelta(hours=i)
            row = {"timestamp_utc": iso(at), "spot_status": "PASS"}
            for a in ("BTC", "ETH"):
                row.update({f"{a.lower()}_{key}": value for key, value in zip(COLS, candle(a, at))})
            writer.writerow(row)

    capture = {"iso_year": 2026, "iso_week": 45, "readiness": "READY",
        "generated_at_utc": iso(ISSUED - timedelta(hours=1)),
        "hourly_gap_diagnostics": {"observed_hours": 168, "missing_hour_count": 0},
        "source_capture_paths": ["existing-original-capture"],
        "hourly_sequence": {
            "first_hour_utc": iso(MON),
            "last_hour_utc": iso(MON + timedelta(hours=167)),
            "spot_flow_readback": {
                a: {"quote_unit": "USDT", "symbol": a+"USDT", "source_rows_sha256": "UNCHANGED_FLOW_HASH"}
                for a in ("BTC", "ETH")}}}
    for asset in ("BTC", "ETH"):
        capture["hourly_sequence"][asset.lower()] = {"week_range": {
            "open": candle(asset, MON)[0], "close": candle(asset, MON + timedelta(hours=167))[3],
            "high": candle(asset, MON + timedelta(hours=167))[1],
            "low": candle(asset, MON)[2],
        }}

    archives = {}
    for i in range(7):
        day = MON + timedelta(days=i)
        start, stop = day - timedelta(hours=2), day + timedelta(days=1)
        retrieved = stop + timedelta(minutes=20)
        run_id = 90000 + i
        records = []
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w") as archive:
            for asset in ("BTC", "ETH"):
                symbol = asset+"USDT"
                bars = []
                for j in range(26):
                    at = start + timedelta(hours=j)
                    bars.append([int(at.timestamp() * 1000), *candle(asset, at)])
                raw = json.dumps(bars).encode()
                archive.writestr(symbol+"_spot.json", raw)
                records.append({
                    "name": symbol+"_spot", "status": "PASS", "venue": "BINANCE_SPOT",
                    "url": ("https://data-api.binance.vision/api/v3/klines?"
                            f"symbol={symbol}&interval=1h&limit=1000"),
                    "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                    "row_count": 26,
                })
        archives[run_id] = zip_buffer.getvalue()
        relative = (Path("03_DAILY_CAPTURE_LOGS/hourly/runs") /
                    retrieved.strftime("%Y/%m/%d") / f"SOURCE_RUN_{run_id}.json")
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "contract": "HOURLY_SEQUENCE_CAPTURE_v2_2",
            "spot_status": "PASS", "window_start_utc": iso(start),
            "window_end_utc": iso(stop), "retrieved_at_utc": iso(retrieved),
            "source_records": records,
        }))
    return repo, capture, archives


def proof(repo, capture, archives):
    return attest_completed_week(
        repo, 2026, 45, capture, issued_at=ISSUED,
        run_lookup=lambda p: int(p.stem.split("_")[-1]),
        artifact_loader=lambda run_id: archives[run_id])


def context(capture):
    return {"completed_week_hourly_capture": capture,
            "master_monday_pointer": {"iso_year": 2026, "iso_week": 45, "status": "READY"},
            "master_monday_machine_package": {
                "api_status": "success", "created_at_utc": iso(ISSUED - timedelta(hours=1))},
            "weekly_envelope_quote": {"BTC": "USDT", "ETH": "USDT"}}


def candidate():
    points = [{"day": i, "date_utc": iso(datetime(2026, 11, 9, tzinfo=UTC) +
              timedelta(days=i-1))[:10], "expected_close": 80000+i}
              for i in range(1, 8)]
    return {"forecast_freeze": {"price_quote": {"BTC": "USDT", "ETH": "USDT"},
            "daily_price_path": {
                a: {"status": "PUBLISHED", "points": copy.deepcopy(points), "reason": None}
                for a in ("BTC", "ETH")}}}


def test_authenticated_original_raw_168h_unlocks_both_seven_day_assets(tmp_path):
    repo, capture, archives = fixture(tmp_path)
    source = proof(repo, capture, archives)
    assert source.verified_assets == ("BTC", "ETH")
    assert len(source.source_run_ids) == 7
    evidence, gate = _source_gate(context(capture), 2026, 46, ISSUED, source)
    assert gate == "ELIGIBLE" and evidence["envelope_quote_independently_verified"]
    assert evidence["verified_source_quotes"] == {"BTC": "USDT", "ETH": "USDT"}
    original = candidate()
    out = reject_unverified_initial_daily_quotes(
        copy.deepcopy(original), context(capture),
        year=2026, week=46, issued_at=ISSUED, trusted_price_source=source)
    assert out == original


def test_price_row_tamper_rejected_even_when_flow_hash_unchanged(tmp_path):
    repo, capture, archives = fixture(tmp_path)
    csvpath = repo / "03_DAILY_CAPTURE_LOGS/weekly/2026/W45/WEEKLY_HOURLY_ENRICHED.csv"
    rows = list(csv.DictReader(csvpath.open()))
    old_flow_hash = capture["hourly_sequence"]["spot_flow_readback"]["BTC"]["source_rows_sha256"]
    rows[80]["btc_close"] = str(float(rows[80]["btc_close"]) + 1)
    with csvpath.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    source = proof(repo, capture, archives)
    assert source.verified_assets == ("ETH",)
    assert capture["hourly_sequence"]["spot_flow_readback"]["BTC"]["source_rows_sha256"] == old_flow_hash
    out = reject_unverified_initial_daily_quotes(
        candidate(), context(capture), year=2026, week=46,
        issued_at=ISSUED, trusted_price_source=source)
    assert out["forecast_freeze"]["daily_price_path"]["BTC"]["status"] == "UNAVAILABLE"
    assert out["forecast_freeze"]["daily_price_path"]["ETH"]["status"] == "PUBLISHED"


def test_btc_currency_mismatch_cannot_borrow_eth_attestation(tmp_path):
    repo, capture, archives = fixture(tmp_path)
    source = proof(repo, capture, archives)
    original = candidate()
    original["forecast_freeze"]["price_quote"]["BTC"] = "USD"
    ctx = context(capture)
    ctx["weekly_envelope_quote"] = original["forecast_freeze"]["price_quote"]
    out = reject_unverified_initial_daily_quotes(
        original, ctx, year=2026, week=46,
        issued_at=ISSUED, trusted_price_source=source)
    assert out["forecast_freeze"]["daily_price_path"]["BTC"]["status"] == "UNAVAILABLE"
    assert out["forecast_freeze"]["daily_price_path"]["ETH"]["status"] == "PUBLISHED"


def test_no_publication_after_first_target_day_close_even_with_valid_raw(tmp_path):
    repo, capture, archives = fixture(tmp_path)
    source = proof(repo, capture, archives)
    too_late = datetime(2026, 11, 10, tzinfo=UTC)
    _, gate = _source_gate(context(capture), 2026, 46, too_late, source)
    assert gate == "SEVEN_DAY_PROSPECTIVE_WINDOW_CLOSED_OR_NOT_STARTED"
    out = reject_unverified_initial_daily_quotes(
        candidate(), context(capture), year=2026, week=46,
        issued_at=too_late, trusted_price_source=source)
    assert all(out["forecast_freeze"]["daily_price_path"][a]["status"] == "UNAVAILABLE"
               for a in ("BTC", "ETH"))


def test_unverified_caller_boolean_never_opens_daily_path(tmp_path):
    repo, capture, archives = fixture(tmp_path)
    ctx = context(capture)
    ctx["envelope_quote_independently_verified"] = True
    out = reject_unverified_initial_daily_quotes(
        candidate(), ctx, year=2026, week=46, issued_at=ISSUED)
    assert all(out["forecast_freeze"]["daily_price_path"][a]["status"] == "UNAVAILABLE"
               for a in ("BTC", "ETH"))


def test_original_artifact_redirect_strips_bearer_and_rejects_http():
    handler = NoCrossHostBearerRedirect()
    request = urllib.request.Request(
        "https://api.github.com/repos/example/repo/actions/artifacts/123/zip",
        headers={"Authorization": "Bearer INTERNAL_SECRET"})
    redirected = handler.redirect_request(
        request, None, 302, "Found", {},
        "https://storage.example.invalid/temporary-signed-artifact")
    assert redirected.get_header("Authorization") is None
    with pytest.raises(PriceEvidenceError, match="SOURCE_ARTIFACT_UNSAFE_REDIRECT"):
        handler.redirect_request(request, None, 302, "Found", {},
                                 "http://storage.example.invalid/insecure")


def _neutral14_synthetic():
    from scripts.cycle_navigator import price_input_attestation as mod
    start=datetime(2026,11,3,tzinfo=UTC); end=start+timedelta(hours=26)
    cut=end+timedelta(minutes=15)
    iso_at=lambda mins:iso(end+timedelta(minutes=mins))
    git=lambda raw:hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\x00"+raw).hexdigest()
    wf=b"synthetic workflow"; collector=b"synthetic collector"; action=b"synthetic action"
    records=[]; zz=io.BytesIO()
    with zipfile.ZipFile(zz,"w") as archive:
        for a in ("BTC","ETH"):
            symbol=a+"USDT"; bars=[]
            for i in range(26):
                at=int((start+timedelta(hours=i)).timestamp()*1000)
                bars.append([at,10,12,9,11,1,at+3599999,11,1,1,11,0])
            raw=json.dumps(bars).encode();archive.writestr(symbol+"_spot.json",raw)
            records.append({"name":symbol+"_spot","venue":"BINANCE_SPOT","status":"PASS","row_count":26,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),"url":f"https://data-api.binance.vision/api/v3/klines?symbol={symbol}&interval=1h&startTime={int(start.timestamp()*1000)}&endTime={int(end.timestamp()*1000)-1}"})
    csv_bytes=b"timestamp_utc,source_window_end_utc,spot_status,btc_open,btc_high,btc_low,btc_close,eth_open,eth_high,eth_low,eth_close\n2026-11-04T00:00:00Z,2026-11-04T01:00:00Z,PASS,10,12,9,11,10,12,9,11\n2026-11-04T01:00:00Z,2026-11-04T02:00:00Z,PASS,10,12,9,11,10,12,9,11\n"
    path="03_DAILY_CAPTURE_LOGS/hourly/2026/11/2026-11-04.csv"
    manifest={"run_id":"HOURLY_SEQUENCE_20261104T020200Z_0123456789ab","contract":"HOURLY_SEQUENCE_CAPTURE_v2_2","status":"COMPLETE","spot_status":"PASS","spot_venue":"BINANCE","forward_fill":False,"interpolation":False,"window_start_utc":iso(start),"window_end_utc":iso(end),"retrieved_at_utc":iso_at(2),"requested_hours":26,"spot_complete_hours":26,"source_records":records,"permanent_outputs":[path],"permanent_output_receipts":[{"logical_path":"HOURLY_SEQUENCE_ROOT/2026/11/2026-11-04.csv","bytes":len(csv_bytes),"raw_payload_sha256":hashlib.sha256(csv_bytes).hexdigest()}]}
    mb=json.dumps(manifest).encode(); head="a"*40; commit="b"*40
    expected={"snapshot_sha":"c"*40,"csv_path":path,"csv_blob_sha":git(csv_bytes),"manifest_path":"03_DAILY_CAPTURE_LOGS/hourly/runs/2026/11/04/020200_HOURLY_SEQUENCE_20261104T020200Z_0123456789ab.json","manifest_blob_sha":git(mb),"commit_sha":commit,"commit_subject":"data: materialize hourly sequence 1"}
    run={"id":1,"path":".github/workflows/hourly-sequence-capture.yml","branch":"main","attempt":1,"head":head,"status":"completed","conclusion":"success","updated":iso_at(14)}
    job={"id":2,"run_id":1,"run_attempt":1,"head_sha":head,"name":"sequence","status":"completed","conclusion":"success","completed_at":iso_at(11),"steps":[{"name":"Commit compact hourly sequence with verified readback","status":"completed","conclusion":"success","started_at":iso_at(9),"completed_at":iso_at(10)}]}
    readback={"matched":True,"commit":commit,"run":1,"push":iso_at(9),"readback":iso_at(10)}
    artifact=zz.getvalue(); digest=hashlib.sha256(artifact).hexdigest(); name="hourly-sequence-source-evidence-1-1"
    native=mod.Neutral14NativeRead(checkout_sha=head,checkout_log_excerpt=f"{iso_at(1)} [command]/usr/bin/git log -1 --format=%H\n{iso_at(1)} {head}",event_workflow_bytes=wf,checkout_workflow_bytes=wf,collector_bytes=collector,intraday_action_bytes=action,event_workflow_sha=git(wf),checkout_workflow_sha=git(wf),collector_sha=git(collector),intraday_action_sha=git(action),native_jobs=({"id":2,"name":"sequence","run_id":1,"status":"completed","conclusion":"success","steps":[(n,"success",None) for n in mod._NEUTRAL14_REQUIRED_STEPS]},{"id":3,"name":"intraday","run_id":1,"status":"completed","conclusion":"success","steps":[]},{"id":4,"name":"notify","run_id":1,"status":"completed","conclusion":"skipped"}),source_commit_sha=commit,source_commit_files=((path,git(csv_bytes)),(expected["manifest_path"],git(mb))),source_snapshot_sha=expected["snapshot_sha"],source_snapshot_files=((path,git(csv_bytes)),(expected["manifest_path"],git(mb))),artifact_creation={"id":5,"name":name,"bytes":len(artifact),"sha256":digest,"created_at":iso_at(8)},artifact_metadata=({"id":5,"name":name,"size_in_bytes":len(artifact),"digest":"sha256:"+digest,"expired":False,"created_at":iso_at(8),"workflow_run":{"id":1,"head_sha":head}},),artifact_zip=artifact,observed_at=cut,sibling_changed_paths=("04_MARKET_LEARNING/intraday_execution/LATEST.json",))
    return mod,(csv_bytes,mb,expected,run,job,readback),native,cut

def test_neutral14_durable_source_separate_and_typed(monkeypatch):
    from dataclasses import replace
    mod,args,native,cut=_neutral14_synthetic()
    monkeypatch.setattr(mod,"_NEUTRAL14_WORKFLOWS",frozenset({native.checkout_workflow_sha}))
    monkeypatch.setattr(mod,"_NEUTRAL14_COLLECTOR",native.collector_sha)
    monkeypatch.setattr(mod,"_NEUTRAL14_INTRADAY",native.intraday_action_sha)
    rows,e=mod.replay_neutral14_native_day(*args,native,issued_at=cut)
    assert len(rows)==4 and e["same_window_raw_pairs"]==e["earlier_window_corroborated_pairs"]==1
    assert e["artifact_custody"]=="AVAILABLE_ZIP_BYTES_VERIFIED"
    with pytest.raises(mod.PriceEvidenceError,match="SOURCE_POLICY_REQUIRES_NATIVE_ADAPTER"):
        mod.validate_neutral14_durable_day(*args,issued_at=cut,source_policy=mod.NEUTRAL14_DURABLE_SOURCE_CLASS)
    for n,reason in (
        (replace(native,checkout_log_excerpt="unbound"),"SOURCE_NATIVE_CHECKOUT_LOG_MISMATCH"),
        (replace(native,checkout_workflow_bytes=b"changed"),"SOURCE_NATIVE_CODE_BLOB_MISMATCH"),
        (replace(native,collector_bytes=b"changed"),"SOURCE_NATIVE_CODE_BLOB_MISMATCH"),
        (replace(native,artifact_zip=b"changed"),"SOURCE_ARTIFACT_ZIP_MISMATCH"),
        (replace(native,sibling_changed_paths=None),"SOURCE_NATIVE_SIBLING_PATH_UNKNOWN"),
        (replace(native,sibling_changed_paths=("03_DAILY_CAPTURE_LOGS/hourly/changed.csv",)),"SOURCE_NATIVE_SIBLING_PATH_UNKNOWN"),
        (replace(native,artifact_zip=None,artifact_metadata=()),"SOURCE_ARTIFACT_EXPIRY_UNPROVED"),
        (replace(native,native_jobs=native.native_jobs[:2]),"SOURCE_NATIVE_JOB_CENSUS"),
        (replace(native,source_commit_sha="e"*40),"SOURCE_NATIVE_LINEAGE_IDENTITY"),
        (replace(native,source_commit_files=native.source_commit_files[:1]),"SOURCE_NATIVE_LINEAGE_PATH_CONFLICT"),
        (replace(native,source_snapshot_files=native.source_snapshot_files[:1]),"SOURCE_NATIVE_LINEAGE_PATH_CONFLICT"),
        (replace(native,native_jobs=(dict(native.native_jobs[0],head_sha="e"*40,run_attempt=2,status="queued"),*native.native_jobs[1:])),"SOURCE_NATIVE_JOB_METADATA_CONFLICT"),
        (replace(native,native_jobs=(dict(native.native_jobs[0],run_attempt=2),*native.native_jobs[1:])),"SOURCE_NATIVE_JOB_METADATA_CONFLICT"),
        (replace(native,native_jobs=(dict(native.native_jobs[0],head_sha="e"*40),*native.native_jobs[1:])),"SOURCE_NATIVE_JOB_METADATA_CONFLICT"),
        (replace(native,native_jobs=(dict(native.native_jobs[0],status="queued"),*native.native_jobs[1:])),"SOURCE_NATIVE_JOB_METADATA_CONFLICT"),
        (replace(native,native_jobs=(dict(native.native_jobs[0],steps=[x for x in native.native_jobs[0]["steps"] if x[0]!="Run actions/upload-artifact@v4"]),*native.native_jobs[1:])),"SOURCE_NATIVE_REQUIRED_STEP"),
    ):
        with pytest.raises(mod.PriceEvidenceError,match=reason):
            mod.replay_neutral14_native_day(*args,n,issued_at=cut)
    with pytest.raises(mod.PriceEvidenceError,match="SOURCE_READBACK_AFTER_CUT"):
        mod.replay_neutral14_native_day(*args,native,issued_at=cut-timedelta(minutes=5))
    wrong_path=list(args); wrong_path[2]=dict(args[2],manifest_path="03_DAILY_CAPTURE_LOGS/hourly/runs/2026/01/01/unrelated.json")
    with pytest.raises(mod.PriceEvidenceError,match="SOURCE_MANIFEST_PATH_IDENTITY"):
        mod.validate_neutral14_durable_day(*wrong_path,issued_at=cut)
    wrong_vintage=list(args); wrong_vintage[0]=args[0].splitlines(keepends=True)[0]+args[0].splitlines(keepends=True)[1]
    with pytest.raises(mod.PriceEvidenceError,match="SOURCE_BLOB_MISMATCH"):
        mod.replay_neutral14_native_day(*wrong_vintage,native,issued_at=cut)
    expired=replace(native,artifact_zip=None,artifact_metadata=(),observed_at=cut+timedelta(days=15))
    _,e=mod.replay_neutral14_native_day(*args,expired,issued_at=cut)
    assert e["artifact_custody"]=="RETENTION_ELAPSED_NATIVE_RECEIPT_ONLY" and e["raw_provider_bytes_reverified"] is False

def test_neutral14_native_replay_cannot_masquerade_as_original_issue():
    from scripts.cycle_navigator import price_input_attestation as mod
    cut=datetime(2026,12,22,2,15,tzinfo=UTC); end=int(cut.timestamp()*1000)//3600000*3600000
    start=end-673*3600000; snapshot="d"*40; days={}
    for at in range(start,end,3600000):
        day=datetime.fromtimestamp(at/1000,tz=UTC).strftime("%Y-%m-%d")
        if day not in days: days[day]=([],{"snapshot_sha":snapshot,"csv_path":day,"known_ms":at+3600000,"source_policy":mod.NEUTRAL14_DURABLE_SOURCE_CLASS,"source_class":mod.NEUTRAL14_DURABLE_SOURCE_CLASS,"run_id":1,"run_attempt":1})
        r,e=days[day];e["known_ms"]=at+3600000
        for symbol in ("BTCUSDT","ETHUSDT"):r.append({"open_ms":at,"symbol":symbol})
    grouped=list(days.values())
    selected,proof,evidence=mod.bind_neutral14_durable_snapshot(grouped,issued_at=cut,snapshot_sha=snapshot)
    assert len(selected)==1346 and len(evidence)==29
    assert proof["contract"]=="CN_NEUTRAL14_NATIVE_REPLAY_ONLY_v1"
    assert proof["contract"]!="CN_NC_VOL50_PIT_INPUT_RECEIPT_v1"
    with pytest.raises(mod.PriceEvidenceError,match="SOURCE_DAY_COUNT"):
        mod.bind_neutral14_durable_snapshot(grouped[:-1],issued_at=cut,snapshot_sha=snapshot)
    bad=copy.deepcopy(grouped);bad[-1][0].pop()
    with pytest.raises(mod.PriceEvidenceError,match="SOURCE_PAIRED_GRID"):
        mod.bind_neutral14_durable_snapshot(bad,issued_at=cut,snapshot_sha=snapshot)

    # A caller cannot turn the historical source class into an original-issue
    # receipt by changing every mutable policy label, or deleting its class.
    all_flipped=copy.deepcopy(grouped)
    for _,e in all_flipped: e["source_policy"]="WHOLE_RUN_TERMINAL"
    with pytest.raises(mod.PriceEvidenceError,match="SOURCE_POLICY_CLASS_CONFLICT"):
        mod.bind_neutral14_durable_snapshot(all_flipped,issued_at=cut,snapshot_sha=snapshot)
    conflict=copy.deepcopy(grouped); conflict[0][1]["source_class"]="UNKNOWN"
    with pytest.raises(mod.PriceEvidenceError,match="SOURCE_POLICY_CLASS_CONFLICT"):
        mod.bind_neutral14_durable_snapshot(conflict,issued_at=cut,snapshot_sha=snapshot)
    for _,e in all_flipped: del e["source_class"]
    _,still_replay,_=mod.bind_neutral14_durable_snapshot(all_flipped,issued_at=cut,snapshot_sha=snapshot)
    assert still_replay["contract"]=="CN_NEUTRAL14_NATIVE_REPLAY_ONLY_v1"



def test_neutral14_prospective_graph_time_and_valid_zip_grid():
    """Offline synthetic bytes; prospective source candidate only, never issuance."""
    from scripts.cycle_navigator import price_input_attestation as mod
    from unittest.mock import patch
    import json,hashlib,io,zipfile,copy
    from dataclasses import replace
    from datetime import datetime,timedelta,timezone
    UTC=timezone.utc; issue=datetime(2026,12,22,2,15,tzinfo=UTC); end=issue.replace(minute=0); snap="c"*40
    stamp=lambda x:x.isoformat().replace("+00:00","Z")
    sha=lambda b:hashlib.sha256(b).hexdigest()
    git=lambda b:hashlib.sha1(b"blob "+str(len(b)).encode()+b"\x00"+b).hexdigest()
    wf=b"synthetic wf"; collector=b"synthetic collector"; action=b"synthetic action"
    with patch.object(mod,"_NEUTRAL14_WORKFLOWS",frozenset({git(wf)})), patch.object(mod,"_NEUTRAL14_COLLECTOR",git(collector)), patch.object(mod,"_NEUTRAL14_INTRADAY",git(action)):
        start_read=issue-timedelta(seconds=90); done=issue-timedelta(seconds=20)
        window=mod.Neutral14ProspectiveReadWindow(start_read,done,1_000_000_000,71_000_000_000,121_000_000_000)
        days=[]
        for i in range(29):
         day=datetime(2026,11,24,tzinfo=UTC)+timedelta(days=i); stop=min(day+timedelta(days=1),end); start=stop-timedelta(hours=26)
         retrieved=stop+timedelta(minutes=2); token=retrieved.strftime("HOURLY_SEQUENCE_%Y%m%dT%H%M%SZ_")+"0123456789ab"
         manifest_path=retrieved.strftime("03_DAILY_CAPTURE_LOGS/hourly/runs/%Y/%m/%d/%H%M%S_")+token+".json"
         path=day.strftime("03_DAILY_CAPTURE_LOGS/hourly/%Y/%m/%Y-%m-%d.csv")
         rows=["timestamp_utc,source_window_end_utc,spot_status,btc_open,btc_high,btc_low,btc_close,eth_open,eth_high,eth_low,eth_close"]
         for j in range(int((stop-day).total_seconds()/3600)):
          at=day+timedelta(hours=j); rows.append(f"{stamp(at)},{stamp(stop)},PASS,10,12,9,11,10,12,9,11")
         csv_bytes=("\n".join(rows)+"\n").encode()
         records=[]; zz=io.BytesIO()
         with zipfile.ZipFile(zz,"w") as z:
          for symbol in ("BTCUSDT","ETHUSDT"):
           raw=[]
           for j in range(26):
            at=int((start+timedelta(hours=j)).timestamp()*1000);raw.append([at,10,12,9,11,1,at+3599999,11,1,1,11,0])
           body=json.dumps(raw).encode();z.writestr(symbol+"_spot.json",body)
           records.append({"name":symbol+"_spot","venue":"BINANCE_SPOT","status":"PASS","row_count":26,"bytes":len(body),"sha256":sha(body),"url":f"https://data-api.binance.vision/api/v3/klines?symbol={symbol}&interval=1h&startTime={int(start.timestamp()*1000)}&endTime={int(stop.timestamp()*1000)-1}"})
         blob=zz.getvalue();rid=i+1; jid=1000+i; commit=f"{rid:040x}"; head="a"*40
         m={"run_id":token,"contract":"HOURLY_SEQUENCE_CAPTURE_v2_2","status":"COMPLETE","spot_status":"PASS","spot_venue":"BINANCE","forward_fill":False,"interpolation":False,"window_start_utc":stamp(start),"window_end_utc":stamp(stop),"retrieved_at_utc":stamp(retrieved),"requested_hours":26,"spot_complete_hours":26,"source_records":records,"permanent_outputs":[path],"permanent_output_receipts":[{"logical_path":"HOURLY_SEQUENCE_ROOT/"+path.split("/hourly/")[1],"bytes":len(csv_bytes),"raw_payload_sha256":sha(csv_bytes)}]}
         mb=json.dumps(m).encode();expected={"snapshot_sha":snap,"csv_path":path,"csv_blob_sha":git(csv_bytes),"manifest_path":manifest_path,"manifest_blob_sha":git(mb),"commit_sha":commit,"commit_subject":f"data: materialize hourly sequence {rid}"}
         at=lambda n:stamp(stop+timedelta(minutes=n))
         run={"id":rid,"path":".github/workflows/hourly-sequence-capture.yml","branch":"main","attempt":1,"head":head,"status":"completed","conclusion":"success","updated":at(12)}
         job={"id":jid,"run_id":rid,"run_attempt":1,"head_sha":head,"name":"sequence","status":"completed","conclusion":"success","completed_at":at(11),"steps":[{"name":"Commit compact hourly sequence with verified readback","status":"completed","conclusion":"success","started_at":at(9),"completed_at":at(10)}]}
         rb={"matched":True,"commit":commit,"run":rid,"push":at(9),"readback":at(10)}
         name=f"hourly-sequence-source-evidence-{rid}-1"; art={"id":rid+4000,"name":name,"bytes":len(blob),"sha256":sha(blob),"created_at":at(8)}
         metadata={"id":art["id"],"name":name,"size_in_bytes":len(blob),"digest":"sha256:"+sha(blob),"expired":False,"created_at":at(8),"workflow_run":{"id":rid,"head_sha":head}}
         expired=start_read>=stop+timedelta(minutes=8,days=14,seconds=1)
         fs=((path,git(csv_bytes)),(manifest_path,git(mb)))
         n=mod.Neutral14NativeRead(checkout_sha=head,checkout_log_excerpt=f"{at(1)} [command]/usr/bin/git log -1 --format=%H\n{at(1)} {head}",event_workflow_bytes=wf,checkout_workflow_bytes=wf,collector_bytes=collector,intraday_action_bytes=action,event_workflow_sha=git(wf),checkout_workflow_sha=git(wf),collector_sha=git(collector),intraday_action_sha=git(action),native_jobs=({"id":jid,"name":"sequence","run_id":rid,"status":"completed","conclusion":"success","steps":[(x,"success",None) for x in mod._NEUTRAL14_REQUIRED_STEPS]},{"id":jid+100,"name":"intraday","run_id":rid,"status":"completed","conclusion":"success","steps":[]},{"id":jid+200,"name":"notify","run_id":rid,"status":"completed","conclusion":"skipped"}),source_commit_sha=commit,source_commit_files=fs,source_snapshot_sha=snap,source_snapshot_files=fs,artifact_creation=art,artifact_metadata=() if expired else (metadata,),artifact_zip=None if expired else blob,observed_at=start_read,sibling_changed_paths=("04_MARKET_LEARNING/intraday_execution/LATEST.json",))
         days.append((csv_bytes,mb,expected,run,job,rb,n))
        def call(ds=days,w=window,cut=issue):return mod.prepare_neutral14_prospective_candidate(ds,window=w,issued_at=cut,snapshot_sha=snap)
        out=call()
        assert out["status"]=="PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE",out
        assert len(out["rows"])==1346 and len(out["day_evidence"])==29
        print("PROSPECTIVE_29_PASS",sum(x["raw_provider_bytes_reverified"] for x in out["day_evidence"]),len(out["rows"]))
        def bad(ds,w,cut,reason):
         r=call(ds,w,cut);assert r=={"status":"UNAVAILABLE_14D_ONLY","reason":reason},r;print("REJECT",reason)
        bad(days,replace(window,completed_monotonic_ns=122_000_000_000),issue,"SOURCE_PROSPECTIVE_TOTAL_DEADLINE")
        bad(days,replace(window,completed_monotonic_ns=20_000_000_000),issue,"SOURCE_PROSPECTIVE_CLOCK_DISAGREEMENT")
        bad(days,window,issue+timedelta(hours=1),"SOURCE_PROSPECTIVE_HOUR_ROLLOVER")
        bad(days,replace(window,completed_utc=issue+timedelta(seconds=1)),issue,"SOURCE_PROSPECTIVE_ISSUE_CLOCK")
        bad(days[:-1],window,issue,"SOURCE_DAY_COUNT")
        a=list(days);a[-1]=(*a[-1][:-1],replace(a[-1][-1],artifact_zip=None,artifact_metadata=()))
        bad(a,window,issue,"SOURCE_ARTIFACT_EXPIRY_UNPROVED")
        a=list(days);a[-1]=(*a[-1][:-1],replace(a[-1][-1],observed_at=issue+timedelta(seconds=1)))
        bad(a,window,issue,"SOURCE_PROSPECTIVE_OBSERVATION_CLOCK")
        a=list(days);a[-1]=(*a[-1][:3],dict(a[-1][3],updated=stamp(issue+timedelta(seconds=1))),*a[-1][4:])
        bad(a,window,issue,"SOURCE_PROSPECTIVE_OBSERVATION_CLOCK")
        try:mod.replay_neutral14_native_day(*days[-1],issued_at=issue);raise AssertionError("historical accepted prospective")
        except mod.PriceEvidenceError as e:assert str(e)=="SOURCE_ARTIFACT_OBSERVATION_CLOCK";print("REPLAY_BOUNDARY_UNCHANGED")
        
        # A self-consistent native digest is not proof of ZIP structure.
        a=list(days);n=a[-1][-1];malformed=b"not a zip"
        creation=dict(n.artifact_creation,bytes=len(malformed),sha256=sha(malformed))
        meta=dict(n.artifact_metadata[0],size_in_bytes=len(malformed),digest="sha256:"+sha(malformed))
        a[-1]=(*a[-1][:-1],replace(n,artifact_zip=malformed,artifact_creation=creation,artifact_metadata=(meta,)))
        bad(a,window,issue,"SOURCE_PROSPECTIVE_MALFORMED")
        # Replay convenience API cannot opt into the prospective clock class.
        try:
         mod.replay_neutral14_native_day(*days[-1],issued_at=issue,prospective_window=window)
         raise AssertionError("replay accepted a prospective window")
        except TypeError:
         print("REPLAY_PROSPECTIVE_ARGUMENT_REFUSED")

        # Outer status must agree with the exact terminal graph on prospective path.
        a=list(days);a[-1]=(*a[-1][:3],dict(a[-1][3],conclusion="failure"),*a[-1][4:])
        bad(a,window,issue,"SOURCE_PROSPECTIVE_OUTER_JOB_GRAPH_CONTRADICTION")
        a=list(days);a[-1]=(*a[-1][:3],dict(a[-1][3],conclusion="cancelled"),*a[-1][4:])
        bad(a,window,issue,"SOURCE_PROSPECTIVE_OUTER_JOB_GRAPH_CONTRADICTION")
        a=list(days);n=a[-1][-1];jobs=list(n.native_jobs)
        jobs[1]=dict(jobs[1],conclusion="cancelled",steps=[("Commit prospective observations","skipped",None)])
        cancelled=replace(n,native_jobs=tuple(jobs),sibling_changed_paths=())
        a[-1]=(*a[-1][:-1],cancelled)
        bad(a,window,issue,"SOURCE_PROSPECTIVE_OUTER_JOB_GRAPH_CONTRADICTION")
        a[-1]=(*a[-1][:3],dict(a[-1][3],conclusion="cancelled"),*a[-1][4:])
        r=call(a);assert r["status"]=="PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE";print("COHERENT_CANCELLED_GRAPH_PASS")
        # Measure actual monotonic completion in the transport seam, not a supplied
        # clock object; no external I/O, no source or owner token.
        import time
        def fast_mock(deadline):
         assert type(deadline) is int and deadline>=time.monotonic_ns()
         return days,snap
        raw,measured,ss=mod.measure_neutral14_read_only_batch(fast_mock)
        assert len(raw)==29 and ss==snap and measured.started_monotonic_ns<=measured.completed_monotonic_ns<=measured.deadline_monotonic_ns
        print("ACTUAL_MONOTONIC_READ_COMPLETION_PASS")
        def slow_mock(deadline):
         time.sleep(1.05);return days,snap
        try:mod.measure_neutral14_read_only_batch(slow_mock,limit_seconds=1);raise AssertionError("late transport accepted")
        except mod.PriceEvidenceError as e:assert str(e)=="SOURCE_PROSPECTIVE_TOTAL_DEADLINE";print("ACTUAL_MONOTONIC_TIMEOUT_REJECTED")
