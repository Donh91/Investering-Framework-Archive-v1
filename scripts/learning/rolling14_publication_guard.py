"""Optional Rolling14 publication guard; no settlement or release authority."""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import subprocess
from zoneinfo import ZoneInfo

ROOT = Path("04_MARKET_LEARNING/handlekompas/research/rolling_14d")
CONTRACT = "KOMPAS_ROLLING_14D_HISTORICAL_ACCOUNTABILITY_v1"
MAX_BYTES = 8_000_000


def git(*args, data=None, check=True):
    return subprocess.run(("git", *args), input=data, capture_output=True, check=check)


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out

def finite_float(token):
    number = float(token)
    if not math.isfinite(number):
        raise ValueError("nonfinite JSON value")
    return number


def reject_constant(token):
    raise ValueError("nonstandard JSON constant")


def read_json(data):
    doc = json.loads(data, object_pairs_hook=unique, parse_float=finite_float,
                     parse_constant=reject_constant)
    # Bound object nesting separately from interpreter-dependent decoder limits.
    stack = [(doc, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > 64:
            raise ValueError("optional JSON nesting limit")
        if isinstance(item, dict):
            stack.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            stack.extend((v, depth + 1) for v in item)
    return doc


def allowed(asof):
    t = dt.datetime.fromisoformat(asof.replace("Z", "+00:00"))
    if t.utcoffset() != dt.timedelta(0):
        raise ValueError("expected UTC asof")
    day = t.astimezone(ZoneInfo("Europe/Copenhagen")).date()
    shard = Path(f"{day:%Y/%m/%d}")
    d = {ROOT / "daily" / shard / f"{day}_ROLLING14.json": "rolling14"}
    if day.isoweekday() == 7:
        d[ROOT / "all_history" / shard / f"{day}_FULL_HISTORY.json"] = "all"
    return day, d


def read_bounded(path, limit):
    if any(p.is_symlink() for p in path.parents):
        raise ValueError("unexpected symlink")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("expected regular file")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("oversized optional report")
    return data


def payload(path, scope, day, asof):
    data = read_bounded(path, MAX_BYTES)
    doc = read_json(data)
    if not isinstance(doc, dict):
        raise ValueError("report not object")
    if (doc.get("contract") != CONTRACT or doc.get("scope") != scope
        or doc.get("copenhagen_date") != day.isoformat()
        or doc.get("generated_at_utc") != asof
        or doc.get("research_only") is not True
        or doc.get("frozen_forecasts_unchanged") is not True
        or doc.get("automatic_model_reweighting") is not False
        or doc.get("trade_permission") != "NONE"):
        raise ValueError("unexpected research report")
    if out("rev-parse","--is-shallow-repository") != "false":
        raise ValueError("incomplete publication history")
    if (out("ls-tree", "HEAD", "--", path.as_posix())
            or out("log", "--first-parent", "--diff-merges=first-parent", "--no-renames",
                   "-1", "--format=%H", "HEAD", "--", path.as_posix())):
        raise ValueError("historical report already committed")
    companion = doc.get("daily_shadow_calibration", {})
    require(isinstance(companion, dict))
    for item in (companion, companion.get("risk_observations", {}),
                 companion.get("seven_day_width", {})):
        require(isinstance(item, dict))
        for field in ("trading", "promotion", "automatic_model_reweighting",
                      "automatic_promotion", "portfolio_execution"):
            require(item.get(field, False) is False)
        require(item.get("trade_permission", "NONE") == "NONE")
    if companion.get("status") == "RESEARCH_ONLY":
        require(companion.get("trading") is False and companion.get("promotion") is False)
    if "risk_observations" in companion:
        nested = companion["risk_observations"]
        if nested.get("status") != "UNKNOWN":
            require(nested.get("trading") is False and nested.get("promotion") is False)
        if nested.get("status") in ("PENDING", "DESCRIPTIVE_ONLY"):
            require(companion.get("status") == "RESEARCH_ONLY")
    seven = companion.get("seven_day_width", {})
    if seven.get("status") == "PENDING_MAIN_PROOF":
        require(companion.get("status") == "RESEARCH_ONLY")
        require(seven.get("checkout") == out("rev-parse", "HEAD"))
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def attempt():
    return [os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]]


def seal(manifest, asof, paths):
    day, limits = allowed(asof)
    rows = {}
    for name in paths:
        path = Path(name)
        if path not in limits or name in rows or path.as_posix() != name:
            raise ValueError("unexpected path")
        body = payload(path, limits[path], day, asof)
        rows[name] = [len(body), digest(body)]
    record = {"attempt": attempt(), "head": git("rev-parse","HEAD").stdout.decode().strip(),
              "asof": asof, "reports": rows,
              "source": os.environ.get("ROLLING14_SOURCE")}
    with manifest.open("x", encoding="utf-8") as f:
        json.dump(record, f, sort_keys=True)


def stage(manifest, outcome, record=None):
    # Clear only staged research entries, regardless of optional step result.
    # A Git failure here must stop publication, not conceal unknown index state.
    paths = (ROOT / "daily", ROOT / "all_history")
    staged = git("diff", "--cached", "--name-only", "-z", "--", *paths).stdout
    if staged:
        names = [name.decode() for name in staged.rstrip(b"\0").split(b"\0")]
        git("restore", "--staged", "--", *names)
    if outcome != "success":
        return False
    if record is None:
        record = read_json(read_bounded(manifest, 8192))
    if record["attempt"] != attempt() or record["head"] != git("rev-parse","HEAD").stdout.decode().strip():
        raise ValueError("wrong attempt or checkout")
    day, limits = allowed(record["asof"])
    reports = record["reports"]
    if not isinstance(reports, dict) or len(reports) > len(limits):
        raise ValueError("bad allowlist")
    ready = {}
    for name, binding in reports.items():
        p = Path(name)
        if p not in limits or p.as_posix() != name:
            raise ValueError("unexpected path")
        data = payload(p, limits[p], day, record["asof"])
        if [len(data), digest(data)] != binding:
            raise ValueError("validated bytes changed")
        ready[name] = data
    # One index update after every candidate validates. Stage the captured bytes,
    # not a second read of a mutable working-tree path.
    index = b""
    for name, data in ready.items():
        oid = git("hash-object", "-w", "--stdin", data=data).stdout.strip()
        index += b"100644 " + oid + b"\t" + name.encode() + b"\0"
    if index:
        git("update-index", "-z", "--index-info", data=index)
    return bool(ready)


def out(*args):
    return git(*args).stdout.decode("ascii").strip()


def require(condition):
    if not condition:
        raise ValueError("unverified optional publication")


def verify_origin(checkout):
    # The official step stays authoritative. This second check gates research only.
    head = out("rev-parse", "HEAD")
    require(checkout == head or out("show", "-s", "--format=%P", head) == checkout)
    if checkout != head:
        git("diff", "--quiet", checkout, head, "--", ".",
            ":(exclude)04_MARKET_LEARNING/handlekompas/official/outcomes/**",
            ":(exclude)04_MARKET_LEARNING/handlekompas/strategic/outcomes/**",
            ":(exclude)04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes/**",
            ":(exclude)04_MARKET_LEARNING/handlekompas/research/interpretation_learning_v1/**")
    require(out("symbolic-ref", "--short", "HEAD") == "main")
    require(not out("diff", "--cached", "--name-only"))
    git("diff", "--quiet", "HEAD", "--", ".")
    git("fetch", "--no-tags", "origin", "main")
    require(out("rev-parse", "FETCH_HEAD") == head)
    return head


def confirm(base, candidate, rows):
    git("fetch", "--no-tags", "origin", "main")
    tip = out("rev-parse", "FETCH_HEAD")
    require(out("show", "-s", "--format=%P", candidate) == base)
    history = out("rev-list", "--first-parent", "--max-count=128", tip).splitlines()
    require(candidate in history)
    require(set(out("diff", "--name-only", base, candidate).splitlines()) == set(rows))
    for name, binding in rows.items():
        # A later edit followed by a restore is not a continuous receipt.
        require(not out("log", "--first-parent", "--diff-merges=first-parent",
                        "--format=%H", candidate + ".." + tip, "--", name))
        require(out("ls-tree", candidate, "--", name).startswith("100644 blob "))
        blob = out("rev-parse", candidate + ":" + name)
        require(out("rev-parse", tip + ":" + name) == blob)
        data = git("cat-file", "blob", blob).stdout
        require([len(data), digest(data)] == binding)
    return tip


def publish(manifest, outcome, checkout):
    if outcome != "success":
        return "OPTIONAL_REJECTED"
    require(os.environ.get("GITHUB_EVENT_NAME") in ("schedule", "workflow_dispatch"))
    # Preserve the same parsed manifest throughout validation, commit and readback.
    record = read_json(read_bounded(manifest, 8192))
    require(record["attempt"] == attempt())
    if not record["reports"]:
        return "NO_NEW_REPORT"
    base = verify_origin(checkout)
    require(record["head"] == base and record["source"] == checkout)
    for name in record["reports"]:
        _, limits = allowed(record["asof"])
        require(Path(name) in limits and Path(name).as_posix() == name)
        raw = read_bounded(Path(name), MAX_BYTES)
        doc = read_json(raw)
        require(doc.get("first_known_publication_verified") is False
                and "certified_predictive_skill" in doc and doc["certified_predictive_skill"] is None
                and [len(raw), digest(raw)] == record["reports"][name])
    require(stage(manifest, outcome, record))
    rows = record["reports"]
    require(set(out("diff", "--cached", "--name-only").splitlines()) == set(rows))
    require(set(out("diff", "--cached", "--diff-filter=A", "--name-only").splitlines()) == set(rows))
    tree = out("write-tree")
    for name, binding in rows.items():
        data = git("show", tree + ":" + name).stdout
        require([len(data), digest(data)] == binding)
    run, number = attempt()
    require(run.isdecimal() and number.isdecimal())
    git("commit", "-m", f"learning: optional Rolling14 {run} attempt {number}")
    candidate = out("rev-parse", "HEAD")
    require(out("show", "-s", "--format=%P", candidate) == base)
    require(out("rev-parse", "HEAD^{tree}") == tree)
    # One ordinary push. No retry or rebase. Only our exact commit may count.
    pushed = git("push", "origin", candidate + ":refs/heads/main", check=False)
    tip = confirm(base, candidate, rows)
    state = "REMOTE_CONFIRMED" if pushed.returncode == 0 else "REMOTE_PRESENT_NO_ACK"
    observed = dt.datetime.now(dt.timezone.utc).isoformat()
    blobs = {name: out("rev-parse", candidate + ":" + name) for name in rows}
    return json.dumps({"state": state, "original_checkout": checkout, "parent": base,
                       "producer_head": base, "confirmed_at_utc": observed, "blobs": blobs,
                       "event": os.environ.get("GITHUB_EVENT_NAME"), "admitted": False,
                       "attempt": attempt(), "commit": candidate, "tip": tip,
                       "asof": record["asof"], "reports": rows}, sort_keys=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("seal", "stage", "publish"))
    parser.add_argument("manifest", type=Path)
    parser.add_argument("clock_or_outcome")
    parser.add_argument("path", nargs="*")
    ns = parser.parse_args()
    if ns.phase == "seal":
        seal(ns.manifest, ns.clock_or_outcome, ns.path)
    elif ns.phase == "publish":
        result = publish(ns.manifest, ns.clock_or_outcome, os.environ["ROLLING14_SOURCE"])
        print(result)
        if result.startswith("{"):
            target = Path("/tmp") / ns.manifest.with_suffix(".receipt.json").name
            with target.open("x", encoding="utf-8") as f:
                f.write(result + "\n")
    else:
        try:
            ok = stage(ns.manifest, ns.clock_or_outcome)
        except (ValueError, KeyError, TypeError, OSError, RecursionError):
            # A missing receipt or invalid optional file must not veto mature outcomes.
            print("ROLLING14_REJECTED_OPTIONAL_INPUT")
            return
        print("ROLLING14_STAGED" if ok else "ROLLING14_NOT_STAGED")


if __name__ == "__main__":
    main()
