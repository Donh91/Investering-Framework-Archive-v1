"""M6 within the existing Learning Operations job. No remote operations.

Only an authenticated checkout is an input. The candidate stays in the private
runner index until the existing one-commit publication. A local measurement,
a run locator and a stage plan are never approval or native completion evidence.
"""
import argparse
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile

if __package__:
    from . import m6_verified as m
else:
    from importlib.util import module_from_spec, spec_from_file_location
    _spec = spec_from_file_location("m6_verified", Path(__file__).with_name("m6_verified.py"))
    m = module_from_spec(_spec)
    _spec.loader.exec_module(m)

require = m.require
git = m.git
rev = m.rev
GUARD = "scripts/research/m6_publication.py"
READER = "scripts/research/m6_verified.py"
MAX_INPUT_BYTES = 256 * m.MIB
MAX_INPUT_BLOB = 25 * m.MIB
GOV_RESULT = "research/framework_memory/edge_compound_governor/LATEST.json"
DEPENDENCIES = (
    ".github", ".agents", "00_FMOS", "AGENTS.md", "scripts", "00_ARCHIVE_CONTROL",
    "01_CORE_FRAMEWORK/governance", "06_RESEARCH_LAB/m6_protocols", "research/data_governance",
    "research/framework_memory", "research/api_agent/outputs/research_lab_sol/RL-DISTRIBUTION-SURVIVAL-META-006",
    "03_DAILY_CAPTURE_LOGS/breadth_rich",  # upstream PIT feature collector
    "04_MARKET_LEARNING/handlekompas/official/outcomes",  # calibration upstream
    "04_MARKET_LEARNING/handlekompas/official/LATEST_COMPASS.json",
    "04_MARKET_LEARNING/handlekompas/research/2026-10-13__TASK_1_5_EDGE_ADMISSION_GATE_v1.json",
)


def warn_capacity(metric, used, limit):
    # Small individual pages can mask aggregate pressure. Use the same
    # half-budget warning as Storage Health without changing any hard stop.
    if 2 * used >= limit:
        # Adaptive replay reserves stdout for its single binding output.
        print(f"::warning title=M6 capacity::{metric} {used}/{limit}. "
              "Review partition rollover before the publication limit.", file=sys.stderr)


def materialize(root, dest, files):
    # Exactly the selected public source blobs of this checkout. Never read
    # from a later working copy, provider or local latest alias.
    listing = b"".join(x.encode() + b"\n" for x in files.values())
    sizes = git(root, "cat-file", "--batch-check=%(objectsize)", data=listing).splitlines()
    require(len(sizes) == len(files) and all(x.isdigit() and 0 < int(x) <= MAX_INPUT_BLOB for x in sizes),
            "incomplete source selection")
    total = sum(map(int, sizes))
    require(total <= MAX_INPUT_BYTES, "incomplete source selection")
    warn_capacity("input bytes", total, MAX_INPUT_BYTES)
    warn_capacity("largest input bytes", max(map(int, sizes), default=0), MAX_INPUT_BLOB)
    stream = io.BytesIO(git(root, "cat-file", "--batch", data=listing))
    for (path, key), n in zip(files.items(), sizes, strict=True):
        require(stream.readline() == key.encode() + b" blob " + n + b"\n", "source framing")
        data = stream.read(int(n))
        require(len(data) == int(n) and stream.read(1) == b"\n" and m.identity(data)["blob"] == key,
                "source identity")
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            require(f.write(data) == len(data), "input write")
    require(not stream.read(), "source tail")


def serialize(root, folder, files, cutoff):
    frozen = folder / "inputs"
    materialize(root, frozen, files)
    output = folder / "report"
    proc = subprocess.run([sys.executable, "-I", "-B", "scripts/learning/m6_warning_event_outcomes.py",
                           "--repo-root", str(frozen), "--output", str(output), "--now-utc", cutoff, "--strict-inputs"],
                          cwd=root, env={"PATH": os.environ["PATH"], "TZ":"UTC", "LC_ALL":"C.UTF-8"},
                          capture_output=True, timeout=300)
    require(proc.returncode == 0, "producer failed")
    with m.directory(folder) as fd:
        raw = m.read_file(fd, "report", m.MAX_STAGE)
    after = {p.relative_to(frozen).as_posix():m.identity(p.read_bytes())["blob"]
             for p in frozen.rglob("*") if p.is_file() and not p.is_symlink()}
    require(after == files, "frozen inputs changed")
    report = m.decode(raw, canonical=False)
    require(m.encode(report, True) + b"\n" == raw and report["generated_at_utc"] == cutoff
            and m.decode(proc.stdout, canonical=False)["event_count"] == report["event_count"],
            "producer contract")
    return report, m.identity(raw)


def install(root, scratch, before, candidate, request):
    # Complete snapshot in a throwaway Git index. Only M6 paths may differ.
    m.checkout(root, before)
    index = scratch / "index"
    git(root, "read-tree", before, index=index)
    prior = git(root, "ls-tree", "--name-only", "-rz", before, "--", m.M6_DIR).split(b"\0")[:-1]
    new = {}
    for p in sorted((candidate / m.M6_DIR).iterdir()):
        key = m.object_id(git(root, "hash-object", "-w", "--stdin", data=p.read_bytes()).decode().strip())
        new[p.relative_to(candidate).as_posix().encode()] = key.encode()
    entries = [b"0 " + b"0"*40 + b"\t" + path for path in prior if path not in new]
    entries.extend(b"100644 " + key + b"\t" + path for path, key in new.items())
    git(root, "update-index", "-z", "--index-info", index=index, data=b"\0".join(entries)+b"\0")
    tree = m.object_id(git(root, "write-tree", index=index).decode().strip())
    wanted = rev(root, tree + ":" + m.M6_DIR)
    m.check_members(root, wanted, candidate)
    require(git(root, "diff", "--cached", "--quiet", before) == b"", "index changed")
    m.checkout(root, before)
    # This is a disposable runner checkout. Its old committed tree remains
    # reachable. A failed worktree update is never offered as a publication.
    git(root, "read-tree", "-m", "-u", before, tree)
    m.checkout(root, before)
    require(git(root, "diff", "--cached", "--quiet", tree) == b"", "incomplete staged tree")
    m.check_members(root, wanted)
    with m.sealed(root/m.TARGET, request):
        pass
    return wanted


def durable(folder, name, record):
    value = m.canonical(record)
    m.bound(len(value), m.ROOT_BYTES, "handoff size")
    with m.directory(folder) as fd:
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
        with os.fdopen(os.open(name, flags, 0o600, dir_fd=fd), "wb") as f:
            require(f.write(value) == len(value), "handoff write")
            f.flush()
            os.fsync(f.fileno())
        os.fsync(fd)


def verify_controls(root, before):
    m.check_programs(root, before, (GUARD, READER, m.PRODUCER, m.RECEIVER, m.WORKFLOW))


def reproduce(root, before):
    # Separate existing-job step without provider environment. Always execute
    # the checked-out, reviewed program, never code selected by the manifest.
    verify_controls(root, before)
    req = m.committed(root, before)
    reader = m.Reader(req)
    s = reader.source
    require(m.clock(s["cutoff"]) <= datetime.now(timezone.utc), "future publication")
    if "execution" in s:
        publication = m.object_id(git(root, "log", "-1", "--first-parent", "--format=%H",
                                      before, "--", m.M6_DIR).decode().strip())
        intervening(root, s["source"], rev(root, publication+"^1"))
        require(rev(root, before+":"+m.PRODUCER) == s["producer"], "unqualified producer revision")
    files, _ = m.source_members(root, s["source"])
    with tempfile.TemporaryDirectory() as tmp:
        report, legacy = serialize(root, Path(tmp), files, s["cutoff"])
        require(legacy == s["legacy"] and m.digest(m.canonical(report)) == reader.pin["logical_sha256"]
                and m.digest(m.canonical([e["event_id"] for e in report["events"]])) ==
                reader.pin["order_sha256"], "source replay differs")
        with m.sealed(root/m.TARGET, req):
            pass
    require(req == m.committed(root, before), "current generation changed")
    return m.read_binding(root, before, req)


def unchanged(root, report, source, prior):
    # Compare only after a strict build from the full current Git inventory.
    # Include ordering, all source hashes, per-event tape bindings and outcomes.
    old = prior["source"]
    normalized = dict(report, generated_at_utc=old["cutoff"])
    if m.digest(m.canonical(normalized)) != prior["logical_sha256"]:
        return False
    if "execution" in old:
        require(all(source[k] == old[k] for k in ("producer", "receiver", "workflow"))
                and all(rev(root, source["source"]+":"+p) == rev(root, old["source"]+":"+p)
                        for p in (GUARD, READER)), "changed no-op recipe")
    return True


def occurrence(event):
    keys = ("event_id", "knowledge_timestamp", "compass_id", "source_path", "source_hash")
    horizons = event["horizons"]
    require(set(horizons) == m.HORIZONS, "horizon membership changed")
    targets = {k: h["target_at_utc"] for k, h in horizons.items()}
    settled = {k: m.digest(m.canonical(h)) for k, h in horizons.items()
               if h["maturity_state"] == "MATURED"}
    # A complete asset in a partial horizon must survive completion of its peer.
    for k, h in horizons.items():
        for symbol in ("BTC", "ETH"):
            asset = h.get(symbol)
            if isinstance(asset, dict) and asset.get("state") == "MATURED":
                settled[k, symbol] = m.digest(m.canonical(asset))
    return m.encode([[event[k] for k in keys], targets]), settled


def check_successor(prior, events):
    remaining = iter(prior)
    expected = next(remaining, None)
    seen = set()
    for event in events:
        key = event["event_id"]
        require(key not in seen, "duplicate successor")
        seen.add(key)
        if key not in prior:
            continue
        require(key == expected, "changed occurrence order")
        expected = next(remaining, None)
        fixed, settled = prior[key]
        updated, after = occurrence(event)
        require(fixed == updated, "immutable occurrence changed")
        require(all(after.get(k) == v for k, v in settled.items()), "settled horizon changed")
    require(expected is None, "lost original occurrence")


def publication_digest(report, source):
    # Account for the exact bytes that are already generated to bind the pointer.
    members = physical = 0
    expected = None
    for name, data in m.generate(report, source):
        if name == m.TARGET.name:
            expected = m.digest(data)
            warn_capacity("pointer bytes", len(data), m.ROOT_BYTES)
        else:
            members += 1
            physical += len(data)
    require(expected is not None, "missing publication pointer")
    warn_capacity("page count", members, m.MAX_FILES)
    warn_capacity("page bytes", physical, m.MAX_SOURCE)
    return expected


def generate(root, before, folder, execution, run, cutoff):
    m.checkout(root, before)
    require(folder.is_absolute() and folder.resolve() == folder and not folder.is_relative_to(root.resolve()),
            "private handoff required")
    folder.mkdir(mode=0o700)
    previous = m.committed(root, before)
    with m.sealed(root / m.TARGET, previous) as (old, _, fd, spans):
        require(m.clock(cutoff) >= m.clock(old.source["cutoff"]), "backward clock")
        retained = {e["event_id"]: occurrence(e)
                    for e in m.VerifiedEvents(fd.fileno(), spans, old)}
        prior_pin = old.pin
    verify_controls(root, before)
    m.ordinal(root, execution["workflow_commit"], before)
    files, source = m.source_fields(root, before)
    source.update(cutoff=cutoff, run=run, execution=execution)
    require(rev(root, m.object_id(execution["workflow_commit"]) + ":" + m.WORKFLOW) == source["workflow"],
            "wrong workflow")
    with tempfile.TemporaryDirectory(dir=folder) as td:
        tmp = Path(td)
        report, source["legacy"] = serialize(root, tmp, files, cutoff)
        source["events"] = report["event_count"]
        m.check_source(source)
        check_successor(retained, report["events"])
        warn_capacity("events", source["events"], m.MAX_EVENTS)
        warn_capacity("hourly tapes", source["hourly"], m.MAX_DAYS)
        warn_capacity("staging bytes", source["legacy"]["bytes"], m.MAX_STAGE)
        if unchanged(root, report, source, prior_pin):
            # Keep the original proof and cutoff, even on a newly checked inventory.
            require(m.committed(root, before) == previous, "prior changed during evaluation")
            req = previous
            tree = rev(root, before + ":" + m.M6_DIR)
        else:
            require(m.clock(cutoff) > m.clock(old.source["cutoff"]), "ambiguous successor")
            expected = publication_digest(report, source)
            proof = m.canonical(dict(source=source, manifest_sha256=expected,
                                     logical_sha256=m.digest(m.canonical(report)),
                                     order_sha256=m.digest(m.canonical([e["event_id"] for e in report["events"]]))))
            req = m.Request(proof, m.digest(proof))
            stage = tmp / "stage"
            stage.mkdir(mode=0o700)
            m.stage(stage, report, req)
            require(m.committed(root, before) == previous, "prior changed before installation")
            tree = install(root, tmp, before, stage, req)
    # Bind this check independently of the generation actually consumed. The
    # governor binds the entire private plan, including a no-op's current roster.
    plan = dict(checkout=before, tree=tree, proof_sha256=req.expected_sha256,
                checked_membership=source["membership_sha256"], checked_cutoff=cutoff,
                run=run, attempt=execution["attempt"], workflow=execution["workflow_commit"])
    durable(folder, "plan", plan)
    require(m.transaction(root, before, folder)[1] == req, "handoff mismatch")
    return plan


def intervening(root, base, tip, extra=()):
    if base == tip:
        return
    lines = git(root, "rev-list", "--first-parent", "--max-count=257", "--parents",
                m.object_id(base)+".."+m.object_id(tip)).decode().splitlines()
    require(0 < len(lines) <= 256 and lines[-1].split()[1:2] == [base], "rebase ancestry")
    for entry in lines:
        commit, parent, *_ = entry.split()
        changed = git(root, "diff", "--no-renames", "--name-only", "-z", parent, commit)
        for data in changed.split(b"\0")[:-1]:
            p = data.decode()
            source = ((p.startswith(m.DAILY+"/") and Path(p).match("CMP-*.json"))
                      or m.TAPE.fullmatch(p))
            require(not source and not any(p == k or p.startswith(k+"/") for k in DEPENDENCIES + extra),
                    "intervening M6 dependency")


def audit_tip(root, source, original, tip, binding, ready):
    # Keep the original short-lived checkout binding through the existing
    # receipt commit. No new model invocation on contention or partial output.
    head = rev(root,"HEAD")
    parent = rev(root,head+"^1")
    require(rev(root,original+"^1") == source and
            patch_id(root,source,original) == patch_id(root,parent,head), "changed audit delta")
    roots = tuple(p for flag in m.AUDITS for p in m.audit_roots(root,source,flag))
    extra = roots + ("research/evidence_gap",)
    intervening(root,source,parent,extra)
    if ready:
        require(parent == tip, "unexpected audit parent")
    else:
        intervening(root,parent,tip,extra)
    require(rev(root,head+":"+m.M6_DIR) == rev(root,source+":"+m.M6_DIR), "audit source changed")
    req = m.committed(root,head)
    require(binding == m.read_binding(root,source,req), "different audit input")


def patch_id(root, parent, head):
    # Compare every change in the integrated job, not only the M6 directory.
    raw = git(root, "diff-tree", "--no-commit-id", "-r", "--no-abbrev", "--raw",
              "--no-renames", "-z", parent, head)
    require(bool(raw), "empty proposal")
    return m.digest(raw)


def check_governor_history(root, before, commits, saved, blob):
    history = GOV_RESULT.rsplit("/", 1)[0] + "/history"
    path = None
    if saved is not None:
        require(bool(commits) and saved["material_delta"] is True, "material receipt not committed")
        require("prior_false_bootstrap_supersession" in saved, "unsupported governor baseline")
        day = m.clock(saved["generated_at_utc"]).strftime("%Y/%m/%d")
        suffix = "-bootstrap-supersession" if saved["prior_false_bootstrap_supersession"] else ""
        path = history + "/" + day + "/" + saved["semantic_fingerprint"][:16] + suffix + ".json"
    for commit in dict.fromkeys(commits):
        delta = git(root, "diff", "--no-renames", "--name-status", "-z", before, commit, "--", history)
        if path is None:
            require(not delta, "no-op changed governor history")
            continue
        require(delta in (b"", b"A\0" + path.encode() + b"\0"), "governor history rewritten")
        entry = git(root, "ls-tree", "-z", commit, "--", path)
        require(entry == ("100644 blob " + blob + "\t" + path + "\0").encode(),
                "missing or different governor history")


def validate(root, before, folder, run, execution, *, committed_at=()):
    plan, req = m.transaction(root, before, folder)
    require(plan["run"] == run and plan["attempt"] == execution["attempt"]
            and plan["workflow"] == execution["workflow_commit"], "wrong job")
    with m.sealed(root / m.TARGET, req):
        pass
    with m.directory(folder) as fd:
        result = m.decode(m.read_file(fd, "consumer", m.ROOT_BYTES))
    data = (root/GOV_RESULT).read_bytes()
    require(set(result) == {"checkout","proof","output","semantic","material","plan"}
            and result["checkout"] == before and result["proof"] == req.expected_sha256
            and result["plan"] == m.digest(m.canonical(plan))
            and type(result["material"]) is bool
            and (isinstance(result["semantic"], str) and m.HEX.fullmatch(result["semantic"])
                 if result["material"] else result["semantic"] is None)
            and m.digest(data) == result["output"], "missing governor binding")
    # A separate output can create a commit while the governor reuses LATEST.
    # An old material receipt alone cannot establish a new material write.
    expected = ("100644 blob " + m.identity(data)["blob"] + "\t" + GOV_RESULT + "\0").encode()
    prior = git(root, "ls-tree", "-z", before, "--", GOV_RESULT)
    require(not prior or prior.startswith(b"100644 blob "), "wrong prior governor mode")
    require(result["material"] == (prior != expected), "governor material flag disagrees with Git")
    for commit in dict.fromkeys(committed_at):
        require(git(root, "ls-tree", "-z", commit, "--", GOV_RESULT) == expected,
                "missing or different governor output")
    if result["material"]:
        saved = m.decode(data, canonical=False)
        require(saved["semantic_fingerprint"] == result["semantic"] and
                saved["source_bindings"]["m6_events"]["sha256"] == m.Reader(req).pin["manifest_sha256"],
                "unbound material governor")
    else:
        # Reused LATEST must still have its own byte-identical material history.
        # This does not claim that a new receipt was materialized on a no-op.
        check_governor_history(root, before, (before,), m.decode(data, canonical=False),
                               m.identity(data)["blob"])
    check_governor_history(root, before, committed_at, saved if result["material"] else None,
                           m.identity(data)["blob"])
    return plan


def proposal(root, before, folder, run, execution, original, tip, phase):
    head = rev(root, "HEAD")
    commits = (original, head, tip) if phase == "accepted" else (original, head)
    plan = validate(root, before, folder, run, execution, committed_at=commits)
    parent = rev(root, head+"^1")
    require(rev(root, original+"^1") == before, "wrong original base")
    require(rev(root, head+":"+m.M6_DIR) == plan["tree"] == rev(root, original+":"+m.M6_DIR),
            "uncommitted or mixed snapshot")
    require(rev(root, head+":"+GOV_RESULT) == m.identity((root/GOV_RESULT).read_bytes())["blob"],
            "governor not in commit")
    require(patch_id(root, before, original) == patch_id(root, parent, head), "rebase changed patch")
    require(m.committed(root, head).expected_sha256 == plan["proof_sha256"], "publication mismatch")
    intervening(root, before, parent)
    if phase == "advance":
        intervening(root, parent, tip)
    elif phase == "ready":
        require(parent == tip, "incorrect parent")
    elif phase == "accepted":
        readback(root, tip)
        intervening(root, head, tip)
        require(rev(root, tip+":"+m.M6_DIR) == plan["tree"], "different live generation")
        m.ordinal(root, head, tip)
        cleanup(folder)
    else:
        raise ValueError("unknown phase")


def readback(root, tip):
    require(rev(root, "FETCH_HEAD") == rev(root, "refs/remotes/origin/main") == tip,
            "no authoritative Git readback")


def cleanup(folder):
    with m.directory(folder) as fd:
        with os.scandir(fd) as rows:
            require(sorted(p.name for p in rows) == ["consumer", "plan"], "unexpected staging files")
        # Only the two one-run local records, after authoritative Git readback.
        for name in ("consumer", "plan"):
            os.unlink(name, dir_fd=fd)
        os.fsync(fd)
    folder.rmdir()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("reproduce","audit-advance","audit-ready","stage","advance","ready","accepted","unchanged"))
    ap.add_argument("--checkout", required=True)
    ap.add_argument("--transaction", type=Path)
    ap.add_argument("--binding")
    ap.add_argument("--original")
    ap.add_argument("--tip")
    a = ap.parse_args()
    root = Path.cwd()
    before, folder = m.object_id(a.checkout), a.transaction
    if a.phase in ("reproduce","audit-advance","audit-ready"):
        require(os.environ.get("GITHUB_JOB") == "learn-and-validate", "unexpected adaptive caller")
        if a.phase == "reproduce":
            print("binding=" + reproduce(root, before))
        else:
            audit_tip(root, before, m.object_id(a.original), m.object_id(a.tip),
                      a.binding, a.phase == "audit-ready")
        return
    require(folder is not None, "missing transaction")
    run, execution = m.job()
    if a.phase == "stage":
        cutoff = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        generate(root, before, folder, execution, run, cutoff)
    elif a.phase == "unchanged":
        m.checkout(root, before)
        tip = m.object_id(a.tip)
        readback(root, tip)
        plan = validate(root, before, folder, run, execution)
        intervening(root, before, tip)
        require(rev(root, tip+":"+m.M6_DIR) == rev(root, before+":"+m.M6_DIR) == plan["tree"],
                "changed generation")
        cleanup(folder)
    else:
        proposal(root, before, folder, run, execution, m.object_id(a.original), m.object_id(a.tip), a.phase)


if __name__ == "__main__":
    main()
