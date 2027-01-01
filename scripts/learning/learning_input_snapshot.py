"""Read the archived hourly owner window at one observed Learning checkout.

Callers supply independently verified main-update and checkout observations.
Git author/commit dates and the market close are not visibility observations.
This module has no publication, live fallback or scientific admission path.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.daily_capture import hourly_sequence_consumer as spot
from scripts.learning import compass_outcomes as compass

ROOT = "03_DAILY_CAPTURE_LOGS/hourly"
POINTER = ROOT + "/LATEST.json"
HOUR = timedelta(hours=1)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _clock(value):
    # Hosted log times have seven fractional digits. Never round down to µs.
    match = isinstance(value, str) and re.fullmatch(
        r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?Z", value
    )
    _require(match, "explicit UTC clock required")
    return datetime.fromisoformat(match[1] + "+00:00"), int((match[2] or "").ljust(9, "0"))


def _object(pairs):
    result = dict(pairs)
    _require(len(pairs) == len(result), "duplicate JSON field")
    return result


def _reject_constant(_):
    raise ValueError("non-finite JSON number")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class MainUpdate:
    run: int
    job: int
    parent: str
    commit: str
    observed_at: str


@dataclass(frozen=True)
class HourlySnapshot:
    checkout: str
    observed_at: str
    cutoff: str
    update: MainUpdate
    checkout_tree: str
    hourly_tree: str
    reader_blobs: tuple[tuple[str, str], ...]
    opens: tuple[str, ...]
    files: tuple[tuple[str, bytes], ...] = field(repr=False)

    @property
    def manifest(self):
        return tuple((name, len(data), _sha(data)) for name, data in self.files)

    def read_bytes(self, path: str) -> bytes:
        # No lookup of HEAD, the worktree or a similarly named later file.
        return dict(self.files)[path]


def _git(repo, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(repo), *args],
        env={"PATH": os.environ["PATH"], "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "",
             "GIT_OPTIONAL_LOCKS": "0"}, timeout=60,
    )


def _entry(repo, ref, path, mode=b"100644 blob"):
    raw = _git(repo, "ls-tree", "-z", ref, "--", path)
    head, sep, name = raw.partition(b"\t")
    _require(sep and name == path.encode() + b"\0" and head.startswith(mode + b" "), "unexpected tree entry")
    return head.split()[-1].decode()


def _blob(repo, ref, path):
    return _git(repo, "cat-file", "blob", _entry(repo, ref, path))


def _one(values):
    rows = list(values)
    _require(len(rows) == 1, "missing or ambiguous hosted event")
    return rows[0]


def _hosted_update(repo, update, receipt):
    """Check the sanitized original job extract, not a claimed first-seen time."""
    _require(type(receipt["n"]) is int and type(receipt["id"]) is int and
             (receipt["n"], receipt["id"]) == (update.run, update.job)
             and receipt["status"] == "completed" and receipt["conclusion"] == "success",
             "unverified hourly job")
    for name in ("Run actions/checkout@v4", "Preflight actual newly completed owner hour"):
        step = _one(s for s in receipt["observed"] if s["name"] == name)
        _require(step["status"] == "completed" and step["conclusion"] == "success", "incomplete hourly job")
    initial = _one(receipt["checkout"])
    local = _one(c for c in receipt["commits"] if c["run"] == str(update.run))
    _require(re.fullmatch("[0-9a-f]{40}", initial["sha"]) and
             re.fullmatch("[0-9a-f]{10,40}", local["commit"]), "invalid owner checkout or local commit")
    # Git may rebase the local commit. Only the observed parent -> tip matters.
    pushed = _one(m for m in receipt["moves"] if update.parent.startswith(m["before"])
                  and update.commit.startswith(m["after"]))
    _require(pushed is receipt["moves"][0] and all(
        type(m["row"]) is int and m["row"] > pushed["row"] and _clock(m["at"]) >= _clock(pushed["at"])
        for m in receipt["moves"][1:]), "expected the first main update")
    for key, oid in (("before", update.parent), ("after", update.commit)):
        prefix = pushed[key]
        _require(re.fullmatch("[0-9a-f]{10,40}", prefix) and
                 _git(repo, "rev-parse", "--disambiguate=" + prefix).decode().splitlines() == [oid],
                 "ambiguous published revision")
    if initial["sha"] == update.parent:
        _require(update.commit.startswith(local["commit"]), "unexplained staged commit")
    else:
        revisions = _git(repo, "rev-list", "--first-parent", "--reverse",
                         initial["sha"] + ".." + update.parent).decode().splitlines()
        _require(revisions and _git(repo, "rev-parse", revisions[0] + "^1").decode().strip() == initial["sha"]
                 and not _git(repo, "log", "-1", "--first-parent", "--format=%H",
                              initial["sha"] + ".." + update.parent, "--", ROOT), "owner changed during rebase")
    first, last = receipt["jobClock"]
    _require(all(type(r["row"]) is int for r in (initial, local, pushed)) and
             0 < initial["row"] < local["row"] < pushed["row"] and pushed["at"] == update.observed_at and
             _clock(first) <= _clock(initial["at"]) <= _clock(local["at"]) <= _clock(pushed["at"]) <= _clock(last),
             "missing or inconsistent main receipt")
    return _clock(initial["at"]), _clock(local["at"])


def _verify_update(repo, checkout, observed_at, cutoff, update, receipt):
    for ref in (checkout, update.parent, update.commit):
        _require(isinstance(ref, str) and re.fullmatch("[0-9a-f]{40}", ref), "exact Git revision required")
    _require(all(type(i) is int and i > 0 for i in (update.run, update.job)), "missing hosted observation")
    _require(_clock(update.observed_at) <= _clock(observed_at) <= _clock(cutoff), "late main or checkout")
    _require(_git(repo, "rev-parse", "--is-shallow-repository").strip() == b"false", "incomplete history")
    _require(_git(repo, "cat-file", "-t", checkout).strip() == b"commit", "checkout is not a commit")
    local = _hosted_update(repo, update, receipt)
    # Require the last change of the ENTIRE input tree on first-parent history.
    # This covers additions and changes undone by a later commit.
    change = _git(repo, "log", "-1", "--first-parent", "--format=%H%n%P%n%s", checkout, "--", ROOT)
    _require(change.decode().splitlines() == [
        update.commit, update.parent, f"data: materialize hourly sequence {update.run}"
    ], "wrong main update or changed hourly tree")
    return local


def _owner_files(repo, checkout, update):
    pointer = _blob(repo, checkout, POINTER)
    p = json.loads(pointer, object_pairs_hook=_object, parse_constant=_reject_constant)
    _require(p["contract"] == "HOURLY_SEQUENCE_LATEST_POINTER_v2_2", "unknown pointer")
    retrieved = _clock(p["retrieved_at_utc"])
    start, end = _clock(p["window_start_utc"]), _clock(p["window_end_utc"])
    _require(start < end <= retrieved <= _clock(update.observed_at), "invalid owner clock order")
    hours = p["requested_hours"]
    _require(type(hours) is int and hours > 0 and
             (end[0] - start[0]) // HOUR == hours and not any(
                 t[1] or t[0].minute or t[0].second for t in (start, end)
             ), "invalid owner window")
    stamp, run = retrieved[0], p["run_id"]
    _require(isinstance(run, str) and re.fullmatch(
        f"HOURLY_SEQUENCE_{stamp:%Y%m%dT%H%M%SZ}_[0-9a-f]{{12}}", run
    ), "wrong capture identity")
    receipt = f"{ROOT}/runs/{stamp:%Y/%m/%d/%H%M%S}_{run}.json"
    _require(p["run_path"] == receipt, "wrong receipt path")
    latest = _git(repo, "log", "-1", "--first-parent", "--format=%H", checkout, "--", POINTER)
    _require(latest.decode().strip() == update.commit, "pointer not published with receipt")
    history = _git(repo, "log", "-2", "--first-parent", "--format=%H", checkout, "--", receipt)
    _require(history.decode().splitlines() == [update.commit], "missing, reused or changed receipt")
    raw = _blob(repo, checkout, receipt)
    capture = json.loads(raw, object_pairs_hook=_object, parse_constant=_reject_constant)
    _require(capture["contract"] == "HOURLY_SEQUENCE_CAPTURE_v2_2" and
             capture["forward_fill"] is False and capture["interpolation"] is False and
             capture["spot_status"] == "PASS" and spot.pointer_has_complete_spot(p), "unproven spot window")
    records = capture["source_records"]
    _require(isinstance(records, list) and records and
             run.endswith("_" + _sha(json.dumps(records, sort_keys=True).encode())[:12]), "wrong source identity")
    for key in ("run_id", "retrieved_at_utc", "window_start_utc", "window_end_utc", "status",
                "requested_hours", "spot_complete_hours", "directional_summary_sha256"):
        _require(type(p[key]) is type(capture[key]) and p[key] == capture[key], "mixed pointer and receipt")
    _require(type(p["spot_complete_hours"]) is int and p["spot_complete_hours"] == hours, "spot gap")

    expected = tuple(start[0] + HOUR * i for i in range(hours))
    pending = {f"HOURLY_SEQUENCE_ROOT/{t:%Y/%m/%Y-%m-%d}.csv" for t in expected}
    files = {POINTER: pointer, receipt: raw}
    for item in capture["permanent_output_receipts"]:
        key = item["logical_path"]
        _require(key in pending, "duplicate or unrelated source")
        pending.remove(key)
        path = key.replace("HOURLY_SEQUENCE_ROOT", ROOT, 1)
        data = _blob(repo, checkout, path)
        _require(type(item["bytes"]) is int and item["bytes"] == len(data) and
                 item["raw_payload_sha256"] == _sha(data), "whole source bytes differ")
        files[path] = data
    _require(not pending, "incomplete day coverage")
    _require(sorted(capture["permanent_outputs"]) == sorted(set(files) - {POINTER, receipt}),
             "different declared source files")
    # The original issuer records whole seconds. Preserve any finer evidence
    # supplied by the capture instead of silently flooring it to that second.
    return files, expected, retrieved, "." in p["retrieved_at_utc"]


def _readers(repo, checkout, files, expected, retrieved):
    """Use the two existing source readers on exactly the same bytes."""
    programs = []
    for module in (spot, compass):
        name = module.__name__.replace(".", "/") + ".py"
        oid = _entry(repo, checkout, name)
        _require(_git(repo, "cat-file", "blob", oid) == Path(module.__file__).read_bytes(),
                 "reader version mismatch")
        programs.append((name, oid))
    with TemporaryDirectory() as temp:
        root = Path(temp)
        for name, data in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        pointer, rows = spot.read_complete_spot_window(root / POINTER, root / ROOT)
        last = spot.read_latest_complete_spot_row(root / POINTER, root / ROOT)
        _require(last == (pointer, *rows[-1]), "latest spot reader disagreement")
        records = compass.load_hourly(root, expected[0], expected[-1], as_of=retrieved)
        selected = [r for r in records if expected[0] <= r["timestamp_utc"] <= expected[-1]]
        _require(tuple(t for t, _ in rows) == expected == tuple(r["timestamp_utc"] for r in selected),
                 "reader membership disagreement")
        for (t, row), record in zip(rows, selected, strict=True):
            source_end = _clock(row["source_window_end_utc"])
            _require((t + HOUR, 0) <= source_end <= (retrieved, 0)
                     and source_end == (record["source_window_end_utc"], 0)
                     and record["observation_close_utc"] == t + HOUR, "source clock disagreement")
            for key in ("btc", "eth", "ethbtc"):
                _require(record[key] is not None and float(row[key + "_close"]) == record[key],
                         "spot close disagreement")
    return tuple(programs), tuple(r["timestamp_utc"] for _, r in rows)


def read_hourly_snapshot(repo: Path, *, checkout: str, observed_at: str,
                         cutoff: str, update: MainUpdate, receipt: dict) -> HourlySnapshot:
    """Resolve the owner's original full files, never a time-filtered newer file.

    receipt is the original normalized hourly job. Its checkout, local commit,
    main update, step states and log bounds must be independently obtained.
    observed_at is a witnessed upper bound for the checkout. The output covers
    these specific spot readers only. It cannot establish other downstream reads,
    authorize reuse at a different revision or replace a publication check.
    """
    try:
        initial, local = _verify_update(repo, checkout, observed_at, cutoff, update, receipt)
        files, expected, retrieved, fractional = _owner_files(repo, checkout, update)
        # A whole-second capture cannot order two observations within that second.
        _require((initial if fractional else (initial[0], 0)) <= retrieved, "capture before checkout")
        _require(retrieved <= local, "capture later than staged commit")
        programs, opens = _readers(repo, checkout, files, expected, retrieved[0])
        tree = _git(repo, "rev-parse", checkout + "^{tree}").decode().strip()
    except (KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError, RuntimeError) as exc:
        raise ValueError("incomplete archived input or observation") from exc
    return HourlySnapshot(checkout, observed_at, cutoff, update, tree,
                          _entry(repo, checkout, ROOT, b"040000 tree"),
                          programs, opens, tuple(sorted(files.items())))


def verify_hourly_bindings(repo: Path, *, snapshot: HourlySnapshot, receipt: dict,
                           through: str, references: Iterable[tuple[str, str]]) -> tuple[tuple[str, int, str], ...]:
    """Check receiver day references against the original Git input, including earlier days.

    Supply the exact independently observed revision and all (path, SHA-256) pairs
    from a verified receiver. Repeated references share a whole file. The output
    inventories the supplied references only. It proves neither the completeness
    of the receiver nor acceptance of a publication. A no-op yields no new data.
    """
    try:
        source = read_hourly_snapshot(repo, checkout=snapshot.checkout, observed_at=snapshot.observed_at,
                                      cutoff=snapshot.cutoff, update=snapshot.update, receipt=receipt)
        _require(source == snapshot, "snapshot mismatch")
        _require(isinstance(through, str) and re.fullmatch("[0-9a-f]{40}", through)
                 and _git(repo, "cat-file", "-t", through).strip() == b"commit", "exact revision required")
        if through != source.checkout:
            interval = source.checkout + ".." + through
            count = int(_git(repo, "rev-list", "--first-parent", "--count", interval))
            _require(count > 0 and _git(repo, "rev-parse", f"{through}~{count}").decode().strip()
                     == source.checkout, "wrong first-parent history")
            # A changed file restored before the final tip still invalidates the interval.
            owners = [ROOT, *(name for name, _ in source.reader_blobs)]
            _require(not _git(repo, "log", "-1", "--first-parent", "--format=%H", interval, "--", *owners),
                     "hourly input changed in the observed interval")
        days = {}
        for name, expected in references:
            match = isinstance(name, str) and re.fullmatch(
                ROOT + r"/([0-9]{4}/[0-9]{2})/([0-9]{4}-[0-9]{2}-[0-9]{2})\.csv", name
            )
            _require(match and datetime.fromisoformat(match[2]).strftime("%Y/%m") == match[1],
                     "invalid hourly day")
            if name not in days:
                raw = _blob(repo, source.checkout, name)
                _require(raw, "empty hourly day")
                days[name] = (len(raw), _sha(raw))
            _require(isinstance(expected, str) and expected == days[name][1], "wrong hourly source digest")
        _require(days, "missing hourly references")
        return tuple((p, *days[p]) for p in sorted(days))
    except (AttributeError, KeyError, OSError, TypeError, subprocess.SubprocessError) as exc:
        raise ValueError("incomplete hourly readback") from exc
