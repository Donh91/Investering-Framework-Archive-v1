#!/usr/bin/env python3
"""Mature immutable Strategic Compass checkpoints from governed hourly BTC/ETH evidence."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import stat
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

ROOT = Path("04_MARKET_LEARNING/handlekompas/strategic")
HOURLY = Path("03_DAILY_CAPTURE_LOGS/hourly")
CHECKPOINTS = {
    "21_30d": {"7d": 7, "14d": 14, "21d": 21, "30d": 30},
    "4_8w": {"14d": 14, "28d": 28, "42d": 42, "56d": 56},
}


def canon(v: Any) -> bytes:
    return (json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()


def parse_time(v: Any) -> datetime | None:
    if not isinstance(v, str):
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.utcoffset() is not None else None
    except ValueError:
        return None


def pct(a: Any, b: Any) -> float | None:
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or isinstance(a, bool) or isinstance(b, bool) or float(a) == 0:
        return None
    return (float(b) / float(a) - 1.0) * 100.0


def load_hourly(repo: Path, start: datetime, end: datetime) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    day = start.date()
    while day <= end.date():
        path = repo / HOURLY / f"{day:%Y/%m}/{day:%Y-%m-%d}.csv"
        if path.exists():
            try:
                for row in csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))):
                    t = parse_time(row.get("timestamp_utc"))
                    if t is None or t < start - timedelta(hours=2) or t > end + timedelta(hours=2):
                        continue
                    def num(key: str) -> float | None:
                        try:
                            return float(row[key]) if row.get(key) not in (None, "") else None
                        except (TypeError, ValueError):
                            return None
                    rows.append({"t": t, "btc": num("btc_close"), "eth": num("eth_close"), "ethbtc": num("ethbtc_close")})
            except Exception:
                pass
        day += timedelta(days=1)
    return sorted(rows, key=lambda x: x["t"])


def closest(rows: list[dict[str, Any]], target: datetime) -> dict[str, Any] | None:
    eligible = [r for r in rows if abs((r["t"] - target).total_seconds()) <= 7200]
    return min(eligible, key=lambda r: abs((r["t"] - target).total_seconds())) if eligible else None


def excursion(start: float | None, values: list[float]) -> tuple[float | None, float | None]:
    changes = [pct(start, v) for v in values] if start is not None else []
    finite = [v for v in changes if v is not None]
    return (max(finite), min(finite)) if finite else (None, None)


def direction_score(predicted: str, realized: float | None) -> dict[str, Any]:
    if predicted in {"UNAVAILABLE", "NO_EDGE", "MIXED"}:
        return {"result": "ABSTAINED", "correct": None, "predicted": predicted, "realized_pct": realized}
    if realized is None:
        return {"result": "UNAVAILABLE", "correct": None, "predicted": predicted, "realized_pct": None}
    if predicted == "SIDEWAYS":
        return {"result": "UNAVAILABLE_NO_REGISTERED_SIDEWAYS_TOLERANCE", "correct": None, "predicted": predicted, "realized_pct": realized}
    correct = realized > 0 if predicted == "UP" else realized < 0 if predicted == "DOWN" else None
    if correct is None:
        return {"result": "UNSUPPORTED", "correct": None, "predicted": predicted, "realized_pct": realized}
    return {"result": "CORRECT" if correct else "INCORRECT", "correct": correct, "predicted": predicted, "realized_pct": realized}



def asset_direction_scores(
    forecast: dict[str, Any], lane: str, btc_return: float | None, eth_return: float | None, ethbtc_return: float | None
) -> dict[str, Any]:
    if lane == "21_30d":
        return {
            "btc": direction_score(str(forecast.get("btc_direction") or "UNAVAILABLE"), btc_return),
            "eth": direction_score(str(forecast.get("eth_direction") or "UNAVAILABLE"), eth_return),
            "ethbtc": direction_score(str(forecast.get("ethbtc_direction") or "UNAVAILABLE"), ethbtc_return),
        }
    return {
        "btc": {"result": "UNAVAILABLE_NO_ASSET_SPECIFIC_FORECAST", "correct": None, "predicted": None, "realized_pct": btc_return},
        "eth": {"result": "UNAVAILABLE_NO_ASSET_SPECIFIC_FORECAST", "correct": None, "predicted": None, "realized_pct": eth_return},
        "ethbtc": {"result": "UNAVAILABLE_NO_ASSET_SPECIFIC_FORECAST", "correct": None, "predicted": None, "realized_pct": ethbtc_return},
    }


# CN issuer methods whose 21-30d directions are a hard-coded NO_EDGE (weekly_offline_issuer.py
# since c4412693, 2026-11-09). An abstention under them is a constant rule, not a forecast
# decision (Bridge CN-CALIBRATION-LOOP-AUDIT-20261203 section 7 item 6). Label only: the
# result stays ABSTAINED and nothing is rescored.
#
# CONTRACT: this set names the issuer METHOD, not the constant it emits. A change that makes the
# offline issuer's 21-30d call data-driven (CN repair item 3) MUST bump its issuer_method, so the
# new method is not in this set. As a second guard, abstention_label also requires the frozen call
# to equal CONSTANT_RULE_21_30D, so a data-driven call published under the old name is not
# labelled unless it happens to be all NO_EDGE. Pinned by
# tests/cycle_navigator/test_inert_scorer_labels.py::test_constant_rule_contract_names_the_method_and_the_constant.
CONSTANT_RULE_ISSUER_METHODS = frozenset({"CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1"})
CONSTANT_RULE_21_30D = {"direction": "NO_EDGE", "btc_direction": "NO_EDGE", "eth_direction": "NO_EDGE", "ethbtc_direction": "NO_EDGE"}
ABSTAIN_BY_CONSTANT_ISSUER_RULE = "ABSTAIN_BY_CONSTANT_ISSUER_RULE"


def cn_issuer_method(repo: Path, anchor: dict[str, Any]) -> tuple[str | None, str | None]:
    """The issuer method recorded in the source manifest next to the anchor's bound CN package."""
    rel = ((anchor.get("source_bindings") or {}).get("cycle_navigator") or {}).get("path")
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel or ".." in Path(rel).parts:
        return None, None
    manifest_rel = str(Path(rel).parent / "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json")
    try:
        manifest = json.loads((repo / manifest_rel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, manifest_rel
    method = manifest.get("issuer_method") if isinstance(manifest, dict) else None
    return (method if isinstance(method, str) else None), manifest_rel


def abstention_label(repo: Path, anchor: dict[str, Any], lane: str, direction_accuracy: dict[str, Any]) -> dict[str, Any] | None:
    """Label a 21-30d outcome whose every asset abstained because the CN issuer hard-codes NO_EDGE."""
    if lane != "21_30d" or not direction_accuracy:
        return None
    if any(not isinstance(x, dict) or x.get("result") != "ABSTAINED" for x in direction_accuracy.values()):
        return None
    frozen = anchor.get("strategic_21_30d") or {}
    if any(frozen.get(k) != value for k, value in CONSTANT_RULE_21_30D.items()):
        return None
    method, manifest_rel = cn_issuer_method(repo, anchor)
    if method not in CONSTANT_RULE_ISSUER_METHODS:
        return None
    return {
        "label": ABSTAIN_BY_CONSTANT_ISSUER_RULE,
        "cn_issuer_method": method,
        "cn_source_manifest_path": manifest_rel,
        "meaning": "The frozen 21-30d directions are NO_EDGE because the CN issuer hard-codes them. "
                   "The abstention carries no forecast information; read it as an inert scorer, not as abstention skill.",
    }


def checkpoint_role(lane: str, label: str) -> str:
    if (lane, label) in {("21_30d", "30d"), ("4_8w", "56d")}:
        return "FINAL_MATURITY"
    if (lane, label) in {("21_30d", "21d"), ("4_8w", "42d")}:
        return "STRATEGIC_CHECKPOINT"
    return "MONITOR_ONLY"


def mature(repo: Path, anchor_path: Path, lane: str, label: str, days: int, now: datetime) -> dict[str, Any] | None:
    anchor = json.loads(anchor_path.read_text())
    issued = parse_time(anchor.get("issued_at_utc"))
    if issued is None:
        return None
    target = issued + timedelta(days=days)
    if now < target:
        return None
    out = repo / ROOT / "outcomes" / issued.strftime("%Y/%m/%d") / f"{anchor['anchor_id']}_{label}.json"
    if out.exists():
        return {"status": "ALREADY_MATURED", "path": str(out.relative_to(repo))}

    rows = load_hourly(repo, issued, target)
    endpoint = closest(rows, target)
    if endpoint is None:
        return {"status": "PENDING_TARGET_EVIDENCE", "anchor_id": anchor.get("anchor_id"), "checkpoint": label}

    ref = anchor.get("market_reference") or {}
    btc0, eth0, ratio0 = ref.get("btc_usdt"), ref.get("eth_usdt"), ref.get("ethbtc")
    btc_r, eth_r, ratio_r = pct(btc0, endpoint.get("btc")), pct(eth0, endpoint.get("eth")), pct(ratio0, endpoint.get("ethbtc"))
    interval = [r for r in rows if issued <= r["t"] <= target]
    btc_mfe, btc_mae = excursion(btc0, [r["btc"] for r in interval if isinstance(r.get("btc"), (int, float))])
    eth_mfe, eth_mae = excursion(eth0, [r["eth"] for r in interval if isinstance(r.get("eth"), (int, float))])
    forecast = anchor["strategic_21_30d"] if lane == "21_30d" else anchor["cycle_4_8w"]
    structural_direction = str(forecast.get("direction") or "UNAVAILABLE")
    direction_accuracy = asset_direction_scores(forecast, lane, btc_r, eth_r, ratio_r)

    value = {
        "contract": "STRATEGIC_COMPASS_OUTCOME_v1",
        "scoring_contract": anchor.get("scoring_contract"),
        "anchor_id": anchor.get("anchor_id"),
        "forecast_path": str(anchor_path.relative_to(repo)),
        "lane": lane,
        "checkpoint": label,
        "checkpoint_role": checkpoint_role(lane, label),
        "target_at_utc": target.isoformat().replace("+00:00", "Z"),
        "target_observation_at_utc": endpoint["t"].isoformat().replace("+00:00", "Z"),
        "realized": {
            "btc_return_pct": btc_r, "eth_return_pct": eth_r, "ethbtc_return_pct": ratio_r,
            "btc_mfe_pct": btc_mfe, "btc_mae_pct": btc_mae,
            "eth_mfe_pct": eth_mfe, "eth_mae_pct": eth_mae,
        },
        "frozen_direction_fields": {
            "structural_direction": structural_direction,
            "btc_direction": forecast.get("btc_direction") if lane == "21_30d" else None,
            "eth_direction": forecast.get("eth_direction") if lane == "21_30d" else None,
            "ethbtc_direction": forecast.get("ethbtc_direction") if lane == "21_30d" else None,
        },
        "direction_accuracy": direction_accuracy,
        "unscored_dimensions": {
            "path_sequence": "PENDING_GOVERNED_PATH_SCORER",
            "regime_destination": "PENDING_GOVERNED_REGIME_OUTCOME_SERIES",
            "rotation_ladder": "PENDING_GOVERNED_CAP_BUCKET_OUTCOME_SERIES",
            "breadth_transmission": "PENDING_GOVERNED_BREADTH_OUTCOME_SERIES",
            "distribution_warning": "PENDING_GOVERNED_EVENT_SCORER",
        },
        "authority": {"portfolio_execution": False, "forecast_rewrite": False, "purpose": "POST_MATURITY_ACCOUNTABILITY_ONLY"},
    }
    # Not `label`: that is the checkpoint argument, returned in the run receipt below.
    constant_rule = abstention_label(repo, anchor, lane, direction_accuracy)
    if constant_rule:
        value["abstention_label"] = constant_rule
    value["outcome_sha256"] = hashlib.sha256(canon(value)).hexdigest()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(canon(value))
    return {"status": "MATURED", "path": str(out.relative_to(repo)), "anchor_id": anchor.get("anchor_id"), "checkpoint": label, "outcome_sha256": value["outcome_sha256"]}



# ORACLE A5: original settlement-owner adapter, no parallel price collector.
from scripts.learning.forecast_settlement_price_owner import parse_binance, binance_request
LEGS = {"BTC": ("BTCUSDT",), "ETH": ("ETHUSDT",), "ETHBTC": ("BTCUSDT", "ETHUSDT")}
from scripts.cycle_navigator.weekly_offline_issuer import STRATEGIC_TARGET_DAYS, STRATEGIC_TARGET_QUOTES as QUOTES, FIELD

def _oracle_time(value):
    if not isinstance(value, str) or not value.endswith('Z'):
        raise ValueError('ORACLE_UTC_REQUIRED')
    return datetime.fromisoformat(value[:-1] + '+00:00')

def _oracle_positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0

def preview_exact_target(bound, observations, *, as_of):
    """Use exact owner-bound CN target and existing settlement raw bytes.

    Caller must independently verify original publication and receipt provenance.
    No outcome file written, no official/canonical/scientific authority granted.
    """
    identity, forecast = bound['identity'], bound['forecast']
    asset, days = identity['asset'], identity['days']
    if asset not in LEGS or type(days) is not int or days not in STRATEGIC_TARGET_DAYS:
        raise ValueError('ORACLE_TARGET_UNSUPPORTED')
    freeze, package, issue = (identity[k] for k in ('freeze_sha256','package_sha256','machine_issue_number'))
    if any(not isinstance(x,str) or not re.fullmatch('[0-9a-f]{64}',x) for x in (freeze,package)) or type(issue) is not int or issue <= 0:
        raise ValueError('ORACLE_TARGET_IDENTITY')
    key=f'CN{issue}-{freeze}-{asset}-{days}d'
    if identity.get('target_key') != key or identity.get('quote') != QUOTES[asset] or identity.get('outcome_path') != f'outcomes/exact_targets_v2/{key}.json':
        raise ValueError('ORACLE_TARGET_IDENTITY')
    issued, target = map(_oracle_time,(identity['issue_at_utc'],identity['target_at_utc']))
    issue_s = issued.timestamp()
    if issue_s != int(issue_s) or target.timestamp() != ((int(issue_s)+3599)//3600)*3600 + days*86400:
        raise ValueError('ORACLE_TARGET_CLOCK')
    if type(forecast.get('target_unix')) is not int or forecast['target_unix'] != int(target.timestamp()):
        raise ValueError('ORACLE_TARGET_CLOCK')
    base_result={'target_key':key,'authority':'DESCRIPTIVE_PREVIEW_ONLY_NOT_OUTCOME_ADMISSION'}
    if forecast.get('status') == 'UNAVAILABLE':
        return {**base_result,'status':'ABSTAINED'}
    if forecast.get('status') != 'EXPERIMENTAL' or any(not _oracle_positive(forecast.get(k)) for k in ('flat_baseline','base','bear','bull')) or not forecast['bear'] <= forecast['base'] <= forecast['bull']:
        raise ValueError('ORACLE_FORECAST_INVALID')
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError('ORACLE_ASOF_UNZONED')
    if as_of < target:
        return {**base_result,'status':'PENDING_FUTURE_DUE'}
    if set(observations) != set(LEGS[asset]):
        return {**base_result,'status':'PENDING_EXACT_EVIDENCE'}
    prices, receipts = {}, {}
    expected_open=target-timedelta(minutes=1)
    expected_close=target-timedelta(milliseconds=1)
    for symbol in LEGS[asset]:
        row=observations[symbol]
        raw=row['raw']
        if not isinstance(raw,bytes) or not raw or len(raw)>100000 or hashlib.sha256(raw).hexdigest()!=row.get('raw_sha256'):
            raise ValueError('ORACLE_RAW_HASH_MISMATCH')
        received=_oracle_time(row['retrieved_at_utc'])
        if not target <= received <= as_of:
            raise ValueError('ORACLE_OBSERVATION_CLOCK')
        expected_url, owner_open = binance_request(symbol,target)
        if row.get('source_request_url') != expected_url or owner_open != expected_open:
            raise ValueError('ORACLE_REQUEST_IDENTITY_MISMATCH')
        obs=parse_binance(raw,symbol,target,expected_open)
        if (obs['instrument']!=symbol or obs['source']!='BINANCE_SPOT_MARKET_DATA_ONLY_KLINES' or obs['confirmed'] is not True
            or _oracle_time(obs['candle_open_utc'])!=expected_open or _oracle_time(obs['candle_close_utc'])!=expected_close):
            raise ValueError('ORACLE_EXACT_CANDLE_MISMATCH')
        prices[symbol]=obs['close']
        receipts[symbol]={'raw_sha256':row['raw_sha256'],'retrieved_at_utc':row['retrieved_at_utc'],'source':obs['source'],'source_request_url':expected_url,'instrument':symbol,'candle_open_utc':obs['candle_open_utc'],'candle_close_utc':obs['candle_close_utc'],'close':obs['close'],'raw_bytes':len(raw)}
    actual=prices['ETHUSDT']/prices['BTCUSDT'] if asset=='ETHBTC' else prices[LEGS[asset][0]]
    if not _oracle_positive(actual):
        raise ValueError('ORACLE_ACTUAL_INVALID')
    flat=forecast['flat_baseline']
    result={**base_result,'status':'EXACT_EVIDENCE_PREVIEW','quote':QUOTES[asset],'target_at_utc':identity['target_at_utc'],
        'forecast_package_sha256':package,'forecast_freeze_sha256':freeze,'source_receipts':receipts,'actual_close':actual,
        'model_abs_pct_error':abs(forecast['base']/actual-1)*100,
        'flat_abs_pct_error':abs(flat/actual-1)*100,
        'terminal_sensitivity_contains_actual':forecast['bear']<=actual<=forecast['bull']}
    if not all(math.isfinite(result[k]) for k in ('model_abs_pct_error','flat_abs_pct_error')):
        raise ValueError('ORACLE_ERROR_NONFINITE')
    return result

# ORACLE A6: write-once storage. Admission belongs to the original owner.
_KEY = re.compile(r'CN[1-9][0-9]*-[0-9a-f]{64}-(?:' + '|'.join(map(re.escape, QUOTES))
                  + r')-(?:' + '|'.join(map(str, STRATEGIC_TARGET_DAYS)) + r')d\Z')
_MAX = 262144

def _canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')

def prepare_outcome_bytes(outcome):
    """Deterministic serialization; the existing owner still owns admission."""
    if not isinstance(outcome, dict) or not isinstance(outcome.get('target_key'), str) or not _KEY.fullmatch(outcome['target_key']):
        raise ValueError('ORACLE_STORAGE_TARGET_KEY_INVALID')
    if 'outcome_sha256' in outcome:
        raise ValueError('ORACLE_STORAGE_RESERVED_HASH')
    result = dict(outcome)
    result['outcome_sha256'] = hashlib.sha256(_canonical(result)).hexdigest()
    body = _canonical(result)
    if len(body) > _MAX:
        raise ValueError('ORACLE_STORAGE_OVERSIZE')
    return body

def _dir_at(parent, name):
    try:
        os.mkdir(name, mode=0o755, dir_fd=parent)
        os.fsync(parent)
    except FileExistsError:
        pass
    return os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)

def _same_or_conflict(directory, name, body):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, 'rb') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size != len(body) or f.read(_MAX + 1) != body:
            raise FileExistsError('ORACLE_STORAGE_IMMUTABLE_COLLISION')
    return 'DUPLICATE_NOOP'

def persist_owner_admitted_outcome(root: Path, outcome):
    """Publish complete bytes once; refuse differing existing content.

    Only called after independently admitted publication and settlement evidence.
    Preview/pending/abstention results are never admissible storage inputs here.
    Root is the pre-existing trusted Strategic Compass directory on Ubuntu.
    """
    if not isinstance(outcome, dict) or outcome.get('status') != 'MATURED' or outcome.get('authority') != {'portfolio_execution': False, 'scientific_promotion': False, 'canonical_promotion': False}:
        raise ValueError('ORACLE_STORAGE_NONFINAL_OR_AUTHORITY_INVALID')
    body = prepare_outcome_bytes(outcome)
    name = outcome['target_key'] + '.json'
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    root_fd = os.open(os.fspath(root), flags)
    try:
        parent_fd = _dir_at(root_fd, 'outcomes')
        try:
            directory = _dir_at(parent_fd, 'exact_targets_v2')
            try:
                try:
                    return _same_or_conflict(directory, name, body)
                except FileNotFoundError:
                    pass
                tmp = '.oracle-' + uuid.uuid4().hex + '.tmp'
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=directory)
                try:
                    with os.fdopen(fd, 'wb') as f:
                        f.write(body)
                        f.flush()
                        os.fsync(f.fileno())
                    try:
                        os.link(tmp, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
                    except FileExistsError:
                        return _same_or_conflict(directory, name, body)
                    os.fsync(directory)
                    return 'CREATED'
                finally:
                    os.unlink(tmp, dir_fd=directory)
                    os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            os.close(parent_fd)
    finally:
        os.close(root_fd)

def _oracle_read(repo, path):
    from scripts.learning.strategic_compass import strict_object
    if path.is_symlink() or not path.resolve().is_relative_to(repo.resolve()):
        raise ValueError('ORACLE_SOURCE_PATH_INVALID')
    raw = path.read_bytes()
    return strict_object(raw), raw

def _oracle_bound_week(repo, pointer_path):
    from scripts.learning.strategic_compass import bound_cn_source, bind_forward_payload
    pointer, _ = _oracle_read(repo, pointer_path)
    path, package, package_sha = bound_cn_source(repo, pointer)
    if path.parent != pointer_path.parent:
        raise ValueError('ORACLE_HISTORICAL_POINTER_PATH_MISMATCH')
    _, freeze_raw = _oracle_read(repo, path.with_name('CYCLE_NAVIGATOR_FORECAST_FREEZE.json'))
    _, manifest_raw = _oracle_read(repo, path.with_name('CYCLE_NAVIGATOR_SOURCE_MANIFEST.json'))
    _, package_raw = _oracle_read(repo, path)
    bound = bind_forward_payload(package_raw, freeze_raw, manifest_raw,
        expected_package_sha=package_sha, expected_freeze_sha=pointer.get('forecast_freeze_sha256'))
    site, _ = _oracle_read(repo, path.with_name('CYCLE_NAVIGATOR_SITE_PUBLIC_FREEZE_RECEIPT.json'))
    if (site.get('contract') != 'CN_SITE_PUBLIC_FREEZE_RECEIPT_v1'
        or site.get('status') != 'SITE_FROZEN_SOURCE_OF_RECORD'
        or site.get('machine_issue_number') != package['issue_number']
        or site.get('public_issue_number') != package['public_issue_number']
        or site.get('frozen_unix') != package['generated_unix']
        or site.get('source_forecast_freeze_path') != str(path.with_name('CYCLE_NAVIGATOR_FORECAST_FREEZE.json').relative_to(repo))
        or site.get('source_forecast_freeze_sha256') != pointer['forecast_freeze_sha256']
        or site.get('source_manifest_sha256') != package.get('source_manifest_sha256')):
        raise ValueError('ORACLE_SITE_FREEZE_BINDING_INVALID')
    return bound

def _pinned_followup(repo, selector):
    """Explicit exact-freeze selector, not evidence of approval or custody."""
    match = re.fullmatch(r'([0-9]{4})-W([0-9]{2}):([0-9a-f]{64})', selector)
    if not match:
        raise ValueError('ORACLE_FOLLOWUP_SELECTOR_INVALID')
    year, week, digest = match.groups()
    datetime.fromisocalendar(int(year), int(week), 1)
    pointer = repo / '05_CYCLE_NAVIGATOR' / 'weekly' / year / ('W' + week) / 'CYCLE_NAVIGATOR_DELIVERY_POINTER.json'
    return pointer, digest


def run_exact_targets(repo, now, *, followup_freezes=()):

    """Due-only exact target census on historical CN bindings.

    Explicit diagnostic pins only, not admission. Automatic follow-up uses
    original Pages receipts via receipt_followup. Existing settlement evidence
    is forecast-bound; no invented source authority or score.
    """
    seen = set()
    rows = []
    selected = {}
    for selector in followup_freezes:
        pointer, digest = _pinned_followup(repo, selector)
        if selected.get(pointer) not in (None, digest):
            raise ValueError('ORACLE_FOLLOWUP_SELECTOR_CONFLICT')
        selected[pointer] = digest
    for pointer, expected_digest in sorted(selected.items()):

        try:
            if expected_digest is not None:
                pointer_doc, _ = _oracle_read(repo, pointer)
                if pointer_doc.get('forecast_freeze_sha256') != expected_digest:
                    raise ValueError('ORACLE_FOLLOWUP_FREEZE_PIN_MISMATCH')
            path = pointer.with_name('CYCLE_NAVIGATOR_MACHINE_PACKAGE.json')
            package, _ = _oracle_read(repo, path)
            if FIELD not in (package.get('forecast_freeze') or {}):
                if expected_digest is not None:
                    raise ValueError('ORACLE_FOLLOWUP_PAYLOAD_MISSING')
                continue
            bound = _oracle_bound_week(repo, pointer)
            for targets in bound['targets'].values():
                for target in targets.values():
                    identity = target['identity']
                    if expected_digest is not None and identity.get('freeze_sha256') != expected_digest:
                        raise ValueError('ORACLE_FOLLOWUP_FREEZE_PIN_MISMATCH')
                    key = identity['target_key']
                    if key in seen:
                        continue
                    seen.add(key)
                    if now < _oracle_time(identity['target_at_utc']):
                        continue
                    preview = preview_exact_target(target, {}, as_of=now)
                    if preview['status'] == 'PENDING_FUTURE_DUE':
                        continue
                    if preview['status'] == 'PENDING_EXACT_EVIDENCE':
                        preview['status'] = 'PENDING_ORIGINAL_SOURCE_ADMISSION'
                    rows.append(preview)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, OverflowError, RecursionError) as exc:
            code = str(exc)
            rows.append({'status': 'PENDING_ORIGINAL_SOURCE_BINDING', 'week': str(pointer.parent.relative_to(repo)),
                         'reason': code if re.fullmatch(r'ORACLE_[A-Z_]+', code) else 'ORACLE_SOURCE_BINDING_UNAVAILABLE'})
    return rows


# Read-only reuse of the original CN Pages receipt owner. Never enumerate
# historical weekly directories in the native job, or treat a receipt as
# settlement/scientific authority.
from scripts.cycle_navigator.attest_weekly_pages_delivery import (
    REPO as CN_RECEIPT_REPO, ISSUE as CN_RECEIPT_ISSUE, RECEIPT_CONTRACT,
)

def _receipt_api(path):
    import urllib.request
    # Public original repo, no new credential or paid provider. Fixed endpoint;
    # normal PR/local tests never invoke this native production route.
    if not re.fullmatch(r'issues/1593/comments\?per_page=100&page=[1-9][0-9]*|actions/runs/[1-9][0-9]*', path):
        raise ValueError('ORACLE_RECEIPT_API_PATH_INVALID')
    request = urllib.request.Request(
        'https://api.github.com/repos/' + CN_RECEIPT_REPO + '/' + path,
        headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'CN-original-outcome-writer'})
    with urllib.request.urlopen(request, timeout=8) as response:
        raw = response.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError('ORACLE_RECEIPT_API_OVERSIZE')
    return json.loads(raw)


def _receipt_documents():
    # The original issue is the index. Bounded pagination, never a partial
    # successful census if the safety limit or transport fails.
    rows = []
    for page in range(1, 21):
        batch = _receipt_api(f'issues/{CN_RECEIPT_ISSUE}/comments?per_page=100&page={page}')
        if not isinstance(batch, list) or len(batch) > 100:
            raise ValueError('ORACLE_RECEIPT_PAGE_INVALID')
        rows.extend(batch)
        if len(batch) < 100:
            return rows
    raise ValueError('ORACLE_RECEIPT_PAGE_LIMIT')


def _receipt_identity(comment, now):
    from scripts.learning.strategic_compass import strict_object
    body = comment.get('body')
    if not isinstance(body, str) or not body.startswith('<!-- ' + RECEIPT_CONTRACT + ':'):
        return None
    if (comment.get('user', {}).get('login') != 'github-actions[bot]'
        or comment.get('user', {}).get('id') != 41898282
        or comment.get('issue_url') != 'https://api.github.com/repos/' + CN_RECEIPT_REPO + '/issues/' + str(CN_RECEIPT_ISSUE)
        or type(comment.get('id')) is not int or comment['id'] <= 0
        or comment.get('created_at') != comment.get('updated_at')):
        raise ValueError('ORACLE_RECEIPT_PROVENANCE_INVALID')
    match = re.fullmatch(r'<!-- CN_MONDAY_PAGES_DELIVERY_v1:(20[0-9]{2}-W[0-9]{2}) -->\s+~~~json\s+(\{[^\n]+\})\s+~~~\s*', body)
    if not match:
        raise ValueError('ORACLE_RECEIPT_FORMAT_INVALID')
    week, raw = match.groups()
    proof = strict_object(raw.encode())
    if (proof.get('contract') != RECEIPT_CONTRACT or proof.get('status') != 'COMPLETE_VERIFIED'
        or proof.get('week') != week or proof.get('source_owner') != 'Archive #1516'
        or proof.get('closure_owner') != 'Archive #1593'
        or proof.get('authority') != 'PUBLIC_DELIVERY_ONLY_NO_FORECAST_SKILL_OR_PORTFOLIO_AUTHORITY'):
        raise ValueError('ORACLE_RECEIPT_CONTRACT_INVALID')
    year, number = map(int, week.split('-W'))
    monday = datetime.fromisocalendar(year, number, 1).replace(tzinfo=timezone.utc)
    issued, checked, posted = map(_oracle_time, (proof['original_issued_at_utc'],
                                                proof['cdn_checked_at_utc'], comment['created_at']))
    if not (monday <= issued < monday + timedelta(days=1)
            and issued <= checked <= issued + timedelta(hours=36)
            and checked <= posted <= now):
        raise ValueError('ORACLE_RECEIPT_CLOCK_INVALID')
    for key in ('public_issue_number', 'pages_run_id', 'asset_count_verified'):
        if type(proof.get(key)) is not int or proof[key] <= 0:
            raise ValueError('ORACLE_RECEIPT_IDENTITY_INVALID')
    if proof['asset_count_verified'] < 25 or not re.fullmatch('[0-9a-f]{40}', proof.get('site_checkout_sha') or '') \
            or not re.fullmatch('[0-9a-f]{64}', proof.get('source_freeze_sha256') or ''):
        raise ValueError('ORACLE_RECEIPT_HASH_INVALID')
    public_path = f'data/public-freezes/{year}/W{number:02d}/CN{proof["public_issue_number"]}_PUBLIC_FREEZE.json'
    cdn = proof.get('source_to_cdn_sha256')
    if (not isinstance(cdn, dict) or set(cdn) != {'data/latest.json','data/publication-lineage.json',public_path}
        or any(not isinstance(v,str) or not re.fullmatch('[0-9a-f]{64}', v) for v in cdn.values())):
        raise ValueError('ORACLE_RECEIPT_CDN_BINDING_INVALID')
    return proof, issued, checked, posted


def _receipt_run(proof, checked, posted):
    run = _receipt_api('actions/runs/' + str(proof['pages_run_id']))
    started, ended = map(_oracle_time, (run['run_started_at'], run['updated_at']))
    if (run.get('id') != proof['pages_run_id'] or run.get('workflow_id') != 356736773
        or run.get('path') != '.github/workflows/cycle-navigator-pages.yml'
        or run.get('name') != 'Deploy Cycle Navigator to GitHub Pages'
        or run.get('head_branch') != 'main' or run.get('head_sha') != proof['site_checkout_sha']
        or run.get('repository',{}).get('full_name') != CN_RECEIPT_REPO
        or run.get('head_repository',{}).get('full_name') != CN_RECEIPT_REPO
        or run.get('status') != 'completed' or run.get('conclusion') != 'success'
        or not started <= checked <= posted <= ended):
        raise ValueError('ORACLE_RECEIPT_RUN_MISMATCH')


def _historical_bytes(repo, commit, relative):
    import subprocess
    # Exact immutable ancestor, no fetch, checkout, credential access, or
    # working-tree rewrite. Existing outcome workflow checks out full history.
    if not re.fullmatch('[0-9a-f]{40}', commit) or not re.fullmatch(
            r'05_CYCLE_NAVIGATOR/weekly/20[0-9]{2}/W[0-9]{2}/CYCLE_NAVIGATOR_[A-Z_]+\.json', relative):
        raise ValueError('ORACLE_RECEIPT_HISTORY_PATH_INVALID')
    raw = subprocess.check_output(['git', 'show', commit + ':' + relative], cwd=repo,
                                  stderr=subprocess.DEVNULL, timeout=5)
    if len(raw) > 2_000_000:
        raise ValueError('ORACLE_RECEIPT_HISTORY_OVERSIZE')
    return raw


def _receipt_ancestor(repo, commit):
    import subprocess
    if subprocess.run(['git', 'merge-base', '--is-ancestor', commit, 'HEAD'], cwd=repo,
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5).returncode:
        raise ValueError('ORACLE_RECEIPT_NOT_MAIN_ANCESTOR')


def _receipt_frozen_targets(repo, comment, now):
    from scripts.learning.strategic_compass import strict_object, bind_forward_payload
    identity = _receipt_identity(comment, now)
    if identity is None:
        return None
    proof, issued, checked, posted = identity
    commit = proof['site_checkout_sha']
    _receipt_ancestor(repo, commit)
    year, week = proof['week'].split('-W')
    prefix = f'05_CYCLE_NAVIGATOR/weekly/{year}/W{week}/'
    def read(name):
        relative = prefix + 'CYCLE_NAVIGATOR_' + name + '.json'
        raw = _historical_bytes(repo, commit, relative)
        return strict_object(raw), raw, relative
    freeze, freeze_raw, freeze_path = read('FORECAST_FREEZE')
    # A legitimate ordinary CN publication is not an ORACLE cohort. No
    # target preview or score, no additional report key for W50.
    if hashlib.sha256(freeze_raw).hexdigest() != proof['source_freeze_sha256']:
        raise ValueError('ORACLE_RECEIPT_FREEZE_HASH_MISMATCH')
    if FIELD not in freeze:
        return None
    _receipt_run(proof, checked, posted)
    pointer, _, _ = read('DELIVERY_POINTER')
    package, package_raw, package_path = read('MACHINE_PACKAGE')
    manifest, manifest_raw, manifest_path = read('SOURCE_MANIFEST')
    site, _, _ = read('SITE_PUBLIC_FREEZE_RECEIPT')
    freeze_sha = proof['source_freeze_sha256']
    package_sha = hashlib.sha256(package_raw).hexdigest()
    manifest_sha = hashlib.sha256(manifest_raw).hexdigest()
    issue, public = pointer.get('issue_number'), proof['public_issue_number']
    if (type(issue) is not int or issue <= 0
        or pointer.get('contract') != 'CYCLE_NAVIGATOR_DELIVERY_POINTER_v1'
        or pointer.get('week_dir') != prefix.rstrip('/')
        or (pointer.get('iso_year'), pointer.get('iso_week')) != (int(year), int(week))
        or pointer.get('public_issue_number') != public
        or pointer.get('machine_package_sha256') != package_sha
        or pointer.get('forecast_freeze_sha256') != freeze_sha
        or package.get('issue_number') != issue or package.get('public_issue_number') != public
        or package.get('source_manifest_sha256') != manifest_sha
        or package.get('generated_unix') != int(issued.timestamp())
        or (manifest.get('target_iso_year'), manifest.get('target_iso_week')) != (int(year), int(week))
        or manifest.get('issue_number') != issue or manifest.get('public_issue_number') != public
        or site.get('contract') != 'CN_SITE_PUBLIC_FREEZE_RECEIPT_v1'
        or site.get('status') != 'SITE_FROZEN_SOURCE_OF_RECORD'
        or site.get('forecast_week') != proof['week']
        or site.get('machine_issue_number') != issue or site.get('public_issue_number') != public
        or site.get('frozen_unix') != int(issued.timestamp())
        or site.get('source_forecast_freeze_path') != freeze_path
        or site.get('source_forecast_freeze_sha256') != freeze_sha
        or site.get('source_manifest_sha256') != manifest_sha):
        raise ValueError('ORACLE_RECEIPT_SOURCE_BINDING_MISMATCH')
    # Refuse rewritten current freeze/manifest bytes, even if a replacement
    # package or pointer supplies a freshly calculated digest.
    for relative, expected in ((freeze_path, freeze_sha), (manifest_path, manifest_sha)):
        _, current = _oracle_read(repo, repo / relative)
        if hashlib.sha256(current).hexdigest() != expected:
            raise ValueError('ORACLE_RECEIPT_CURRENT_SOURCE_CHANGED')
    bound = bind_forward_payload(package_raw, freeze_raw, manifest_raw,
                                 expected_package_sha=package_sha, expected_freeze_sha=freeze_sha)
    return {'receipt_id': comment['id'], 'week': proof['week'], 'pages_run_id': proof['pages_run_id'],
            'site_checkout_sha': proof['site_checkout_sha'],
            'machine_issue_number': issue, 'public_issue_number': public,
            'freeze_sha256': freeze_sha, 'manifest_sha256': manifest_sha, 'package_sha256': package_sha,
            'issued_at_utc': proof['original_issued_at_utc'], 'first_verified_at_utc': proof['cdn_checked_at_utc'],
            'targets': bound['targets']}


# Extension of the original price owner, not a second source or forecast cohort.
from scripts.learning import forecast_settlement_price_owner as settlement_owner

ORACLE_EVIDENCE_CONTRACT = 'FORECAST_SETTLEMENT_ORACLE_EVIDENCE_v1'
ORACLE_SETTLEMENT_CONTRACT = 'FORECAST_SETTLEMENT_ORACLE_EXACT_TARGET_TIME_v1'


def oracle_settlement_binding(cohort, bound):
    identity = bound['identity']
    publication = {k: cohort[k] for k in (
        'receipt_id', 'week', 'pages_run_id', 'site_checkout_sha',
        'machine_issue_number', 'public_issue_number', 'freeze_sha256',
        'manifest_sha256', 'package_sha256', 'issued_at_utc', 'first_verified_at_utc')}
    for key in ('machine_issue_number', 'public_issue_number', 'freeze_sha256', 'package_sha256'):
        if identity[key] != publication[key]:
            raise ValueError('ORACLE_SETTLEMENT_PUBLICATION_MISMATCH')
    if any(type(publication[k]) is not int or publication[k] <= 0 for k in (
            'receipt_id', 'pages_run_id', 'machine_issue_number', 'public_issue_number')):
        raise ValueError('ORACLE_SETTLEMENT_PUBLICATION_ID_INVALID')
    if any(not isinstance(publication[k], str) or not re.fullmatch('[0-9a-f]{64}', publication[k])
           for k in ('freeze_sha256', 'manifest_sha256', 'package_sha256')):
        raise ValueError('ORACLE_SETTLEMENT_PUBLICATION_HASH_INVALID')
    if not re.fullmatch('[0-9a-f]{40}', publication['site_checkout_sha']):
        raise ValueError('ORACLE_SETTLEMENT_CHECKOUT_INVALID')
    issued, verified, target = map(_oracle_time, (publication['issued_at_utc'],
        publication['first_verified_at_utc'], identity['target_at_utc']))
    year, week, _ = issued.isocalendar()
    if (publication['week'] != f'{year}-W{week:02d}' or issued != _oracle_time(identity['issue_at_utc'])
            or not issued <= verified <= issued + timedelta(hours=36) or verified >= target):
        raise ValueError('ORACLE_SETTLEMENT_PUBLICATION_CLOCK_INVALID')
    return {**publication, 'target_key': identity['target_key'], 'target_at_utc': identity['target_at_utc'],
            'asset': identity['asset'], 'quote': identity['quote'],
            'forecast_sha256': settlement_owner.digest(bound['forecast'])}


def _read_owner_oracle_settlement(repo, binding, *, as_of, authenticated_custody=None):
    # The original owner must independently authenticate admission and source
    # custody, not return a self-hashed JSON file as proof of authorization.
    # Absent reviewed owner extension means no live settlement, by design.
    try:
        from scripts.learning.forecast_settlement_price_owner import read_verified_oracle_settlement
    except ImportError:
        return None
    return read_verified_oracle_settlement(
        repo, binding, as_of=as_of, authenticated_custody=authenticated_custody)


def _admitted_oracle_outcome(bound, binding, owner_proof, *, as_of):
    """Consume only a proof from the original owner's verified accessor.

    This is an integrity/semantic validator, not independent source admission.
    No caller-controlled path, HTTP request, or legacy forecast-ID relabeling.
    """
    receipt, raw_legs = owner_proof
    fields = {'contract', 'owner_contract', 'settlement_contract_version', 'oracle_binding',
              'admission', 'legs', 'authority', 'evidence_sha256'}
    if (not isinstance(receipt, dict) or set(receipt) != fields
            or receipt['contract'] != ORACLE_EVIDENCE_CONTRACT
            or receipt['owner_contract'] != settlement_owner.OWNER_CONTRACT
            or receipt['settlement_contract_version'] != ORACLE_SETTLEMENT_CONTRACT
            or settlement_owner.digest(receipt['oracle_binding']) != settlement_owner.digest(binding)
            or receipt['authority'] != settlement_owner.AUTHORITY
            or any(v is not False for v in receipt['authority'].values())):
        raise ValueError('ORACLE_SETTLEMENT_RECEIPT_INVALID')
    if settlement_owner.digest({k:v for k,v in receipt.items() if k != 'evidence_sha256'}) != receipt['evidence_sha256']:
        raise ValueError('ORACLE_SETTLEMENT_EVIDENCE_HASH_MISMATCH')
    admission = receipt['admission']
    if (not isinstance(admission, dict) or set(admission) != {'receipt_id', 'receipt_sha256'}
            or type(admission['receipt_id']) is not int or admission['receipt_id'] <= 0
            or not re.fullmatch('[0-9a-f]{64}', admission['receipt_sha256'])):
        raise ValueError('ORACLE_SETTLEMENT_ADMISSION_INVALID')
    expected = set(LEGS[binding['asset']])
    if (not isinstance(raw_legs, dict) or not isinstance(receipt['legs'], dict)
            or set(raw_legs) != expected or set(receipt['legs']) != expected):
        raise ValueError('ORACLE_SETTLEMENT_LEG_SET_INVALID')
    observations = {}
    target = _oracle_time(binding['target_at_utc'])
    for symbol in sorted(expected):
        leg, raw = receipt['legs'][symbol], raw_legs[symbol]
        if (not isinstance(leg, dict) or set(leg) != {'source_id', 'source_instrument',
                'source_candle_open_utc', 'source_candle_close_utc', 'source_candle_confirmed',
                'source_request_url', 'source_raw_sha256', 'source_raw_bytes', 'source_retrieved_at_utc'}
                or leg['source_id'] != 'BINANCE_SPOT_MARKET_DATA_ONLY_KLINES'
                or leg['source_instrument'] != symbol or leg['source_candle_confirmed'] is not True
                or _oracle_time(leg['source_candle_open_utc']) != target - timedelta(minutes=1)
                or _oracle_time(leg['source_candle_close_utc']) != target - timedelta(milliseconds=1)
                or not isinstance(raw, bytes) or type(leg['source_raw_bytes']) is not int
                or len(raw) != leg['source_raw_bytes']):
            raise ValueError('ORACLE_SETTLEMENT_LEG_INVALID')
        observations[symbol] = {'raw': raw, 'raw_sha256': leg['source_raw_sha256'],
            'retrieved_at_utc': leg['source_retrieved_at_utc'], 'source_request_url': leg['source_request_url']}
    preview = preview_exact_target(bound, observations, as_of=as_of)
    if preview['status'] != 'EXACT_EVIDENCE_PREVIEW':
        raise ValueError('ORACLE_SETTLEMENT_PREVIEW_NOT_MATURE')
    return {**preview, 'contract': 'ORACLE_EXACT_TARGET_OUTCOME_v1', 'status': 'MATURED',
            'authority': {'portfolio_execution': False, 'scientific_promotion': False, 'canonical_promotion': False},
            'publication_binding': binding, 'forecast': bound['forecast'],
            'settlement_evidence_sha256': receipt['evidence_sha256'], 'settlement_admission': admission}


def settle_receipt_target(repo, cohort, bound, *, as_of, authenticated_custody=None):
    preview = preview_exact_target(bound, {}, as_of=as_of)
    publication = {k:v for k,v in cohort.items() if k != 'targets'}
    if preview['status'] != 'PENDING_EXACT_EVIDENCE':
        return {**preview, 'publication_binding': publication}
    pending = {**preview, 'status': 'PENDING_ORIGINAL_SOURCE_ADMISSION', 'publication_binding': publication}
    try:
        binding = oracle_settlement_binding(cohort, bound)
        kwargs = {} if authenticated_custody is None else {"authenticated_custody": authenticated_custody}
        proof = _read_owner_oracle_settlement(repo, binding, as_of=as_of, **kwargs)
        if proof is None:
            return pending
        outcome = _admitted_oracle_outcome(bound, binding, proof, as_of=as_of)
        storage = persist_owner_admitted_outcome(repo / ROOT, outcome)
        return {**outcome, 'storage_status': storage}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, OverflowError) as exc:
        # Do not let an optional evidence rejection interrupt legacy maturation.
        code = str(exc)
        return {**pending, 'reason': code if re.fullmatch(r'ORACLE_[A-Z_]+', code)
                else 'ORACLE_OWNER_EVIDENCE_REJECTED'}


def receipt_followup(repo, now, comments, *, authenticated_custody=None, rotation_slot=None):
    # Native hourly scheduling may rotate work, but never confer custody or
    # claim prior inspection. Imported/diagnostic calls keep legacy ordering.
    if rotation_slot is not None and (type(rotation_slot) is not int or rotation_slot < 0):
        raise ValueError('ORACLE_CUSTODY_ROTATION_SLOT_INVALID')
    # No new register: immutable receipt ID + original week and freeze.
    # Conflicting receipts for a week are never resolved by choosing latest.
    candidates = {}
    conflicts = set()
    for comment in comments:
        try:
            cohort = _receipt_frozen_targets(repo, comment, now)
            if cohort is None:
                continue
            week = cohort['week']
            if week in candidates and candidates[week] != cohort:
                conflicts.add(week)
            candidates[week] = cohort
        except Exception as exc:
            # Isolate all optional source errors from the legacy maturity job.
            # Do not print response bodies, paths or credentials.
            print('ORACLE_RECEIPT_UNAVAILABLE:' + type(exc).__name__, file=sys.stderr)
    selected, seen = [], set()
    for week, cohort in sorted(candidates.items()):
        if week in conflicts:
            print('ORACLE_RECEIPT_CONFLICT', file=sys.stderr)
            continue
        for targets in cohort['targets'].values():
            for target in targets.values():
                identity = target['identity']
                key = identity['target_key']
                if key in seen or now < _oracle_time(identity['target_at_utc']):
                    continue
                seen.add(key)
                selected.append((cohort, target))
    order = list(range(len(selected)))
    if rotation_slot is not None and len(order) > 1:
        # Keep the stride coprime to this fixed cohort size: on consecutive
        # UTC hourly slots every key eventually starts a fresh read budget.
        # Prefer a stride near the typical six-read capacity; missed slots
        # and a changing cohort are not coverage evidence or a guarantee.
        stride = min(10, len(order) - 1)
        while math.gcd(stride, len(order)) != 1:
            stride -= 1
        start = (rotation_slot * stride) % len(order)
        order = order[start:] + order[:start]
    results = [None] * len(selected)
    for idx in order:
        cohort, target = selected[idx]
        # Even exhausted/deferred targets remain visible in the report.
        # The original owner independently verifies every attempted target.
        results[idx] = settle_receipt_target(repo, cohort, target, as_of=now,
                                             authenticated_custody=authenticated_custody)
    return results


def _native_receipt_followup(repo, now, *, authenticated_custody=None, rotation_slot=None):
    # Separate, explicitly governed continuation switch. New issuance can
    # remain off while admitted frozen targets are followed. Do not enable
    # this switch before original-owner admission/release; do not retire it
    # while admitted targets are outstanding. Default-off performs no API reads.
    if not (os.environ.get('CN_ORACLE_RECEIPT_FOLLOWUP') == '1'
            and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('GITHUB_REPOSITORY') == CN_RECEIPT_REPO
            and os.environ.get('GITHUB_WORKFLOW') == 'Official Compass Outcomes'
            and os.environ.get('GITHUB_REF') == 'refs/heads/main'
            and os.environ.get('GITHUB_EVENT_NAME') in ('schedule', 'workflow_dispatch')):
        return []
    try:
        kwargs = {} if rotation_slot is None else {"rotation_slot": rotation_slot}
        return receipt_followup(repo, now, _receipt_documents(),
                                authenticated_custody=authenticated_custody, **kwargs)
    except Exception as exc:
        print('ORACLE_RECEIPT_FOLLOWUP_UNAVAILABLE:' + type(exc).__name__, file=sys.stderr)
        return []


def _native_cli_custody(repo, now):
    """Construct only the existing owner's verifier in its exact native job.

    Environment values select a reviewed transport, never settlement authority.
    Keep the read budget and attempt policy fixed; no fallback to unpinned data.
    Return None on a refused optional lane, leaving legacy maturity untouched.
    """
    env = os.environ
    if now.utcoffset() is None or now > datetime.now(timezone.utc):
        print('ORACLE_CUSTODY_NATIVE_CLOCK_REFUSED', file=sys.stderr)
        return None
    if not (env.get('CN_ORACLE_RECEIPT_FOLLOWUP') == '1'
            and env.get('GITHUB_ACTIONS') == 'true'
            and env.get('GITHUB_REPOSITORY') == CN_RECEIPT_REPO
            and env.get('GITHUB_WORKFLOW') == 'Official Compass Outcomes'
            and env.get('GITHUB_WORKFLOW_REF') == CN_RECEIPT_REPO + '/.github/workflows/compass-outcomes.yml@refs/heads/main'
            and env.get('GITHUB_REF') == 'refs/heads/main'
            and env.get('GITHUB_JOB') == 'mature'
            and env.get('GITHUB_EVENT_NAME') in ('schedule', 'workflow_dispatch')
            and env.get('GITHUB_RUN_ATTEMPT') == '1'
            and re.fullmatch(r'[1-9][0-9]*', env.get('GITHUB_RUN_ID', ''))
            and re.fullmatch(r'[0-9a-f]{40}', env.get('GITHUB_SHA', ''))
            and env.get('GITHUB_WORKSPACE')):
        print('ORACLE_CUSTODY_NATIVE_CONTEXT_REFUSED', file=sys.stderr)
        return None
    try:
        workspace = Path(env['GITHUB_WORKSPACE']).resolve(strict=True)
    except (OSError, RuntimeError):
        print('ORACLE_CUSTODY_NATIVE_CONTEXT_REFUSED', file=sys.stderr)
        return None
    if workspace != repo:
        print('ORACLE_CUSTODY_NATIVE_CONTEXT_REFUSED', file=sys.stderr)
        return None
    try:
        from scripts.oracle.custody_readers_v1 import consumer_custody
        reader = consumer_custody(repo, event_sha=env['GITHUB_SHA'], max_reads=60)
        if reader.api is None:
            print('ORACLE_CUSTODY_SNAPSHOT_REFUSED', file=sys.stderr)
            return None
        return reader
    except Exception as exc:
        # Optional integration failure must not stop legacy outcome maturity.
        # Never echo exception payloads, environment or remote bodies.
        print('ORACLE_CUSTODY_NATIVE_UNAVAILABLE:' + type(exc).__name__, file=sys.stderr)
        return None


def main(*, authenticated_custody=None, native_cli=False) -> None:
    # The explicit script entrypoint may construct the reviewed owner transport.
    # The verifier still decides authority; imported callers retain their injected seam.
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", type=Path, default=Path.cwd())
    ap.add_argument("--now-utc")
    ap.add_argument("--followup-freeze", action="append", default=[], metavar="YYYY-Www:SHA256",
                    help="Read back a specific previously frozen target even when issuance is off; no admission authority")
    args = ap.parse_args()
    repo = args.repo_root.resolve()
    now = parse_time(args.now_utc) if args.now_utc else datetime.now(timezone.utc).replace(microsecond=0)
    if now is None:
        raise SystemExit("invalid_now")
    anchors = repo / ROOT / "anchors"
    results: list[dict[str, Any]] = []
    if anchors.exists():
        for anchor in sorted(anchors.rglob("SC-*.json")):
            for lane, checkpoints in CHECKPOINTS.items():
                for label, days in checkpoints.items():
                    result = mature(repo, anchor, lane, label, days, now)
                    if result:
                        results.append(result)
    report = {"contract": "STRATEGIC_COMPASS_MATURITY_RUN_v1",
              "generated_at_utc": now.isoformat().replace("+00:00", "Z"), "results": results}
    # Receipt-driven followup has its own default-off owner switch, independent
    # of new-issuance opt-in. No historical weekly glob in the native job.
    # Retain explicit diagnostic pins without granting publication authority.
    reader = None
    if native_cli and authenticated_custody is None and os.environ.get('CN_ORACLE_RECEIPT_FOLLOWUP') == '1':
        reader = _native_cli_custody(repo, now)
        followup = [] if reader is None else _native_receipt_followup(
            repo, now, authenticated_custody=reader,
            rotation_slot=int(now.timestamp()) // 3600)
        if reader is not None:
            print(reader.summary(), file=sys.stderr)
    else:
        followup = _native_receipt_followup(repo, now, authenticated_custody=authenticated_custody)
    if args.followup_freeze:
        explicit = run_exact_targets(repo, now, followup_freezes=args.followup_freeze)
        known = {row.get("target_key") for row in followup}
        followup.extend(row for row in explicit if row.get("target_key") not in known)
    if followup or args.followup_freeze:
        report["exact_targets_v2"] = followup
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main(native_cli=True)
