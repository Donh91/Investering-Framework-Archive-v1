#!/usr/bin/env python3
"""S1 precedent ledger v1: contracts, the hard lines, path classes and rule matching.

Stdlib only, deterministic, no network, no git, no wall clock: every time comes from the caller.
The ledger (00_FMOS/S1_DECISIONS/PRECEDENT_LEDGER.json) holds owner decisions as versioned rules.
A rule can only ever park, deny, approve or send to the owner an escalation that S1 raised. It never
grants a new right: hard lines always go to the owner, and the validator refuses any rule that tries
to auto-resolve one.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

LEDGER_CONTRACT = "S1_PRECEDENT_LEDGER_v1"
REPO_ROOT = Path(__file__).resolve().parents[2]
LEDGER_PATH = REPO_ROOT / "00_FMOS" / "S1_DECISIONS" / "PRECEDENT_LEDGER.json"
MANIFEST_PATH = REPO_ROOT / "00_FMOS" / "S1_REQUIRED_PR_JOBS_POLICY_V1.json"

# The item risk vocabulary of scripts/governance/s1_tick_brief_v1.py (ITEM_RISKS), lowest first.
RISKS = ("LOW", "MEDIUM", "HIGH", "HIGH_IMPACT", "EXTREME")

# Actions an escalation can name. PR actions need at least one target.
PR_ACTIONS = frozenset({"MERGE", "BRANCH_UPDATE", "PAGES_CHANGE", "CLOSE", "PARK", "REQUEST_REVIEW"})
MONEY_ACTIONS = frozenset({"PAID_API", "CAP_RAISE"})
HARD_LINE_ACTIONS = frozenset({"LIVE_TRADING", "ORDER_EXECUTION", "FUND_MOVEMENT", "PUBLISH_PRIVATE_DATA",
                               "CREDENTIAL_CHANGE", "SECRET_CHANGE", "PERMISSION_CHANGE", "SETTINGS_CHANGE",
                               "DELETE_DATA", "WORKFLOW_PERMISSION_CHANGE"})
ACTIONS = PR_ACTIONS | MONEY_ACTIONS | HARD_LINE_ACTIONS

# The owner's two reply words per action (yes, no), as the banner offers them. The router reads an owner answer with
# these, never with the words a queue item carries: the queue is a comment, and anyone posting as Donh91 can forge it.
REPLY_WORDS = {"BRANCH_UPDATE": ("OPDATÉR", "PARKÉR"), "MERGE": ("MERGE", "PARKÉR"), "PAGES_CHANGE": ("UDGIV", "PARKÉR"),
               "CLOSE": ("LUK", "BEHOLD"), "PARK": ("PARKÉR", "BEHOLD"), "REQUEST_REVIEW": ("ANMOD", "PARKÉR")}

# Whether DOING the action can be undone without a forbidden step. A branch update adds a merge commit that only a
# force-push removes, and a merge or a Pages change is public at once: none of them is reversible. Not doing an action
# (PARK, AUTO_DENY) is always reversible.
ACTION_REVERSIBLE = {"CLOSE": True, "PARK": True, "REQUEST_REVIEW": True}

HARD_LINE_IDS = ("LIVE_TRADING_OR_FUND_MOVEMENT", "PRIVATE_DATA_PUBLICATION", "CREDENTIALS_SECRETS_PERMISSIONS_SETTINGS",
                 "DATA_DELETION", "WORKFLOW_PERMISSION_CHANGE", "HIGH_IMPACT_MERGE")

# Path classes. A file has exactly one class, the first that matches in this order (most severe first).
PATH_CLASSES = ("CUSTODY", "PRIVATE", "GOVERNANCE", "ROUND3", "RESEARCH", "OTHER")
CUSTODY_PREFIXES = ("secrets/", "vault/", "config/private/")
PRIVATE_PREFIXES = ("private/", "data/private/", "08_SOURCE_MATERIAL/private/")
# AGENTS.md section 0.2e item 1 names these governance patterns outside the manifest: 07_PROMPTS_AND_AGENTS/** and
# **/*__canonical.* (a file name that holds "__canonical.").
GOVERNANCE_PROMPT_PREFIX = "07_PROMPTS_AND_AGENTS/"
CANONICAL_MARK = "__canonical."
# AGENTS.md section 0.2e item 2: the lane's own CI and what the gate jobs read (OWNER_GATED, so a HIGH_IMPACT floor).
CI_PREFIXES = ("scripts/health/", "scripts/data_governance/", "scripts/data_storage/", "tests/data_governance/", "tests/data_storage/",
               "research/data_governance/")
CI_FILES = ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", "sitecustomize.py", "usercustomize.py")
REQUIREMENTS_RE = re.compile(r"^requirements[\w.-]*\.(txt|in)$")


def ci_surface(path: str) -> bool:
    base = path.rsplit("/", 1)[-1]
    return (path.startswith(CI_PREFIXES) or base in CI_FILES or bool(REQUIREMENTS_RE.match(base)) or base.endswith(".pth")
            or ("/" not in path and path.endswith(".py")) or (base == "__init__.py" and path.startswith(("tests/", "scripts/"))))
CLASS_RISK_FLOOR = {"CUSTODY": "HIGH_IMPACT", "PRIVATE": "HIGH_IMPACT", "GOVERNANCE": "HIGH_IMPACT", "ROUND3": "HIGH_IMPACT",
                    "RESEARCH": "LOW", "OTHER": "LOW"}
FORBIDDEN_AUTO_CLASSES = frozenset({"CUSTODY", "PRIVATE", "GOVERNANCE", "ROUND3"})

OUTCOME_RE = re.compile(r"^(AUTO_APPROVE|AUTO_DENY|OWNER_REQUIRED|PARK:[A-Z][A-Z0-9_]{1,63})$")
UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
RULE_ID_RE = re.compile(r"^R[1-9][0-9]{0,4}$")
PREDICATES = {"research_freeze": bool, "weekly_freeze_window": bool, "path_classes_subset": list, "max_risk_class": str,
              "target_state": str, "draft": bool, "budget_state": list, "min_behind": int}
RULE_FIELDS = ("id", "source", "owner_decision", "scope", "outcome", "reversible", "created_utc", "expires_utc", "condition",
               "status", "reconfirmed_utc")
OPTIONAL_RULE_FIELDS = ("reconfirm_source",)
RULE_STATUSES = ("ACTIVE", "REVOKED")
PENDING_SOURCES = ("BRIDGE_173_PENDING",)
LEDGER_FIELDS = ("contract", "version", "updated_utc", "hard_lines", "path_classes", "rules", "overrides")
OVERRIDE_FIELDS = ("rule_id", "receipt_sha256", "owner_decision", "source", "at_utc")


# ------------------------------------------------------------------------------------------------ primitives
def parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not UTC_RE.match(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def fmt_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def outcome_verb(outcome: str) -> str:
    return outcome.split(":", 1)[0]


def risk_at_least(a: str, b: str) -> bool:
    return RISKS.index(a) >= RISKS.index(b)


def reply_words(action: Any) -> tuple[str, str]:
    return REPLY_WORDS.get(action, ("JA", "NEJ"))


def load_json(path: Path | str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------------ path classes
def load_governance_paths(manifest_path: Path | str = MANIFEST_PATH) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """governance_prefixes and governance_exact_paths of the S1 standing-policy manifest, or None when unreadable."""
    try:
        doc = load_json(manifest_path)
        prefixes, exact = doc["governance_prefixes"], doc["governance_exact_paths"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not (isinstance(prefixes, list) and isinstance(exact, list) and all(isinstance(p, str) and p for p in prefixes + exact)):
        return None
    return tuple(prefixes), tuple(exact)


def classify_path(path: str, research_prefixes: Iterable[str], governance: tuple[tuple[str, ...], tuple[str, ...]] | None) -> str:
    low = path.lower()
    if path.startswith(CUSTODY_PREFIXES) or "/secrets/" in low or "credential" in low or low.endswith(".env") or "/.env" in low:
        return "CUSTODY"
    if path.startswith(PRIVATE_PREFIXES) or "/private/" in low:
        return "PRIVATE"
    if governance is None:
        return "GOVERNANCE"                                     # fail closed: no manifest, no lower class
    prefixes, exact = governance
    if path in exact or path.startswith(prefixes) or "BOUNDARY" in path or "AUTHORITY" in path or path.endswith("conftest.py") \
            or path.startswith(GOVERNANCE_PROMPT_PREFIX) or CANONICAL_MARK in path.rsplit("/", 1)[-1] or ci_surface(path):
        return "GOVERNANCE"
    if re.search(r"round[_\-]?3", low):
        return "ROUND3"
    if path.startswith(tuple(research_prefixes)):
        return "RESEARCH"
    return "OTHER"


# ------------------------------------------------------------------------------------------------ validation
def _validate_predicates(prefix: str, preds: Any, errors: list[str]) -> None:
    if not isinstance(preds, dict):
        errors.append(f"{prefix}:BAD_PREDICATES")
        return
    for key, value in preds.items():
        kind = PREDICATES.get(key)
        if kind is None:
            errors.append(f"{prefix}:UNKNOWN_PREDICATE:{key}")
        elif type(value) is not kind:
            errors.append(f"{prefix}:BAD_PREDICATE_TYPE:{key}")
        elif key == "path_classes_subset" and (not value or any(c not in PATH_CLASSES for c in value)):
            errors.append(f"{prefix}:BAD_PREDICATE_VALUE:{key}")
        elif key == "max_risk_class" and value not in RISKS:
            errors.append(f"{prefix}:BAD_PREDICATE_VALUE:{key}")
        elif key == "budget_state" and (not value or any(not isinstance(v, str) or not v for v in value)):
            errors.append(f"{prefix}:BAD_PREDICATE_VALUE:{key}")
        elif key == "min_behind" and value < 0:
            errors.append(f"{prefix}:BAD_PREDICATE_VALUE:{key}")


def validate_rule(r: Any, errors: list[str], warnings: list[str]) -> None:
    rid = r.get("id") if isinstance(r, dict) else None
    p = rid if isinstance(rid, str) and RULE_ID_RE.match(rid) else "RULE?"
    if not isinstance(r, dict):
        errors.append(f"{p}:NOT_AN_OBJECT")
        return
    if p == "RULE?":
        errors.append(f"{p}:BAD_ID")
    for key in r:
        if key not in RULE_FIELDS and key not in OPTIONAL_RULE_FIELDS:
            errors.append(f"{p}:UNKNOWN_RULE_FIELD:{key}")
    for key in RULE_FIELDS:
        if key not in r:
            errors.append(f"{p}:MISSING_FIELD:{key}")
    src = r.get("source")
    if not isinstance(src, str) or not src.strip():
        errors.append(f"{p}:NO_SOURCE")
    elif src in PENDING_SOURCES:
        warnings.append(f"SOURCE_PENDING:{p}")
    if not isinstance(r.get("owner_decision"), str) or not r.get("owner_decision", "").strip():
        errors.append(f"{p}:NO_OWNER_DECISION_TEXT")
    outcome = r.get("outcome")
    if not isinstance(outcome, str) or not OUTCOME_RE.match(outcome):
        errors.append(f"{p}:BAD_OUTCOME")
        outcome = "OWNER_REQUIRED"
    if type(r.get("reversible")) is not bool:
        errors.append(f"{p}:BAD_REVERSIBLE")
    if parse_utc(r.get("created_utc")) is None:
        errors.append(f"{p}:BAD_TIME:created_utc")
    for key in ("expires_utc", "reconfirmed_utc"):
        if r.get(key) is not None and parse_utc(r.get(key)) is None:
            errors.append(f"{p}:BAD_TIME:{key}")
    if r.get("status") not in RULE_STATUSES:
        errors.append(f"{p}:BAD_STATUS")
    cond = r.get("condition")
    if cond is not None:
        if not isinstance(cond, dict) or set(cond) != {"active_while"}:
            errors.append(f"{p}:BAD_CONDITION")
        else:
            _validate_predicates(f"{p}:condition", cond["active_while"], errors)
    scope = r.get("scope")
    if not isinstance(scope, dict) or set(scope) != {"actions", "predicates"}:
        errors.append(f"{p}:BAD_SCOPE")
        return
    actions = scope["actions"]
    if not isinstance(actions, list) or not actions or len(set(map(str, actions))) != len(actions):
        errors.append(f"{p}:BAD_ACTIONS")
        return
    for a in actions:
        if a not in ACTIONS:
            errors.append(f"{p}:UNKNOWN_ACTION:{a}")
    preds = scope["predicates"]
    _validate_predicates(p, preds, errors)
    if outcome_verb(outcome) == "OWNER_REQUIRED":
        return
    # A rule may never auto-resolve a hard line (or money, which AGENTS.md section 0.2e keeps with the owner).
    for a in actions:
        if a in HARD_LINE_ACTIONS:
            errors.append(f"{p}:HARD_LINE_ACTION:{a}")
        if a in MONEY_ACTIONS:
            errors.append(f"{p}:MONEY_ACTION:{a}")
    if isinstance(preds, dict):
        classes = preds.get("path_classes_subset")
        if isinstance(classes, list) and FORBIDDEN_AUTO_CLASSES & set(classes):
            errors.append(f"{p}:HARD_LINE_PATH_CLASS:{','.join(sorted(FORBIDDEN_AUTO_CLASSES & set(classes)))}")
        risk = preds.get("max_risk_class")
        if isinstance(risk, str) and risk in RISKS and risk_at_least(risk, "HIGH_IMPACT"):
            errors.append(f"{p}:HARD_LINE_RISK:{risk}")


def expected_hard_lines() -> list[str]:
    return list(HARD_LINE_IDS)


def validate_ledger(doc: Any) -> tuple[list[str], list[str]]:
    """(errors, warnings). Any error means the ledger resolves nothing."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(doc, dict):
        return ["NOT_AN_OBJECT"], warnings
    if doc.get("contract") != LEDGER_CONTRACT:
        errors.append("BAD_CONTRACT")
    for key in doc:
        if key not in LEDGER_FIELDS:
            errors.append(f"UNKNOWN_LEDGER_FIELD:{key}")
    if type(doc.get("version")) is not int or doc.get("version") < 1:
        errors.append("BAD_VERSION")
    if parse_utc(doc.get("updated_utc")) is None:
        errors.append("BAD_TIME:updated_utc")
    hard = doc.get("hard_lines")
    if not (isinstance(hard, list) and [h.get("id") if isinstance(h, dict) else None for h in hard] == list(HARD_LINE_IDS)
            and all(isinstance(h, dict) and h.get("overridable") is False and isinstance(h.get("text"), str) and h["text"]
                    and set(h) == {"id", "text", "overridable"} for h in hard)):
        errors.append("HARD_LINES_ALTERED")
    pc = doc.get("path_classes")
    if not (isinstance(pc, dict) and set(pc) == {"RESEARCH"} and isinstance(pc["RESEARCH"], list) and pc["RESEARCH"]
            and all(isinstance(x, str) and x.endswith("/") and not x.startswith("/") for x in pc["RESEARCH"])):
        errors.append("BAD_PATH_CLASSES")
    rules = doc.get("rules")
    if not isinstance(rules, list):
        errors.append("BAD_RULES")
        rules = []
    seen = set()
    for r in rules:
        validate_rule(r, errors, warnings)
        rid = r.get("id") if isinstance(r, dict) else None
        if rid in seen:
            errors.append(f"{rid}:DUPLICATE_ID")
        seen.add(rid)
    overrides = doc.get("overrides")
    if not isinstance(overrides, list):
        errors.append("BAD_OVERRIDES")
        overrides = []
    for i, o in enumerate(overrides):
        if not (isinstance(o, dict) and set(o) == set(OVERRIDE_FIELDS) and o.get("rule_id") in seen
                and isinstance(o.get("receipt_sha256"), str) and re.match(r"^[0-9a-f]{64}$", o["receipt_sha256"])
                and isinstance(o.get("owner_decision"), str) and o["owner_decision"].strip()
                and isinstance(o.get("source"), str) and o["source"].strip() and parse_utc(o.get("at_utc"))):
            errors.append(f"OVERRIDE_{i}:BAD")
    return errors, warnings


# ------------------------------------------------------------------------------------------------ status and matching
def rule_status(rule: Mapping[str, Any], ledger: Mapping[str, Any], now: datetime) -> str:
    """ACTIVE | CONTESTED | EXPIRED | REVOKED. CONTESTED: an owner override of one of its auto-decisions is newer than
    the rule (or its last owner re-confirmation); it stops auto-resolving until the owner re-confirms it."""
    if rule.get("status") == "REVOKED":
        return "REVOKED"
    expires = parse_utc(rule.get("expires_utc"))
    if expires is not None and now >= expires:
        return "EXPIRED"
    since = parse_utc(rule.get("reconfirmed_utc")) or parse_utc(rule.get("created_utc"))
    for o in ledger.get("overrides") or []:
        at = parse_utc(o.get("at_utc")) if isinstance(o, dict) else None
        if isinstance(o, dict) and o.get("rule_id") == rule.get("id") and at is not None and since is not None and since < at <= now:
            return "CONTESTED"
    return "ACTIVE"


def predicates_hold(preds: Mapping[str, Any], facts: Mapping[str, Any]) -> bool:
    """Every predicate must hold on the facts. An unknown fact never satisfies a predicate."""
    targets = facts.get("targets") or []
    for key, want in preds.items():
        if key in ("research_freeze", "weekly_freeze_window"):
            if facts.get(key) is not want:
                return False
        elif key == "budget_state":
            if facts.get("budget_state") not in want:
                return False
        elif key == "path_classes_subset":
            if not targets or any(not t["path_classes"] or not set(t["path_classes"]) <= set(want) for t in targets):
                return False
        elif key == "max_risk_class":
            if not targets or any(not risk_at_least(want, t["risk_class"]) for t in targets):
                return False
        elif key == "target_state":
            if not targets or any(t.get("state") != want for t in targets):
                return False
        elif key == "draft":
            if not targets or any(t.get("draft") is not want for t in targets):
                return False
        elif key == "min_behind":
            if not targets or any(type(t.get("behind")) is not int or t["behind"] < want for t in targets):
                return False
        else:
            return False
    return True


def matching_rules(ledger: Mapping[str, Any], action: str, facts: Mapping[str, Any], now: datetime) -> list[tuple[dict, str]]:
    """[(rule, status)] for every rule whose scope matches, that has not expired or been revoked, and whose condition
    holds. A CONTESTED rule is returned (so the receipt can name it) but never auto-resolves."""
    out = []
    for r in ledger.get("rules") or []:
        status = rule_status(r, ledger, now)
        if status in ("EXPIRED", "REVOKED"):
            continue
        if action not in r["scope"]["actions"]:
            continue
        cond = r.get("condition")
        if cond and not predicates_hold(cond["active_while"], facts):
            continue
        if predicates_hold(r["scope"]["predicates"], facts):
            out.append((r, status))
    return out
