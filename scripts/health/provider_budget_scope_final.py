"""Detached #2576 account-final CFGI scope binding, layered on native V3 binding.

Caller must fetch workflow source at exact native checkout, full attempt jobs and
capture-job logs over authenticated GitHub APIs. No provider calls or writes.
Only materialize_final(), never the historical 4h-only builder, is a candidate
for the eventual protected writer. No reservation or monthly-spend authority.
"""
from datetime import datetime, timezone, timedelta
import io, re, zipfile
from scripts.health import provider_budget_capture_binding as bind
from scripts.health import provider_budget_status as budget

WORKFLOW_BLOB = "a8778aec99f08afd22c16c3cb000cbe01fee77e1"
FIELDS = {"4h": ["score", "volatility", "volume", "impulse", "technical", "social", "dominance", "trends", "whales", "orders"], "1d": ["score"]}
SYMBOLS = ["MARKET", "BTC", "ETH"]
DIR = {"4h": "cfgi-owner-output/", "1d": "cfgi-1d-owner-output/"}
COST = {"4h": 30, "1d": 3}


def require(ok, reason):
    if not ok: raise ValueError(reason)


def scopes(capture, workflow_raw):
    require(bind.git_blob(workflow_raw) == WORKFLOW_BLOB, "SCOPE_WORKFLOW_UNREVIEWED")
    slow = capture["execution_plan"].get("slow_macro_planned")
    require(type(slow) is bool, "SCOPE_PLAN_MISSING")
    if capture.get("trigger") == "workflow_dispatch":
        require(slow, "SCOPE_MANUAL_PLAN_CONTRADICTION")
    return ["4h", "1d"] if slow else ["4h"]


def logged_receipts(*, run, jobs, log_job_id, job_log, expected, capture):
    """Verify native attempt/job identity and order, not a caller sorted list."""
    rows = jobs.get("jobs")
    require(type(rows) is list and type(jobs.get("total_count")) is int
            and len(rows) == jobs["total_count"] and len({j.get("id") for j in rows}) == len(rows), "SCOPE_JOB_LIST_INCOMPLETE")
    require(all(j.get("run_id") == run["id"] and type(j.get("run_attempt")) is int
                and j["run_attempt"] == run["run_attempt"] and j.get("head_sha") == run["head_sha"] for j in rows), "SCOPE_JOB_ATTEMPT_MISMATCH")
    found = [j for j in rows if j.get("name") == "capture"]
    require(len(found) == 1 and type(log_job_id) is int and found[0].get("id") == log_job_id
            and found[0].get("status") == "completed" and found[0].get("conclusion") == "success", "SCOPE_CAPTURE_JOB_INELIGIBLE")
    job = found[0]
    start, end = bind.dt(job["started_at"]), bind.dt(job["completed_at"])
    cap = bind.dt(capture["captured_at_utc"])
    require(type(job_log) is str and 0 < len(job_log) <= bind.LIMIT_UNPACKED, "SCOPE_LOG_MISSING_OR_OVERSIZE")
    result = []
    for line in job_log.splitlines():
        if '"CFGI_OWNER_RECEIPT_v3"' not in line: continue
        stamp, sep, body = line.partition(" ")
        require(sep and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z", stamp), "SCOPE_LOG_CLOCK_INVALID")
        clock = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        r = bind.parse(body)
        require(type(r) is dict and r.get("contract") == "CFGI_OWNER_RECEIPT_v3", "SCOPE_LOG_CONTRACT_INVALID")
        retrieved = bind.dt(r["retrieved_at_utc"])
        # Captured/retrieved fields are second precision; original native log
        # order disambiguates two receipts printed in the same second.
        require(start <= retrieved <= clock <= end and clock < cap + timedelta(seconds=1)
                and (not result or (clock > result[-1][0]
                     and retrieved >= bind.dt(result[-1][2]["retrieved_at_utc"])
                     and retrieved >= result[-1][0].replace(microsecond=0))), "SCOPE_LOG_ORDER_OR_CLOCK_INVALID")
        result.append((clock, stamp, r))
    require([x[2].get("timeframe") for x in result] == expected, "SCOPE_LOG_RECEIPTS_MISSING_DUPLICATE_OR_REORDERED")
    return result


def final_header(logged):
    """Preserve every verified debit and final remaining; never infer missing headers."""
    previous = None; total = 0
    for _, _, receipt in logged:
        frame = receipt["timeframe"]; billing = receipt.get("billing")
        require(receipt.get("status") == "PASS" and receipt.get("fields") == FIELDS[frame]
                and type(receipt.get("row_count")) is int and receipt["row_count"] == 3
                and type(billing) is dict and billing.get("expected_credits") == COST[frame]
                and budget.v3_header_observations_valid(billing), "SCOPE_RECEIPT_INVALID")
        for h in billing["provider_credit_header_observations"]:
            used, remaining = h["credits_used_header"], h["credits_remaining_header"]
            require(type(used) is int and 0 <= used <= COST[frame] and type(remaining) is int and remaining >= 0,
                    "SCOPE_DEBIT_OR_REMAINING_UNKNOWN")
            require(previous is None or previous - remaining == used, "SCOPE_ACCOUNT_DEBIT_CONTRADICTION")
            total += used; previous = remaining
    require(previous is not None, "SCOPE_FINAL_HEADER_MISSING")
    return total, previous


def scope_members(artifact_raw, expected, logged, *, binding, capture, run):
    # V3 read_artifact validates whole ZIP digest, duplicate/path/symlink/size safety.
    bind.read_artifact(artifact_raw, binding)
    members = {}
    with zipfile.ZipFile(io.BytesIO(artifact_raw)) as z:
        for info in z.infolist():
            if not info.is_dir() and (info.filename == "collector-status.json" or any(info.filename.startswith(v) for v in DIR.values())):
                members[info.filename] = z.read(info)
    codes = bind.parse(members["collector-status.json"])
    require(type(codes) is dict and ("cfgi_sentiment_1d" in codes) == ("1d" in expected), "SCOPE_EXECUTION_STATUS_CONTRADICTION")
    for frame, owner in (("4h", "cfgi_sentiment"), ("1d", "cfgi_sentiment_1d")):
        prefix = DIR[frame]; pair = {k:v for k,v in members.items() if k.startswith(prefix)}
        if frame not in expected:
            require(not pair, "SCOPE_UNEXPECTED_1D_MEMBER"); continue
        require(type(codes.get(owner)) is int and codes[owner] == 0, "SCOPE_EXPECTED_OWNER_NONPASS")
        rname, sname = prefix + "receipt.json", prefix + "owner_snapshot.json"
        require(set(pair) == {rname, sname}, "SCOPE_EXPECTED_OWNER_MEMBERS_MISSING")
        r, s = bind.parse(pair[rname]), bind.parse(pair[sname])
        logged_r = next(x[2] for x in logged if x[2]["timeframe"] == frame)
        require(budget.canon(r) == budget.canon(logged_r) and r.get("sha256") == bind.sha256(pair[sname]), "SCOPE_ARTIFACT_RECEIPT_LOG_MISMATCH")
        require(s.get("contract") == "CFGI_OWNER_SNAPSHOT_v3" and s.get("source") == "CFGI_V3"
                and s.get("timeframe") == frame and s.get("fields") == FIELDS[frame]
                and s.get("symbols") == SYMBOLS and type(s.get("limit")) is int and s["limit"] == 1
                and s.get("retrieved_at_utc") == r.get("retrieved_at_utc")
                and budget.canon(s.get("billing")) == budget.canon(r.get("billing"))
                and type(s.get("rows")) is list and len(s["rows"]) == 3
                and all(type(x) is dict for x in s["rows"])
                and [x.get("symbol") for x in s["rows"]] == SYMBOLS
                and [x.get("asset_class") for x in s["rows"]] == ["index", "crypto", "crypto"]
                and all(x.get("owner_status") == "PASS" for x in s["rows"]), "SCOPE_OWNER_SNAPSHOT_IDENTITY_MISMATCH")
    return members


def materialize_final(*, artifact_raw, workflow_raw, jobs, log_job_id, job_log, now=None, **metadata):
    """Native proof first. Missing expected scope => bound UNKNOWN, not old 4h PASS."""
    binding, capture, row = bind.bind_metadata(**metadata)
    # Original V3 full artifact/capture checks remain mandatory, including 4h pair.
    base = bind.materialize(artifact_raw=artifact_raw, now=now, **metadata)
    generated = bind.dt(base["generated_at_utc"])
    proof = {"contract": "CFGI_ACCOUNT_FINAL_SCOPE_v1", "source_run_id": binding["source_run_id"],
             "capture_job_id": log_job_id, "workflow_checkout_blob": bind.git_blob(workflow_raw),
             "status": "UNKNOWN", "provider_first_publication_verified": False}
    try:
        expected = scopes(capture, workflow_raw)
        proof["expected_scopes"] = expected
        logs = logged_receipts(run=metadata["run"], jobs=jobs, log_job_id=log_job_id,
                               job_log=job_log, expected=expected, capture=capture)
        total, remaining = final_header(logs)
        members = scope_members(artifact_raw, expected, logs, binding=binding, capture=capture, run=metadata["run"])
        # Next ordinary 4h cost remains30, never the final 1d receipt's cost3.
        last = logs[-1][2]
        state, reason = (("EXHAUSTED", "CFGI_CREDITS_REMAINING_ZERO") if remaining == 0 else
                         ("LOW_INSUFFICIENT_FOR_NEXT_STANDARD_CALL", "CFGI_REMAINING_BELOW_CURRENT_STANDARD_CALL_COST") if remaining < COST["4h"] else
                         ("PASS", "CFGI_CREDITS_AVAILABLE"))
        cfgi = {"provider": "CFGI", "status": state, "reason": reason, "owner_receipt_status": "PASS",
                "retrieved_at_utc": last["retrieved_at_utc"], "credits_used": total, "credits_remaining": remaining,
                "current_standard_call_expected_credits": COST["4h"], "semantics": "FINAL_SCOPE_HEADERS_NOT_ACCOUNT_MONTHLY_SPEND"}
        proof.update(status="PASS", final_scope=expected[-1], receipts=[{"timeframe": r["timeframe"], "native_log_utc": stamp,
                     "retrieved_at_utc": r["retrieved_at_utc"], "receipt_sha256": bind.sha256(members[DIR[r["timeframe"]]+"receipt.json"]), "snapshot_sha256": r["sha256"]}
                     for _, stamp, r in logs])
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as e:
        # No market/credit values in proof reason. Original 4h positive observation
        # cannot become the account-final remaining after missing later scope.
        proof["reason"] = str(e) if re.fullmatch(r"SCOPE_[A-Z0-9_]+", str(e)) else "SCOPE_EVIDENCE_INVALID"
        cfgi = {"provider": "CFGI", "status": "UNKNOWN_CREDIT_HEADER_ABSENT", "reason": "CFGI_ACCOUNT_FINAL_SCOPE_UNPROVEN",
                "owner_receipt_status": "UNKNOWN", "retrieved_at_utc": None, "credits_used": None, "credits_remaining": None,
                "current_standard_call_expected_credits": None, "semantics": "NO_ACCOUNT_FINAL_HEADER"}
    result = budget.budget_packet(cfgi, binding["source_run_id"], generated, failed_attempt=base.get("failed_attempt"))
    result["source_binding"] = binding
    result["account_final_scope_binding"] = proof
    result["status_sha256"] = bind.sha256(budget.canon({k:v for k,v in result.items() if k != "status_sha256"}))
    return result


def latest_action_final(new, previous, *, source_evidence=None, legacy_source=None):
    """Protected writer must recompute from fresh authenticated evidence in the
    serialized write lane. A rehashed caller packet is never authority.
    source_evidence is the same exact native input to materialize_final, excluding now.
    """
    proof = new.get("account_final_scope_binding")
    require(type(proof) is dict and proof.get("contract") == "CFGI_ACCOUNT_FINAL_SCOPE_v1"
            and proof.get("source_run_id") == new.get("source_run_id")
            and proof.get("status") in ("PASS", "UNKNOWN")
            and proof.get("provider_first_publication_verified") is False, "SCOPE_FINAL_PROOF_REQUIRED")
    row = new.get("providers", {}).get("CFGI", {})
    require(type(row) is dict and row.get("provider") == "CFGI", "SCOPE_FINAL_PROVIDER_INVALID")
    if proof["status"] == "UNKNOWN":
        require(new.get("status") == "UNKNOWN" and row.get("status") == "UNKNOWN_CREDIT_HEADER_ABSENT"
                and row.get("reason") == "CFGI_ACCOUNT_FINAL_SCOPE_UNPROVEN"
                and row.get("owner_receipt_status") == "UNKNOWN"
                and row.get("semantics") == "NO_ACCOUNT_FINAL_HEADER"
                and all(k in row and row[k] is None for k in ("credits_remaining", "credits_used", "retrieved_at_utc", "current_standard_call_expected_credits")),
                "SCOPE_UNKNOWN_WITH_CREDIT_VALUES")
    else:
        expected = proof.get("expected_scopes")
        receipts = proof.get("receipts")
        require(expected in (["4h"], ["4h", "1d"]) and proof.get("final_scope") == expected[-1]
                and type(receipts) is list and all(type(x) is dict for x in receipts)
                and [x.get("timeframe") for x in receipts] == expected
                and type(proof.get("capture_job_id")) is int and proof["capture_job_id"] > 0
                and proof.get("workflow_checkout_blob") == WORKFLOW_BLOB,
                "SCOPE_FINAL_PROOF_MALFORMED")
        remaining, used = row.get("credits_remaining"), row.get("credits_used")
        require(type(remaining) is int and remaining >= 0 and type(used) is int
                and 0 <= used <= 3 * sum(COST[x] for x in expected)
                and type(row.get("current_standard_call_expected_credits")) is int
                and row["current_standard_call_expected_credits"] == COST["4h"]
                and row.get("owner_receipt_status") == "PASS"
                and row.get("semantics") == "FINAL_SCOPE_HEADERS_NOT_ACCOUNT_MONTHLY_SPEND", "SCOPE_FINAL_CREDIT_VALUES_INVALID")
        status, reason = (("EXHAUSTED", "CFGI_CREDITS_REMAINING_ZERO") if remaining == 0 else
                         ("LOW_INSUFFICIENT_FOR_NEXT_STANDARD_CALL", "CFGI_REMAINING_BELOW_CURRENT_STANDARD_CALL_COST") if remaining < COST["4h"] else
                         ("PASS", "CFGI_CREDITS_AVAILABLE"))
        require(row.get("status") == status and row.get("reason") == reason
                and new.get("status") == ("PASS" if status == "PASS" else "DEGRADED"), "SCOPE_FINAL_STATUS_CONTRADICTION")
        prior = None; hashes = set()
        cap = bind.dt(new["source_binding"]["capture_recorded_at_utc"])
        for r in receipts:
            require(set(r) == {"timeframe", "native_log_utc", "retrieved_at_utc", "receipt_sha256", "snapshot_sha256"}, "SCOPE_FINAL_RECEIPT_SHAPE")
            for k in ("receipt_sha256", "snapshot_sha256"):
                h = r[k]; require(type(h) is str and re.fullmatch(r"[a-f0-9]{64}", h) and h not in hashes, "SCOPE_FINAL_RECEIPT_HASH_INVALID"); hashes.add(h)
            log = r["native_log_utc"]
            require(type(log) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z", log), "SCOPE_FINAL_LOG_CLOCK_INVALID")
            clock = datetime.fromisoformat(log.replace("Z", "+00:00")); retrieved = bind.dt(r["retrieved_at_utc"])
            require(retrieved <= clock < cap + timedelta(seconds=1) and (prior is None or (clock > prior[0] and retrieved >= prior[1] and retrieved >= prior[0].replace(microsecond=0))), "SCOPE_FINAL_CLOCK_ORDER_INVALID")
            prior = (clock, retrieved)
        require(row.get("retrieved_at_utc") == receipts[-1]["retrieved_at_utc"], "SCOPE_FINAL_CLOCK_MISMATCH")
    require(type(source_evidence) is dict and "now" not in source_evidence, "SCOPE_FRESH_NATIVE_EVIDENCE_REQUIRED")
    recomputed = materialize_final(now=bind.dt(new["generated_at_utc"]), **source_evidence)
    require(budget.canon(new) == budget.canon(recomputed), "SCOPE_FINAL_RECOMPUTE_MISMATCH")
    # V3's same-attempt NOOP compares the native binding and provider values,
    # but does not know this companion's proof. Never preserve a contradictory
    # or missing final-scope proof as an identical attempt. Legacy unbound
    # source IDs are distinct and continue through V3's governed proof path.
    if previous is not None and previous.get("source_run_id") == new.get("source_run_id"):
        require(previous.get("status_sha256") == bind.sha256(budget.canon({
            k: v for k, v in previous.items() if k != "status_sha256"})), "LATEST_HASH_INVALID")
        if budget.canon(previous.get("account_final_scope_binding")) != budget.canon(recomputed["account_final_scope_binding"]):
            return "HOLD_SAME_ATTEMPT_SCOPE_PROOF_CONFLICT"
    action = bind.latest_action(new, previous, legacy_source=legacy_source)
    if action == "NOOP_LEGACY_SAME_ATTEMPT":
        return _legacy_noop_disposition(new, previous)
    return action


def _legacy_noop_disposition(new, previous):
    """Only called after V3 authenticates the legacy same attempt and the new
    complete packet has been freshly recomputed. Not standalone authority.
    Legacy never bound an additional final 1d receipt.
    """
    proof = new.get("account_final_scope_binding", {})
    row = new.get("providers", {}).get("CFGI", {})
    oldrow = previous.get("providers", {}).get("CFGI", {})
    keys = ("provider", "status", "reason", "owner_receipt_status", "retrieved_at_utc",
            "credits_used", "credits_remaining", "current_standard_call_expected_credits")
    if (proof.get("status") != "PASS" or proof.get("expected_scopes") != ["4h"]
            or previous.get("status") != new.get("status")
            or budget.canon({k: oldrow.get(k) for k in keys}) != budget.canon({k: row.get(k) for k in keys})):
        return "HOLD_SAME_ATTEMPT_SCOPE_PROOF_CONFLICT"
    return "NOOP_LEGACY_SAME_ATTEMPT"
