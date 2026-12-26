"""Authenticate a completed week's original Binance spot OHLC input before CN issuance.

Read-only reuse of the existing Hourly Sequence writer and its 14-day raw
GitHub Actions evidence. No new collector, paid model invocation or publisher.
Raw provider bytes are processed in memory, never persisted in public outputs.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable

SOURCE_ROOT = Path("03_DAILY_CAPTURE_LOGS")
SPOT_PAIRS = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}
CONTRACT = "CN_ORIGINAL_SPOT_OHLC_ATTESTATION_v1"


class PriceEvidenceError(RuntimeError):
    pass


def _sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _clock(value: str) -> datetime:
    if not isinstance(value, str):
        raise PriceEvidenceError("SOURCE_CLOCK_MISSING")
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PriceEvidenceError("SOURCE_CLOCK_INVALID") from exc
    if at.utcoffset() is None:
        raise PriceEvidenceError("SOURCE_CLOCK_UNZONED")
    return at.astimezone(timezone.utc)


def _num(value) -> Decimal:
    try:
        d = Decimal(str(value))
        if not d.is_finite() or d <= 0:
            raise ValueError()
        return d
    except (InvalidOperation, ValueError) as exc:
        raise PriceEvidenceError("ORIGINAL_PRICE_INVALID") from exc


def _ohlc(value) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    row = tuple(_num(x) for x in value)
    if len(row) != 4 or row[2] > min(row[0], row[3]) or row[1] < max(row[0], row[3]):
        raise PriceEvidenceError("ORIGINAL_OHLC_INCONSISTENT")
    return row


@dataclass(frozen=True)
class OriginalSpotPriceProof:
    """Only produced by the read-only byte-verifying attestation function."""
    completed_week: str
    completed_capture_sha256: str
    weekly_ohlc_sha256: str
    verified_assets: tuple[str, ...]
    source_run_ids: tuple[int, ...]
    attested_at_utc: str

    def quote_for(self, asset: str) -> str | None:
        return "USDT" if asset in self.verified_assets else None

    def public_summary(self) -> dict:
        return {
            "contract": CONTRACT,
            "authority": "PREMODEL_SOURCE_PRICE_AND_UNIT_ONLY_NOT_FORECAST_ACCURACY",
            "completed_week": self.completed_week,
            "completed_capture_sha256": self.completed_capture_sha256,
            "weekly_ohlc_sha256": self.weekly_ohlc_sha256,
            "quote": {a: self.quote_for(a) or "UNAVAILABLE" for a in SPOT_PAIRS},
            "source_run_ids": list(self.source_run_ids),
            "attested_at_utc": self.attested_at_utc,
            "forecast_scoring_authority": False,
        }


def _run_id_from_original_commit(repo: Path, relative: Path) -> int:
    # Exact file history, not a moving latest pointer or an issue comment.
    cp = subprocess.run(
        ["git", "-C", str(repo), "log", "-1", "--format=%H%x00%cI%x00%s", "--", relative.as_posix()],
        capture_output=True, check=False, timeout=20)
    if cp.returncode != 0:
        raise PriceEvidenceError("ORIGINAL_RUN_GIT_HISTORY_UNAVAILABLE")
    try:
        sha, _, subject = cp.stdout.decode().strip().split("\x00", 2)
    except ValueError as exc:
        raise PriceEvidenceError("ORIGINAL_RUN_COMMIT_MISSING") from exc
    match = re.fullmatch(r"data: materialize hourly sequence (\d+)", subject)
    if not match or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise PriceEvidenceError("ORIGINAL_RUN_COMMIT_IDENTITY_INVALID")
    retained = subprocess.run(
        ["git", "-C", str(repo), "show", f"{sha}:{relative.as_posix()}"],
        capture_output=True, check=False, timeout=20)
    if retained.returncode or retained.stdout != (repo / relative).read_bytes():
        raise PriceEvidenceError("ORIGINAL_RUN_MANIFEST_CHANGED")
    return int(match.group(1))


class NoCrossHostBearerRedirect(urllib.request.HTTPRedirectHandler):
    """GitHub artifact storage redirects must never receive our GitHub token."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise PriceEvidenceError("SOURCE_ARTIFACT_UNSAFE_REDIRECT")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and (urllib.parse.urlsplit(newurl).netloc
                                       != urllib.parse.urlsplit(req.full_url).netloc):
            redirected.remove_header("Authorization")
            redirected.remove_header("Cookie")
        return redirected


def _github_artifact_zip(run_id: int, *, repo_full_name: str, token: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo_full_name) or not token:
        raise PriceEvidenceError("SOURCE_ARTIFACT_AUTH_UNAVAILABLE")
    base = f"https://api.github.com/repos/{repo_full_name}"
    def fetch(url: str, limit: int) -> bytes:
        request = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json", "Authorization": "Bearer " + token,
            "User-Agent": "CN-Original-OHLC-Proof/1"})
        try:
            with urllib.request.build_opener(NoCrossHostBearerRedirect()).open(request, timeout=20) as response:
                data = response.read(limit + 1)
        except Exception as exc:
            raise PriceEvidenceError("SOURCE_ARTIFACT_TRANSPORT_UNAVAILABLE") from exc
        if len(data) > limit:
            raise PriceEvidenceError("SOURCE_ARTIFACT_TOO_LARGE")
        return data
    listing = json.loads(fetch(f"{base}/actions/runs/{run_id}/artifacts?per_page=100", 500000))
    target = f"hourly-sequence-source-evidence-{run_id}-1"
    found = [a for a in listing.get("artifacts", []) if a.get("name") == target
             and not a.get("expired") and isinstance(a.get("id"), int)]
    if len(found) != 1:
        raise PriceEvidenceError("SOURCE_ARTIFACT_EXPIRED_OR_MISSING")
    return fetch(f"{base}/actions/artifacts/{found[0]['id']}/zip", 2000000)


def _original_bars(manifest: dict, zip_bytes: bytes, asset: str) -> dict[datetime, tuple[Decimal, Decimal, Decimal, Decimal]]:
    symbol = SPOT_PAIRS[asset]
    records = [r for r in manifest.get("source_records", []) if r.get("name") == symbol + "_spot"]
    if len(records) != 1:
        raise PriceEvidenceError("ORIGINAL_RAW_RECEIPT_MISSING")
    row = records[0]
    url = urllib.parse.urlsplit(str(row.get("url", "")))
    params = urllib.parse.parse_qs(url.query)
    if (row.get("status") != "PASS" or row.get("venue") != "BINANCE_SPOT"
            or url.scheme != "https" or url.netloc != "data-api.binance.vision"
            or url.path != "/api/v3/klines"
            or params.get("symbol") != [symbol] or params.get("interval") != ["1h"]):
        raise PriceEvidenceError("ORIGINAL_SPOT_PAIR_OR_QUOTE_UNVERIFIED")
    filename = symbol + "_spot.json"
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
            raw = archive.read(filename)
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        raise PriceEvidenceError("ORIGINAL_RAW_BYTES_MISSING") from exc
    if len(raw) > 100000 or _sha(raw) != row.get("sha256") or len(raw) != row.get("bytes"):
        raise PriceEvidenceError("ORIGINAL_RAW_RESPONSE_HASH_MISMATCH")
    try:
        candles = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise PriceEvidenceError("ORIGINAL_RAW_JSON_INVALID") from exc
    if not isinstance(candles, list) or len(candles) != row.get("row_count"):
        raise PriceEvidenceError("ORIGINAL_RAW_ROWCOUNT_INVALID")
    start = _clock(manifest["window_start_utc"])
    end = _clock(manifest["window_end_utc"])
    bars = {}
    for candle in candles:
        try:
            at = datetime.fromtimestamp(int(candle[0]) / 1000, tz=timezone.utc)
            price = _ohlc(candle[1:5])
        except (IndexError, TypeError, ValueError, OverflowError) as exc:
            raise PriceEvidenceError("ORIGINAL_RAW_CANDLE_INVALID") from exc
        if at.minute or at.second or at.microsecond or not start <= at < end or at in bars:
            raise PriceEvidenceError("ORIGINAL_RAW_TIME_WINDOW_INVALID")
        bars[at] = price
    return bars


def attest_completed_week(
    repo: Path, completed_year: int, completed_week: int, capture: dict, *,
    issued_at: datetime, token: str = "", repo_full_name: str = "",
    run_lookup: Callable[[Path], int] | None = None,
    artifact_loader: Callable[[int], bytes] | None = None,
) -> OriginalSpotPriceProof:
    """Authenticate original provider bytes AND exact 168 retained price rows.

    Inject run_lookup/artifact_loader only in offline tests. Both live paths use
    Git commit history and original Actions artifacts. A failure abstains, never
    manufactures an attestation from numeric source labels.
    """
    repo = repo.resolve()
    issued = issued_at.astimezone(timezone.utc)
    monday = datetime.combine(date.fromisocalendar(completed_year, completed_week, 1),
                              datetime.min.time(), timezone.utc)
    end = monday + timedelta(days=7)
    week_id = f"{completed_year:04d}-W{completed_week:02d}"
    if issued_at.utcoffset() is None or issued < end or not isinstance(capture, dict):
        raise PriceEvidenceError("SOURCE_ISSUE_OR_CAPTURE_CLOCK_INVALID")
    if (capture.get("iso_year"), capture.get("iso_week")) != (completed_year, completed_week):
        raise PriceEvidenceError("SOURCE_COMPLETED_WEEK_MISMATCH")
    rel = SOURCE_ROOT / "weekly" / str(completed_year) / f"W{completed_week:02d}" / "WEEKLY_HOURLY_ENRICHED.csv"
    if not (repo / rel).is_file():
        raise PriceEvidenceError("ORIGINAL_WEEKLY_PRICE_CSV_MISSING")
    rows = list(csv.DictReader((repo / rel).open(newline="", encoding="utf-8")))
    expected_times = [monday + timedelta(hours=i) for i in range(168)]
    if len(rows) != 168 or [_clock(r["timestamp_utc"]) for r in rows] != expected_times:
        raise PriceEvidenceError("ORIGINAL_WEEKLY_PRICE_TIMESTAMPS_INVALID")
    expected: dict[str, dict[datetime, tuple]] = {a: {} for a in SPOT_PAIRS}
    for at, row in zip(expected_times, rows):
        if row.get("spot_status") != "PASS":
            raise PriceEvidenceError("ORIGINAL_WEEKLY_SPOT_STATUS_INVALID")
        for asset in SPOT_PAIRS:
            p = asset.lower()
            expected[asset][at] = _ohlc([row[p+"_"+key] for key in ("open", "high", "low", "close")])
    # The model receives weekly summaries, not the 168 provider candles.
    # Authenticate those numeric summaries against the same 168 raw inputs.
    for asset in SPOT_PAIRS:
        items = list(expected[asset].values())
        supplied = ((capture.get("hourly_sequence") or {}).get(asset.lower()) or {}).get("week_range") or {}
        values = {"open": items[0][0], "close": items[-1][3],
                  "high": max(x[1] for x in items), "low": min(x[2] for x in items)}
        if any(_num(supplied.get(k)) != v for k, v in values.items()):
            raise PriceEvidenceError("MODEL_INPUT_WEEKLY_PRICE_FRAME_MISMATCH")
    # Select existing 26h capture runs with maximal forward coverage, no new reader.
    manifests = []
    root = repo / SOURCE_ROOT / "hourly" / "runs"
    for day_offset in range(8):
        day = monday + timedelta(days=day_offset)
        d = root / day.strftime("%Y/%m/%d")
        for path in d.glob("*.json") if d.is_dir() else ():
            try:
                m = json.loads(path.read_bytes())
                start, stop, captured = (_clock(m[key]) for key in
                    ("window_start_utc", "window_end_utc", "retrieved_at_utc"))
            except (OSError, KeyError, ValueError, TypeError, PriceEvidenceError):
                continue
            if (m.get("contract") == "HOURLY_SEQUENCE_CAPTURE_v2_2"
                    and m.get("spot_status") == "PASS" and start < stop
                    and stop <= captured <= issued and stop > monday and start < end):
                manifests.append((start, stop, path, m))
    selected = []
    cursor = monday
    while cursor < end:
        options = [x for x in manifests if x[0] <= cursor < x[1] and x not in selected]
        if not options:
            raise PriceEvidenceError("ORIGINAL_SOURCE_RUN_COVERAGE_GAP")
        winner = max(options, key=lambda x: x[1])
        selected.append(winner)
        cursor = winner[1]
        if len(selected) > 12:
            raise PriceEvidenceError("ORIGINAL_SOURCE_RUN_EXCESS")
    evidence = {asset: {} for asset in SPOT_PAIRS}
    failed = set()
    run_ids = []
    for _, _, path, manifest in selected:
        relative = path.relative_to(repo)
        run_id = (run_lookup or (lambda p: _run_id_from_original_commit(repo, p)))(relative)
        archive = (artifact_loader or (lambda rid: _github_artifact_zip(
            rid, repo_full_name=repo_full_name, token=token)))(run_id)
        run_ids.append(run_id)
        for asset in SPOT_PAIRS:
            if asset in failed:
                continue
            try:
                raw = _original_bars(manifest, archive, asset)
                for at, ohlc in raw.items():
                    if monday <= at < end:
                        if at in evidence[asset] and evidence[asset][at] != ohlc:
                            raise PriceEvidenceError("ORIGINAL_RAW_OVERLAP_CONFLICT")
                        evidence[asset][at] = ohlc
            except PriceEvidenceError:
                failed.add(asset)
    verified = tuple(a for a in SPOT_PAIRS if a not in failed and evidence[a] == expected[a])
    if not verified:
        raise PriceEvidenceError("ORIGINAL_RAW_TO_WEEKLY_OHLC_PROOF_MISSING")
    # Value-free canonical digest of the exact price units and source-week stream.
    normalized = [{"time": at.isoformat(), "assets": {
        a: [format(v.normalize(), "f") for v in expected[a][at]]
        for a in SPOT_PAIRS}} for at in expected_times]
    return OriginalSpotPriceProof(
        completed_week=week_id,
        completed_capture_sha256=_sha(_canonical(capture)),
        weekly_ohlc_sha256=_sha(_canonical(normalized)),
        verified_assets=verified,
        source_run_ids=tuple(run_ids),
        attested_at_utc=issued.isoformat().replace("+00:00", "Z"),
    )

def validate_neutral14_durable_day(csv_bytes, manifest_bytes, expected, run, job, readback, *, issued_at, source_policy="WHOLE_RUN_TERMINAL"):
    if source_policy != "WHOLE_RUN_TERMINAL":
        raise PriceEvidenceError("SOURCE_POLICY_REQUIRES_NATIVE_ADAPTER")
    try:
        return _validate_neutral14_durable_day(csv_bytes, manifest_bytes, expected, run, job, readback,
            issued_at=issued_at, source_policy=source_policy)
    except PriceEvidenceError:
        raise
    except (AttributeError,KeyError,TypeError,ValueError,OverflowError,OSError) as exc:
        raise PriceEvidenceError("SOURCE_ADAPTER_MALFORMED") from exc


def _validate_neutral14_durable_day(csv_bytes, manifest_bytes, expected, run, job, readback, *, issued_at, source_policy):
    """Read-only candidate: expected/native metadata must come from authenticated owner reads.
    Durable provider source receipts and Git bytes, NOT a raw-provider re-attestation.
    """
    import csv, io, math
    from datetime import timedelta
    def need(ok, reason):
        if not ok:
            raise PriceEvidenceError(reason)
    def git_blob(raw):
        return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    def ms(dt):
        return int(dt.timestamp() * 1000)
    need(issued_at.utcoffset() is not None, "ISSUE_CLOCK_UNZONED")
    cut = issued_at.astimezone(timezone.utc)
    need(source_policy in ("WHOLE_RUN_TERMINAL","NEUTRAL14_DURABLE_NATIVE_SOURCE_v1"), "SOURCE_POLICY_UNKNOWN")
    keys = {"snapshot_sha","csv_path","csv_blob_sha","manifest_path","manifest_blob_sha","commit_sha","commit_subject"}
    need(type(expected) is dict and set(expected)==keys, "SOURCE_PIN_SHAPE")
    need(all(isinstance(expected[k],str) and re.fullmatch(r"[a-f0-9]{40}",expected[k]) for k in ("snapshot_sha","csv_blob_sha","manifest_blob_sha","commit_sha")), "SOURCE_PIN_INVALID")
    match=re.fullmatch(r"03_DAILY_CAPTURE_LOGS/hourly/(\d{4})/(\d{2})/(\1-\2-\d{2})\.csv",expected["csv_path"])
    need(match is not None and expected["manifest_path"].startswith("03_DAILY_CAPTURE_LOGS/hourly/runs/") and expected["manifest_path"].endswith(".json"), "SOURCE_PATH_INVALID")
    need(isinstance(csv_bytes,bytes) and isinstance(manifest_bytes,bytes) and git_blob(csv_bytes)==expected["csv_blob_sha"] and git_blob(manifest_bytes)==expected["manifest_blob_sha"], "SOURCE_BLOB_MISMATCH")
    subject=re.fullmatch(r"data: materialize hourly sequence ([1-9]\d*)",expected["commit_subject"])
    need(subject is not None, "SOURCE_COMMIT_SUBJECT")
    native_id=int(subject[1])
    need(type(run.get("id")) is int and run["id"]==native_id and run.get("path")==".github/workflows/hourly-sequence-capture.yml" and run.get("branch")=="main" and type(run.get("attempt")) is int and run["attempt"]==1, "SOURCE_RUN_IDENTITY")
    need(type(job.get("run_id")) is int and job["run_id"]==native_id and job.get("run_attempt")==run["attempt"] and job.get("head_sha")==run.get("head") and job.get("name")=="sequence" and job.get("status")=="completed" and job.get("conclusion")=="success", "SOURCE_JOB_NOT_SUCCESS")
    steps=[x for x in job.get("steps",[]) if x.get("name")=="Commit compact hourly sequence with verified readback"]
    need(len(steps)==1 and steps[0].get("status")=="completed" and steps[0].get("conclusion")=="success", "SOURCE_READBACK_STEP_MISSING")
    step=steps[0]
    need(readback.get("matched") is True and readback.get("commit")==expected["commit_sha"] and readback.get("run")==native_id, "SOURCE_READBACK_IDENTITY")
    pushed,read_at=_clock(readback["push"]),_clock(readback["readback"])
    job_at=_clock(job["completed_at"])+timedelta(seconds=1)
    need(_clock(step["started_at"]) <= pushed <= read_at <= _clock(step["completed_at"])+timedelta(seconds=1) <= job_at <= cut, "SOURCE_READBACK_AFTER_CUT")
    if source_policy=="WHOLE_RUN_TERMINAL":
        need(run.get("status")=="completed" and run.get("conclusion")=="success" and _clock(run["updated"])+timedelta(seconds=1)<=cut,"WHOLE_RUN_NOT_SUCCESS_BY_CUT")
    manifest=json.loads(manifest_bytes)
    retrieved=_clock(manifest["retrieved_at_utc"])
    run_token=manifest.get("run_id")
    prefix=retrieved.strftime("HOURLY_SEQUENCE_%Y%m%dT%H%M%SZ_")
    need(isinstance(run_token,str) and re.fullmatch(re.escape(prefix)+r"[a-f0-9]{12}",run_token) is not None
         and expected["manifest_path"]==retrieved.strftime("03_DAILY_CAPTURE_LOGS/hourly/runs/%Y/%m/%d/%H%M%S_")+run_token+".json","SOURCE_MANIFEST_PATH_IDENTITY")
    need(manifest.get("contract")=="HOURLY_SEQUENCE_CAPTURE_v2_2" and manifest.get("status")=="COMPLETE" and manifest.get("spot_status")=="PASS" and manifest.get("spot_venue")=="BINANCE" and manifest.get("forward_fill") is False and manifest.get("interpolation") is False,"SOURCE_MANIFEST_CONTRACT")
    window_start,window_end,received=(_clock(manifest[k]) for k in ("window_start_utc","window_end_utc","retrieved_at_utc"))
    need(window_start<window_end<=received<=pushed,"SOURCE_MANIFEST_CLOCK")
    width=int((window_end-window_start).total_seconds()/3600)
    need(width==manifest.get("requested_hours")==manifest.get("spot_complete_hours") and width>0,"SOURCE_MANIFEST_COVERAGE")
    path=expected["csv_path"]
    logical="HOURLY_SEQUENCE_ROOT/"+path.split("/hourly/",1)[1]
    matches=[r for r in manifest.get("permanent_output_receipts",[]) if r.get("logical_path")==logical]
    need(path in manifest.get("permanent_outputs",[]) and len(matches)==1 and matches[0].get("bytes")==len(csv_bytes) and matches[0].get("raw_payload_sha256")==_sha(csv_bytes),"SOURCE_DURABLE_OUTPUT_HASH_MISMATCH")
    for symbol in SPOT_PAIRS.values():
        records=[r for r in manifest.get("source_records",[]) if r.get("name")==symbol+"_spot"]
        need(len(records)==1,"SOURCE_PAIR_RECORD_MISSING")
        r=records[0]; url=urllib.parse.urlsplit(str(r.get("url","")));params=urllib.parse.parse_qs(url.query)
        need(r.get("status")=="PASS" and r.get("venue")=="BINANCE_SPOT" and url.scheme=="https" and url.netloc=="data-api.binance.vision" and url.path=="/api/v3/klines" and params.get("symbol")==[symbol] and params.get("interval")==["1h"] and params.get("startTime")==[str(ms(window_start))] and params.get("endTime")==[str(ms(window_end)-1)] and r.get("row_count")==width and isinstance(r.get("sha256"),str) and re.fullmatch(r"[a-f0-9]{64}",r["sha256"]) and type(r.get("bytes")) is int and r["bytes"]>0,"SOURCE_PAIR_RECORD_INVALID")
    lines=csv_bytes.splitlines(keepends=True)
    need(len(lines)>1,"SOURCE_CSV_EMPTY")
    header=next(csv.reader([lines[0].decode("utf-8")]))
    need(len(header)==len(set(header)),"SOURCE_CSV_HEADER_DUPLICATE")
    rows=[]; previous=None
    for original in lines[1:]:
        cols=next(csv.reader([original.decode("utf-8")]))
        need(len(cols)==len(header),"SOURCE_CSV_ROW_SHAPE")
        row=dict(zip(header,cols)); at=_clock(row["timestamp_utc"])
        need(row.get("spot_status")=="PASS" and not at.minute and not at.second and not at.microsecond and at.strftime("%Y-%m-%d")==match[3] and window_start<=at<window_end and (previous is None or at==previous+timedelta(hours=1)),"SOURCE_CSV_CLOCK_OR_STATUS")
        source_end=_clock(row["source_window_end_utc"])
        need(at+timedelta(hours=1)<=source_end<=window_end,"SOURCE_ROW_WINDOW_CLOCK")
        previous=at; row_hash=_sha(original)
        for asset,symbol in SPOT_PAIRS.items():
            value=_ohlc([row[asset.lower()+"_"+k] for k in ("open","high","low","close")])[3]
            need(math.isfinite(float(value)) and float(value)>0,"SOURCE_CSV_PRICE_NONFINITE")
            rows.append({"symbol":symbol,"venue":"BINANCE_SPOT","quote":"USDT","open_ms":ms(at),"close_ms":ms(at)+3599999,"known_ms":ms(job_at),"close":float(value),"original_row_sha256":row_hash})
    evidence={**expected,"run_id":native_id,"run_attempt":run["attempt"],"job_id":job["id"],"known_ms":ms(job_at),"csv_sha256":_sha(csv_bytes),"manifest_sha256":_sha(manifest_bytes),"source_policy":source_policy,"raw_provider_bytes_reverified":False}
    return rows,evidence


def bind_neutral14_durable_snapshot(day_results, *, issued_at, snapshot_sha):
    """Assemble exact last 673 paired hours; every aggregate is replay-only.
    No prospective issue identity/clock provenance exists in this function.
    A separate authenticated original producer receipt is required before any
    neutral source proof may enter the original issuance path.
    """
    from datetime import timedelta
    if issued_at.utcoffset() is None: raise PriceEvidenceError("ISSUE_CLOCK_UNZONED")
    cut=int(issued_at.astimezone(timezone.utc).timestamp()*1000); hour=3600000; end=cut//hour*hour
    need=PriceEvidenceError
    if len(day_results)!=29: raise need("SOURCE_DAY_COUNT")
    records=[]; rows=[]
    for r,e in day_results:
        if e["snapshot_sha"]!=snapshot_sha or e["known_ms"]>cut: raise need("SOURCE_SNAPSHOT_BINDING")
        records.append(e);rows.extend(r)
    if len({e["csv_path"] for e in records})!=29: raise need("SOURCE_DAY_DUPLICATE")
    if len({e.get("source_policy") for e in records})!=1: raise need("SOURCE_POLICY_MIXED")
    policy=records[0].get("source_policy")
    if policy not in ("WHOLE_RUN_TERMINAL",NEUTRAL14_DURABLE_SOURCE_CLASS): raise need("SOURCE_POLICY_UNKNOWN")
    expected_class=NEUTRAL14_DURABLE_SOURCE_CLASS if policy==NEUTRAL14_DURABLE_SOURCE_CLASS else None
    if any(e.get("source_class")!=expected_class for e in records): raise need("SOURCE_POLICY_CLASS_CONFLICT")
    selected=[r for r in rows if end-673*hour<=r["open_ms"]<end]
    selected.sort(key=lambda r:(r["open_ms"],r["symbol"]))
    expected=[(t,symbol) for t in range(end-673*hour,end,hour) for symbol in ("BTCUSDT","ETHUSDT")]
    if [(r["open_ms"],r["symbol"]) for r in selected]!=expected: raise need("SOURCE_PAIRED_GRID")
    latest=max(records,key=lambda e:e["known_ms"])
    aggregate=sorted(records,key=lambda e:e["csv_path"])
    proof={"contract":"CN_NEUTRAL14_NATIVE_REPLAY_ONLY_v1","tape_sha256":_sha(_canonical(selected)),"original_receipt_sha256":_sha(_canonical(aggregate)),"cut_unix_ms":cut,"snapshot_sha":snapshot_sha,"run_id":latest["run_id"],"run_attempt":latest["run_attempt"],"snapshot_known_ms":latest["known_ms"]}
    return selected,proof,aggregate


# The durable-native source class is restricted to neutral 14D. It does not
# replace OriginalSpotPriceProof or authorize publication. These immutable
# inputs must be assembled by the independently authenticated native reader.
NEUTRAL14_DURABLE_SOURCE_CLASS = "NEUTRAL14_DURABLE_NATIVE_SOURCE_v1"
_NEUTRAL14_WORKFLOWS = frozenset({
    "9bbde88fe8ad403425e1939f08e9d5b8bfee0f3f",
    "5a77bbae46dfb43be029a9a31d58025c3ed9b744",
    "bf377aa11419a994377971c245449663f916f545",
})
_NEUTRAL14_COLLECTOR = "4a3bd2d824af6eb6586b86a4b998a1d322b02e55"
_NEUTRAL14_INTRADAY = "ec0ebac186b59ada8ba22a080458412812b3c486"
_NEUTRAL14_REQUIRED_STEPS = (
    "Run actions/checkout@v4", "Run actions/setup-python@v5",
    "Materialize last 26 completed hours", "Run actions/upload-artifact@v4",
    "Commit compact hourly sequence with verified readback",
)

@dataclass(frozen=True)
class Neutral14NativeRead:
    """Transport boundary: a native reader supplies exact observed records,
    not caller assertions of authenticity. This class itself is not a trust root."""
    checkout_sha: str
    checkout_log_excerpt: str
    event_workflow_bytes: bytes
    checkout_workflow_bytes: bytes
    collector_bytes: bytes
    intraday_action_bytes: bytes
    event_workflow_sha: str
    checkout_workflow_sha: str
    collector_sha: str
    intraday_action_sha: str
    native_jobs: tuple
    # Exact authenticated commit and immutable snapshot file-list reads.
    source_commit_sha: str
    source_commit_files: tuple
    source_snapshot_sha: str
    source_snapshot_files: tuple
    # Native creation log fields: exact name, ID, bytes, digest, completion clock.
    artifact_creation: dict
    artifact_metadata: tuple
    artifact_zip: bytes | None
    observed_at: datetime
    # Actual source sibling changed-path census, from native commits; [] for
    # canceled pre-commit sibling; None if unknown. Notify must be skipped.
    sibling_changed_paths: tuple | None

def _neutral14_native_day(csv_bytes, manifest_bytes, expected, run, job, readback, native, *, issued_at, prospective_window=None):
    """Pure evidence check, not an authenticated GitHub transport. Unwired."""
    def need(ok, reason):
        if not ok: raise PriceEvidenceError(reason)
    need(isinstance(native, Neutral14NativeRead), "SOURCE_NATIVE_RECORD_MISSING")
    need(isinstance(native.checkout_sha,str) and re.fullmatch(r"[a-f0-9]{40}",native.checkout_sha)
         and native.event_workflow_sha==native.checkout_workflow_sha
         and native.checkout_workflow_sha in _NEUTRAL14_WORKFLOWS
         and native.collector_sha==_NEUTRAL14_COLLECTOR
         and native.intraday_action_sha==_NEUTRAL14_INTRADAY,"SOURCE_NATIVE_CODE_UNADMITTED")
    def git_blob(body):
        need(isinstance(body,bytes),"SOURCE_NATIVE_CODE_BYTES")
        return hashlib.sha1(b"blob "+str(len(body)).encode()+b"\x00"+body).hexdigest()
    log=native.checkout_log_excerpt.splitlines()
    checkout=[i for i,line in enumerate(log) if "[command]/usr/bin/git log -1 --format=%H" in line]
    need(len(checkout)==1 and checkout[0]+1<len(log) and log[checkout[0]+1].split()[-1]==native.checkout_sha,"SOURCE_NATIVE_CHECKOUT_LOG_MISMATCH")
    need(git_blob(native.event_workflow_bytes)==native.event_workflow_sha and git_blob(native.checkout_workflow_bytes)==native.checkout_workflow_sha and git_blob(native.collector_bytes)==native.collector_sha and git_blob(native.intraday_action_bytes)==native.intraday_action_sha,"SOURCE_NATIVE_CODE_BLOB_MISMATCH")
    need(native.source_commit_sha==expected["commit_sha"] and native.source_snapshot_sha==expected["snapshot_sha"],"SOURCE_NATIVE_LINEAGE_IDENTITY")
    expected_paths=((expected["csv_path"],expected["csv_blob_sha"]),(expected["manifest_path"],expected["manifest_blob_sha"]))
    for observed in (native.source_commit_files,native.source_snapshot_files):
        need(len({p for p,_ in observed})==len(observed) and all(observed.count(pair)==1 for pair in expected_paths),"SOURCE_NATIVE_LINEAGE_PATH_CONFLICT")
    jobs=native.native_jobs
    need(len(jobs)==3 and sorted(j.get("name") for j in jobs)==["intraday","notify","sequence"],"SOURCE_NATIVE_JOB_CENSUS")
    seq=next(j for j in jobs if j["name"]=="sequence")
    sibling=next(j for j in jobs if j["name"]=="intraday")
    notify=next(j for j in jobs if j["name"]=="notify")
    need(len({j["id"] for j in jobs})==3 and all(j["run_id"]==run["id"] and j.get("run_attempt",run["attempt"])==run["attempt"] and j.get("head_sha",run["head"])==run["head"] and j["status"]=="completed" for j in jobs),"SOURCE_NATIVE_JOB_METADATA_CONFLICT")
    need(seq["id"]==job["id"] and seq["run_id"]==run["id"] and run["attempt"]==1
         and seq["conclusion"]=="success" and job["run_attempt"]==1,
         "SOURCE_NATIVE_SEQUENCE_IDENTITY")
    steps=seq["steps"]
    need(len({x[0] for x in steps})==len(steps) and all(sum(x[0]==name and x[1]=="success" for x in steps)==1 for name in _NEUTRAL14_REQUIRED_STEPS),
        "SOURCE_NATIVE_REQUIRED_STEP")
    need(notify["conclusion"]=="skipped" and sibling["run_id"]==run["id"] and notify["run_id"]==run["id"]
         and sibling["conclusion"] in ("success","cancelled"),
         "SOURCE_NATIVE_SIBLING_OR_VETO")
    need(native.sibling_changed_paths is not None and all(isinstance(p,str) and p.startswith("04_MARKET_LEARNING/intraday_execution/") for p in native.sibling_changed_paths),
         "SOURCE_NATIVE_SIBLING_PATH_UNKNOWN")
    if sibling["conclusion"]=="cancelled":
        need(not native.sibling_changed_paths and any(x[0]=="Commit prospective observations" and x[1]=="skipped" for x in sibling["steps"]),
            "SOURCE_NATIVE_CANCELED_SIBLING_NOT_CLOSED")
    created=native.artifact_creation
    name="hourly-sequence-source-evidence-"+str(run["id"])+"-"+str(run["attempt"])
    need(created["name"]==name and type(created["id"]) is int and created["id"]>0
         and type(created["bytes"]) is int and created["bytes"]>0 and re.fullmatch(r"[0-9a-f]{64}",created["sha256"])
         and _clock(created["created_at"])<=_clock(job["completed_at"]),"SOURCE_ARTIFACT_CREATION")
    need(native.observed_at.utcoffset() is not None,"SOURCE_ARTIFACT_OBSERVATION_CLOCK")
    if prospective_window is None:
        need(native.observed_at>=issued_at,"SOURCE_ARTIFACT_OBSERVATION_CLOCK")
    else:
        need(prospective_window.started_utc<=native.observed_at<=prospective_window.completed_utc<=issued_at
             and _clock(job["completed_at"])+timedelta(seconds=1)<=native.observed_at
             and run.get("status")=="completed" and _clock(run["updated"])+timedelta(seconds=1)<=native.observed_at,
             "SOURCE_PROSPECTIVE_OBSERVATION_CLOCK")
        require_graph=(run.get("conclusion")=="success" and sibling["conclusion"]=="success") or (run.get("conclusion")=="cancelled" and sibling["conclusion"]=="cancelled")
        need(require_graph,"SOURCE_PROSPECTIVE_OUTER_JOB_GRAPH_CONTRADICTION")
    raw_pairs={}
    if native.artifact_zip is not None:
        need(len(native.artifact_metadata)==1,"SOURCE_ARTIFACT_METADATA_COUNT")
        md=native.artifact_metadata[0]
        need(md["id"]==created["id"] and md["name"]==name and md["size_in_bytes"]==created["bytes"]
             and md["digest"]=="sha256:"+created["sha256"] and md["workflow_run"]["id"]==run["id"]
             and md["workflow_run"]["head_sha"]==run["head"] and md["expired"] is False
             and _clock(md["created_at"])<=_clock(job["completed_at"])
             and len(native.artifact_zip)==created["bytes"] and _sha(native.artifact_zip)==created["sha256"],"SOURCE_ARTIFACT_ZIP_MISMATCH")
        m=json.loads(manifest_bytes)
        with zipfile.ZipFile(io.BytesIO(native.artifact_zip)) as z:
            names=z.namelist()
            records={r["name"]+("" if r["name"].endswith("_spot") else "_okx")+".json":r for r in m["source_records"] if type(r.get("bytes")) is int and r.get("sha256")}
            need(len(names)==len(set(names)) and set(names)==set(records) and all("/" not in p and not p.startswith(".") for p in names)
                 and z.testzip() is None,"SOURCE_ARTIFACT_MEMBER_CENSUS")
            for p,r in records.items():
                body=z.read(p)
                need(len(body)==r["bytes"] and _sha(body)==r["sha256"],"SOURCE_ARTIFACT_RAW_RECEIPT")
        for a in SPOT_PAIRS:
            raw_pairs[a]=_original_bars(m,native.artifact_zip,a)
            with zipfile.ZipFile(io.BytesIO(native.artifact_zip)) as z:
                candles=json.loads(z.read(SPOT_PAIRS[a]+"_spot.json"))
                start=_clock(m["window_start_utc"]); end=_clock(m["window_end_utc"])
                expected_opens=list(range(int(start.timestamp()*1000),int(end.timestamp()*1000),3600000))
                need([c[0] for c in candles]==expected_opens and all(type(c[0]) is int and type(c[6]) is int and c[6]==c[0]+3599999 for c in candles),"SOURCE_RAW_GRID_MISMATCH")
        artifact_state="AVAILABLE_ZIP_BYTES_VERIFIED"
    else:
        need(not native.artifact_metadata and native.observed_at>=_clock(created["created_at"])+timedelta(days=14,seconds=1),
            "SOURCE_ARTIFACT_EXPIRY_UNPROVED")
        artifact_state="RETENTION_ELAPSED_NATIVE_RECEIPT_ONLY"
    rows,evidence=_validate_neutral14_durable_day(csv_bytes,manifest_bytes,expected,run,job,readback,
         issued_at=issued_at,source_policy=NEUTRAL14_DURABLE_SOURCE_CLASS)
    exact=earlier=0
    m=json.loads(manifest_bytes)
    for row in csv.DictReader(io.StringIO(csv_bytes.decode("utf-8"))):
        at=_clock(row["timestamp_utc"])
        if raw_pairs:
            for a in SPOT_PAIRS:
                need(at in raw_pairs[a] and tuple(Decimal(format(float(v),".12g")) for v in raw_pairs[a][at])==_ohlc([row[a.lower()+"_"+k] for k in ("open","high","low","close")]),"SOURCE_RAW_STORED_PRICE_MISMATCH")
            if _clock(row["source_window_end_utc"])==_clock(m["window_end_utc"]): exact+=1
            else: earlier+=1
    evidence.update({"source_class":NEUTRAL14_DURABLE_SOURCE_CLASS,"actual_checkout_sha":native.checkout_sha,
        "workflow_blob_sha":native.checkout_workflow_sha,"collector_blob_sha":native.collector_sha,
        "artifact_id":created["id"],"artifact_sha256":created["sha256"],"artifact_custody":artifact_state,
        "same_window_raw_pairs":exact,"earlier_window_corroborated_pairs":earlier,
        "raw_provider_bytes_reverified":bool(raw_pairs), "native_receipt_sha256":_sha(_canonical({
            "jobs":jobs,"artifact_creation":created,"artifact_metadata":native.artifact_metadata,
            "sibling_changed_paths":native.sibling_changed_paths,"source_commit_sha":native.source_commit_sha,
            "source_commit_files":native.source_commit_files,"source_snapshot_sha":native.source_snapshot_sha,
            "source_snapshot_files":native.source_snapshot_files}))})
    return rows,evidence

def replay_neutral14_native_day(csv_bytes, manifest_bytes, expected, run, job, readback, native, *, issued_at):
    """Only historical replay: no original issuance or score exists here."""
    try: return _neutral14_native_day(csv_bytes, manifest_bytes, expected, run, job, readback, native, issued_at=issued_at)
    except PriceEvidenceError: raise
    except (AttributeError,KeyError,TypeError,ValueError,OverflowError,OSError,zipfile.BadZipFile) as exc:
        raise PriceEvidenceError("SOURCE_NATIVE_MALFORMED") from exc

@dataclass(frozen=True)
class Neutral14ProspectiveReadWindow:
    """Native reader observation window, not a credential or issuance receipt.
    Caller must independently capture wall UTC and monotonic deadline from the
    actual authorized source reader. The reader completes BEFORE owner issue.
    """
    started_utc: datetime
    completed_utc: datetime
    started_monotonic_ns: int
    completed_monotonic_ns: int
    deadline_monotonic_ns: int

def prepare_neutral14_prospective_candidate(day_inputs, *, window, issued_at, snapshot_sha):
    """Detached, no issuer authority. Reject the 14D candidate only on timeout,
    rollover, stale/incomplete graph, or invalid source. Never alter 7D.
    day_inputs are exact native-read byte observations, not replay receipts.
    """
    def require(ok,reason):
        if not ok: raise PriceEvidenceError(reason)
    try:
        require(isinstance(window,Neutral14ProspectiveReadWindow)
             and all(x.utcoffset() is not None for x in (window.started_utc,window.completed_utc,issued_at))
             and window.started_utc<=window.completed_utc<=issued_at,"SOURCE_PROSPECTIVE_ISSUE_CLOCK")
        ns=(window.started_monotonic_ns,window.completed_monotonic_ns,window.deadline_monotonic_ns)
        require(all(type(x) is int and x>=0 for x in ns) and ns[0]<=ns[1]<=ns[2]
             and ns[2]-ns[0]<=120_000_000_000,"SOURCE_PROSPECTIVE_TOTAL_DEADLINE")
        wall_elapsed=(window.completed_utc-window.started_utc).total_seconds()*1_000_000_000
        require(abs(wall_elapsed-(ns[1]-ns[0]))<=2_000_000_000 and wall_elapsed<=ns[2]-ns[0]+2_000_000_000,
             "SOURCE_PROSPECTIVE_CLOCK_DISAGREEMENT")
        require(int(window.started_utc.timestamp())//3600==int(window.completed_utc.timestamp())//3600==int(issued_at.timestamp())//3600,
             "SOURCE_PROSPECTIVE_HOUR_ROLLOVER")
        require(len(day_inputs)==29,"SOURCE_DAY_COUNT")
        results=[_neutral14_native_day(*args,issued_at=issued_at,prospective_window=window) for args in day_inputs]
        rows,proof,aggregate=bind_neutral14_durable_snapshot(results,issued_at=issued_at,snapshot_sha=snapshot_sha)
        # Explicitly cannot be passed to the existing original candidate issuer.
        # An independently authenticated ORIGINAL preflight/issue binding is separate.
        prov={"contract":"CN_NEUTRAL14_NATIVE_PROSPECTIVE_INPUT_CANDIDATE_v1",
              "source_class":NEUTRAL14_DURABLE_SOURCE_CLASS,
              "actual_cut_unix_ms":proof["cut_unix_ms"],"snapshot_sha":proof["snapshot_sha"],
              "source_receipt_sha256":proof["original_receipt_sha256"],"tape_sha256":proof["tape_sha256"],
              "snapshot_known_ms":proof["snapshot_known_ms"],
              "read_started_utc":window.started_utc.isoformat(),
              "read_completed_utc":window.completed_utc.isoformat(),
              "elapsed_ns":ns[1]-ns[0],"deadline_ns":ns[2]-ns[0]}
        return {"status":"PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE","provenance":prov,"rows":rows,"day_evidence":aggregate}
    except (PriceEvidenceError,AttributeError,TypeError,KeyError,ValueError,OverflowError,OSError,zipfile.BadZipFile) as exc:
        reason=str(exc)
        return {"status":"UNAVAILABLE_14D_ONLY","reason":reason if re.fullmatch(r"[A-Z0-9_]+",reason) else "SOURCE_PROSPECTIVE_MALFORMED"}

def measure_neutral14_read_only_batch(read_batch, *, limit_seconds=120):
    """Transport seam: capture wall and monotonic clocks in this process, not
    from a transport response. read_batch must be the independently authorized
    native reader and enforce the supplied absolute monotonic deadline at each
    HTTP request; this final check catches overruns even after its last read.
    No token, publication or source authority is obtained by this wrapper.
    """
    import time
    if type(limit_seconds) is not int or not 1<=limit_seconds<=120:
        raise PriceEvidenceError("SOURCE_PROSPECTIVE_TOTAL_DEADLINE")
    started_utc=datetime.now(timezone.utc)
    started_ns=time.monotonic_ns()
    deadline=started_ns+limit_seconds*1_000_000_000
    day_inputs,snapshot_sha=read_batch(deadline)
    completed_ns=time.monotonic_ns()
    completed_utc=datetime.now(timezone.utc)
    if completed_ns<started_ns or completed_ns>deadline:
        raise PriceEvidenceError("SOURCE_PROSPECTIVE_TOTAL_DEADLINE")
    if completed_utc<started_utc:
        raise PriceEvidenceError("SOURCE_PROSPECTIVE_CLOCK_DISAGREEMENT")
    elapsed_wall=(completed_utc-started_utc).total_seconds()*1_000_000_000
    if abs(elapsed_wall-(completed_ns-started_ns))>2_000_000_000:
        raise PriceEvidenceError("SOURCE_PROSPECTIVE_CLOCK_DISAGREEMENT")
    if int(started_utc.timestamp())//3600!=int(completed_utc.timestamp())//3600:
        raise PriceEvidenceError("SOURCE_PROSPECTIVE_HOUR_ROLLOVER")
    return day_inputs,Neutral14ProspectiveReadWindow(started_utc,completed_utc,started_ns,completed_ns,deadline),snapshot_sha
