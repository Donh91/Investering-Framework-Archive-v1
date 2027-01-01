#!/usr/bin/env python3
"""PROJECT ORACLE #722: ORACLE settlement-evidence producer (offline, default-off).

For one binding (the exact dict strategic_compass_outcomes.oracle_settlement_binding
returns), observe the last fully closed Binance 1m candle [target-60s, target-1ms]
per leg with the ORIGINAL owner request and parser (binance_request, parse_binance),
and write, once:

  research/framework_memory/settlement_evidence/oracle/<target_key>.json
  research/framework_memory/settlement_raw/oracle/<target_key>/<SYMBOL>.json

in exactly the FORECAST_SETTLEMENT_ORACLE_EVIDENCE_v1 format that
read_verified_oracle_settlement(...) on main reads, plus the per-run
ORACLE_SETTLEMENT_PRODUCED_v1 list, bound to the run attempt, that the staging
and custody receipt steps read (custody_receipt_v1.parse_produced). ETHBTC is
two synchronized legs, never the direct ETHBTC instrument.

What this module does NOT contain: a production price client, a publication
reader, or any network call. Price bytes come from an injected KlineSource.
The `produce` CLI refuses unless CN_ORACLE_RECEIPT_FOLLOWUP is exactly "1"; only
then does it delegate to the R2/R3 caller (production_runner_v1), which accepts
only the exact Official Compass Outcomes `mature` job on main, attempt 1. The
switch is '0' on main and the workflow wiring is an unapplied owner-gated patch
(research/oracle/custody_transport_a/README.md).

A produced file has no authority on its own: it settles nothing until a
run-bound ORACLE_SETTLEMENT_RECEIPT_v1 for it verifies, and the existing owner
reader and consumer re-validate every field.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import stat
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.learning import forecast_settlement_price_owner as owner  # noqa: E402
from scripts.oracle import custody_receipt_v1 as custody  # noqa: E402

UTC = timezone.utc
PRODUCER_VERSION = custody.PRODUCER_VERSION
PRODUCED_CONTRACT = custody.PRODUCED_CONTRACT
EVIDENCE_ROOT = custody.EVIDENCE_ROOT        # equal to the owner's, pinned by tests
RAW_ROOT = custody.RAW_ROOT
LEGS = custody.LEGS
SOURCE_ID = "BINANCE_SPOT_MARKET_DATA_ONLY_KLINES"
EVIDENCE_LIMIT = custody.EVIDENCE_LIMIT
RAW_LIMIT = custody.RAW_LIMIT
MAX_TARGETS = 64
LEG_KEYS = frozenset({"source_id", "source_instrument", "source_candle_open_utc", "source_candle_close_utc",
                      "source_candle_confirmed", "source_request_url", "source_raw_sha256", "source_raw_bytes",
                      "source_retrieved_at_utc"})

ERROR_CODES = frozenset({
    "ORACLE_PRODUCER_ARGUMENT_INVALID",
    "ORACLE_PRODUCER_BINDING_SCHEMA_INVALID",
    "ORACLE_PRODUCER_BINDING_INVALID",
    "ORACLE_PRODUCER_NOT_DUE",
    "ORACLE_PRODUCER_ADMISSION_INVALID",
    "ORACLE_PRODUCER_TARGET_NOT_MINUTE_ALIGNED",
    "ORACLE_PRODUCER_SOURCE_UNAVAILABLE",
    "ORACLE_PRODUCER_REQUEST_MISMATCH",
    "ORACLE_PRODUCER_REQUEST_REPEATED",
    "ORACLE_PRODUCER_RAW_INVALID",
    "ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID",
    "ORACLE_PRODUCER_OBSERVATION_BEFORE_TARGET",
    "ORACLE_PRODUCER_OBSERVATION_AFTER_AS_OF",
    "ORACLE_PRODUCER_SOURCE_REJECTED",
    "ORACLE_PRODUCER_CANDLE_MISMATCH",
    "ORACLE_PRODUCER_EVIDENCE_OVERSIZE",
    "ORACLE_PRODUCER_PRODUCED_INVALID",
    "ORACLE_PRODUCER_RAW_HASH_MISMATCH",
    "ORACLE_PRODUCER_DUPLICATE_TARGET",
    "ORACLE_PRODUCER_TOO_MANY_TARGETS",
    "ORACLE_PRODUCER_STORAGE_ROOT_MISSING",
    "ORACLE_PRODUCER_WRITE_CONFLICT",
    "ORACLE_PRODUCER_WRITE_FAILED",
    "ORACLE_PRODUCER_EXISTING_EVIDENCE_INVALID",
    "ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED",
    "ORACLE_PRODUCER_RECEIPT_CENSUS_FAILED",
    "ORACLE_PRODUCER_FAILED",
})


class ProducerError(ValueError):
    """Typed fail-closed refusal; str(error) is exactly the code."""

    def __init__(self, code: str):
        if code not in ERROR_CODES:
            code = "ORACLE_PRODUCER_FAILED"
        super().__init__(code)
        self.code = code


def _require(ok: Any, code: str) -> None:
    if not ok:
        raise ProducerError(code)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _aware(value: Any) -> bool:
    return isinstance(value, datetime) and value.utcoffset() is not None


# ------------------------------------------------------------------------------------------------ source interface
@dataclass(frozen=True)
class KlineResponse:
    """What a source returns for one exact owner request URL."""

    request_url: str
    raw: bytes
    retrieved_at: datetime   # timezone-aware; when the bytes were received


class KlineSource(Protocol):
    """GET-only source of original Binance spot 1m kline bytes for ONE exact URL
    built by owner.binance_request. Implementations must not retry with another
    URL, rewrite bytes or invent a retrieval time. The production adapter (over
    the owner's existing transport) is deliberately NOT in this module."""

    def get(self, request_url: str) -> KlineResponse: ...


# ------------------------------------------------------------------------------------------------ pure producer
@dataclass(frozen=True)
class ProducedSettlement:
    target_key: str
    binding_sha256: str
    evidence_path: str
    evidence_bytes: bytes
    raw: tuple[tuple[str, str, bytes], ...]   # (symbol, path, bytes), in leg order

    def raw_by_symbol(self) -> dict[str, bytes]:
        return {symbol: payload for symbol, _, payload in self.raw}


def validate_binding(binding: Any, as_of: datetime) -> tuple[datetime, tuple[str, ...]]:
    """The original owner's own binding validation (schema, target key, clocks)."""
    _require(isinstance(binding, Mapping) and set(binding) == owner._ORACLE_BINDING_KEYS,
             "ORACLE_PRODUCER_BINDING_SCHEMA_INVALID")
    _require(_aware(as_of), "ORACLE_PRODUCER_ARGUMENT_INVALID")
    try:
        return owner._oracle_validate_binding(dict(binding), as_of)
    except ValueError:
        raise ProducerError("ORACLE_PRODUCER_BINDING_INVALID") from None


def admission_for_publication(binding: Mapping[str, Any], publication: Any,
                              expected: custody.ExpectedCustody = custody.COMPASS_OUTCOMES_RECEIPTS) -> dict:
    """Admission v1, computed exactly as the custody verifier recomputes it."""
    try:
        return custody.check_publication_admission(publication, expected, binding)
    except custody.CustodyError:
        raise ProducerError("ORACLE_PRODUCER_ADMISSION_INVALID") from None


def _check_admission(binding: Mapping[str, Any], admission: Any) -> dict:
    _require(isinstance(admission, Mapping) and set(admission) == {"receipt_id", "receipt_sha256"}
             and type(admission["receipt_id"]) is int and admission["receipt_id"] == binding["receipt_id"]
             and custody._hex(admission["receipt_sha256"], 64), "ORACLE_PRODUCER_ADMISSION_INVALID")
    return {"receipt_id": admission["receipt_id"], "receipt_sha256": admission["receipt_sha256"]}


class AcquisitionClock:
    """Trusted runner clock, distinct from the fixed due/replay cutoff (CP036, #2479/7539288487).

    A truthful live source stamps its receipt AFTER the cutoff, so `retrieved <= as_of` alone
    refuses every live read. With this clock each read is bounded instead by two samples of
    one non-decreasing UTC clock that starts at the cutoff: started <= retrieved <= upper.
    Only a reviewed live runner may pass one (R2); without it (replay, tests) behaviour is
    unchanged. A local clock is not authenticated provenance: custody still checks the job
    and step windows."""

    def __init__(self, cutoff: datetime, read: Callable[[], datetime]):
        _require(_aware(cutoff) and callable(read), "ORACLE_PRODUCER_ARGUMENT_INVALID")
        self._last = cutoff.astimezone(UTC)
        self._read = read

    def sample(self) -> datetime:
        try:
            now = self._read()
            _require(_aware(now), "ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID")
            now = now.astimezone(UTC)
            _require(now >= self._last, "ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID")
        except ProducerError:
            raise
        except Exception:
            raise ProducerError("ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID") from None
        self._last = now
        return now


def observe_leg(symbol: str, target: datetime, source: KlineSource, *, as_of: datetime,
                observation_clock: AcquisitionClock | None = None) -> tuple[dict, bytes]:
    """One exact closed-minute observation through the original owner request and parser."""
    _require(_aware(as_of) and _aware(target), "ORACLE_PRODUCER_ARGUMENT_INVALID")
    _require(as_of >= target, "ORACLE_PRODUCER_NOT_DUE")
    _require(observation_clock is None or isinstance(observation_clock, AcquisitionClock),
             "ORACLE_PRODUCER_ARGUMENT_INVALID")
    url, opened = owner.binance_request(symbol, target)
    _require(opened == target - timedelta(minutes=1), "ORACLE_PRODUCER_TARGET_NOT_MINUTE_ALIGNED")
    started = observation_clock.sample() if observation_clock is not None else None
    _require(started is None or started >= as_of, "ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID")
    try:
        response = source.get(url)
    except ProducerError:
        raise
    except Exception:
        raise ProducerError("ORACLE_PRODUCER_SOURCE_UNAVAILABLE") from None
    _require(isinstance(response, KlineResponse), "ORACLE_PRODUCER_SOURCE_UNAVAILABLE")
    _require(response.request_url == url, "ORACLE_PRODUCER_REQUEST_MISMATCH")
    raw = response.raw
    _require(isinstance(raw, bytes) and 0 < len(raw) <= RAW_LIMIT, "ORACLE_PRODUCER_RAW_INVALID")
    _require(_aware(response.retrieved_at), "ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID")
    retrieved = response.retrieved_at.astimezone(UTC)
    _require(retrieved >= target, "ORACLE_PRODUCER_OBSERVATION_BEFORE_TARGET")
    upper = as_of if observation_clock is None else observation_clock.sample()
    _require(started is None or retrieved >= started, "ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID")
    _require(retrieved <= upper, "ORACLE_PRODUCER_OBSERVATION_AFTER_AS_OF")
    try:
        obs = owner.parse_binance(raw, symbol, target, opened)
    except owner.SettlementSourceError:
        raise ProducerError("ORACLE_PRODUCER_SOURCE_REJECTED") from None
    _require(obs["source"] == SOURCE_ID and obs["instrument"] == symbol and obs["confirmed"] is True
             and owner.parse_dt(obs["candle_open_utc"]) == opened
             and owner.parse_dt(obs["candle_close_utc"]) == target - timedelta(milliseconds=1),
             "ORACLE_PRODUCER_CANDLE_MISMATCH")
    leg = {"source_id": obs["source"], "source_instrument": symbol,
           "source_candle_open_utc": obs["candle_open_utc"], "source_candle_close_utc": obs["candle_close_utc"],
           "source_candle_confirmed": True, "source_request_url": url, "source_raw_sha256": _sha256(raw),
           "source_raw_bytes": len(raw), "source_retrieved_at_utc": owner.iso(retrieved)}
    return leg, raw


def build_oracle_settlement(binding: Mapping[str, Any], admission: Mapping[str, Any],
                            legs: Mapping[str, tuple[dict, bytes]]) -> ProducedSettlement:
    """Pure: canonical evidence bytes + raw legs for one binding. Deterministic."""
    key = binding["target_key"]
    symbols = LEGS[binding["asset"]]
    _require(isinstance(legs, Mapping) and set(legs) == set(symbols), "ORACLE_PRODUCER_PRODUCED_INVALID")
    doc = {"contract": owner.ORACLE_EVIDENCE_CONTRACT, "owner_contract": owner.OWNER_CONTRACT,
           "settlement_contract_version": owner.ORACLE_SETTLEMENT_CONTRACT,
           "oracle_binding": copy.deepcopy(dict(binding)), "admission": dict(admission),
           "legs": {s: dict(legs[s][0]) for s in symbols}, "authority": dict(owner.AUTHORITY)}
    doc["evidence_sha256"] = owner.digest(doc)
    evidence = owner.canon(doc)
    _require(len(evidence) <= EVIDENCE_LIMIT, "ORACLE_PRODUCER_EVIDENCE_OVERSIZE")
    produced = ProducedSettlement(
        target_key=key, binding_sha256=owner.digest(dict(binding)), evidence_path=custody.evidence_path(key),
        evidence_bytes=evidence, raw=tuple((s, custody.raw_path(key, s), legs[s][1]) for s in symbols))
    check_produced(produced)
    return produced


def produce_oracle_settlement(binding: Mapping[str, Any], publication: Any, source: KlineSource, *,
                              as_of: datetime,
                              expected: custody.ExpectedCustody = custody.COMPASS_OUTCOMES_RECEIPTS,
                              observation_clock: AcquisitionClock | None = None) -> ProducedSettlement:
    """Validate, refuse before due, recompute admission from the CN publication
    comment itself (a caller cannot pass an admission), observe every leg, build.
    Writes nothing."""
    target, symbols = validate_binding(binding, as_of)
    _require(as_of >= target, "ORACLE_PRODUCER_NOT_DUE")
    checked = _check_admission(binding, admission_for_publication(binding, publication, expected))
    legs = {symbol: observe_leg(symbol, target, source, as_of=as_of,
                                observation_clock=observation_clock) for symbol in symbols}
    return build_oracle_settlement(binding, checked, legs)


def _parse_evidence(raw: bytes, code: str) -> dict:
    try:
        doc = custody._strict_json(raw, code, code)
    except custody.CustodyError:
        raise ProducerError(code) from None
    _require(isinstance(doc, dict) and set(doc) == custody.EVIDENCE_KEYS, code)
    return doc


def check_produced(produced: Any) -> None:
    """Self-consistency before any write: paths derived from the key, evidence
    hash, binding, and each leg's raw hash and byte count."""
    bad = "ORACLE_PRODUCER_PRODUCED_INVALID"
    _require(isinstance(produced, ProducedSettlement) and isinstance(produced.evidence_bytes, bytes), bad)
    try:
        symbols = custody._legs_for(produced.target_key)
        _require(produced.evidence_path == custody.evidence_path(produced.target_key), bad)
        _require([s for s, _, _ in produced.raw] == list(symbols), bad)
        _require(all(p == custody.raw_path(produced.target_key, s) for s, p, _ in produced.raw), bad)
    except custody.CustodyError:
        raise ProducerError(bad) from None
    doc = _parse_evidence(produced.evidence_bytes, bad)
    _require(owner.canon(doc) == produced.evidence_bytes, bad)
    _require(doc["evidence_sha256"] == owner.digest({k: v for k, v in doc.items() if k != "evidence_sha256"}), bad)
    _require(isinstance(doc["oracle_binding"], dict) and doc["oracle_binding"].get("target_key") == produced.target_key
             and owner.digest(doc["oracle_binding"]) == produced.binding_sha256, bad)
    legs = doc["legs"]
    _require(isinstance(legs, dict) and set(legs) == set(symbols), bad)
    for symbol, _, payload in produced.raw:
        leg = legs[symbol]
        _require(isinstance(leg, dict) and set(leg) == LEG_KEYS, bad)
        _require(isinstance(payload, bytes) and 0 < len(payload) <= RAW_LIMIT, "ORACLE_PRODUCER_RAW_INVALID")
        _require(leg["source_raw_sha256"] == _sha256(payload) and leg["source_raw_bytes"] == len(payload),
                 "ORACLE_PRODUCER_RAW_HASH_MISMATCH")


# ------------------------------------------------------------------------------------------------ write-once storage
def _open_dir(parent: int, name: str, *, create: bool) -> int:
    if create:
        try:
            os.mkdir(name, mode=0o755, dir_fd=parent)
        except FileExistsError:
            pass
    return os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)


def _walk(root_fd: int, parts: Sequence[str], create_from: int) -> int:
    """Descriptor-bound walk with no symlink anywhere; parts[create_from:] may be created."""
    fd = os.dup(root_fd)
    try:
        for index, part in enumerate(parts):
            try:
                child = _open_dir(fd, part, create=index >= create_from)
            except FileNotFoundError:
                raise ProducerError("ORACLE_PRODUCER_STORAGE_ROOT_MISSING") from None
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _read_existing(directory: int, name: str, limit: int) -> bytes | None:
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        _require(stat.S_ISREG(info.st_mode) and info.st_size <= limit, "ORACLE_PRODUCER_WRITE_CONFLICT")
        return stream.read(limit + 1)


def _write_once(directory: int, name: str, payload: bytes, limit: int) -> str:
    existing = _read_existing(directory, name, limit)
    if existing is not None:
        _require(existing == payload, "ORACLE_PRODUCER_WRITE_CONFLICT")
        return "DUPLICATE_NOOP"
    tmp = ".oracle-producer-" + uuid.uuid4().hex + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(tmp, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
        except FileExistsError:
            _require(_read_existing(directory, name, limit) == payload, "ORACLE_PRODUCER_WRITE_CONFLICT")
            return "DUPLICATE_NOOP"
        return "CREATED"
    finally:
        os.unlink(tmp, dir_fd=directory)


def _split(relative: str) -> list[str]:
    return relative.split("/")


def write_oracle_settlement(repo_root: Path, produced: ProducedSettlement) -> str:
    """Write raw legs, then the evidence file last (its presence marks a complete
    write). Identical existing bytes are a no-op; any differing byte fails closed
    and changes nothing already stored. The legacy parents
    research/framework_memory/settlement_{evidence,raw} must already exist."""
    check_produced(produced)
    try:
        root_fd = os.open(os.fspath(Path(repo_root).resolve()), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise ProducerError("ORACLE_PRODUCER_STORAGE_ROOT_MISSING") from None
    try:
        evidence_parts = _split(produced.evidence_path)
        evidence_dir = _walk(root_fd, evidence_parts[:-1], create_from=len(_split(EVIDENCE_ROOT)) - 1)
        try:
            existing = _read_existing(evidence_dir, evidence_parts[-1], EVIDENCE_LIMIT)
            _require(existing is None or existing == produced.evidence_bytes, "ORACLE_PRODUCER_WRITE_CONFLICT")
            raw_states = []
            for _, path, payload in produced.raw:
                parts = _split(path)
                raw_dir = _walk(root_fd, parts[:-1], create_from=len(_split(RAW_ROOT)) - 1)
                try:
                    raw_states.append(_write_once(raw_dir, parts[-1], payload, RAW_LIMIT))
                finally:
                    os.close(raw_dir)
            state = _write_once(evidence_dir, evidence_parts[-1], produced.evidence_bytes, EVIDENCE_LIMIT)
            return "DUPLICATE_NOOP" if state == "DUPLICATE_NOOP" and set(raw_states) == {"DUPLICATE_NOOP"} else "CREATED"
        finally:
            os.close(evidence_dir)
    except ProducerError:
        raise
    except OSError:
        raise ProducerError("ORACLE_PRODUCER_WRITE_FAILED") from None
    finally:
        os.close(root_fd)


def existing_evidence_matches(repo_root: Path, binding: Mapping[str, Any]) -> bool:
    """True when evidence for this exact binding is already stored AND its stored bytes verify
    (never re-fetch): contract, authority, admission shape, canonical bytes and digest, the exact
    legs as regular files with their raw SHA-256 and length (check_produced). False when absent.
    Evidence for another binding under this key is WRITE_CONFLICT; any other stored defect is
    EXISTING_EVIDENCE_INVALID (CP037, #2479/7539357905), never ALREADY_PRESENT. Present is not
    settled: only a verifying run-bound receipt settles."""
    path = Path(repo_root) / custody.evidence_path(binding["target_key"])
    if not os.path.lexists(path):
        return False
    try:
        raw = custody._read_regular(Path(repo_root), custody.evidence_path(binding["target_key"]), EVIDENCE_LIMIT)
    except custody.CustodyError:
        raise ProducerError("ORACLE_PRODUCER_EXISTING_EVIDENCE_INVALID") from None
    doc = _parse_evidence(raw, "ORACLE_PRODUCER_EXISTING_EVIDENCE_INVALID")
    _require(isinstance(doc["oracle_binding"], dict) and owner.digest(doc["oracle_binding"]) == owner.digest(dict(binding)),
             "ORACLE_PRODUCER_WRITE_CONFLICT")
    key = binding["target_key"]
    bad = "ORACLE_PRODUCER_EXISTING_EVIDENCE_INVALID"
    try:
        _require(doc["contract"] == owner.ORACLE_EVIDENCE_CONTRACT
                 and doc["owner_contract"] == owner.OWNER_CONTRACT
                 and doc["settlement_contract_version"] == owner.ORACLE_SETTLEMENT_CONTRACT
                 and doc["authority"] == owner.AUTHORITY, bad)
        _check_admission(binding, doc["admission"])
        legs = tuple((symbol, custody.raw_path(key, symbol),
                      custody._read_regular(Path(repo_root), custody.raw_path(key, symbol), RAW_LIMIT))
                     for symbol in custody._legs_for(key))
        check_produced(ProducedSettlement(
            key, owner.digest(dict(binding)), custody.evidence_path(key), raw, legs))
    except (custody.CustodyError, ProducerError):
        raise ProducerError(bad) from None
    return True


def produce_due_settlements(repo_root: Path, targets: Sequence[tuple[Mapping[str, Any], Any]],
                            source: KlineSource, *, as_of: datetime,
                            observation_clock: AcquisitionClock | None = None) -> dict:
    """Batch over (binding, CN publication comment) pairs. Per-target isolation: one failure
    never blocks another target and is reported with its typed code. Returns
    {"statuses": {target_key: status}, "created": [...], "errors": {target_key: code}}."""
    _require(isinstance(targets, Sequence) and len(targets) <= MAX_TARGETS, "ORACLE_PRODUCER_TOO_MANY_TARGETS")
    _require(all(isinstance(t, tuple) and len(t) == 2 and isinstance(t[0], Mapping) for t in targets),
             "ORACLE_PRODUCER_ARGUMENT_INVALID")
    keys = [binding.get("target_key") for binding, _ in targets]
    _require(all(isinstance(k, str) for k in keys), "ORACLE_PRODUCER_BINDING_SCHEMA_INVALID")
    _require(len(set(keys)) == len(keys), "ORACLE_PRODUCER_DUPLICATE_TARGET")
    statuses, created, errors = {}, [], {}
    for binding, publication in sorted(targets, key=lambda t: t[0]["target_key"]):
        key = binding["target_key"]
        try:
            target, _ = validate_binding(binding, as_of)
            if as_of < target:
                statuses[key] = "PENDING_FUTURE_DUE"
                continue
            if existing_evidence_matches(repo_root, binding):
                statuses[key] = "ALREADY_PRESENT"
                continue
            statuses[key] = write_oracle_settlement(
                repo_root, produce_oracle_settlement(binding, publication, source, as_of=as_of,
                                                    observation_clock=observation_clock))
            if statuses[key] == "CREATED":
                created.append(key)
        except ProducerError as exc:
            statuses[key] = "FAILED"
            errors[key] = exc.code
    return {"statuses": statuses, "created": sorted(created), "errors": errors}


def produced_manifest_bytes(created: Sequence[str], *, run_id: int, run_attempt: int) -> bytes:
    """The ORACLE_SETTLEMENT_PRODUCED_v1 list the staging and receipt steps read, bound
    to this run attempt; round-trips through custody_receipt_v1.parse_produced."""
    raw = json.dumps({"contract": PRODUCED_CONTRACT, "created": sorted(created), "run_id": run_id,
                      "run_attempt": run_attempt}, sort_keys=True, separators=(",", ":")).encode()
    try:
        custody.parse_produced(raw, run_id=run_id, run_attempt=run_attempt)
    except custody.CustodyError:
        raise ProducerError("ORACLE_PRODUCER_PRODUCED_INVALID") from None
    return raw


# -------------------------------------------------------------------- CLI (refuses unless the switch is "1")
def _production_targets(repo_root: Path, now: datetime):
    # Requirement R3 (README): due bindings from the existing CN receipt follow-up reader.
    raise ProducerError("ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED")


def _production_source() -> KlineSource:
    # Requirement R2 (README): a reviewed adapter over the owner's existing transport.
    raise ProducerError("ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ORACLE settlement producer (refuses unless CN_ORACLE_RECEIPT_FOLLOWUP=1)")
    sub = parser.add_subparsers(dest="command", required=True)
    produce = sub.add_parser("produce")
    produce.add_argument("--repo-root", required=True)
    produce.add_argument("--now-utc", required=True)
    produce.add_argument("--produced", required=True)
    produce.add_argument("--run-id", required=True, type=int)
    produce.add_argument("--run-attempt", required=True, type=int)
    args = parser.parse_args(argv)
    if os.environ.get("CN_ORACLE_RECEIPT_FOLLOWUP") == "1":
        from scripts.oracle.production_runner_v1 import run
        return run(args)
    try:
        now = owner.parse_dt(args.now_utc)
        targets = _production_targets(Path(args.repo_root), now)
        result = produce_due_settlements(Path(args.repo_root), targets, _production_source(), as_of=now)
        Path(args.produced).write_bytes(produced_manifest_bytes(result["created"], run_id=args.run_id,
                                                                run_attempt=args.run_attempt))
        print(json.dumps(result, sort_keys=True))
        return 2 if result["errors"] else 0
    except ProducerError as exc:
        print(exc.code, file=sys.stderr)
        return 2
    except ValueError:
        print("ORACLE_PRODUCER_ARGUMENT_INVALID", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
