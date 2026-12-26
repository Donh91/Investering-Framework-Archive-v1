"""Shadow S1-to-Chief handoff. No network, writes, approval or merge authority."""

import hashlib
import json
import re
from datetime import datetime, timezone

REPO = "Donh91/Investering-Framework-Archive-v1"
SCHEMA = "S1_CHIEF_HANDOFF_v1"


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}", value) is not None


def _positive(value):
    return type(value) is int and value > 0


def _time(value):
    if not isinstance(value, str) or re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z", value) is None:
        raise ValueError("UTC timestamp required")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def _native_classifier():
    """Load only the existing classifier beside this trusted checkout, never PR code."""
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "scripts/governance/s1_decision_v1.py"
    if path.resolve() != path:
        raise ValueError("classifier path")
    spec = spec_from_file_location("_s1_handoff_native_classifier", path)
    if spec is None or spec.loader is None:
        raise ValueError("classifier loader")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.pr_gates, module.unverified_gate


def handoff(decision, brief, now, *, require_native=True):
    """Project a verified reader's snapshot; the caller authenticates its source.

    An empty result on invalid data is unknown, never permission to close a case.
    Only structured identifiers and fixed enums leave the projector; no PR text does.
    Only non-draft entries in the brief are evaluated. An invalid or partial
    result is never permission to close or clear existing Chief follow-up.
    """
    out = {"schema": SCHEMA, "authority": "NONE", "merge_authorized": False,
           "owner_approval_requested": False, "cases": [], "status": "UNVERIFIED"}
    if not isinstance(decision, dict) or not isinstance(brief, dict):
        return out
    repo = brief.get("repo")
    if (decision.get("schema") != "S1_DECISION_V1"
            or decision.get("observer") != "S1_OBSERVER_v10"
            or brief.get("schema") != "S1_TICK_BRIEF_V1"
            or not isinstance(repo, dict) or repo.get("full_name") != REPO
            or type(repo.get("id")) is not int or repo["id"] != 1289482022
            or repo.get("identity") is not True
            or brief.get("complete") is not True or decision.get("pins_ok") is not True
            or not _sha(decision.get("main"))
            or any(decision.get(k) != brief.get(k)
                   for k in ("main", "run_id", "run_attempt", "generated_at"))
            or not _positive(decision.get("run_id"))
            or not _positive(decision.get("run_attempt"))
            or not _positive(brief.get("run_id"))
            or not _positive(brief.get("run_attempt"))
            or not isinstance(brief.get("prs"), list)):
        return out
    try:
        issued = _time(decision["generated_at"])
        current = _time(now)
        expiry = _time(decision.get("expires_at"))
        if not issued <= current < expiry or (current - issued).total_seconds() > 2700:
            return dict(out, status="STALE_OR_FUTURE")
    except (ValueError, KeyError, TypeError, OverflowError):
        return out
    cases = []
    skipped = unknown = 0
    counts = {}
    for entry in brief["prs"]:
        if isinstance(entry, dict) and _positive(entry.get("n")):
            counts[entry["n"]] = counts.get(entry["n"], 0) + 1
    allowed = ("LOW", "MEDIUM", "HIGH", "HIGH_IMPACT", "OWNER_GATED",
               "EXTREME", "UNCLEAR")

    def risk(container, field, default="UNCLEAR"):
        value = container.get(field, default) if isinstance(container, dict) else default
        return value if value in allowed else "UNCLEAR"

    # A native decision summary contains at most six first blockers. Read the
    # full existing classifier, not a second approximation of merge policy.
    # Legacy replay is opt-in and never an authenticated complete gate census.
    native = require_native or "review_policy" in decision or "thin" in brief
    reader = None
    unread_gate = None
    cfg = brief.get("thin")
    intent_prs = set()
    if native:
        try:
            if (not isinstance(cfg, dict)
                    or cfg.get("review_policy") != decision.get("review_policy")
                    or cfg.get("review_policy") not in ("CODEX_FINAL_REQUIRED", "CODEX_CLAUDE_OR_OFFLINE_RECALL", "NATIVE_GATES")
                    or cfg.get("fallback_route") not in ("OFF", "ON")
                    or cfg.get("executor") != decision.get("executor")
                    or cfg.get("executor") not in ("OFF", "SHADOW", "LIVE")
                    or not isinstance(brief.get("open_intents"), list)
                    or not all(isinstance(i, dict) and _positive(i.get("pr")) for i in brief["open_intents"])):
                raise ValueError("native config")
            intent_prs = {i["pr"] for i in brief["open_intents"]}
            reader, unread_gate = _native_classifier()
        except Exception:  # diagnostic only: a broken local classifier cannot clear work
            unknown += 1
    stops = {}
    raw = decision.get("skipped", [])
    if not isinstance(raw, list):
        unknown += 1
        raw = []
    for reason in raw:
        match = isinstance(reason, str) and re.fullmatch(
            r"([1-9][0-9]{0,15}):(C[1-9]|B1):([^\r\n]+)", reason)
        if not match or not match[3].strip() or counts.get(int(match[1])) != 1:
            unknown += 1
            continue
        stops.setdefault(int(match[1]), set()).add(match[2])

    for entry in brief["prs"]:
        if not (isinstance(entry, dict) and _positive(entry.get("n"))
                and counts[entry["n"]] == 1 and _sha(entry.get("head"))):
            unknown += 1
            continue
        if entry.get("skip") == "B1:fork_head":
            skipped += 1
            continue
        item = entry.get("item")
        risks = (risk(entry.get("lane"), "risk_floor"),
                 risk(entry.get("thin"), "risk"),
                 "LOW" if item is None else risk(item, "risk"))
        # The decision summary caps skips at six. The brief records C1-C6
        # on each PR. Only an explicit empty list proves no open gates.
        gates = set(stops.get(entry["n"], ()))
        evidence = entry.get("open")
        incomplete = not isinstance(evidence, list)
        if isinstance(evidence, list):
            for reason in evidence:
                match = isinstance(reason, str) and re.fullmatch(r"(C[1-6]):([^\r\n]+)", reason)
                if match and match[2].strip():
                    gates.add(match[1])
                else:
                    incomplete = True
        review_only = False
        if native:
            try:
                if reader is None:
                    raise ValueError("classifier unavailable")
                reasons = reader(entry, cfg, intent_prs)
                if not isinstance(reasons, list):
                    raise ValueError("native gates")
                classified = set()
                for reason in reasons:
                    match = isinstance(reason, str) and re.fullmatch(r"(C[1-9]|B1):([^\r\n]+)", reason)
                    if not match or not match[2].strip():
                        raise ValueError("native gate")
                    classified.add(match[1])
                if any(unread_gate(reason) for reason in reasons) or not gates.issubset(classified):
                    incomplete = True
                gates.update(classified)
                review_only = (isinstance(entry.get("author"), dict) and entry["author"].get("s1") is False
                               and reasons in (["C5:independent_review_required"], ["C5:codex_authored"]))
            except Exception:  # malformed native evidence must not hide a case
                incomplete = True
        if entry.get("skip") or "UNCLEAR" in risks or incomplete:
            unknown += 1
        thin = entry.get("thin")
        review = entry.get("review")
        flags = []
        if isinstance(review, dict) and (review.get("changes_requested") or review.get("unresolved_p0p1")):
            flags.append("FINDINGS")
        if isinstance(thin, dict):
            if thin.get("hold_labels"):
                flags.append("HOLD")
            if thin.get("claude") == "VETO" or thin.get("p01_named"):
                flags.append("RECHECK_FINDINGS")
            if thin.get("diff_x"):
                flags.append("INSPECT_DIFF")
        if incomplete:
            flags.append("VERIFY_PR_GATES")
        if gates or flags or entry.get("skip") or any(r not in ("LOW", "MEDIUM") for r in risks):
            pr, head = entry["n"], entry["head"]
            high = any(r not in ("LOW", "MEDIUM") for r in risks)
            kind = "HIGH_EVIDENCE" if high else "BLOCKED"
            key = hashlib.sha256(f"{REPO}#{pr}:{head}:{kind}".encode()).hexdigest()
            cases.append({"pr": pr, "head": head, "key": key,
                          "next": flags[0] if flags else ("CHIEF_RECHECK_INDEPENDENT_REVIEW" if review_only else "CHIEF_RECHECK_NON_OWNER_GATES"),
                          "gates": sorted(gates), "flags": flags,
                          "risk_floor": risks[0], "observed_risk": risks[1],
                          "item_risk": risks[2]})
    return dict(out, status="SHADOW_PARTIAL" if unknown else "SHADOW_ONLY",
                cases=cases, skipped_entries=skipped, unknown_entries=unknown,
                native_gate_census=("CLASSIFIED" if native and not unknown else "UNVERIFIED" if native else "LEGACY_UNCLASSIFIED"),
                run=decision["run_id"], attempt=decision["run_attempt"], main=decision["main"])


def research_checks(queue, ready, now):
    """Match the two existing publications. Never run commands from a task."""
    if (queue.get("contract") != "REMEDIATION_MATURATION_ENGINE_v1"
            or ready.get("contract") != "CODEX_READY_TASKS_v1"):
        raise ValueError("contracts")
    for doc in (queue, ready):
        age = (_time(now) - _time(doc["generated_at_utc"])).total_seconds()
        if not 0 <= age <= 86400:
            raise ValueError("snapshot age")

    def index(rows):
        if not isinstance(rows, list):
            raise ValueError("rows")
        result = {}
        for row in rows:
            signature = row["signature"]
            if not re.fullmatch("[0-9a-f]{20}", signature) or signature in result:
                raise ValueError("signature")
            result[signature] = row
        return result

    items = index(queue["items"])
    intake = index(queue["research_intake"])
    tasks = index(ready["tasks"])
    if {s for s, row in intake.items() if row["state"] == "CODEX_READY"} != tasks.keys() & intake.keys():
        raise ValueError("ready set")
    checks = []
    for sig, task in sorted(tasks.items()):
        if not task.get("candidate_id") and sig not in intake and not items[sig].get("candidate_id"):
            continue
        binding = intake[sig]
        item = items[sig]
        if (not task.get("candidate_id")
                or any(row["state"] != "CODEX_READY" for row in (item, binding, task))
                or any(task[k] != item[k] or task[k] != binding[k]
                       for k in ("candidate_id", "candidate_sha256"))
                or task["task_contract_sha256"] != item["task_contract_sha256"]
                or not all(re.fullmatch("[0-9a-f]{64}", task[k])
                           for k in ("candidate_sha256", "task_contract_sha256"))):
            raise ValueError("binding")
        checks.append(dict(signature=sig, candidate_sha256=task["candidate_sha256"],
                           task_contract_sha256=task["task_contract_sha256"],
                           next="CHECK_ORIGINAL_CLAIM_AND_REPRODUCE"))
    return checks


def completion(body, now, queue=None, ready=None, *, require_native=True):
    """Caller supplies authenticated #2218 bytes and optional same-checkout queues."""
    def block(tag):
        start, end = (f"<!-- {tag} {side} -->" for side in ("BEGIN", "END"))
        if body.count(start) != 1 or body.count(end) != 1:
            raise ValueError("markers")
        if body.index(start) >= body.index(end):
            raise ValueError("order")
        payload = body.split(start)[1].split(end)[0].strip()
        match = re.fullmatch(r"```json\n(.*)\n```", payload, re.S)
        if not match:
            raise ValueError("fence")
        return json.loads(match[1], object_pairs_hook=_unique)

    result = handoff(None, None, now)
    try:
        decision, brief = block("S1_DECISION_V1"), block("S1_TICK_BRIEF_V1")
        result = handoff(decision, brief, now, require_native=require_native)
        if result["status"] not in ("SHADOW_ONLY", "SHADOW_PARTIAL"):
            return result
        result["issued"] = decision["generated_at"]
        drafts = brief["drafts"]
        if (not isinstance(drafts, list) or not all(map(_positive, drafts))
                or len(set(drafts)) != len(drafts)
                or any(isinstance(p, dict) and _positive(p.get("n")) and p["n"] in drafts
                       for p in brief["prs"])):
            raise ValueError("drafts")
        result["drafts_to_read"] = sorted(drafts)
        result["coordination"] = "RECHECK_CLAIMS" if (
            result["status"] == "SHADOW_ONLY" and result.get("native_gate_census") == "CLASSIFIED"
            and brief.get("open_intents") == []
            and decision.get("executor") == "LIVE" and decision.get("action") == "NOOP"
            and "halt" in decision and decision.get("merge", True) is None
            and decision.get("unverified") == [] and decision.get("halt") is None
        ) else "RECONCILE_EXECUTOR_FIRST"
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return handoff(None, None, now)
    result["research_status"] = "NOT_SUPPLIED"
    if queue is not None or ready is not None:
        try:
            result["research_to_check"] = research_checks(queue, ready, now)
            result["research_status"] = "MATCHED"
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            result.update(status="SHADOW_PARTIAL", research_status="UNVERIFIED",
                          coordination="RECONCILE_EXECUTOR_FIRST")
    return result


def _candidate_matches(root, task):
    path = task["candidate_path"]
    if not re.fullmatch(r"research/codex/intake/\d{4}/\d{2}/[a-z0-9_-]+\.json", path):
        return False
    source = root / path
    if source.resolve() != source or source.stat().st_size > 512000:
        return False
    candidate = json.loads(source.read_bytes(), object_pairs_hook=_unique)
    canonical = json.dumps(candidate, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return (candidate.get("contract") == "CODEX_RESEARCH_CANDIDATE_v1"
            and candidate.get("candidate_id") == task["candidate_id"]
            and hashlib.sha256(canonical.encode()).hexdigest() == task["candidate_sha256"])


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("ambiguous JSON")
    return result


def build_checks(body, now, queue, ready, census, root, expected, *, require_native=True):
    """Use only the build's existing list read. Mentions are untrusted leads.

    This is pre-publication evidence. No write, reservation or review authority.
    Never treat a missing reference or an old timestamp as an available claim.
    """
    result = completion(body, now, queue, ready, require_native=require_native)
    if result["status"] not in ("SHADOW_ONLY", "SHADOW_PARTIAL"):
        return result
    try:
        if (census["complete"] is not True
                or not _positive(census["run"]) or not _positive(census["attempt"])
                or (result["run"], result["attempt"], result["main"]) != expected
                or (census["run"], census["attempt"], census["main"]) != expected):
            raise ValueError("generation")
        current = _time(now)
        seen, drafts, candidates, local = set(), set(), [], {}
        for n, draft, head_repo, base_repo, head, updated, base in census["rows"]:
            if (not _positive(n) or n in seen or type(draft) is not bool
                    or not _positive(base_repo) or base_repo != 1289482022):
                raise ValueError("identity")
            seen.add(n)
            if draft:
                drafts.add(n)
            if head_repo != base_repo or not _positive(head_repo) or base != "main":
                continue
            if not _sha(head):
                raise ValueError("head")
            local[n] = head
            age = (current - _time(updated)).total_seconds()
            if age < 0:
                raise ValueError("clock")
            if draft and age >= 36000:
                candidates.append((age, n, head))
        if drafts != set(result["drafts_to_read"]) or any(
                local.get(c["pr"]) != c["head"] for c in result["cases"]):
            raise ValueError("changed census")
        links = {}
        for n, sig in census["mentions"]:
            if not _positive(n) or n not in seen or not re.fullmatch("[0-9a-f]{20}", sig):
                raise ValueError("mention")
            if n in local:
                links.setdefault(sig, set()).add(n)
        # Four per hourly slot. For a stable backlog, visit every page before repeating.
        ordered = sorted(candidates, key=lambda x: (-x[0], x[1]))
        pages = max(1, (len(ordered) + 3) // 4)
        start = 4 * (int(_time(result["issued"]).timestamp() // 3600) % pages)
        result["draft_checks"] = [
            dict(pr=n, head=head, age_hours=int(age // 3600), next="CHECK_ORIGINAL_CLAIM")
            for age, n, head in ordered[start:start + 4]]
        result["draft_scope"] = dict(observed=len(drafts), eligible_for_read=len(ordered),
                                     outside_scope=len(drafts - local.keys()))
        result["census_status"] = "BOUND"
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return dict(result, status="SHADOW_PARTIAL", census_status="UNVERIFIED",
                    coordination="RECONCILE_EXECUTOR_FIRST", research_to_check=[],
                    research_status="UNVERIFIED")
    for row in result.get("research_to_check", []):
        sig = row["signature"]
        row["references"] = [dict(pr=n, head=local[n]) for n in sorted(links.get(sig, ()))]
        task = next(t for t in ready["tasks"] if t["signature"] == sig)
        try:
            verified = _candidate_matches(root, task)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, RuntimeError):
            verified = False
        row["candidate_verified"] = verified
        if not verified:
            result.update(status="SHADOW_PARTIAL", research_status="UNVERIFIED",
                          coordination="RECONCILE_EXECUTOR_FIRST")
            row["next"] = "RECHECK_SOURCE"
        elif row["references"]:
            row["next"] = "VERIFY_EXISTING_PR_AND_CLAIM"
    return result


if __name__ == "__main__":
    import sys
    from pathlib import Path

    if sys.argv[1:] == ["--brief"] or (len(sys.argv) == 3 and sys.argv[1] == "--build"):
        root = Path(__file__).resolve().parents[2]
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        def read(name):
            try:
                return json.loads((root / name).read_bytes(), object_pairs_hook=_unique)
            except (OSError, ValueError, RecursionError):
                return {}
        args = (sys.stdin.read(), now, read("LATEST_REMEDIATION_QUEUE.json"),
                read("LATEST_CODEX_READY_TASKS.json"))
        if sys.argv[1] == "--build":
            import os
            expected = (int(os.environ["GITHUB_RUN_ID"]), int(os.environ["GITHUB_RUN_ATTEMPT"]),
                        os.environ["GITHUB_SHA"])
            output = build_checks(*args, read(Path(sys.argv[2]).resolve()), root, expected, require_native=True)
        else:
            output = completion(*args, require_native=True)
    else:
        envelope = json.load(sys.stdin)
        output = handoff(envelope["decision"], envelope["brief"], envelope["now"], require_native=True)
    print(json.dumps(output, sort_keys=True))
