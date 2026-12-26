"""D4 pre-POST model route guard (stdlib only, no network, never writes a file).

One function, ``guard_post``, is meant to be called immediately before a paid
model POST. It checks the outgoing model against the policy files that already
exist on main and returns a typed decision:

* ``evaluate`` gives the policy verdict ``ALLOW`` or ``BLOCK`` plus reasons.
* ``guard_post`` turns that verdict into an action by mode:

  - ``OFF`` (the default when ``MODEL_ROUTE_GUARD_MODE`` is unset): returns at
    once. No file is read and nothing is printed, so behaviour is unchanged.
  - ``WARN``: one JSON line on stderr per decision; never raises, never alters
    the payload. Any internal error is logged as ``GUARD_ERROR`` and ignored.
  - ``ENFORCE``: a ``BLOCK`` verdict (or an internal error) raises
    ``ModelRouteBlocked`` before the caller opens a socket. Only the exact
    value ``ENFORCE`` reaches this branch; activation is an owner decision
    (Bridge OQ-20261208-06).

Sources of truth (read from disk on every non-OFF call, so a monkeypatched
in-memory price table cannot fool the guard):

* route registry: ``research/api_agent/API_TASK_REGISTRY_v1.json``
* routing policy: ``research/api_agent/CAPABILITY_ROUTING_POLICY_v1.json``
* Sol MAX policy: ``research/api_agent/coordination/SOL_MAX_SHARED_MODEL_POLICY_V1.json``
* pricing profile: ``PRICES_PER_MILLION`` parsed with ``ast`` from
  ``scripts/api_agent/api_gateway.py`` (never imported)
* site pins and the expiry window: ``MODEL_ROUTE_PINS_V1.json`` next to this file

Input rules (NEXUS review 6248703270):

* A verification or review date is only the exact ``YYYY-MM-DD`` form. A
  timestamp, trailing text, the ISO basic form or a non-string is
  unverifiable and counts as ``EXPIRED_ROUTE``.
* A verification date after today's UTC date is ``FUTURE_VERIFICATION_DATE``.
  The fields are UTC calendar dates, so the clock tolerance is whole days:
  ``FUTURE_DATE_TOLERANCE_DAYS = 0``. A date written in a local zone that is
  already on the next day blocks until UTC catches up, which is fail-closed
  and clears itself.
* A pricing profile needs ``input`` and ``output`` rates (else
  ``NO_PRICING_PROFILE``). Each rate must be an ``int`` or ``float`` (never
  ``bool``), finite and greater than zero (else ``INVALID_PRICING_PROFILE``).
  Zero is rejected on purpose: every route this guard covers is a paid POST,
  no free tier exists in the price table, and 0.0 is the known symptom of an
  unpriced model (``meme_alpha_runtime.py`` prices an unknown model at 0.0).
  A genuinely free tier would need its own reviewed allowance.

Each of these rejections also names the offending field in ``details``.

The guard never edits a payload, a receipt or any historical record. Model ids
live only in the JSON sources, not in this file (D2 ratchet).
"""
from __future__ import annotations

import ast
import json
import math
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

CONTRACT = "MODEL_ROUTE_GUARD_DECISION_V1"
ENV_MODE = "MODEL_ROUTE_GUARD_MODE"
MODES = ("OFF", "WARN", "ENFORCE")
DEFAULT_MODE = "OFF"

UNKNOWN_MODEL = "UNKNOWN_MODEL"
NO_PRICING_PROFILE = "NO_PRICING_PROFILE"
INVALID_PRICING_PROFILE = "INVALID_PRICING_PROFILE"
UNQUALIFIED_ROUTE = "UNQUALIFIED_ROUTE"
EXPIRED_ROUTE = "EXPIRED_ROUTE"
FUTURE_VERIFICATION_DATE = "FUTURE_VERIFICATION_DATE"
HIDDEN_FALLBACK = "HIDDEN_FALLBACK"
PINNED_LEGACY = "PINNED_LEGACY"
GUARD_ERROR = "GUARD_ERROR"
INVALID_GUARD_MODE = "INVALID_GUARD_MODE"

BLOCKING_REASONS = frozenset({UNKNOWN_MODEL, NO_PRICING_PROFILE, INVALID_PRICING_PROFILE, UNQUALIFIED_ROUTE, EXPIRED_ROUTE,
                              FUTURE_VERIFICATION_DATE, HIDDEN_FALLBACK, GUARD_ERROR})
INFO_REASONS = frozenset({PINNED_LEGACY, INVALID_GUARD_MODE})
ALL_REASONS = BLOCKING_REASONS | INFO_REASONS

# Capability routing builds an in-memory selection receipt before the gateway
# call; its durable execution receipt is emitted only afterwards. The legacy
# label does not prove a trusted pre-POST plan. D4A therefore does not admit a
# capability override until the existing caller supplies verified selection
# evidence. The Sol MAX override uses this guard's native policy check.
CAPABILITY_OVERRIDE = "CAPABILITY_ROUTED_QUALIFIED_OVERRIDE"
SOL_MAX_SELECTION = "SOL_MAX_POLICY_SELECTION"
SOL_MAX_RESEARCH_TASK = "RESEARCH_LAB_SOL_ANALYSIS"
DECLARED_OVERRIDES = frozenset({SOL_MAX_SELECTION})
PIN_REASONS = frozenset({"FROZEN_EXPERIMENT", "SCIENTIFIC_SERIES", "OWNER_MANUAL", "HISTORICAL_READBACK"})
PIN_REASONS_WITHOUT_REVIEW = frozenset({"FROZEN_EXPERIMENT", "HISTORICAL_READBACK"})

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
PINS_RELATIVE = "scripts/model_guard/MODEL_ROUTE_PINS_V1.json"

# Verification dates are UTC calendar dates: a date more than this many days after today's UTC date is rejected.
FUTURE_DATE_TOLERANCE_DAYS = 0
STRICT_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PRICE_RATE_KEYS = ("input", "output")


class ModelRouteBlocked(RuntimeError):
    """Raised only in ENFORCE mode, before the caller's POST."""

    def __init__(self, decision: dict[str, Any]):
        self.decision = decision
        super().__init__("MODEL_ROUTE_BLOCKED:%s:%s:%s" % (decision.get("site"), decision.get("model"), ",".join(decision.get("reasons") or [])))


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError("json_object_required:%s" % path)
    return value


def gateway_prices(source: Path) -> dict[str, Any]:
    """The pricing profile table, parsed from source text; the module is never imported."""
    tree = ast.parse(source.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PRICES_PER_MILLION" for t in node.targets):
            value = ast.literal_eval(node.value)
            if not isinstance(value, dict):
                raise ValueError("price_table_not_a_dict")
            return value
    raise ValueError("price_table_not_found")


def load_sources(root: Path | None = None, pins_path: Path | None = None) -> dict[str, Any]:
    root = Path(root) if root is not None else DEFAULT_ROOT
    pins = _read_json(Path(pins_path) if pins_path is not None else root / PINS_RELATIVE)
    src = pins.get("sources")
    if not isinstance(src, dict):
        raise ValueError("pins_sources_missing")
    max_age = pins.get("max_verification_age_days")
    if type(max_age) is not int or max_age < 1:
        raise ValueError("max_verification_age_days_invalid")
    return {
        "pins": pins,
        "max_age_days": max_age,
        "registry": _read_json(root / src["task_registry"]),
        "policy": _read_json(root / src["routing_policy"]),
        "sol_max": _read_json(root / src["sol_max_policy"]),
        "prices": gateway_prices(root / src["price_table_source"]),
    }


def _date(value: Any) -> date | None:
    """Only the exact YYYY-MM-DD form; anything else is unverifiable."""
    if not isinstance(value, str) or STRICT_DATE.fullmatch(value) is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _verification_problem(verified: Any, today: date, max_age_days: int) -> str | None:
    day = _date(verified)
    if day is None:
        return EXPIRED_ROUTE
    if (day - today).days > FUTURE_DATE_TOLERANCE_DAYS:
        return FUTURE_VERIFICATION_DATE
    if (today - day).days > max_age_days:
        return EXPIRED_ROUTE
    return None


def _price_problem(price: Any) -> str | None:
    """None for a usable pricing profile, else the typed reason."""
    if not isinstance(price, dict) or any(key not in price for key in PRICE_RATE_KEYS):
        return NO_PRICING_PROFILE
    for key in PRICE_RATE_KEYS:
        rate = price[key]
        if type(rate) not in (int, float):  # exact types: bool is an int subclass
            return INVALID_PRICING_PROFILE
        try:
            if not math.isfinite(rate) or rate <= 0:
                return INVALID_PRICING_PROFILE
        except OverflowError:
            # Arbitrary-size int literals can overflow the gateway's float arithmetic.
            return INVALID_PRICING_PROFILE
    return None


def evaluate(site: str, model: Any, *, task: str | None = None, declared_model: str | None = None,
             override: str | None = None, reasoning_effort: str | None = None,
             today: date | None = None, sources: dict[str, Any] | None = None) -> dict[str, Any]:
    """Pure policy verdict for one outgoing (site, model). No I/O when ``sources`` is given."""
    if sources is None:
        sources = load_sources()
    if today is None:
        today = datetime.now(timezone.utc).date()
    registry, policy, sol_max = sources["registry"], sources["policy"], sources["sol_max"]
    prices, pins, max_age = sources["prices"], sources["pins"], sources["max_age_days"]
    refresh = registry.get("model_refresh") or {}
    latest = set((refresh.get("latest_verified_ids") or {}).values())
    tasks = registry.get("tasks") or {}
    policy_models = policy.get("models") or {}
    sol_rows = {r.get("id"): r for r in sol_max.get("available_verified_sol_models") or [] if isinstance(r, dict)}
    forbidden_auto = set(sol_max.get("forbidden_auto_models") or [])

    reasons: list[str] = []
    details: list[str] = []
    add = lambda r: reasons.append(r) if r not in reasons else None

    def check_verified(label: str, value: Any) -> None:
        problem = _verification_problem(value, today, max_age)
        if problem is not None:
            add(problem)
            details.append("%s:%s=%r today=%s" % (problem, label, value, today.isoformat()))

    canonical = None
    cfg = None
    if task is not None:
        cfg = tasks.get(task)
        canonical = cfg.get("model") if isinstance(cfg, dict) else None
        if canonical is None:
            add(UNQUALIFIED_ROUTE)
    # A configured task has one authoritative baseline. A direct transport may
    # supply a default only when it does not claim a registry task.
    expected = canonical if task is not None else declared_model

    if not isinstance(model, str) or not model:
        add(UNKNOWN_MODEL)
        add(NO_PRICING_PROFILE)
    else:
        task_models = {c.get("model") for c in tasks.values() if isinstance(c, dict)}
        known = model in prices or model in policy_models or model in latest or model in task_models or model in sol_rows
        if not known:
            add(UNKNOWN_MODEL)
        price = prices.get(model)
        price_problem = _price_problem(price)
        if price_problem is not None:
            add(price_problem)
            if price_problem == INVALID_PRICING_PROFILE:
                details.append("%s:PRICES_PER_MILLION[%r]=%r" % (price_problem, model, price))
        sol_row = sol_rows.get(model) or {}
        via_sol_max = (site in set(pins.get("sol_max_policy_sites") or []) and sol_row.get("verified_available") is True
                       and model not in forbidden_auto)
        declares_sol_max = override == SOL_MAX_SELECTION
        declared = (declares_sol_max and via_sol_max and cfg is not None
                    and task == SOL_MAX_RESEARCH_TASK
                    and model == sol_max.get("required_new_max_model")
                    and reasoning_effort == sol_max.get("required_new_research_effort") == "max"
                    and sol_max.get("allow_model_fallback_for_new_max") is False)
        if declares_sol_max and not declared:
            add(UNQUALIFIED_ROUTE)
        if declared:
            check_verified("sol_max %s verified_utc_date" % model, sol_row.get("verified_utc_date"))
        pin = next((p for p in pins.get("pins") or [] if isinstance(p, dict) and p.get("site") == site and p.get("model") == model), None)
        if pin is not None:
            add(PINNED_LEGACY)
            review = pin.get("review_by_utc")
            if pin.get("reason") not in PIN_REASONS:
                add(UNQUALIFIED_ROUTE)
            elif review is None:
                if pin.get("reason") not in PIN_REASONS_WITHOUT_REVIEW:
                    add(EXPIRED_ROUTE)
            elif _date(review) is None or _date(review) < today:
                add(EXPIRED_ROUTE)
                details.append("%s:pin review_by_utc=%r today=%s" % (EXPIRED_ROUTE, review, today.isoformat()))
        elif known:
            row = policy_models.get(model) if isinstance(policy_models.get(model), dict) else {}
            via_registry = (model in latest and row.get("api_eligible") is True
                            and row.get("automatic_selection_forbidden") is not True
                            and "COMPAT_READBACK" not in str(row.get("routing_note") or ""))
            if via_registry:
                check_verified("registry model_refresh.verified_at_utc_date", refresh.get("verified_at_utc_date"))
            elif not declared:  # a declared Sol MAX route was date-checked above; the site alone qualifies nothing
                add(UNQUALIFIED_ROUTE)
        if expected is not None and model != expected and not declared:
            add(HIDDEN_FALLBACK)

    blocking = [r for r in reasons if r in BLOCKING_REASONS]
    return {
        "contract": CONTRACT,
        "site": site,
        "task": task,
        "model": model,
        "expected_model": expected,
        "override": override,
        "verdict": "BLOCK" if blocking else "ALLOW",
        "reasons": reasons,
        "details": details,
        "evaluated_on_utc": today.isoformat(),
    }


def resolve_mode(environ: Any = None) -> tuple[str, bool]:
    """Returns (mode, valid). Unset means OFF; an unknown value is treated as WARN (log only, never blocks)."""
    raw = (os.environ if environ is None else environ).get(ENV_MODE)
    if raw is None or raw == "":
        return DEFAULT_MODE, True
    if raw in MODES:
        return raw, True
    return "WARN", False


def guard_post(site: str, payload: Any, *, task: str | None = None, declared_model: str | None = None,
               override: str | None = None, reasoning_effort: str | None = None,
               mode: str | None = None, today: date | None = None,
               root: Path | None = None, pins_path: Path | None = None, stream: Any = None) -> dict[str, Any]:
    """Call immediately before a model POST. Never mutates ``payload``."""
    valid = True
    if mode is None:
        mode, valid = resolve_mode()
    elif mode not in MODES:
        mode, valid = "WARN", False
    if mode == "OFF":
        return {"contract": CONTRACT, "site": site, "mode": "OFF", "action": "ALLOW", "verdict": None, "reasons": []}
    model = payload.get("model") if isinstance(payload, dict) else None
    if override == SOL_MAX_SELECTION:
        # The request decides, not the caller's word: an effort the payload does not carry counts as missing.
        reasoning = payload.get("reasoning") if isinstance(payload, dict) else None
        sent = reasoning.get("effort") if isinstance(reasoning, dict) else None
        reasoning_effort = reasoning_effort if sent == reasoning_effort else None
    try:
        decision = evaluate(site, model, task=task, declared_model=declared_model, override=override,
                            reasoning_effort=reasoning_effort, today=today, sources=load_sources(root, pins_path))
    except Exception as exc:  # noqa: BLE001  (WARN logs it; ENFORCE fails closed)
        decision = {"contract": CONTRACT, "site": site, "task": task, "model": model, "verdict": "BLOCK",
                    "reasons": [GUARD_ERROR], "details": [], "error": "%s:%s" % (type(exc).__name__, str(exc)[:200])}
    if not valid:
        decision["reasons"] = list(decision.get("reasons") or []) + [INVALID_GUARD_MODE]
    decision["mode"] = mode
    if mode == "ENFORCE":
        decision["action"] = "BLOCK" if decision["verdict"] == "BLOCK" else "ALLOW"
    else:
        decision["action"] = "WARN" if decision["verdict"] == "BLOCK" else "ALLOW"
    try:
        print("MODEL_ROUTE_GUARD_V1 " + json.dumps(decision, sort_keys=True, default=str), file=stream if stream is not None else sys.stderr)
    except Exception:  # noqa: BLE001  (a closed stderr must not change WARN behaviour)
        pass
    if decision["action"] == "BLOCK":
        raise ModelRouteBlocked(decision)
    return decision
