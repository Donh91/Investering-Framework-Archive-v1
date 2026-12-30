"""Offline #2152 receiver candidate. No authority to issue or to discover a source pin."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile

MIB = 1024 * 1024
HEX = re.compile("[a-f0-9]{64}")
GIT = re.compile("[a-f0-9]{40}")


class InvalidGeneration(ValueError):
    pass


def require(test, label):
    if not test:
        raise InvalidGeneration(label)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(x, pretty=False):
    args = {"indent": 2} if pretty else {"separators": (",", ":")}
    return json.dumps(x, sort_keys=True, allow_nan=False, **args).encode("ascii")


def decode(raw, canonical=True):
    def obj(pairs):
        value = dict(pairs)
        require(len(pairs) == len(value), "duplicate JSON key")
        return value

    def number(token):
        val = float(token)
        require(math.isfinite(val), "nonfinite JSON number")
        return val

    def shape(x, depth):
        require(depth <= 24, "nested JSON")
        if type(x) in (list, dict):
            for item in x if type(x) is list else x.values():
                if type(item) in (list, dict):
                    shape(item, depth + 1)

    try:
        text = raw if type(raw) is str and not canonical else raw.decode("utf-8")
        data = json.loads(text, object_pairs_hook=obj,
                          parse_float=number, parse_constant=number)
        if canonical:
            shape(data, 1)
            require(encode(data) + b"\n" == raw, "noncanonical member")
        return data
    except InvalidGeneration:
        raise
    except (ValueError, OverflowError, RecursionError) as exc:
        raise InvalidGeneration("invalid JSON") from exc




# A path is part of the schema. The active set consists of this flat directory only.
TARGET = Path("research/framework_memory/m6_warning_events/LATEST.json")
FORMAT = "M6_WARNING_EVENT_PAGES_v1"
REV = "v1.3_SOURCE_DATA_STATUS_OK_ONLY"
PAGE = 224 * 1024  # both sides of a maximal modification, plus diff framing, fit in 512 KiB
ROOT_BYTES = 16 * 1024
MAX_FILES = 2048
MAX_EVENTS = 10000
MAX_STAGE = 384 * MIB
MAX_SOURCE = 160 * MIB
MAX_EVENT = 65536
MAX_DAYS = 4096
MEMBER = re.compile(r"(?:events-[0-9]{8}-[0-9]{4}|tapes-[0-9]{4}(?:\.open)?)\.jsonl")
TAPE = re.compile(r"03_DAILY_CAPTURE_LOGS/hourly/([0-9]{4})/([0-9]{2})/([0-9]{4}-[0-9]{2}-[0-9]{2})\.csv")
HORIZONS = {"24h", "72h", "7d", "14d", "30d"}
AUTHORITY = {"research_only": True, "sell": False, "trim": False,
             "portfolio_action": False, "execution_anchor": False}
# Only invariant typed semantics move into the cleartext header. All observations,
# touched flags, prices, horizons, timestamps, censoring and identities stay per event.
COMMON = {
    "event": ("authority", "contract", "data_health_state", "episode_family_status",
              "integrity_revision", "knowledge_clock_semantics", "provider_first_known_verified",
              "reference_price_semantics", "source_data_status"),
    "asset": ("extrema_basis",),
    "reference_anchor": ("semantics", "extremum_timestamp_semantics"),
    "post_knowledge_close_anchor": ("semantics",),
    "recovery_after_mae": ("reference_price_semantics", "reclaim_clock_semantics",
                           "durable_recovery_proven", "economic_action_authority"),
    "barrier": ("basis", "touch_time_semantics"),
}


def canonical(v):
    return encode(v) + b"\n"


def identity(raw):
    return {"bytes": len(raw), "sha256": digest(raw),
            "blob": hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()}


def bound(n, maximum, label, low=1):
    require(type(n) is int and low <= n <= maximum, label)


def clock(v):
    require(type(v) is str and v.endswith("Z"), "UTC timestamp")
    dt = datetime.fromisoformat(v[:-1] + "+00:00")
    require(dt.isoformat().replace("+00:00", "Z") == v, "canonical UTC")
    return dt


def check_source(s):
    # Supplied independently, never inferred from LATEST or a mutable local ref.
    blobs = {"source", "source_tree", "producer", "workflow", "receiver",
             "freeze_tree", "hourly_tree", "prior_blob"}
    require(type(s) is dict, "source type")
    # A checkout-time job *key* and attempt locate an in-progress invocation.
    # They never assert a completed native job id. Imported V1 pins stay exact.
    counts = {"hourly", "freezes", "events", "run"}
    if "execution" in s:
        ctx = s["execution"]
        require(type(ctx) is dict and set(ctx) == {"key", "attempt", "workflow_commit"}
                and ctx["key"] == "operate" and type(ctx["workflow_commit"]) is str
                and GIT.fullmatch(ctx["workflow_commit"]) and int(ctx["workflow_commit"], 16),
                "execution locator")
        bound(ctx["attempt"], 2**31 - 1, "attempt")
    else:
        counts.add("job")
    fields = {"cutoff", "membership_sha256", "legacy"}
    if "execution" in s:
        fields.add("execution")
    require(type(s) is dict and set(s) == blobs | counts | fields,
            "source schema")
    for k in blobs:
        require(type(s[k]) is str and GIT.fullmatch(s[k]) and int(s[k], 16), "source Git identity")
    for k in counts:
        bound(s[k], 2**63 - 1, k, 0 if k == "events" else 1)
    clock(s["cutoff"])
    bound(s["events"], MAX_EVENTS, "event budget", 0)
    legacy = s["legacy"]
    require(type(legacy) is dict and set(legacy) == {"bytes", "sha256", "blob"}
            and GIT.fullmatch(legacy["blob"]) and int(legacy["blob"], 16), "legacy schema")
    bound(legacy["bytes"], MAX_STAGE, "stage budget")
    for value in (s["membership_sha256"], legacy["sha256"]):
        require(HEX.fullmatch(value) and int(value, 16), "missing hash")


def check_header(header, source):
    require(set(header) == {"contract", "economic_action_scoring_ready", "event_count",
                           "generated_at_utc", "integrity_revision", "live_exit_rule",
                           "primary_warning_states", "provisional_independent_family_count", "warning_is_sell"}
            and header["contract"] == "M6_WARNING_EVENT_INDEX_v1"
            and header["integrity_revision"] == REV
            and header["economic_action_scoring_ready"] is header["warning_is_sell"] is False
            and header["live_exit_rule"] == "NONE"
            and header["primary_warning_states"] == ["CONFIRMED", "ELEVATED", "HIGH"]
            and header["generated_at_utc"] == source["cutoff"]
            and type(header["event_count"]) is int and header["event_count"] == source["events"],
            "index contract")
    bound(header["provisional_independent_family_count"], source["events"], "family count", 0)


def check_event(row, source):
    require(row["contract"] == "M6_WARNING_EVENT_OUTCOME_v1" and row["integrity_revision"] == REV
            and encode(row["authority"]) == encode(AUTHORITY)
            and row["provider_first_known_verified"] is False
            and row["data_health_state"] == row["source_data_status"] == "OK"
            and row["warning_state"] in ("ELEVATED", "HIGH", "CONFIRMED")
            and set(row["horizons"]) == HORIZONS, "event scope")
    dt = clock(row["knowledge_timestamp"])
    require(dt <= clock(source["cutoff"]), "future event")
    event_id = "M6E-" + digest((str(row["compass_id"]) + "|" + dt.isoformat()).encode())[:16]
    require(row["event_id"] == event_id and HEX.fullmatch(row["source_hash"]), "event identity")
    return dt.strftime("%Y%m%d")


def transform(row, shared, restoring):
    def transfer(key, obj):
        fields = COMMON[key]
        if restoring:
            saved = shared[key]
            require(set(saved) == set(fields) and not set(fields).intersection(obj), "ambiguous constants")
            obj.update(saved)
        else:
            saved = {f: obj.pop(f) for f in fields}
            require(encode(shared.setdefault(key, saved)) == encode(saved), "heterogeneous schema")
    transfer("event", row)
    for h in row["horizons"].values():
        for symbol in ("BTC", "ETH"):
            asset = h.get(symbol)
            if asset is not None and asset.get("state") == "MATURED":
                transfer("asset", asset)
                for k in ("reference_anchor", "post_knowledge_close_anchor", "recovery_after_mae"):
                    transfer(k, asset[k])
                for barrier in asset["adverse_barriers"].values():
                    transfer("barrier", barrier)


def tape_key(binding):
    require(set(binding) == {"path", "sha256"} and HEX.fullmatch(binding["sha256"]), "tape schema")
    match = TAPE.fullmatch(binding["path"])
    require(match and match[3][:4] == match[1] and match[3][5:7] == match[2], "tape path")
    require(date.fromisoformat(match[3]).isoformat() == match[3], "tape day")
    return match[3]


def physical_rows(rows, source, shared, tapes):
    for event in rows:
        day = check_event(event, source)
        raw = canonical(event)
        bound(len(raw), MAX_EVENT, "oversize event")
        row = decode(raw, canonical=False)
        transform(row, shared, False)
        require("tape_days" not in row, "ambiguous tape days")
        days = []
        for binding in row.pop("outcome_tape_bindings"):
            key = tape_key(binding)
            require(tapes.setdefault(key, binding) == binding, "conflicting tape version")
            days.append(key)
        require(days == sorted(set(days)) and len(days) <= 32, "invalid day sequence")
        row["tape_days"] = days
        yield day, canonical(row)


def pages(items, kind):
    key, part, buf = None, 0, bytearray()

    def name():
        return f"events-{key}-{part:04d}.jsonl" if kind == "events" else f"tapes-{key}.jsonl"
    for current, raw in items:
        bound(len(raw), PAGE, "row size")
        if buf and (current != key or len(buf) + len(raw) > PAGE):
            yield name(), bytes(buf)
            part = part + 1 if current == key else 0
            buf.clear()
        key = current
        buf.extend(raw)
    if buf:
        yield name(), bytes(buf)


def flatten(m):
    # Preserve the four direct workflow fields without making them an admission check.
    header = dict(m.pop("header"))
    index_contract = header.pop("contract")
    return {**header, "index_contract": index_contract, **m}


def unflatten(m):
    attrs = {"contract", "source", "shared", "member_count", "roster_sha256", "order_sha256",
             "logical_sha256", "days"}
    if partitioned(m["source"]):
        attrs.add("roles")
        require("roles" in m, "missing historical boundary")
    meta = {key: m[key] for key in attrs}
    header = {k:v for k,v in m.items() if k not in attrs and k != "index_contract"}
    meta["header"] = {"contract": m["index_contract"], **header}
    return meta


# Frozen import cohort. Neither a calendar tick nor a new manifest can seal
# another day or replace a closed version. A future anchor needs review.
HISTORY_SOURCE = "ec1d1c94c21c652c89159d7c0f3cecb3f0160cd5"
IMPORT_SOURCE = "f2d91e4e2bf5f7d5194baecbfe5f95d25b4a3153"
HISTORY_PAGES = "9283d18aa6465c0ffb30c70defbc0857b5a2d19d7de5368b716b50d4b73bfc2d"
HISTORY_TAPE = ["tapes-2026.jsonl", 13900, "d76babea7d39946512704df14affc4502082ac1a4767e04003be4c4b0acfe3a8"]
HISTORY_EVENTS = "4c78e43924a0fe8ed1ab51d3c6cbc8a89f335b8e350550b30cf6c172818909f1"
CLOSED_PAGES, CLOSED_DAYS, CLOSED_ROWS = 51, 100, 449


def partitioned(source):
    # Standalone pre-import format remains readable. Every Git transfer
    # and every job must carry the frozen partition.
    return "execution" in source or source["source"] in (HISTORY_SOURCE, IMPORT_SOURCE)


def roles(roster, total):
    events = [r for r in roster if r[0].startswith("events-")]
    fixed = events[:CLOSED_PAGES]
    require(len(fixed) == CLOSED_PAGES and digest(canonical(fixed)) == HISTORY_PAGES,
            "historical page identity")
    require(all(r[0][7:15] > fixed[-1][0][7:15] for r in events[CLOSED_PAGES:]),
            "reopened historical event day")
    require(HISTORY_TAPE in roster, "historical tape identity")
    active = events[CLOSED_PAGES:] + [r for r in roster if r[0].endswith(".open.jsonl")]
    require(len(active) + CLOSED_PAGES + 1 == len(roster) and total >= CLOSED_ROWS,
            "wrong member roles")
    return {"history": {"events": CLOSED_ROWS, "days": CLOSED_DAYS, "members": CLOSED_PAGES+1,
                        "sha256": digest(canonical(fixed+[HISTORY_TAPE])), "versions": HISTORY_EVENTS},
            "active": {"events": total-CLOSED_ROWS, "members": len(active),
                       "sha256": digest(canonical(active))}}


def check_history(hashes):
    # Shared fields and joined tape rows can change the meaning of an
    # unchanged page. Independently verify every expanded version.
    require(len(hashes) == CLOSED_ROWS and digest(canonical(hashes)) == HISTORY_EVENTS,
            "historical event identity")


def generate(report, source):
    """Read only a complete V1 report. A commit or approval is never created here."""
    check_source(source)
    header = {k:v for k,v in report.items() if k != "events"}
    check_header(header, source)
    rows = report["events"]
    require(type(rows) is list and len(rows) == source["events"], "declared event count")
    require(identity(encode(report, True) + b"\n") == source["legacy"], "unbound report")
    keys = [e["event_id"] for e in rows]
    require(len(set(keys)) == len(keys), "duplicate event")
    anchored = partitioned(source)
    if anchored:
        check_history({e["event_id"]: digest(canonical(e)) for e in rows[:CLOSED_ROWS]})
    shared, tapes, roster = {}, {}, []
    total = 0
    grouped = physical_rows(rows, source, shared, tapes)
    for kind, items in (("events", grouped), ("tapes", None)):
        if items is None:
            bound(len(tapes), MAX_DAYS, "tape catalogue budget", 0)
            items = ((key[:4] + (".open" if anchored and i >= CLOSED_DAYS else ""), canonical(v))
                     for i, (key, v) in enumerate(sorted(tapes.items())))
        for name, raw in pages(items, kind):
            total += len(raw)
            require(len(roster) < MAX_FILES and total <= MAX_SOURCE and
                    (not roster or roster[-1][0] < name) and MEMBER.fullmatch(name), "page sequence")
            roster.append([name, len(raw), digest(raw)])
            yield name, raw
    pointer = {"contract": FORMAT, "header": header, "source": source, "shared": shared,
               "member_count": len(roster), "roster_sha256": digest(canonical(roster)),
               "order_sha256": digest(canonical(keys)), "logical_sha256": digest(canonical(report)),
               "days": len(tapes)}
    if anchored:
        pointer["roles"] = roles(roster, len(rows))
    raw = canonical(flatten(pointer))
    bound(len(raw), ROOT_BYTES, "manifest budget")
    yield TARGET.name, raw


@contextmanager
def directory(path):
    """Pin directory components. Accept only fixed relative member names."""
    absolute = Path(path).absolute()
    require(".." not in absolute.parts, "unsafe directory")
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(absolute.anchor, flags)
    try:
        for name in absolute.parts[1:]:
            new = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = new
        yield fd
    finally:
        os.close(fd)


def read_file(directory_fd, name, maximum, expected=None):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    fd = os.open(name, flags, dir_fd=directory_fd)
    with os.fdopen(fd, "rb", buffering=0) as f:
        meta = os.fstat(f.fileno())
        require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, "not a regular file")
        bound(meta.st_size, maximum, "object size")
        require(expected is None or meta.st_size == expected, "member length")
        raw = f.read(meta.st_size)
        after = os.fstat(f.fileno())
        require(len(raw) == after.st_size == meta.st_size and
                after.st_mtime_ns == meta.st_mtime_ns and after.st_ctime_ns == meta.st_ctime_ns, "read changed")
        return raw


def inline(path):
    # V1 retains ordinary JSON and a digest over precisely the bytes decoded.
    with directory(path.parent) as fd:
        with os.scandir(fd) as members:
            require(not any(MEMBER.fullmatch(x.name) for x in members), "mixed inline and paged generation")
        raw = read_file(fd, path.name, 32 * MIB)
    raw_sha = digest(raw)
    text = raw.decode("utf-8")
    del raw
    doc = decode(text, canonical=False)
    require(type(doc) is dict and type(doc.get("events")) is list and
            ("contract" not in doc or doc["contract"] == "M6_WARNING_EVENT_INDEX_v1") and
            not {"page", "index_contract", "members"}.intersection(doc), "missing independent manifest pin")
    require(type(doc.get("event_count")) is int and doc["event_count"] == len(doc["events"]),
            "inline count")
    return doc, raw_sha




@dataclass(frozen=True)
class Request:
    # Both inputs cross the same trust boundary as an existing authenticated Git
    # checkout. Never discover either via the manifest or a local "latest" alias.
    proof: bytes
    expected_sha256: str
    stats: dict | None = None
    checkout_id: str | None = None
    trace: dict | None = None


def request(path, expected):
    if path is None and expected is None:
        return None
    require(path is not None and expected is not None, "both independent proof inputs required")
    with directory(path.parent) as fd:
        raw = read_file(fd, path.name, ROOT_BYTES)
    return Request(raw, expected)


class Reader:
    def __init__(self, req):
        require(type(req) is Request and type(req.proof) is bytes and len(req.proof) <= ROOT_BYTES
                and digest(req.proof) == req.expected_sha256, "unbound request")
        self.pin = decode(req.proof)
        require(set(self.pin) == {"source", "manifest_sha256", "order_sha256", "logical_sha256"},
                "request shape")
        for k in ("manifest_sha256", "order_sha256", "logical_sha256"):
            require(HEX.fullmatch(self.pin[k]) and int(self.pin[k], 16), "request hash")
        self.source = self.pin["source"]
        check_source(self.source)
        self.legacy = self.source["legacy"]
        self.stats = dict(scans=0, consumer_bytes=0, consumer_reads=0, stage_bytes=0,
                          physical_bytes=0, files=0, largest=0, verified_bytes=0)

    def manifest(self, path):
        with directory(path.parent) as fd:
            raw = read_file(fd, path.name, ROOT_BYTES)
        require(digest(raw) == self.pin["manifest_sha256"], "pointer changed")
        m = unflatten(decode(raw))
        require(set(m) == {"contract", "header", "source", "shared", "member_count",
                           "roster_sha256", "order_sha256", "logical_sha256", "days"} |
                ({"roles"} if partitioned(self.source) else set())
                and m["contract"] == FORMAT and encode(m["source"]) == encode(self.source)
                and all(m[k] == self.pin[k] for k in ("order_sha256", "logical_sha256"))
                and set(m["shared"]) <= set(COMMON), "unbound generation")
        check_header(m["header"], self.source)
        bound(m["member_count"], MAX_FILES, "file budget", 0)
        bound(m["days"], MAX_DAYS, "catalogue budget", 0)
        return m

    def names(self, fd, m):
        names = []
        with os.scandir(fd) as files:
            for entry in files:
                if entry.name == TARGET.name:
                    continue
                require(len(names) < m["member_count"] and MEMBER.fullmatch(entry.name), "unregistered member")
                names.append(entry.name)
        require(len(names) == m["member_count"], "partial generation")
        return sorted(names)

    def events(self, path, m):
        tapes, used, roster = {}, set(), []
        anchored = partitioned(self.source)
        versions = {}
        prior_day = ""
        with directory(path.parent) as fd:
            names = self.names(fd, m)
            # Read the small date catalogue first. Hash in canonical filename order.
            for name in sorted(names, key=lambda n: (n.startswith("events-"), n)):
                raw = read_file(fd, name, PAGE)
                self.stats["physical_bytes"] += len(raw)
                self.stats["files"] += 1
                self.stats["largest"] = max(self.stats["largest"], len(raw))
                bound(self.stats["physical_bytes"], MAX_SOURCE, "aggregate read budget")
                roster.append([name, len(raw), digest(raw)])
                require(raw.endswith(b"\n"), "missing final delimiter")
                for line in raw.splitlines(keepends=True):
                    bound(len(line), MAX_EVENT, "oversize row")
                    item = decode(line)
                    if name.startswith("tapes-"):
                        day = tape_key(item)
                        require(day[:4] == name[6:10] and day not in tapes and
                                len(tapes) < m["days"], "tape identity")
                        if anchored:
                            require(day > prior_day and name.endswith(".open.jsonl") == (len(tapes) >= CLOSED_DAYS),
                                    "wrong tape role")
                            prior_day = day
                        else:
                            require(not name.endswith(".open.jsonl"), "unknown tape role")
                        tapes[day] = item
                        continue
                    require("outcome_tape_bindings" not in item, "double tape")
                    days = item.pop("tape_days")
                    require(type(days) is list and len(days) <= 32 and days == sorted(set(days))
                            and all(d in tapes for d in days), "tape references")
                    used.update(days)
                    item["outcome_tape_bindings"] = [tapes[d] for d in days]
                    transform(item, m["shared"], True)
                    require(check_event(item, self.source) == name[7:15], "wrong day")
                    if anchored and len(versions) < CLOSED_ROWS:
                        versions[item["event_id"]] = digest(canonical(item))
                    yield item
            if anchored:
                check_history(versions)
                require(encode(m["roles"]) == encode(roles(sorted(roster), self.source["events"])),
                        "wrong historical boundary")
            require(used == set(tapes) and len(used) == m["days"], "catalogue reachability")
            require(digest(canonical(sorted(roster))) == m["roster_sha256"], "member digest")
            require(self.names(fd, m) == names, "member set changed")
        self.roster = sorted(roster)

    def recheck(self, path, m):
        # Validate the same opening, every member and the current pointer before
        # admission and again before returning the consumer result.
        with directory(path.parent) as fd:
            require(self.names(fd, m) == [row[0] for row in self.roster], "different generation")
            for name, length, key in self.roster:
                require(digest(read_file(fd, name, PAGE, length)) == key, "member changed")
        self.manifest(path)


def assemble(reader, path, output, m):
    """Stream both historical digests. No partially checked record can be consumed."""
    header = m["header"]
    pin, stats = reader.legacy, reader.stats
    spans, ids, families = [], set(), set()
    order = hashlib.sha256(b"[")
    full = hashlib.sha256()
    compact = hashlib.sha256()
    blob = hashlib.sha1(b"blob %d\0" % pin["bytes"])

    def emit(b):
        bound(stats["stage_bytes"] + len(b), pin["bytes"], "stage overflow", 0)
        require(output.write(b) == len(b), "short stage write")
        full.update(b)
        blob.update(b)
        stats["stage_bytes"] += len(b)

    def framing(pretty):
        template = encode({**header, "events": []}, pretty)
        marker = b'"events": [' if pretty else b'"events":['
        require(template.count(marker + b"]") == 1, "ambiguous event field")
        start, end = template.split(marker + b"]")
        return start + marker, b"]" + end + b"\n"

    prefix, suffix = framing(True)
    begin, end = framing(False)
    emit(prefix)
    compact.update(begin)
    for event in reader.events(path, m):
        eid = event["event_id"]
        require(eid not in ids and len(ids) < reader.source["events"], "duplicate or excess event")
        ids.add(eid)
        families.add(event["episode_family_id"])
        if spans:
            order.update(b",")
            emit(b",")
            compact.update(b",")
        order.update(encode(eid))
        compact.update(encode(event))
        emit(b"\n    ")
        value = encode(event, True).replace(b"\n", b"\n    ")
        bound(len(value), MAX_EVENT * 4, "expanded event size")
        spans.append((stats["stage_bytes"], len(value), digest(value)))
        emit(value)
    if spans:
        emit(b"\n  ")
    emit(suffix)
    compact.update(end)
    order.update(b"]\n")
    require(len(families) == header["provisional_independent_family_count"], "family count")
    require(len(spans) == reader.source["events"] and order.hexdigest() == reader.pin["order_sha256"],
            "ordered occurrences")
    require(stats["stage_bytes"] == pin["bytes"] and full.hexdigest() == pin["sha256"]
            and blob.hexdigest() == pin["blob"] and compact.hexdigest() == reader.pin["logical_sha256"],
            "logical identity")
    output.flush()
    os.fsync(output.fileno())
    return tuple(spans)


class VerifiedEvents:
    """Three repeatable scans on one fully checked, private read-only descriptor."""
    def __init__(self, fd, spans, reader):
        self.fd, self.spans, self.reader = fd, spans, reader

    def __iter__(self):
        s = self.reader.stats
        bound(s["scans"] + 1, 3, "extra scan")
        s["scans"] += 1
        for offset, size, expected in self.spans:
            bound(s["consumer_bytes"] + size, 3 * self.reader.legacy["bytes"], "consumer budget")
            raw = os.pread(self.fd, size, offset)
            require(len(raw) == size and digest(raw) == expected, "changed private stage")
            s["consumer_reads"] += 1
            s["consumer_bytes"] += size
            yield decode(raw, canonical=False)


@contextmanager
def sealed(path, req):
    reader = Reader(req)
    try:
        m = reader.manifest(path)
        with tempfile.TemporaryDirectory(prefix="m6-private-") as scratch:
            private = Path(scratch) / "generation"
            with private.open("xb") as writer:
                spans = assemble(reader, path, writer, m)
            with private.open("rb") as file:
                private.unlink()
                h = hashlib.file_digest(file, "sha256")
                require(os.fstat(file.fileno()).st_size == reader.legacy["bytes"] and
                        h.hexdigest() == reader.legacy["sha256"], "stage readback")
                reader.stats["verified_bytes"] = reader.legacy["bytes"]
                reader.recheck(path, m)
                yield reader, m, file, spans
                reader.recheck(path, m)
    finally:
        if req.stats is not None:
            req.stats.update(reader.stats)


def governor_binding(r):
    return {"status": "PASS", "path": TARGET.as_posix(), "sha256": r.pin["manifest_sha256"],
                   "contract": FORMAT, "source_commit": r.source["source"],
                   "logical_report": {**r.legacy, "logical_sha256": r.pin["logical_sha256"],
                                      "order_sha256": r.pin["order_sha256"]}}


def audit_view(path, value, req):
    # The actual governor documents are themselves selectable. Preserve the
    # original logical v1 model input, including its original report digest.
    # Keep the true storage binding on disk. Do not mistake a historical
    # receipt for the current M6 authority or replace it by today's report.
    base = Path("research/framework_memory/edge_compound_governor")
    if not path.is_relative_to(base) or not isinstance(value, dict) or value.get("contract") != "EDGE_COMPOUND_GOVERNOR_v1":
        return value
    records = value["source_bindings"]
    binding = records["m6_events"]
    if "contract" not in binding:
        require(not ({"logical_report", "source_commit"} & binding.keys()), "partial governor binding")
        return value
    require(binding["contract"] == FORMAT and req.checkout_id, "unknown governor binding")
    r = Reader(req)
    if binding["sha256"] != r.pin["manifest_sha256"]:
        # A material-only governor can legitimately lag the current report.
        # Verify that entry against its own original publication in this DAG.
        root = Path.cwd()
        origin = object_id(git(root, "log", "-1", "--first-parent", "--format=%H",
                               req.checkout_id, "--", str(path)).decode().strip())
        require(rev(root, origin+":"+str(path)) == rev(root, req.checkout_id+":"+str(path)),
                "unbound historical governor")
        prior = git(root, "cat-file", "blob", rev(root, origin+":"+TARGET.as_posix()))
        bound(len(prior), ROOT_BYTES, "historical pointer size")
        doc = decode(prior)
        require(doc["contract"] == FORMAT, "invalid historical pointer")
        proof = canonical({"manifest_sha256": digest(prior),
                           **{k:doc[k] for k in ("logical_sha256","order_sha256","source")}})
        r = Reader(Request(proof,digest(proof)))
        ordinal(root, r.source["source"], origin)
    require(canonical(binding) == canonical(governor_binding(r)), "governor provenance differs")
    records["m6_events"] = dict(path=TARGET.as_posix(),status="PASS",sha256=r.legacy["sha256"])
    return value


@contextmanager
def verified(root, relative, req):
    require(relative == TARGET, "unexpected M6 path")
    with sealed(root / relative, req) as (r, m, file, spans):
        report = {**m["header"], "events": VerifiedEvents(file.fileno(), spans, r)}
        binding = governor_binding(r)
        yield report, binding
        require(r.stats["scans"] == 3 and r.stats["consumer_reads"] == 3 * r.source["events"],
                "incomplete governor read")


def projection(path, req):
    # The existing selectors need the whole logical document, not a summary.
    if req is None:
        return inline(path)[0]
    with sealed(path, req) as (reader, _, file, spans):
        bound(reader.legacy["bytes"], MAX_STAGE, "legacy selector capacity")
        file.seek(0)
        data = file.read()
        require(digest(data) == reader.legacy["sha256"], "selector readback")
        return decode(data, canonical=False)


ADAPTIVE = ".github/workflows/adaptive-decision-miss-validation.yml"
AUDITS = {"analysis": ("scripts/api_agent/adaptive_decision_miss_auditor.py", 8, 28),
          "evidence": ("scripts/api_agent/evidence_gap_validation_auditor.py", 9, 70)}
REGISTRY = "research/evidence_gap/ADAPTIVE_EVIDENCE_GAP_REGISTRY_v1.json"


def audit_roots(root, expected, flag):
    # Use the actual pinned recipe and reject an unrecognized selector shape.
    raw = git(root, "cat-file", "blob", rev(root, expected+":"+ADAPTIVE))
    paths = re.findall(r"^ +--"+flag+r"-root ([A-Za-z0-9_/-]+) ", raw.decode(), re.MULTILINE)
    require(len(paths) == len(set(paths)) == AUDITS[flag][1] and
            "research/framework_memory" in paths, "unexpected audit recipe")
    return paths


def check_programs(root, expected, paths):
    for path in paths:
        member = root/path
        require(member.resolve() == root.resolve()/path and
                identity(member.read_bytes())["blob"] == rev(root, expected+":"+path),
                "modified caller or recipe")


def input_roster(roots, paths, head):
    # These are the exact existing selector roots in the approved checkout.
    # The source workflow may change the gap registry between calls. The registry
    # is outside these roots and is bound separately, at its point of use.
    checkout(Path.cwd(), head)
    require(roots and len(roots) == len(set(roots)) and
            all(not x.is_absolute() and ".." not in x.parts and not x.is_symlink()
                and x.resolve() == Path.cwd()/x for x in roots), "unexpected selector root")
    raw = git(Path.cwd(), "ls-tree", "-rz", head, "--", *map(str, roots))
    bound(len(raw), 128 * MIB, "selector inventory")
    result = {}
    require(raw.endswith(b"\0"), "selector framing")
    for item in raw[:-1].split(b"\0"):
        meta, name = item.decode().split("\t", 1)
        mode, kind, oid = meta.split()
        require(kind == "blob" and mode in ("100644","100755"), "unsafe selector entry")
        if name.endswith(".json"):
            require(name not in result, "duplicate selector path")
            result[name] = object_id(oid)
    require(len(result) == len(paths) and set(map(str,paths)) == result.keys(),
            "incomplete selector population")
    return result


def document_loader(roots, paths, req):
    """Keep the selectors' exact ranking, JSON values and original document count."""
    targets = [p for p in paths if p.parts[-len(TARGET.parts):] == TARGET.parts]
    require(len(targets) <= 1 and (req is None or len(targets) == 1), "missing or duplicate M6 document")
    owners = [r.joinpath(*TARGET.parts[2:]) for r in roots if r.parts[-2:] == TARGET.parts[:2]]
    if owners:
        require(len(owners) == 1 and targets == owners, "missing M6 pointer")
    head = req.checkout_id if req else None
    expected = input_roster(roots, paths, head) if head else None
    ordered = hashlib.sha256()
    if head:
        # Record exact ranked membership, including filtered and off-cap inputs.
        for path in paths:
            ordered.update(os.fsencode(path)+b"\0"+expected[str(path)].encode()+b"\0")
    visited = 0
    checked = None
    if targets:
        # Ranking must not decide whether a generation is valid.
        if req is None:
            inline(targets[0])
        else:
            with sealed(targets[0], req) as (reader, manifest, _, _):
                checked = (reader, manifest)

    def finish():
        if head:
            checkout(Path.cwd(), head)
            require(req.trace == {} and visited > 0, "incomplete selector trace")
            req.trace.update(ranked_sha256=ordered.hexdigest(), prefix=visited, total=len(paths))
        if checked:
            checked[0].recheck(targets[0], checked[1])

    def load(path):
        nonlocal visited
        if head:
            require(path == paths[visited], "selector order changed")
            visited += 1
        if path in targets:
            return projection(path, req)
        if head:
            require(path.resolve() == Path.cwd()/path and path.is_file() and not path.is_symlink(),
                    "unsafe selected path")
            raw = path.read_bytes()
            require(identity(raw)["blob"] == expected[str(path)], "selected document differs")
            try:
                value = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeError):
                # The original selector also ignored non-JSON. I/O errors are fatal.
                return None
            return audit_view(path,value,req)
        try:
            return json.loads(path.read_text())
        except Exception:
            return None
    load.finish = finish
    return load


def stage(root, report, req):
    """Create only a new, private generation. Never edit a live directory or a Git ref.

    An owner-reviewed plan must supply the expected generation before staging.
    A restart uses a new empty scratch location. Only a separately verified Git
    tree can publish or retire files. No consumer accepts this mutable tree by name.
    """
    reader = Reader(req)
    path = Path(root) / TARGET
    # Never create a directory through a link or repurpose an older generation.
    with directory(root) as current:
        owned = os.dup(current)
        try:
            for part in TARGET.parts[:-1]:
                try:
                    os.mkdir(part, 0o700, dir_fd=owned)
                except FileExistsError:
                    if part == TARGET.parent.name:
                        raise
                child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=owned)
                os.close(owned)
                owned = child
        finally:
            os.close(owned)
    with directory(path.parent) as fd:
        for name, raw in generate(report, reader.source):
            last = name == TARGET.name
            if last:
                require(digest(raw) == reader.pin["manifest_sha256"], "plan changed")
                os.fsync(fd)
            temporary = ".pending" if last else name
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
            with os.fdopen(os.open(temporary, flags, 0o600, dir_fd=fd), "wb") as file:
                require(file.write(raw) == len(raw), "partial member")
                file.flush()
                os.fsync(file.fileno())
            if last:
                os.rename(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
                os.fsync(fd)
    with sealed(path, req) as (actual, _, _, _):
        return {"files": actual.stats["files"] + 1,
                "member_bytes": actual.stats["physical_bytes"],
                "manifest_sha256": actual.pin["manifest_sha256"],
                "verified_bytes": actual.stats["verified_bytes"]}


# The trusted caller supplies the checkout id from its existing checkout step.
# Git objects are distinct from the mutable files that the readers will consume.
DAILY = "04_MARKET_LEARNING/handlekompas/official/daily"
HOURLY = "03_DAILY_CAPTURE_LOGS/hourly"
PRODUCER = "scripts/learning/m6_warning_event_outcomes.py"
RECEIVER = "scripts/research/edge_compound_governor.py"
WORKFLOW = ".github/workflows/framework-learning-operations.yml"
M6_DIR = TARGET.parent.as_posix()
# Technical input pinned for the single original V1 import. No release authority.
# Same authenticated V1 report. Only the sealed split manifest changes.
IMPORT = "3610d04019a729718662ea41cfed68e36c81f0c42bf8b933bdfffc813d488291"
V1_PUBLICATION = "e39f2948a097e3995d0863e6124faa777b0b3223"
# Exactly one reviewed boundary. No environment, manifest or runtime override.
# A future compact predecessor requires a separate review of the actual squash.
IMPORT_BOUNDARY = V1_PUBLICATION
COMPACT_DELTA_SHA256 = "5758865e1245ce843347752b48bb1dd7e80b54099889219a5f67452e758316cc"


def git(root, *args, data=None, index=None):
    import subprocess
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="",
               GIT_TERMINAL_PROMPT="0", LC_ALL="C", GIT_OPTIONAL_LOCKS="0")
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    p = subprocess.run(["git", "--no-replace-objects", *args], input=data, capture_output=True,
                       cwd=root, env=env, timeout=120)
    require(p.returncode == 0, "missing or invalid Git evidence")
    return p.stdout


def object_id(s):
    require(type(s) is str and GIT.fullmatch(s) and int(s, 16), "invalid Git identity")
    return s


def rev(root, expr):
    return object_id(git(root, "rev-parse", "--verify", expr).decode().strip())


def checkout(root, expected):
    object_id(expected)
    require(Path(git(root, "rev-parse", "--show-toplevel").decode().strip()) == root.resolve()
            and rev(root, "HEAD^{commit}") == expected, "wrong checkout")


def ordinal(root, before, after):
    # Reject incomplete checkouts, including a source seen only on a side branch.
    object_id(before)
    object_id(after)
    if before == after:
        return
    values = git(root, "rev-list", "--first-parent", "--max-count=8192", after).splitlines()
    require(before.encode() in values, "unverified first-parent lineage")


def source_members(root, commit):
    object_id(commit)
    rows = git(root, "ls-tree", "-rz", commit, "--", DAILY, HOURLY)
    bound(len(rows), 32*MIB, "source inventory")
    files = {}
    n = 0
    require(rows.endswith(b"\0"), "source inventory framing")
    for row in rows[:-1].split(b"\0"):
        meta, p = row.decode().split("\t", 1)
        mode, kind, key = meta.split()
        require(mode in ("100644", "100755") and kind == "blob", "unsafe source mode")
        if p.startswith(DAILY + "/") and Path(p).match("CMP-*.json"):
            n += 1
        elif not TAPE.fullmatch(p):
            continue
        require(mode == "100644" and p not in files and p == str(Path(p))
                and re.fullmatch(r"[A-Za-z0-9_./-]+", p)
                and not set(p.split("/")) & {"", ".", "..", ".git"}, "unsafe source path")
        files[p] = object_id(key)
    bound(n, 100000, "source files")
    bound(len(files)-n, MAX_DAYS, "tapes")
    return files, dict(freezes=n, hourly=len(files)-n, membership_sha256=digest(canonical(files)))


def source_fields(root, commit):
    files, fields = source_members(root, commit)
    fields.update(source=commit, source_tree=rev(root, commit+"^{tree}"))
    for k, p in (("producer", PRODUCER), ("workflow", WORKFLOW), ("receiver", RECEIVER),
                 ("freeze_tree", DAILY), ("hourly_tree", HOURLY), ("prior_blob", TARGET.as_posix())):
        fields[k] = rev(root, commit + ":" + p)
    return files, fields


def check_members(root, tree, physical=None):
    entries = git(root, "ls-tree", "-z", object_id(tree))
    bound(len(entries), 512*1024, "Git directory budget")
    expected = {}
    for row in entries.rstrip(b"\0").split(b"\0"):
        meta, name = row.decode().split("\t", 1)
        mode, kind, key = meta.split()
        require(mode == "100644" and kind == "blob" and name not in expected and
                (name == TARGET.name or MEMBER.fullmatch(name)), "unexpected Git member")
        expected[name] = object_id(key)
    bound(len(expected), MAX_FILES+1, "Git manifest size")
    require(TARGET.name in expected, "missing Git pointer")
    with directory((physical or root) / M6_DIR) as fd:
        with os.scandir(fd) as files:
            require(sorted(x.name for x in files) == sorted(expected), "mixed working copy")
        for name, key in expected.items():
            raw = read_file(fd, name, ROOT_BYTES if name == TARGET.name else PAGE)
            require(identity(raw)["blob"] == key, "worktree is not the pinned Git tree")
    return expected[TARGET.name]


def tree_request(root, tree):
    pointer = check_members(root, tree)
    data = git(root, "cat-file", "blob", pointer)
    require(identity(data)["blob"] == pointer, "Git pointer identity")
    doc = decode(data)
    value = canonical({"manifest_sha256": digest(data),
                       **{k: doc[k] for k in ("logical_sha256", "order_sha256", "source")}})
    req = Request(value, digest(value))
    reader = Reader(req)
    s = reader.source
    require(partitioned(s), "unanchored Git generation")
    _, actual = source_fields(root, s["source"])
    require(all(s[k] == v for k,v in actual.items()), "source inputs differ")
    if "execution" in s:
        ctx = s["execution"]
        ordinal(root, ctx["workflow_commit"], s["source"])
        require(rev(root, ctx["workflow_commit"] + ":" + WORKFLOW) == s["workflow"],
                "workflow and checkout differ")
    return req, s


def last_publication(root, head):
    return object_id(git(root, "log", "-1", "--first-parent", "--format=%H",
                         object_id(head), "--", M6_DIR).decode().strip())


def check_transfer(root, parent, req, source):
    require(source.get("source") == IMPORT_SOURCE and req.expected_sha256 == IMPORT and
            rev(root, V1_PUBLICATION+":"+TARGET.as_posix()) == source["legacy"]["blob"],
            "not original V1 transfer")
    require(last_publication(root, parent) == IMPORT_BOUNDARY and
            rev(root, parent+":"+M6_DIR) == rev(root, IMPORT_BOUNDARY+":"+M6_DIR),
            "unexpected M6 predecessor")
    if IMPORT_BOUNDARY != V1_PUBLICATION:
        # Raw Git delta binds every path, mode, old and new object. A compact
        # body alone, a two-parent draft or a later restoration cannot qualify.
        parents = git(root, "rev-list", "-1", "--parents", IMPORT_BOUNDARY).split()
        require(len(parents) == 2, "wrong compact parent")
        before = object_id(parents[1].decode())
        require(last_publication(root, before) == V1_PUBLICATION, "wrong compact parent")
        raw = git(root, "diff-tree", "-r", "--raw", "--no-commit-id", "--no-abbrev",
                  "--no-renames", "-z", before, IMPORT_BOUNDARY)
        require(digest(raw) == COMPACT_DELTA_SHA256, "wrong compact transition")


def committed(root, expected):
    checkout(root, expected)
    tree = rev(root, expected + ":" + M6_DIR)
    req, s = tree_request(root, tree)
    publication = last_publication(root, expected)
    parent = rev(root, publication+"^1")
    require(rev(root, publication+":"+M6_DIR) == tree, "wrong publication tree")
    ordinal(root, s["source"], parent)
    require(len(git(root, "rev-list", "-1", "--parents", publication).split()) == 2,
            "ambiguous producer history")
    if "execution" not in s:
        check_transfer(root, parent, req, s)
    else:
        subject = git(root, "show", "-s", "--format=%s", publication).decode().rstrip("\n")
        require(subject == "ops: update integrated learning and experiment receipts " + str(s["run"]),
                "unexpected producer commit")
        require(rev(root, s["source"]+":"+M6_DIR) == rev(root, parent+":"+M6_DIR), "stale publication")
        previous = decode(git(root, "cat-file", "blob", s["prior_blob"]))
        require(clock(previous["source"]["cutoff"]) < clock(s["cutoff"]), "stale source clock")
    checkout(root, expected)
    return req


def transaction(root, expected, folder):
    # Private producer handoff outside all repository and uploaded runtime roots.
    object_id(expected)
    require(folder.is_absolute() and not folder.resolve().is_relative_to(root.resolve()),
            "unsafe stage location")
    with directory(folder) as fd:
        state = decode(read_file(fd, "plan", ROOT_BYTES))
    require(set(state) == {"checkout", "tree", "proof_sha256", "run", "attempt", "workflow",
                           "checked_membership", "checked_cutoff"} and
            state["checkout"] == expected, "wrong transaction")
    _, observed = source_members(root, expected)
    require(state["checked_membership"] == observed["membership_sha256"], "wrong evaluated inputs")
    bound(state["run"], 2**63-1, "run id")
    bound(state["attempt"], 2**31-1, "attempt")
    require(rev(root, object_id(state["workflow"]) + ":" + WORKFLOW) == rev(root, expected + ":" + WORKFLOW),
            "workflow changed")
    req, s = tree_request(root, state["tree"])
    if state["tree"] == rev(root, expected + ":" + M6_DIR):
        require(req.expected_sha256 == state["proof_sha256"] and
                clock(state["checked_cutoff"]) >= clock(s["cutoff"]), "no-op generation changed")
        return state, req
    require(s["source"] == expected and s["cutoff"] == state["checked_cutoff"]
            and req.expected_sha256 == state["proof_sha256"]
            and s["execution"] == {"attempt":state["attempt"], "key":"operate",
                                   "workflow_commit":state["workflow"]}
            and s["run"] == state["run"], "wrong transaction generation")
    return state, req


def read_binding(root, head, req):
    return digest(canonical(dict(checkout=head, tree=rev(root, head+":"+M6_DIR),
                                 generation=req.expected_sha256)))


def selection(req, docs, included, registry, ctx_hash):
    # An opaque binding only. Do not disclose paths, events or source content.
    if not req or not req.checkout_id:
        return {}
    checkout(Path.cwd(), req.checkout_id)
    require(req.trace and set(req.trace) == {"ranked_sha256","prefix","total"}, "unsealed selection")
    body = dict(checked=read_binding(Path.cwd(), req.checkout_id, req),trace=req.trace,
                selected=digest(canonical(docs)), used=digest(canonical(included)),
                registry=registry, context=ctx_hash)
    return {"m6_selection_sha256": digest(canonical(body))}


def job():
    require(os.environ["GITHUB_JOB"] == "operate", "unexpected job")
    run = int(os.environ["GITHUB_RUN_ID"])
    attempt = int(os.environ["GITHUB_RUN_ATTEMPT"])
    bound(run, 2**63-1, "run id")
    bound(attempt, 2**31-1, "attempt")
    return run, dict(attempt=attempt, key="operate",
                     workflow_commit=object_id(os.environ["GITHUB_WORKFLOW_SHA"]))


def caller_request(args, root):
    expected = args.m6_checkout
    folder = getattr(args, "m6_transaction", None)
    if expected is None:
        require(folder is None and getattr(args, "m6_binding", None) is None, "missing checkout")
        require(not (root/".git").exists(), "checkout required")
        return request(args.m6_proof, args.m6_proof_sha256)
    require(args.m6_proof is args.m6_proof_sha256 is None, "ambiguous proof")
    if folder is None:
        req = committed(root, expected)
        if hasattr(args, "m6_binding"):
            require(args.m6_binding == read_binding(root, expected, req), "unreproduced generation")
            flag = "analysis" if hasattr(args, "analysis_root") else "evidence"
            program, _, limit = AUDITS[flag]
            check_programs(root, expected, (program, ADAPTIVE, "scripts/research/m6_verified.py"))
            require(list(map(str,getattr(args, flag+"_root"))) == audit_roots(root, expected, flag)
                    and args.max_documents == limit and str(args.gap_registry) == REGISTRY,
                    "changed selector arguments")
            return Request(req.proof, req.expected_sha256, checkout_id=expected, trace={})
        return req
    checkout(root, expected)
    state, req = transaction(root, expected, folder)
    check_programs(root, expected, (RECEIVER, WORKFLOW, "scripts/research/m6_verified.py"))
    run, execution = job()
    require((state["run"], state["attempt"], state["workflow"]) ==
            (run, execution["attempt"], execution["workflow_commit"]), "foreign producer transaction")
    if state["tree"] == rev(root, expected + ":" + M6_DIR):
        require(committed(root, expected) == req, "unverified no-op")
    tree = object_id(git(root, "write-tree").decode().strip())
    require(rev(root, tree + ":" + M6_DIR) == state["tree"], "unstaged generation")
    return req


def note_governor(args, req, state):
    if args.m6_transaction is None:
        return
    root = args.repo_root
    target = root/"research/framework_memory/edge_compound_governor/LATEST.json"
    require(args.output.resolve() == target.resolve() and req == caller_request(args, root)
            and state["source_bindings"]["m6_events"]["sha256"] == Reader(req).pin["manifest_sha256"],
            "governor consumed wrong generation")
    receipt = canonical(dict(checkout=args.m6_checkout, proof=req.expected_sha256,
                             output=digest(target.read_bytes()),
                             semantic=state["semantic_fingerprint"] if state["material_delta"] else None,
                             material=state["material_delta"], plan=digest(canonical(transaction(
                                 root, args.m6_checkout, args.m6_transaction)[0]))))
    with directory(args.m6_transaction) as fd:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open("consumer", flags, 0o600, dir_fd=fd), "wb") as f:
            require(f.write(receipt) == len(receipt), "consumer receipt")
            f.flush()
            os.fsync(f.fileno())
        os.fsync(fd)
