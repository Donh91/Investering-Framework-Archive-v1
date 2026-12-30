"""Read-only evidence stage classifier for S1 post-merge observations."""

import ast
import re
import hashlib
import json
from datetime import datetime, timezone
from urllib.parse import urlparse, unquote
import importlib.util as _importlib_util
from pathlib import Path as _Path

# Grok #187 N1/N2: the shared import-shadow rule, loaded by exact file location.
_spec = _importlib_util.spec_from_file_location(
    "_s1_standing_policy_for_classifier", _Path(__file__).resolve().parent / "s1_standing_policy_v1.py")
_standing = _importlib_util.module_from_spec(_spec)
_spec.loader.exec_module(_standing)

_SHA40 = re.compile(r"^[0-9a-f]{40}$")


def _sha(value):
    return isinstance(value, str) and _SHA40.fullmatch(value) is not None


def classify_release_evidence(record):
    """Return an evidence level, never release or trading authorization.

    GitHub identities, URLs and source material must be verified by the caller.
    This code classifies supplied records, not their external authenticity.
    """
    if not isinstance(record, dict) or not _sha(record.get("original_head")):
        return {"stage": "INVALID_INPUT", "authorized": False}
    head = record["original_head"]
    jobs = record.get("required_pr_jobs")
    if not isinstance(jobs, list) or not jobs:
        return {"stage": "CI_NOT_PROVEN", "authorized": False}
    for job in jobs:
        if (not isinstance(job, dict)
                or job.get("head") != head
                or job.get("event") != "pull_request"
                or job.get("status") != "completed"
                or job.get("conclusion") != "success"
                or type(job.get("executed_test_steps")) is not int
                or job["executed_test_steps"] < 1):
            return {"stage": "CI_NOT_PROVEN", "authorized": False}
    if not _sha(record.get("merge_sha")) or not _sha(record.get("main_sha")):
        return {"stage": "CI_ONLY", "authorized": False}
    blobs = record.get("changed_main_blobs")
    if not isinstance(blobs, list) or not blobs:
        return {"stage": "MAIN_NOT_PROVEN", "authorized": False}
    for blob in blobs:
        if (not isinstance(blob, dict) or not blob.get("path")
                or not _sha(blob.get("expected_sha"))
                or blob.get("actual_sha") != blob["expected_sha"]):
            return {"stage": "MAIN_NOT_PROVEN", "authorized": False}
    natural = record.get("natural_consumer")
    if not isinstance(natural, dict):
        return {"stage": "MAIN_READBACK_SUPPLIED", "authorized": False}
    if (natural.get("event") != "natural"
            or not natural.get("run_url")
            or not natural.get("consumer_url")
            or not natural.get("source_id")
            or natural.get("source_id") != natural.get("delivered_source_id")
            or natural.get("clock_eligible") is not True):
        return {"stage": "PRODUCTION_NOT_PROVEN", "authorized": False}
    return {"stage": "PROD_EVIDENCE_SUPPLIED_NEEDS_AUTHENTICATION",
            "authorized": False, "externally_authenticated": False}


def _github(value):
    if not isinstance(value, str):
        return False
    try:
        u = urlparse(value)
    except ValueError:
        return False
    return (u.scheme == "https" and u.netloc == "github.com"
            and u.path.startswith("/Donh91/")
            and not any(s in (".", "..") for s in unquote(u.path).replace(chr(92), "/").split("/")))


def _owner_approval_comment_url(value, repo, pr):
    """Check owner-evidence URL structure; caller MUST verify comment author/body."""
    if not _github(value) or repo != "Donh91/Investering-Framework-Archive-v1":
        return False
    u = urlparse(value)
    allowed_paths = {
        f"/Donh91/Investering-Framework-Archive-v1/pull/{pr}",
        "/Donh91/Investering-Framework-Archive-v1/issues/1156",
    }
    return (u.path in allowed_paths and not u.query and
            re.fullmatch(r"issuecomment-[1-9][0-9]*", u.fragment) is not None)


def _release_sensitive_path(path):
    # Fable Round3 F2: self-modifying release policy must NEVER be a LOW
    # documentation release, including its recipe, skills and machine schemas.
    # This is advisory classification; the caller authenticates the full diff.
    # Grok #187 N1: every manifest governance_prefixes entry is release-sensitive here
    # too (test_s1_postmerge183_shadow_and_superset_v1 checks both directions).
    return (path in ("AGENTS.md", "CLAUDE.md")
            or path.startswith((".github/", ".agents/", "00_FMOS/",
                                "01_CORE_FRAMEWORK/governance/",
                                "00_ARCHIVE_CONTROL/", "schemas/S1_",
                                "scripts/governance/s1_", "tests/governance/test_s1_",
                                "scripts/governance/", "research/api_agent/",
                                "private/", "secrets/", "vault/", "config/private/",
                                "data/private/", "08_SOURCE_MATERIAL/private/"))
            or path == "scripts/governance/check_codex_review_finality.py"
            or (_standing._clean_path(path) is not None and _standing.is_import_shadow_path(path)))


def _low_lane_sensitive_path(paths, manifest_paths=None):
    """Fable R4 B1: True when a LOW record names a release-sensitive path.

    Checked as the FIRST gate of the open-PR lane, before any review logic, so
    it does not depend on the review policy: with ``independent_review_required:
    false`` (the D2 waiver state) or a native APPROVED review, a LOW label still
    cannot carry a governance path. ``manifest_paths`` is the optional
    ``required_job_executed_paths`` list the caller read from the manifest blob
    on current main (Fable R4 B2). Malformed lists are left to
    ``_low_lane_path_census_issue``. Advisory: the caller authenticates the
    complete native path list.
    """
    extra = {p for p in manifest_paths if type(p) is str} if isinstance(manifest_paths, list) else set()
    return isinstance(paths, list) and any(
        type(p) is str and (_release_sensitive_path(p) or p in extra
                            or (_standing._clean_path(p) is not None
                                and _standing.is_import_shadow_path(p, sorted(extra)))) for p in paths)


def _low_lane_paths_with_rename_sources(record):
    """R5RT-F1: a rename or copy SOURCE leaves (or duplicates) its path on main, so it is a changed path too."""
    paths = record.get("expected_changed_paths")
    if not isinstance(paths, list):
        return paths
    entries = record.get("changed_file_statuses")
    # This early LOW path check is not a parser for untrusted native metadata.
    # Defer malformed census input to _changed_test_execution_issue, which
    # rejects this PR without aborting unrelated PRs in the same batch.
    if not isinstance(entries, list):
        return paths
    sources = [e.get("previous_filename") for e in entries
               if isinstance(e, dict) and e.get("status") in ("renamed", "copied")]
    return paths + [p for p in sources if type(p) is str]


def _low_lane_path_census_issue(paths, manifest_paths=None):
    """Last gate before READY for every LOW record: a clean, complete path list is mandatory.

    Returns None or a reason code. Without it the path guard has nothing to test.
    """
    def clean(values, allow_empty):
        return (isinstance(values, list) and (allow_empty or bool(values))
                and not any(type(p) is not str or not p.strip() or p != p.strip()
                            or p.startswith("/") or ".." in p.split("/") for p in values)
                and len(set(values)) == len(values))
    if not clean(paths, False):
        return "LOW_NATIVE_PATH_CENSUS_MISSING"
    if manifest_paths is not None and not clean(manifest_paths, True):
        return "GOVERNANCE_MANIFEST_PATHS_UNUSABLE"
    return None


def _stamp(value):
    if not isinstance(value, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", value) is None:
        return None
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00").astimezone(timezone.utc)
    except ValueError:
        return None


def _claude_review_is_valid(record, current):
    """Owner-admitted advisory review, NEVER a native GitHub approval or merge permit.

    All *_verified evidence must be independently read back from native GitHub
    and the private Bridge by S1 before this deterministic classifier is called.
    Claimed booleans / supplied hashes have no authentication power here.
    """
    r = record
    v = r.get("claude_review")
    if not isinstance(v, dict):
        return False
    if r.get("native_rules_verified") is not True or r.get("native_approval_required") is not False:
        return False  # unknown or required native approval: fail closed
    if r.get("repo_full_name") != "Donh91/Investering-Framework-Archive-v1":
        return False
    pr = r.get("pr_number")
    cid = v.get("comment_id")
    if type(pr) is not int or pr < 1 or type(cid) is not int or cid < 1:
        return False
    if v.get("comment_url") != (
        f"https://github.com/Donh91/Investering-AI-Audit-Bridge/pull/173#issuecomment-{cid}"
    ):
        return False
    risk_map = {"LOW": "LOW", "HIGH": "HIGH_IMPACT"}
    # MEDIUM has no reviewed custody semantics. Reject it until defined.
    if type(r.get("risk")) is not str:
        return False
    risk = risk_map.get(r["risk"])
    if risk is None:
        return False
    independent = v.get("independence")
    if independent != "INDEPENDENT" and not (risk == "LOW" and independent == "SELF_AUTHORED_DESIGN"):
        return False
    # A caller-supplied LOW label cannot down-classify changed release controls.
    # S1 must independently authenticate the entire native exact-HEAD path list.
    paths = r.get("expected_changed_paths")
    if (not isinstance(paths, list) or not paths
            or any(type(p) is not str or not p.strip() or p != p.strip()
                   or p.startswith("/") or ".." in p.split("/") for p in paths)
            or len(set(paths)) != len(paths)
            or (risk == "LOW" and any(_release_sensitive_path(p) for p in paths))):
        return False
    if risk == "HIGH_IMPACT":
        owner = r.get("high_impact_owner_approval")
        if (not isinstance(owner, dict)
                or owner.get("approved") is not True
                or owner.get("repo") != r["repo_full_name"]
                or type(owner.get("pr")) is not int or owner["pr"] != pr
                or owner.get("head_sha") != current["head"]
                or not _owner_approval_comment_url(owner.get("evidence_url"), r["repo_full_name"], pr)
                or owner.get("evidence_url") == v.get("comment_url")):
            return False
    if (v.get("contract") != "CLAUDE_REVIEW_v1"
            or v.get("verdict") != "APPROVE"
            or v.get("repo") != r["repo_full_name"]
            or type(v.get("pr")) is not int or v.get("pr") != pr
            or v.get("head_sha") != current["head"]
            or v.get("requested_head_sha") != current["head"]
            or v.get("risk_class") != risk
            or any(v.get(k) != current[k] for k in (
                ("head", "policy", "source") +
                (() if r.get("review_requires_current_main") is False else ("main",))))
            or v.get("body_readback_verified") is not True
            or v.get("report_readback_verified") is not True
            or re.fullmatch(r"[a-f0-9]{64}", str(v.get("report_sha256", ""))) is None
            or re.fullmatch(r"[a-f0-9]{64}", str(v.get("body_sha256", ""))) is None):
        return False
    return True


_IC1_JS_TEST_SUFFIXES = (".test.mjs", ".test.js", ".test.cjs", ".test.ts",
                         ".spec.mjs", ".spec.js", ".spec.cjs", ".spec.ts")
_IC1_MAX_TEST_SOURCE_BYTES = 2 * 1024 * 1024


def _changed_test_kind(path):
    """"py": Python test module, every derived test case must be executed.
    "exact": non-Python runnable test (JS/shell), needs its exact path as an executed ID.
    None: not a runnable test file (conftest.py and helpers keep #2088 semantics)."""
    name = path.rsplit("/", 1)[-1]
    if path.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py")):
        return "py"
    if (name.endswith(_IC1_JS_TEST_SUFFIXES)
            or (name.endswith((".mjs", ".js", ".cjs", ".ts")) and name.startswith(("test-", "test_")))
            or (name.endswith(".sh") and (name.startswith(("test_", "test-"))
                                          or "/tests/" in "/" + path))):
        return "exact"
    return None


def _git_blob_sha(text):
    data = text.encode("utf-8")
    return hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()


def _derived_test_cases(text):
    """Minimum required test cases of one changed Python test module, from its source.

    Deterministic and static (ast only, the file is never imported or run):
    module-level `def test_*` and `test*` methods written in module-level classes.
    Inherited, generated or load_tests-wired cases are NOT derived, so this is a
    lower bound of what must run, never proof that nothing else should have run.
    Returns None when the source cannot be parsed."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    cases = []
    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
    for node in tree.body:
        if isinstance(node, funcs) and node.name.startswith("test_"):
            cases.append((None, node.name))
        elif isinstance(node, ast.ClassDef):
            cases.extend((node.name, item.name) for item in node.body
                         if isinstance(item, funcs) and item.name.startswith("test"))
    return sorted(set(cases), key=lambda c: (c[0] or "", c[1]))


def _test_case_executed(jobs, path, cls, name):
    """True only for an executed ID naming this exact case (IC-1 Codex P2 on #2088).

    A file-, module- or class-level ID, or the ID of a sibling case, never credits.
    Parametrized `[..]` and unittest subtest ` (..)` suffixes of the same case do."""
    dotted = path[:-3].replace("/", ".")
    tail = f"{cls}.{name}" if cls else name
    for job in jobs:
        ids = job.get("executed_test_ids")
        if not isinstance(ids, list):
            continue
        bases = [f"{path}::{cls}::{name}" if cls else f"{path}::{name}", f"{dotted}.{tail}"]
        # Native unittest discovery -s tests/learning without -t uses
        # module IDs relative to its discovery root. Bind the root to the
        # native CI job, never trust an unscoped basename match.
        scope = job.get("test_discovery_root")
        if (type(scope) is str and scope and scope == scope.strip("/")
                and ".." not in scope.split("/") and path.startswith(scope + "/")):
            bases.append(path[len(scope) + 1:-3].replace("/", ".") + "." + tail)
        for test_id in ids:
            if type(test_id) is not str:
                continue
            if any(test_id == b or test_id.startswith(b + "[") or test_id.startswith(b + " (")
                   for b in bases):
                return True
    return False


def _changed_test_execution_issue(record, current):
    """IC-1: source-supplied native PR file statuses, not name-only deletion guesses.

    This is advisory, never a GitHub authenticator. The S1 caller MUST read
    the changed-file status list from the original PR at the exact current HEAD.
    Absent or conflicting status for a changed Python test fails closed.
    Removed tests require no impossible execution receipt; rename destinations do.
    """
    paths = record.get("expected_changed_paths")
    # If the caller claims to provide IC-1 native file evidence, omitting the
    # expected-path manifest must NEVER silently skip the test-execution gate.
    native_claimed = any(k in record for k in (
        "changed_file_statuses", "changed_file_statuses_source",
        "changed_file_statuses_head_sha", "pr_changed_files_count",
        "pr_changed_files_count_head_sha", "changed_test_sources"))
    if not isinstance(paths, list):
        return ("CHANGED_TEST_NATIVE_STATUS_UNVERIFIED" if native_claimed else None)
        # Legacy callers with no IC-1 metadata remain advisory-only.
    # Untrusted JSON can contain nested lists/objects. Reject per-PR before set(paths).
    # The native path census is independently authenticated by S1, never by this input.
    if any(type(p) is not str or not p or p != p.strip()
           or p.startswith("/") or ".." in p.split("/") for p in paths):
        return "CHANGED_TEST_NATIVE_STATUS_UNVERIFIED"
    tests = [p for p in paths if _changed_test_kind(p) is not None]
    # IC-1 G3: a truncated but internally consistent native PR-files manifest
    # can omit an unexecuted changed test and falsely produce READY. The S1
    # producer must independently read ALL pages plus GET /pulls/{n} changed_files
    # bound to the SAME current HEAD. These supplied fields are not authentication.
    has_native_census = any(k in record for k in (
        "changed_file_statuses", "changed_file_statuses_source",
        "changed_file_statuses_head_sha", "pr_changed_files_count",
        "pr_changed_files_count_head_sha", "changed_test_sources"))
    if not tests and not has_native_census:
        return None  # legacy docs-only records without an IC-1 native census
    if has_native_census and (
            type(record.get("pr_changed_files_count")) is not int
            or record["pr_changed_files_count"] <= 0
            or record["pr_changed_files_count"] > 3000
            or record.get("pr_changed_files_count_head_sha") != current.get("head")
            or record["pr_changed_files_count"] != len(paths)
            or len(set(paths)) != len(paths)):
        return "CHANGED_TEST_NATIVE_STATUS_UNVERIFIED"
    entries = record.get("changed_file_statuses")
    if (record.get("changed_file_statuses_source") != "GITHUB_PR_FILES"
            or record.get("changed_file_statuses_head_sha") != current.get("head")
            or not isinstance(entries, list)):
        return "CHANGED_TEST_NATIVE_STATUS_UNVERIFIED"
    statuses = {}
    for entry in entries:
        if not isinstance(entry, dict):
            return "CHANGED_TEST_NATIVE_STATUS_UNVERIFIED"
        path = entry.get("path")
        status = entry.get("status")
        exists = entry.get("head_exists")
        if (type(path) is not str or path not in paths or path in statuses
                or type(status) is not str
                or status not in {"added", "modified", "changed", "renamed", "copied", "removed", "deleted"}
                or type(exists) is not bool):
            return "CHANGED_TEST_NATIVE_STATUS_UNVERIFIED"
        if status in {"removed", "deleted"}:
            if exists:
                return "CHANGED_TEST_NATIVE_STATUS_UNVERIFIED"
        elif not exists:
            return "CHANGED_TEST_NATIVE_STATUS_UNVERIFIED"
        if status == "renamed":
            previous = entry.get("previous_filename")
            if type(previous) is not str or not previous or previous == path:
                return "CHANGED_TEST_NATIVE_STATUS_UNVERIFIED"
        statuses[path] = status
    if set(statuses) != set(paths):
        return "CHANGED_TEST_NATIVE_STATUS_UNVERIFIED"
    if not tests:
        return None  # complete native file census checked; no changed runnable Python test

    required_jobs = []
    for name in record.get("required_pr_job_names") or []:
        required_jobs.extend(
            job for job in record.get("pr_jobs") or []
            if isinstance(job, dict) and job.get("name") == name
        )
    # Codex P2 on #2088 (review thread 4549672840): one executed ID with a matching
    # module prefix credited the WHOLE changed module. Every test case derived from
    # the changed file's exact-head source must now be executed. The source is
    # caller-supplied and therefore untrusted: S1 must read the blob at the exact
    # HEAD natively; the blob-sha check here only binds text to the claimed blob.
    sources = record.get("changed_test_sources")
    texts = {}
    if sources is not None:
        if not isinstance(sources, list):
            return "CHANGED_TEST_SOURCE_UNVERIFIED"
        for src in sources:
            if not isinstance(src, dict):
                return "CHANGED_TEST_SOURCE_UNVERIFIED"
            src_path, text = src.get("path"), src.get("text")
            if (type(src_path) is not str or src_path not in statuses or src_path in texts
                    or statuses[src_path] in {"removed", "deleted"}
                    or src.get("head_sha") != current.get("head")
                    or type(text) is not str):
                return "CHANGED_TEST_SOURCE_UNVERIFIED"
            try:
                oversize = len(text.encode("utf-8")) > _IC1_MAX_TEST_SOURCE_BYTES
            except UnicodeEncodeError:
                return "CHANGED_TEST_SOURCE_UNVERIFIED"
            if oversize or src.get("blob_sha") != _git_blob_sha(text):
                return "CHANGED_TEST_SOURCE_UNVERIFIED"
            texts[src_path] = text
    for path in tests:
        if statuses[path] in {"removed", "deleted"}:
            continue
        if _changed_test_kind(path) == "exact":
            # Non-Python runnable tests have no derivable case list: the exact
            # file must be named by an executed ID; a directory scope is not proof.
            if not any(type(test_id) is str and (test_id == path or test_id.startswith(path + "::"))
                       for job in required_jobs
                       for test_id in (job.get("executed_test_ids")
                                       if isinstance(job.get("executed_test_ids"), list) else [])):
                return "CHANGED_TESTS_NOT_EXECUTED"
            continue
        if path not in texts:
            return "CHANGED_TEST_SOURCE_UNVERIFIED"
        cases = _derived_test_cases(texts[path])
        if not cases:
            # Unparseable, or a changed "test" module with no statically visible
            # case: nothing can be compared, so nothing is credited.
            return "CHANGED_TEST_CASES_NOT_DERIVABLE"
        if not all(_test_case_executed(required_jobs, path, cls, name) for cls, name in cases):
            return "CHANGED_TESTS_NOT_EXECUTED"
    return None


def classify_pr_disposition(record, *, vault_readers=None):
    """Classify supplied evidence for ONE PR; never grant release authority.

    No supplied boolean, URL or hash authenticates an issuer. The existing
    operator must obtain all inputs from current native sources, authenticate
    custody separately and enforce platform rules immediately before merging.
    READY_TO_MERGE and MERGED_VERIFIED are advisory dispositions of the supplied
    record, not authenticated claims or an executable merge permission.
    Missing telemetry is local to this PR. No provider call or writer. The optional
    WO-VA1 Part B path invokes only the existing integrator's authenticated Archive
    GET/log and independent owner/scope readers; ordinary JSON remains pure.
    """
    r = record if isinstance(record, dict) else {}
    current = r.get("current") if isinstance(r.get("current"), dict) else {}
    evaluated = r.get("evaluated") if isinstance(r.get("evaluated"), dict) else {}
    part_b = None

    def finish(disposition, reason, requirement, owner, trigger):
        # Observation clocks cannot create a new receipt on every tick. A
        # changed disposition/reason (e.g. expired proof) IS a material change.
        fields = ("current", "evaluated", "risk", "platform_denied", "merged", "merge",
                  "expected_changed_paths", "changed_file_statuses", "changed_file_statuses_source",
                  "changed_file_statuses_head_sha", "pr_changed_files_count",
                   "pr_changed_files_count_head_sha", "production", "closed", "supersession",
                  "active_writer_lease", "merge_state", "required_rules_enforced", "rule_census",
                  "unresolved_p0_p1", "source_science_gate", "required_pr_job_names",
                  "pr_jobs", "independent_review_required", "review", "review_requires_current_main",
                  "claude_review", "native_rules_verified", "native_approval_required",
                  "repo_full_name", "pr_number", "independent_reviewer_available",
                  "high_impact_owner_approval",
                  "physical_site_review_required", "physical_site_review_passed",
                  "owner_physical_review_waiver", "recovery", "native_vault_evidence", "release_assessment", "recovery_max_age_seconds",
                  "safepoint_source", "owner_authorized",
                  "s1_general_preflight_required", "s1_general_preflight",
                  "governance_paths_from_main_manifest", "vault_part_b")
        def material_value(value):
            if isinstance(value, dict):
                return {k: material_value(v) for k, v in value.items()
                        if k not in ("observed_at_utc", "updated_at", "updated_at_utc",
                                     "checked_at_utc", "last_seen_at_utc")}
            if isinstance(value, list):
                return [material_value(v) for v in value]
            return value
        material = {k: material_value(r[k]) for k in fields if k in r}
        if part_b is not None:
            material["native_part_b"] = {"attest_comment_id": part_b.attest_comment_id,
                                         "scope_ref": part_b.scope_ref}
        try:
            encoded = json.dumps([material, disposition, reason], sort_keys=True,
                                 separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            encoded = json.dumps([current.get("head"), disposition, reason], default=str)
        fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
        same = r.get("previous_fingerprint") == fingerprint
        touches = r.get("material_touches", 0)
        blocked = disposition not in ("READY_TO_MERGE", "MERGED_VERIFIED", "CLOSED_SUPERSEDED")
        return {
            "contract": "S1_PR_DISPOSITION_ADVISORY_V1",
            "disposition": disposition, "reason": reason,
            "binding_requirement": requirement, "responsible_owner": owner,
            "reactivation_trigger": trigger, "other_prs_may_continue": True,
            "authorized": False, "externally_authenticated": False,
            "evidence_status": "SUPPLIED_RECORD_REQUIRES_NATIVE_AUTHENTICATION",
            "fingerprint": fingerprint, "emit_receipt": not same,
            "terminal_until_material_change": blocked and type(touches) is int and touches >= 4,
            "reactivated": bool(r.get("previous_fingerprint")) and not same,
        }

    def blocked(code, reason, requirement, owner="EXISTING_PR_OWNER", trigger="Current native evidence satisfying the named requirement"):
        return finish(code, reason, requirement, owner, trigger)

    if not r or not all(_sha(current.get(k)) for k in ("head", "main", "policy", "source")):
        return blocked("INTERNAL_REPAIRABLE", "CURRENT_BINDING_MISSING", "Current exact HEAD/main/policy/source SHA census")
    # WO-VA1 Part B is an alternate, owner-present recovery evidence path, not
    # an independent custody flag. Native readers cannot be supplied by JSON.
    if "vault_part_b" in r and r.get("merged") is not True and r.get("closed") is not True:
        from scripts.governance.vault_release_readback_v1 import Hold, readback
        if not isinstance(vault_readers, tuple) or len(vault_readers) != 3:
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "PART_B_NATIVE_READERS_REQUIRED",
                           "Authenticated Archive readback and independent owner/scope evidence")
        try:
            part_b = readback(r, *vault_readers, datetime.now(timezone.utc))
        except Hold as exc:
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "PART_B_" + str(exc),
                           "Current sealed pair, native attester job, ancestry, safepoint and owner/scope proof",
                           "EXISTING_RECOVERY_CUSTODIAN")
    # Opt-in adapter for the existing S1 General source-bound preflight.
    # Existing historical callers remain compatible. A declared S1 General
    # release cannot silently omit the supplementary evidence guard.
    general_required = r.get("s1_general_preflight_required")
    if "s1_general_preflight" in r and general_required is not True:
        return blocked("EXTERNAL_DEPENDENCY", "S1_GENERAL_OPT_IN_UNVERIFIED",
                       "Explicit opt-in and complete native current evidence")
    if general_required is not None and type(general_required) is not bool:
        return blocked("EXTERNAL_DEPENDENCY", "S1_GENERAL_OPT_IN_INVALID",
                       "Exact boolean S1 General preflight requirement")
    if general_required is True:
        from scripts.governance.s1_general_release_evidence_v1 import classify as classify_general
        snapshot = r.get("s1_general_preflight")
        advisory = classify_general(snapshot, part_b=part_b)
        if advisory["status"] != "EVIDENCE_COMPLETE_RECHECK_NATIVE":
            return blocked("EXTERNAL_DEPENDENCY",
                           "S1_GENERAL_" + advisory["reason"],
                           "Current authenticated owner, source, rule, review and executed-test evidence")
        if (snapshot["head"] != current["head"]
                or snapshot["main"] != current["main"]
                or snapshot["high_impact"] != (r.get("risk") == "HIGH")
                or r.get("risk") not in ("LOW", "HIGH")):
            return blocked("EXTERNAL_DEPENDENCY", "S1_GENERAL_NATIVE_BINDING_MISMATCH",
                           "Exact PR HEAD/main and path-derived risk agreement")
        # A caller-selected LOW risk label is not sufficient for source/workflow
        # changes. This is a conservative path falsifier, not a GitHub census:
        # the original caller MUST independently authenticate the complete
        # changed paths against the current PR head before using this advice.
        changed_paths = r.get("expected_changed_paths")
        if (not isinstance(changed_paths, list) or not changed_paths
                or any(type(p) is not str or not p.strip() or p != p.strip()
                       or p.startswith("/") or ".." in p.split("/") for p in changed_paths)
                or len(set(changed_paths)) != len(changed_paths)):
            return blocked("EXTERNAL_DEPENDENCY", "S1_GENERAL_NATIVE_PATH_CENSUS_MISSING",
                           "Complete native exact-head changed paths")
        if r["risk"] == "LOW" and any(
                _release_sensitive_path(p) for p in changed_paths):
            return blocked("SOURCE_OR_SCIENCE_GATE", "HIGH_IMPACT_PATH_MARKED_LOW",
                           "Existing source/workflow governance and independent recovery gates")
        jobs = r.get("pr_jobs")
        names = r.get("required_pr_job_names")
        if (not isinstance(names, list) or not names
                or any(type(n) is not str or not n.strip() for n in names)
                or len(set(names)) != len(names)
                or not isinstance(jobs, list)):
            return blocked("CI_NOT_EXECUTED", "S1_GENERAL_NATIVE_CI_MANIFEST_MISSING",
                           "Policy-derived unique required PR jobs and exact HEAD")
        observed = set()
        for name in names:
            matches = [j for j in jobs if isinstance(j, dict) and j.get("name") == name]
            if (len(matches) != 1
                    or matches[0].get("head") != current["head"]
                    or matches[0].get("event") != "pull_request"
                    or matches[0].get("status") != "completed"
                    or matches[0].get("conclusion") != "success"):
                return blocked("CI_NOT_EXECUTED", "S1_GENERAL_NATIVE_JOB_NOT_EXECUTED",
                               "Exact-head completed native pull_request job")
            step_ids = matches[0].get("executed_test_ids")
            if (not isinstance(step_ids, list) or not step_ids
                    or any(type(t) is not str or not t.strip() or t != t.strip() for t in step_ids)
                    or len(set(step_ids)) != len(step_ids)):
                return blocked("CI_NOT_EXECUTED", "S1_GENERAL_NATIVE_TEST_IDS_UNVERIFIED",
                               "Native run/job/step bound substantive executed test IDs")
            observed.update(step_ids)
        if observed != set(snapshot["executed_tests"]):
            return blocked("CI_NOT_EXECUTED", "S1_GENERAL_TEST_PROOF_MISMATCH",
                           "Exact same named executed tests in native jobs and S1 preflight")

    if r.get("platform_denied") is True:
        return blocked("EXTERNAL_DEPENDENCY", "PLATFORM_ACTION_DENIED", "GitHub/platform approval enforcement", "PLATFORM_CONTROL_OWNER", "Authorized platform control explicitly permits the exact action; no alternate-route evasion")
    if r.get("merged") is True:
        merge = r.get("merge") if isinstance(r.get("merge"), dict) else {}
        paths = r.get("expected_changed_paths")
        blobs = merge.get("blobs")
        valid = (merge.get("head") == current["head"] and _sha(merge.get("sha"))
                 and merge.get("observed_main") == current["main"]
                 and merge.get("main_contains_merge") is True
                 and _sha(merge.get("rollback_sha"))
                 and isinstance(paths, list) and bool(paths)
                 and all(isinstance(p, str) and bool(p) for p in paths)
                 and len(set(paths)) == len(paths)
                 and isinstance(blobs, list) and len(blobs) == len(paths))
        if valid:
            valid = (all(isinstance(b, dict) and isinstance(b.get("path"), str)
                         and _sha(b.get("expected_sha"))
                         and b.get("actual_sha") == b["expected_sha"] for b in blobs)
                     and {b["path"] for b in blobs} == set(paths))
        if not valid:
            return blocked("EXTERNAL_DEPENDENCY", "MERGE_MAIN_READBACK_UNVERIFIED", "Exact merged HEAD, ancestry, complete changed blobs and rollback anchor", trigger="Native merge/main/changed-blob readback succeeds")
        production = r.get("production") or {}
        pending = not (isinstance(production, dict) and production.get("natural") is True
                       and production.get("source") == current["source"]
                       and production.get("fresh") is True and production.get("public_readback") is True)
        out = finish("MERGED_VERIFIED", "POST_FIX_OBSERVATION" if pending else "NATURAL_PRODUCTION_EVIDENCE_SUPPLIED",
                     "Exact merge and main readback", "EXISTING_DOMAIN_OWNER",
                     "Next natural source-to-consumer observation" if pending else "New material source or code change")
        out["production_observation_pending"] = pending
        return out
    if r.get("closed") is True:
        replacement = r.get("supersession") or {}
        if isinstance(replacement, dict) and _github(replacement.get("url")) and replacement.get("verified") is True and _sha(replacement.get("commit")):
            return finish("CLOSED_SUPERSEDED", "EXACT_REPLACEMENT_EVIDENCE_SUPPLIED", "Original owner verified replacement", "EXISTING_PR_OWNER", "New contrary evidence")
        return blocked("EXTERNAL_DEPENDENCY", "CLOSED_WITHOUT_SUPERSESSION_PROOF", "Closed PR is not proof of resolved defect")
    if r.get("risk") == "LOW" and _low_lane_sensitive_path(
            _low_lane_paths_with_rename_sources(r), r.get("governance_paths_from_main_manifest")):
        return blocked("SOURCE_OR_SCIENCE_GATE", "HIGH_IMPACT_PATH_MARKED_LOW",
                       "Existing source/workflow governance and independent recovery gates")
    if any(evaluated.get(k) != current[k] for k in ("head", "main", "policy", "source")):
        return blocked("INTERNAL_REPAIRABLE", "EVALUATION_BINDING_CHANGED", "Revalidate changed HEAD/main/policy/source before merge")
    if r.get("active_writer_lease") is not False:
        return blocked("EXTERNAL_DEPENDENCY", "WRITER_LEASE_ACTIVE_OR_UNKNOWN", "Single writer and exact HEAD ownership", "EXISTING_LEASE_OWNER", "Authenticated lease release or expiry and fresh HEAD check")
    state = r.get("merge_state")
    if state == "conflicting":
        return blocked("MERGE_CONFLICT", "ORIGINAL_BRANCH_CONFLICT", "Clean tested original PR integration", trigger="Original branch conflict repaired, new exact-head CI and review")
    if state != "clean":
        return blocked("EXTERNAL_DEPENDENCY", "MERGEABILITY_COMPUTING_OR_RULE_BLOCKED", "Native mergeability and platform rule census", "GITHUB_PLATFORM", "Completed GitHub computation or satisfied named platform requirement")
    census = r.get("rule_census")
    if not isinstance(census, list) or any(not isinstance(rule, dict) or type(rule.get("binding")) is not bool for rule in census):
        return blocked("EXTERNAL_DEPENDENCY", "REQUIRED_RULE_CENSUS_MISSING", "Current applicable binding-rule census, explicitly empty when none", "REPOSITORY_POLICY_OWNER")
    if r.get("required_rules_enforced") is not True or any(rule["binding"] and rule.get("enforcement") != "active" for rule in census):
        return blocked("EXTERNAL_DEPENDENCY", "REQUIRED_RULES_NOT_ENFORCED", "Binding required rules must be active", "REPOSITORY_POLICY_OWNER", "Required protection demonstrably active, without bypass")
    if r.get("unresolved_p0_p1") is not False:
        return blocked("INTERNAL_REPAIRABLE", "BLOCKING_FINDING_OPEN_OR_UNKNOWN", "No unresolved concrete P0/P1")
    if r.get("owner_authorized") is not True:
        return blocked("EXTERNAL_DEPENDENCY", "OWNER_RELEASE_MANDATE_UNVERIFIED", "Valid owner authorization for this release scope", "REPOSITORY_OWNER")
    if r.get("source_science_gate") != "PASS":
        return blocked("SOURCE_OR_SCIENCE_GATE", "SOURCE_OR_SCIENCE_REQUIREMENT_UNMET", "Original source/science contract", "EXISTING_SOURCE_OWNER")
    names = r.get("required_pr_job_names")
    jobs = r.get("pr_jobs")
    if not isinstance(names, list) or not names or not all(isinstance(x, str) and x for x in names) or len(set(names)) != len(names) or not isinstance(jobs, list):
        return blocked("CI_NOT_EXECUTED", "REQUIRED_JOB_CENSUS_MISSING", "Policy-derived complete required PR job census", "EXISTING_CI_OWNER")
    for name in names:
        matches = [j for j in jobs if isinstance(j, dict) and j.get("name") == name]
        if len(matches) != 1 or any(matches[0].get(k) != v for k, v in {
            "head": current["head"], "event": "pull_request", "status": "completed", "conclusion": "success"}.items()) or type(matches[0].get("executed_test_steps")) is not int or matches[0]["executed_test_steps"] < 1:
            return blocked("CI_NOT_EXECUTED", "CURRENT_PR_TEST_EXECUTION_UNPROVEN", "Exact-head PR-event required jobs with actual executed test steps", "EXISTING_CI_OWNER")
    if type(r.get("independent_review_required")) is not bool:
        return blocked("REVIEW_REQUIRED_BY_POLICY", "REVIEW_POLICY_UNKNOWN", "Current domain/platform review policy", "EXISTING_REVIEW_OWNER")
    if r["independent_review_required"]:
        review = r.get("review") or {}
        # A policy may permit reuse across an unrelated main advance, but not
        # across head, source or policy changes. Missing policy stays strict.
        review_keys = ("head", "policy", "source")
        if r.get("review_requires_current_main") is not False:
            review_keys += ("main",)
        native_ok = (isinstance(review, dict) and review.get("state") == "APPROVED"
                     and review.get("independent") is True
                     and all(review.get(k) == current[k] for k in review_keys))
        if not native_ok and not _claude_review_is_valid(r, current):
            # Claude's Audit-02b: a proven absent reviewer identity is an OWNER
            # resolution, never an excuse to remove a binding approval gate.
            if r.get("independent_reviewer_available") is False:
                return blocked("REVIEW_REQUIRED_BY_POLICY", "INDEPENDENT_REVIEWER_IDENTITY_ABSENT",
                               "Independent approval required but no non-author native reviewer exists",
                               "REPOSITORY_OWNER",
                               "Owner supplies independent reviewer or admissible source-bound Claude advisory review with native-rule verification")
            return blocked("REVIEW_REQUIRED_BY_POLICY", "REQUIRED_INDEPENDENT_APPROVAL_MISSING_OR_STALE",
                           "Native approval or qualified exact-head Claude review under owner policy",
                           "EXISTING_REVIEW_OWNER")
    changed_test_issue = _changed_test_execution_issue(r, current)
    if changed_test_issue:
        return blocked("CI_NOT_EXECUTED", changed_test_issue,
                       "Native exact-HEAD changed-test status and actually executed tests, "
                       "excluding removed sources and using rename destinations",
                       "EXISTING_CI_OWNER")
    if r.get("physical_site_review_required") is True and r.get("physical_site_review_passed") is not True and r.get("owner_physical_review_waiver") is not True:
        return blocked("EXTERNAL_DEPENDENCY", "PHYSICAL_REVIEW_REQUIRED", "Applicable physical SITE review policy", "EXISTING_SITE_OWNER")
    if r.get("risk") not in ("LOW", "HIGH"):
        return blocked("INTERNAL_REPAIRABLE", "RISK_CLASSIFICATION_MISSING", "Changed-file/domain risk classification")
    if r["risk"] == "HIGH" and part_b is None:
        recovery = r.get("recovery") or {}
        if "native_vault_evidence" in r:
            from scripts.governance.s1_vault_receipt_v1 import bind_technical_receipt

            evidence = r["native_vault_evidence"]
            if not isinstance(evidence, dict):
                evidence = {}
            result = bind_technical_receipt(evidence.get("comment"), evidence.get("native"))
            if "recovery" not in result:
                return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", result["reason"],
                               "Matching native technical receipt, run and snapshot",
                               "EXISTING_RECOVERY_CUSTODIAN")
            # Only the independent assessment path may provide custody flags.
            claims = recovery if isinstance(recovery, dict) else {}
            recovery = {**result["recovery"], **{
                key: claims.get(key) for key in ("independent_custody", "separation")
            }}
        if not isinstance(recovery, dict) or recovery.get("technical_recovery") is not True:
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "TECHNICAL_RECOVERY_MISSING", "High-impact independently verified recovery", "EXISTING_RECOVERY_CUSTODIAN")
        if recovery.get("source") != current["source"]:
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "RECOVERY_SOURCE_STALE", "Recovery bound to exact intended source", "EXISTING_RECOVERY_CUSTODIAN")
        if not all(_sha(recovery.get(k)) for k in ("snapshot", "tree", "workflow")) or not re.fullmatch(r"[a-f0-9]{64}", str(recovery.get("manifest_sha256", ""))) or not _github(recovery.get("receipt_url")):
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "RECOVERY_IDENTITY_INCOMPLETE", "Snapshot/tree/workflow/manifest and native receipt binding", "EXISTING_RECOVERY_CUSTODIAN")
        observed, now = _stamp(recovery.get("observed_at_utc")), _stamp(r.get("now_utc"))
        limit = r.get("recovery_max_age_seconds")
        if observed is None or now is None or type(limit) is not int or not 1 <= limit <= 86400 or not 0 <= (now - observed).total_seconds() <= limit:
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "RECOVERY_FRESHNESS_UNPROVEN", "Policy freshness at use, never future-dated or clock-only attestation", "EXISTING_RECOVERY_CUSTODIAN")
        # The native receipt never grants release permission. Its false flag
        # must remain false even when separate custody/release evidence exists.
        if recovery.get("native_release_permission") is not False:
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "NATIVE_TECHNICAL_RECEIPT_AUTHORITY_INVALID", "Preserve native technical receipt release_permission=false", "EXISTING_RECOVERY_CUSTODIAN")
        for field, reason in (("independent_custody", "CUSTODY_UNATTESTED"), ("separation", "DESTRUCTIVE_AUTHORITY_SEPARATION_UNVERIFIED")):
            if recovery.get(field) is not True:
                return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", reason, "Independent source-bound custody and release proof", "EXISTING_RECOVERY_CUSTODIAN")
        assessment = r.get("release_assessment") or {}
        if not isinstance(assessment, dict) or assessment.get("release_permission") is not True:
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "RECOVERY_RELEASE_NOT_PERMITTED", "Separate independent aggregated release assessment, not native receipt mutation", "EXISTING_RECOVERY_CUSTODIAN")
        if (assessment.get("independent") is not True
                or not _github(assessment.get("attestation_url"))
                or assessment.get("attestation_url") == recovery["receipt_url"]
                or any(assessment.get(k) != current[k] for k in ("head", "main", "policy", "source"))
                or any(assessment.get(k) != recovery[k] for k in ("snapshot", "manifest_sha256"))):
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "RELEASE_ASSESSMENT_BINDING_UNVERIFIED", "Independent issuer and exact PR/main/policy/source/snapshot/manifest binding", "EXISTING_RECOVERY_CUSTODIAN")
        assessment_time = _stamp(assessment.get("observed_at_utc"))
        if assessment_time is None or not 0 <= (now - assessment_time).total_seconds() <= limit:
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "RELEASE_ASSESSMENT_STALE", "Current independent release assessment at use", "EXISTING_RECOVERY_CUSTODIAN")
        if r.get("safepoint_source") != current["source"]:
            return blocked("INDEPENDENT_RECOVERY_UNVERIFIED", "IMMEDIATE_SAFEPOINT_MISSING", "Verified immediate safepoint for exact source", "EXISTING_SOURCE_OWNER")
    if r["risk"] == "LOW":
        census_issue = _low_lane_path_census_issue(
            r.get("expected_changed_paths"), r.get("governance_paths_from_main_manifest"))
        if census_issue:
            return blocked("EXTERNAL_DEPENDENCY", census_issue,
                           "Complete native exact-head changed paths for every LOW record, and the "
                           "manifest path list exactly as read from current main when supplied")
    return finish("READY_TO_MERGE", "CURRENT_REQUIRED_EVIDENCE_SUPPLIED", "Authenticated owner mandate and fresh native enforcement still required", "EXISTING_AUTHORIZED_INTEGRATOR", "Any change of HEAD/main/policy/source or binding evidence requires reevaluation")


def classify_pr_batch(records):
    """Existing S1 can evaluate independent candidates without global HOLD."""
    if not isinstance(records, list):
        raise ValueError("PR record list required")
    return [{"input_index": index, **classify_pr_disposition(record)}
            for index, record in enumerate(records)]


if __name__ == "__main__":
    # Finite read-only invocation by the existing S1/operator, not a scheduler
    # or unattended integrator. JSON goes to stdout; no repository writes.
    import sys
    payload = json.load(sys.stdin)
    print(json.dumps({"contract": "S1_PR_DISPOSITION_BATCH_ADVISORY_V1",
                      "authorized": False, "externally_authenticated": False,
                      "results": classify_pr_batch(payload)}, sort_keys=True))
