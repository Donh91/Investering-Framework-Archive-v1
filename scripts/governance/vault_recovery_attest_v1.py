"""WO-VA1 offline verifier. Inputs are authenticated GET results, never release authority."""
from datetime import datetime, timedelta, timezone
import json
import re

ARCHIVE = "Donh91/Investering-Framework-Archive-v1"
VAULT = "Donh91/Investering-Framework-Vault"
WORKFLOW = ".github/workflows/vault-canonical-recovery.yml"
ATTEST_WORKFLOW = ".github/workflows/vault-recovery-attest.yml"
APP_ID, BOT_ID = 5759401, 356654356
NATIVE, FINAL = "VAULT_NATIVE_RECEIPT_V1", "VAULT_FINAL_REF_RECEIPT_v1"
LINK = f"https://api.github.com/repos/{ARCHIVE}/issues/1593"
CORE = ("run_id", "run_attempt", "snapshot_commit", "source_sha", "source_tree_sha", "manifest_sha256")
# Live Vault rulesets read back with bypass_actors visible (admin readback, Bridge
# CUSTODY-UNBLOCK-20261203). GitHub returns bypass_actors only to a caller with write
# access to the ruleset, so a read-only attest token sees no bypass_actors at all.
# Without them, a ruleset qualifies only if it is unchanged since that readback
# (updated_at pin) and the caller can never bypass it. Any ruleset edit fails closed
# until a reviewed readback updates the pin.
RULESET_PINS = {
    26489349: ("refs/heads/backup/vault-final-*", ("update", "deletion", "non_fast_forward"), "2026-11-13T08:18:59.417Z"),
    26439078: ("refs/heads/agent/task-*", ("deletion", "non_fast_forward"), "2026-11-03T09:50:17.393Z"),
    24772605: ("refs/heads/main", ("deletion", "non_fast_forward"), "2026-10-09T06:41:14.004Z"),
}


def obj(x):
    return x if isinstance(x, dict) else {}


def text(x):
    return x if isinstance(x, str) else ""


def iso(x):
    try:
        t = datetime.fromisoformat(text(x).replace("Z", "+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def hexval(x, n):
    return bool(re.fullmatch(r"[a-f0-9]{" + str(n) + "}", text(x)))


def positive(x):
    return type(x) is int and x > 0


def receipt(comment, marker):
    c = obj(comment)
    bot, app = obj(c.get("user")), obj(c.get("performed_via_github_app"))
    stamp = iso(c.get("created_at"))
    if (bot.get("id"), bot.get("type"), bot.get("login")) != (BOT_ID, "Bot", "framework-vault-receipts[bot]"):
        return {}
    if (app.get("id"), app.get("slug")) != (APP_ID, "framework-vault-receipts"):
        return {}
    if c.get("issue_url") != LINK or not positive(c.get("id")) or not stamp or c.get("updated_at") != c.get("created_at"):
        return {}
    body = text(c.get("body"))
    if len(body) > 16000:
        return {}
    blocks = re.findall(r"(?ms)^~~~json[ \t]*\n(.*?)\n~~~[ \t]*$", body)
    if len(blocks) != 1:
        return {}
    try:
        fields = obj(json.loads(blocks[0]))
    except (ValueError, RecursionError):
        return {}
    ident = text(fields.get("run_id")) + "-" + text(fields.get("run_attempt"))
    if fields.get("schema") != marker or not re.fullmatch(r"[1-9][0-9]{0,15}-[1-9][0-9]{0,5}", ident):
        return {}
    if body.splitlines()[:1] != [f"<!-- {marker}:{ident} -->"]:
        return {}
    if not all(hexval(fields.get(key), 40) for key in ("snapshot_commit", "source_sha", "source_tree_sha")):
        return {}
    if not hexval(fields.get("manifest_sha256"), 64):
        return {}
    return fields


def no_bypass(r, pinned_updated_at):
    """Empty bypass list when visible; otherwise unchanged since the admin readback."""
    if "bypass_actors" in r:
        return r["bypass_actors"] == []
    return r.get("current_user_can_bypass") == "never" and r.get("updated_at") == pinned_updated_at


def protected(rules, rid, pattern, required, pinned_updated_at=None):
    if not isinstance(rules, list):
        return False
    matches = [r for r in rules if obj(r).get("id") == rid]
    if len(matches) != 1:
        return False
    r = matches[0]
    cond = obj(obj(r.get("conditions")).get("ref_name"))
    declared = r.get("rules")
    return (r.get("enforcement") == "active" and r.get("target") == "branch"
            and no_bypass(r, pinned_updated_at) and isinstance(cond.get("include"), list)
            and pattern in cond["include"] and cond.get("exclude") == []
            and isinstance(declared, list) and all(any(obj(rule).get("type") == k for rule in declared)
                                                   for k in required))


def verify_pair(evidence, now):
    """Return blockers. Empty means the technical pair qualifies, not custody or release approval.

    The caller must GET the exact resources at the expected repository and ref, then hash the
    raw manifest bytes. Comparison must be requested as source...observed-main. At use, a new
    ancestor comparison and immediate exact-main safepoint are still mandatory.
    """
    e = obj(evidence)
    n, f = receipt(e.get("native"), NATIVE), receipt(e.get("final"), FINAL)
    if not n or not f:
        return ["RECEIPTS"]
    if (any(n[k] != f[k] for k in CORE)
            or f.get("original_native_comment_id") != e["native"]["id"]
            or e["final"]["id"] <= e["native"]["id"]
            or f.get("ruleset_id") != 26489349
            or f.get("final_state") != "CREATED_BY_THIS_FINALIZER"
            or n.get("restore") != "PASS_ALL_FILES_AND_GIT_TREE"):
        return ["PAIR"]
    out = []
    at, sealed = iso(n.get("verified_at_utc")), iso(f.get("verified_at_utc"))
    published = iso(e["final"]["created_at"])
    if not (at and sealed and published and isinstance(now, datetime) and now.tzinfo is not None
            # GitHub's created_at has whole seconds; the receipt stamp has microseconds.
            and at <= sealed and sealed.replace(microsecond=0) <= published <= now
            and now - at < timedelta(hours=24)):
        out.append("FRESHNESS")
    day = r"\d{4}-\d{2}-\d{2}"
    ref_day = r"\d{8}"
    suffix = f"{n['run_id']}-{n['run_attempt']}"
    expected = ((n.get("snapshot_ref"), e.get("stage"), f"refs/heads/agent/task-{ref_day}-recovery-{suffix}", "STAGING_REF"),
                (f.get("final_ref"), e.get("seal"), f"refs/heads/backup/vault-final-{ref_day}-{suffix}", "SEALED_REF"))
    for ref, row, pattern, reason in expected:
        value = obj(obj(row).get("object"))
        if not re.fullmatch(pattern, text(ref)) or obj(row).get("ref") != ref or (value.get("type"), value.get("sha")) != ("commit", n["snapshot_commit"]):
            out.append(reason)
    run = obj(e.get("run"))
    if (run.get("id"), run.get("run_attempt"), run.get("path"), run.get("status"), run.get("conclusion"), obj(run.get("repository")).get("full_name")) != (
            int(n["run_id"]), int(n["run_attempt"]), WORKFLOW, "completed", "success", VAULT):
        out.append("RUN")
    page = obj(e.get("jobs"))
    jobs = page.get("jobs")
    good = isinstance(jobs, list) and page.get("total_count") == len(jobs)
    if good:
        for name in ("snapshot", "publish_archive_receipt"):
            rows = [obj(j) for j in jobs if obj(j).get("name") == name]
            if len(rows) != 1 or (rows[0].get("status"), rows[0].get("conclusion")) != ("completed", "success"):
                good = False
    if not good:
        out.append("JOBS")
    doc = obj(e.get("manifest"))
    if (not re.fullmatch(f"manifests/{day}-run-{suffix}__snapshot-manifest.json", text(n.get("manifest_identity")))
            or (e.get("manifest_digest"), doc.get("source_sha"), doc.get("source_tree_sha"))
            != (n["manifest_sha256"], n["source_sha"], n["source_tree_sha"])):
        out.append("MANIFEST")
    src = obj(e.get("source"))
    if (src.get("sha"), obj(obj(src.get("commit")).get("tree")).get("sha")) != (n["source_sha"], n["source_tree_sha"]):
        out.append("SOURCE_TREE")
    comp = obj(e.get("comparison"))
    expected_status = ("identical",) if e.get("main") == n["source_sha"] else ("ahead",)
    if (not hexval(e.get("main"), 40) or comp.get("status") not in expected_status
            or obj(comp.get("merge_base_commit")).get("sha") != n["source_sha"]):
        out.append("ANCESTRY")
    rules = e.get("rulesets")
    if not all(protected(rules, rid, ref, requirements, pinned)
               for rid, (ref, requirements, pinned) in RULESET_PINS.items()):
        out.append("RULESETS")
    return out


def verify_attest_run(comment, payload, run, workflow_blob_at_head, pinned_workflow_blob, now,
                      expected_sealed_comment_id):
    """Consumer provenance checks. An Actions bot name alone is not evidence."""
    c, p, r = obj(comment), obj(payload), obj(run)
    bot = obj(c.get("user"))
    posted, started, ended = iso(c.get("created_at")), iso(r.get("run_started_at")), iso(r.get("updated_at"))
    at = iso(p.get("snapshot_at_utc"))
    return bool(
        c.get("issue_url") == LINK and (bot.get("id"), bot.get("login"), bot.get("type")) == (41898282, "github-actions[bot]", "Bot")
        and posted and started and ended and at and isinstance(now, datetime) and now.tzinfo is not None
        and started <= posted <= ended <= now and at <= posted and now - at < timedelta(hours=24)
        and c.get("updated_at") == c.get("created_at")
        and p.get("verdict") == "PASS" and p.get("release_permission") is False
        and positive(expected_sealed_comment_id) and p.get("final_comment_id") == expected_sealed_comment_id
        and positive(p.get("attest_run_id")) and p.get("attest_run_id") == r.get("id")
        and positive(p.get("attest_run_attempt")) and p.get("attest_run_attempt") == r.get("run_attempt")
        and r.get("path") == p.get("attest_workflow_path") == ATTEST_WORKFLOW
        and r.get("head_branch") == "main" and r.get("status") == "completed" and r.get("conclusion") == "success"
        and obj(r.get("repository")).get("full_name") == ARCHIVE
        and r.get("event") in ("issue_comment", "workflow_dispatch") and p.get("attest_event") == r.get("event")
        and hexval(r.get("head_sha"), 40) and p.get("attest_workflow_sha") == r.get("head_sha")
        and hexval(pinned_workflow_blob, 40) and workflow_blob_at_head == pinned_workflow_blob
    )
