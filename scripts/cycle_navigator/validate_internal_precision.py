from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

# GitHub Actions invokes this as `python scripts/cycle_navigator/validate_internal_precision.py`.
# That entrypoint otherwise lacks repository root on sys.path. Without it, the
# provenance-only original W46 claim reconstruction cannot import its owner.
# Reviewed W46 same-Monday original/amended snapshots. These code-pinned
# SHA-256 values cannot be rewritten through ordinary mutable source manifests.
# W47+ amendments must use their own owner-reviewed evidence and code.
W46_BEFORE_FORECAST_SHA256 = "990d518786ad841d52c5fe41fe267b4c823c996b468383b3d0d356350ff6243b"
W46_AFTER_FORECAST_SHA256 = "1cee0508f21b7974f3200f60dc65ea51c81c536f7f9c155c89e58fec39ba7f0b"
W46_BEFORE_ARCHIVE_MANIFEST_SHA256 = "76ae647181e16704d3eaee1f2f51072e387601249200c0cadb68d56218d65c54"

_REPO_PACKAGE_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_PACKAGE_ROOT not in sys.path:
    sys.path.insert(0, _REPO_PACKAGE_ROOT)


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


def sha256_path(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()



def authorized_w46_reissue_preserving_original_claims(
    repo: Path, root: Path, internal: dict[str, Any],
    public_freeze_path: Path, machine_path: Path,
) -> bool:
    """Accept only W46's original, immutable internal claims after its approved
    same-Monday public daily-path repair. Never rewrite the historical freeze,
    treat a new issue as its predecessor, or use this for any other week.
    """
    try:
        expected_root = repo / "05_CYCLE_NAVIGATOR/weekly/2026/W46"
        if root.resolve() != expected_root.resolve():
            return False
        base = root / "revisions/2026-11-09-first-unavailable"
        request = read_json(root / "W46_OWNER_REISSUE_REQUEST.json")
        source = read_json(root / "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json")
        archive = read_json(base / "BEFORE_INTEGRITY_MANIFEST.json")
        old_public_path = base / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
        old_machine_path = base / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
        old_public = read_json(old_public_path)
        new_public = read_json(public_freeze_path)
        old_machine = read_json(old_machine_path)
        new_machine = read_json(machine_path)
        amendment = source.get("owner_approved_same_day_revision")
        if not isinstance(amendment, dict):
            return False
        if (
            request.get("contract") != "CN_OWNER_APPROVED_W46_SAME_DAY_REISSUE_v1"
            or request.get("owner_scope") != "2026-W46"
            or request.get("original_machine_issue_number") != 34
            or request.get("original_public_issue_number") != 33
            or request.get("original_daily_product_status") != "INCOMPLETE"
            or request.get("keep_original_revision") is not True
            or request.get("no_backdating") is not True
            or request.get("no_hindsight") is not True
            or request.get("only_before_2026_11_10_utc") is not True
            or amendment.get("contract") != request["contract"]
            or amendment.get("forecast_week") != "2026-W46"
            or amendment.get("machine_issue_number") != 34
            or amendment.get("public_issue_number") != 33
            or amendment.get("no_api_request") is not True
            or amendment.get("no_portfolio_execution") is not True
            or amendment.get("scoring_policy") != "FIRST_KNOWN_AMENDED_ISSUANCE_NO_HINDSIGHT_OR_RESCORING"
            or archive.get("contract") != "CN_W46_BEFORE_ARCHIVE_v1"
            # The archived BEFORE manifest is independently frozen original
            # evidence, unlike the replaceable current source manifest.
            or archive.get("amendment") != amendment
            or internal.get("contract") != "CYCLE_NAVIGATOR_INTERNAL_PRECISION_FREEZE_v2"
            or internal.get("issue_number") != 34
            or internal.get("iso_year") != 2026
            or internal.get("iso_week") != 46
            or internal.get("rules", {}).get("no_hindsight_rewrite") is not True
        ):
            return False
        before = amendment.get("before_forecast_sha256")
        after = amendment.get("after_forecast_sha256")
        if (
            not isinstance(before, str) or len(before) != 64
            or not isinstance(after, str) or len(after) != 64
            or before == after
            or before != W46_BEFORE_FORECAST_SHA256
            or after != W46_AFTER_FORECAST_SHA256
            or sha256_path(base / "BEFORE_INTEGRITY_MANIFEST.json") != W46_BEFORE_ARCHIVE_MANIFEST_SHA256
            or before != request.get("original_forecast_sha256")
            or before != internal.get("source_public_freeze_sha256")
            or before != archive.get("original_revision_sha256")
            or before != archive.get("files", {}).get("CYCLE_NAVIGATOR_FORECAST_FREEZE.json")
            or before != sha256_path(old_public_path)
            or after != sha256_path(public_freeze_path)
            or after != archive.get("amendment", {}).get("after_forecast_sha256")
            or archive.get("files", {}).get("CYCLE_NAVIGATOR_MACHINE_PACKAGE.json") != sha256_path(old_machine_path)
            or internal.get("source_machine_package_sha256_at_materialization") != sha256_path(old_machine_path)
            or amendment.get("before_issued_utc") != "2026-11-09T10:33:42Z"
            or amendment.get("after_issued_utc") != "2026-11-09T10:52:34.925867Z"
        ):
            return False

        # The exact original scientific claims must be unchanged. The amendment
        # issued previously unavailable DAILY points, not a new risk thesis.
        public_claim_fields = (
            "btc_range_low", "btc_range_high", "eth_range_low",
            "eth_range_high", "ethbtc_condition", "breadth_condition",
            "structural_calls", "intraday_map",
        )
        machine_claim_fields = ("base_case_2_3_weeks", "base_case_4_8_weeks")
        if any(old_public.get(k) != new_public.get(k) for k in public_claim_fields):
            return False
        if any(old_machine.get(k) != new_machine.get(k) for k in machine_claim_fields):
            return False
        for asset in ("BTC", "ETH"):
            old_path = (old_public.get("daily_price_path") or {}).get(asset) or {}
            new_path = (new_public.get("daily_price_path") or {}).get(asset) or {}
            if (
                old_path.get("status") != "UNAVAILABLE"
                or old_path.get("points") != []
                or new_path.get("status") != "PUBLISHED"
                or not isinstance(new_path.get("points"), list)
                or len(new_path["points"]) != 7
            ):
                return False
        claims = internal.get("claims")
        if not isinstance(claims, list) or len(claims) != 14:
            return False
        ids = [c.get("claim_id") for c in claims if isinstance(c, dict)]
        if len(ids) != 14 or len(set(ids)) != 14:
            return False
        if any(
            not c["claim_id"].startswith("CN34-Y2026-W46-")
            or c.get("source_public_freeze_sha256") != before
            or c.get("source_machine_package_sha256_at_materialization") != sha256_path(old_machine_path)
            for c in claims
        ):
            return False
        # Stronger than a same-hash assertion: reconstruct the complete first
        # internal issuance from its separately archived exact original inputs.
        # This catches altered claim texts, reordered/missing claims, changed
        # maturity and alias mappings, not just changed claimed SHA fields.
        from scripts.cycle_navigator.build_internal_precision import build_current_freeze
        original_rebuilt = build_current_freeze(
            old_machine, old_public, 34, 2026, 46,
            before, sha256_path(old_machine_path),
        )
        if internal != original_rebuilt:
            return False
        return True
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False



def nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value.strip().upper() != "UNAVAILABLE"


def expected_parameter_ids(freeze: dict[str, Any]) -> list[str]:
    result: list[str] = []
    if freeze.get("btc_range_low") is not None and freeze.get("btc_range_high") is not None:
        result.append("btc_range")
    if freeze.get("eth_range_low") is not None and freeze.get("eth_range_high") is not None:
        result.append("eth_range")
    if nonempty(freeze.get("ethbtc_condition")):
        result.append("ethbtc_condition")
    if nonempty(freeze.get("breadth_condition")):
        result.append("breadth_condition")
    for i, call in enumerate(freeze.get("structural_calls") or [], start=1):
        if nonempty(call):
            result.append(f"structural_call_{i}")
    intraday = freeze.get("intraday_map")
    if isinstance(intraday, dict):
        for bucket in ("day_1_2", "day_3_4", "day_5_7"):
            if nonempty(intraday.get(bucket)):
                result.append(f"intraday_{bucket}")
    return result


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


# The original W38 delivery pointer predates completed_source_year. Preserve
# precisely that historical input, not a missing-year fallback for newer weeks.
W38_LEGACY_POINTER_SHA256 = "cca9d318a6bb710f6094ea24b941fa29d14c2c2d599fc392eceda2f1d01bc985"


def completed_pointer_identity(ptr: dict[str, Any], *, pointer_raw: bytes | None = None) -> tuple[int, int]:
    target = date.fromisocalendar(int(ptr["iso_year"]), int(ptr["iso_week"]), 1)
    prior = (target - timedelta(weeks=1)).isocalendar()
    completed = (prior.year, prior.week)
    raw = (json.dumps(ptr, sort_keys=True, separators=(",", ":")) + "\n").encode()
    legacy = (completed == (2026, 37) and "completed_source_year" not in ptr
              and pointer_raw == raw
              and hashlib.sha256(pointer_raw).hexdigest() == W38_LEGACY_POINTER_SHA256)
    if int(ptr["completed_source_week"]) != prior.week or (
            not legacy and ptr.get("completed_source_year") != prior.year):
        raise SystemExit("INTERNAL_PRECISION_WEEK_IDENTITY_MISMATCH")
    return completed


def completed_source_identity(ptr: dict[str, Any], score: dict[str, Any], *, pointer_raw: bytes | None = None) -> tuple[int, int]:
    completed = completed_pointer_identity(ptr, pointer_raw=pointer_raw)
    if (score.get("completed_iso_year"), score.get("completed_iso_week")) != completed:
        raise SystemExit("INTERNAL_PRECISION_SCORE_WEEK_IDENTITY_MISMATCH")
    return completed


MISSED_W53 = "NO_ISSUED_FORECAST_2026_W53"


def verified_w53_gap(repo: Path, root: Path, ptr: dict[str, Any]) -> bool:
    """Only W52 #40 followed directly by W01 #41. Missing files alone prove nothing."""
    base = repo / "05_CYCLE_NAVIGATOR"
    missing = base / "weekly/2026/W53"
    if (root != base / "weekly/2027/W01" or missing.exists() or missing.is_symlink()
            or (ptr.get("iso_year"), ptr.get("iso_week"), ptr.get("issue_number"),
                ptr.get("completed_source_year"), ptr.get("completed_source_week")) != (2027, 1, 41, 2026, 53)):
        return False
    try:
        old = base / "weekly/2026/W52/CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
        mp = root / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
        fp = root / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
        sp = root / "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json"
        cp = base / "self_calibration/2026/W53.json"
        m, s, c = read_json(mp), read_json(sp), read_json(cp)
        ref = s["weekly_self_calibration"]
        p = read_json(root / "CYCLE_NAVIGATOR_SCORECARD.json")
        e = m["evaluation"]
        rows = e["parameter_scores"]
        return (
            sha256_path(old) == "73dbf8ca7e670ad6e20d0c742aa4a07c4fa16f27df124475241583514ded5075"
            and ptr["contract"] == "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1"
            and m["contract"] == "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1"
            and s["contract"] == "CYCLE_NAVIGATOR_SOURCE_MANIFEST_v1"
            and ptr["machine_package_sha256"] == sha256_path(mp)
            and (ptr["public_issue_number"], m["public_issue_number"]) == (40, 40)
            and ptr["forecast_freeze_sha256"] == sha256_path(fp)
            and m["forecast_freeze"] == read_json(fp)
            and m["forecast_freeze"]["daily_price_path"]["forecast_week"] == "2027-W01"
            and (m["issue_number"], m["previous_issue_number"]) == (41, 40)
            and m["source_manifest_sha256"] == sha256_path(sp)
            and (s["target_iso_year"], s["target_iso_week"], s["completed_iso_year"],
                 s["completed_iso_week"], s["previous_issue_number"]) == (2027, 1, 2026, 53, 40)
            and ref["path"] == cp.relative_to(repo).as_posix() and ref["sha256"] == sha256_path(cp)
            and ref["contract"] == c["contract"] == "CN_WEEKLY_SELF_CALIBRATION_v1"
            and ref["status"] == c["status"] == "UNAVAILABLE"
            and c["scored_week"] == "2026-W53" and c["reason"] == "PRIOR_FREEZE_WEEK_MISMATCH"
            and p == {**e, "contract": "CYCLE_NAVIGATOR_SCORECARD_v1", "issue_scored": None,
                      "completed_iso_year": 2026, "completed_iso_week": 53}
            and e["score_status"] == "UNAVAILABLE"
            and type(e["parameter_coverage_pct"]) in (int, float) and e["parameter_coverage_pct"] == 0
            and all(e[key] is None for key in ("public_continuity_score", "price_range_score",
                                               "structural_score", "decision_utility_score"))
            and [r["parameter_id"] for r in rows] == expected_parameter_ids(read_json(old))
            and all(r["status"] == "NOT_EVALUABLE" and r["score"] is None for r in rows)
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def parameter_rows_for_week(params: list[dict[str, Any]], year: int, week: int, issue: int) -> list[dict[str, Any]]:
    return [r for r in params if int(r.get("completed_iso_year", -1)) == year
            and int(r.get("completed_iso_week", -1)) == week
            and int(r.get("issue_scored", -1)) == issue]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", type=Path, default=Path("."))
    args = ap.parse_args()
    repo = args.repo_root.resolve()
    pointer_raw = (repo / "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json").read_bytes()
    ptr = json.loads(pointer_raw)
    root = repo / ptr["week_dir"]
    required = [
        "CYCLE_NAVIGATOR_INTERNAL_PRECISION_FREEZE.json",
        "CYCLE_NAVIGATOR_INTERNAL_PRECISION_SCORECARD.json",
        "CYCLE_NAVIGATOR_INTERNAL_PRECISION_BOX.md",
        "CYCLE_NAVIGATOR_INTERNAL.md",
    ]
    missing = [name for name in required if not (root / name).exists()]
    if missing:
        raise SystemExit("INTERNAL_PRECISION_MISSING_ARTIFACTS:" + ",".join(missing))

    score = read_json(root / "CYCLE_NAVIGATOR_INTERNAL_PRECISION_SCORECARD.json")
    current = read_json(root / "CYCLE_NAVIGATOR_INTERNAL_PRECISION_FREEZE.json")
    public = read_json(root / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json")
    if current.get("source_public_freeze_sha256") != sha256_path(root / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"):
        if not authorized_w46_reissue_preserving_original_claims(
            repo, root, current,
            root / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json",
            root / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json",
        ):
            raise SystemExit("INTERNAL_PRECISION_CURRENT_FREEZE_HASH_MISMATCH")
        # Historical CN34 internal claims are the first-issued science record.
        # Do not silently rebind their source hash to the revised public path.
        print("INTERNAL_PRECISION_W46_REISSUE_ORIGINAL_CLAIMS_RETAINED")
    ids = [c.get("claim_id") for c in current.get("claims", [])]
    if not ids or len(ids) != len(set(ids)) or any(not x for x in ids):
        raise SystemExit("INTERNAL_PRECISION_CURRENT_CLAIM_IDS_INVALID")
    current_param_ids = {c.get("source_parameter_id") for c in current.get("claims", [])}
    missing_current = [p for p in expected_parameter_ids(public) if p not in current_param_ids]
    if missing_current:
        raise SystemExit("INTERNAL_PRECISION_CURRENT_FREEZE_COVERAGE_MISSING:" + ",".join(missing_current))

    completed_year, completed_week = completed_source_identity(ptr, score, pointer_raw=pointer_raw)
    prior = repo / "05_CYCLE_NAVIGATOR/weekly" / str(completed_year) / f"W{completed_week:02d}" / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
    gap = not prior.exists()
    if gap:
        if not verified_w53_gap(repo, root, ptr):
            raise SystemExit("INTERNAL_PRECISION_PRIOR_FREEZE_MISSING")
        required_gap = {
            "score_status": "UNAVAILABLE", "parameter_score_source": MISSED_W53,
            "issue_scored": None, "public_weekly_structural_score": None,
            "source_prior_public_freeze_sha256": None, "parameter_scores": [], "family_scores": {},
            "mature_coverage_pct": None, "scored_coverage_pct": None, "newly_matured_long_horizon_scores": [],
            "mature_parameter_count": 0, "accounted_parameter_count": 0,
            "scored_parameter_count": 0, "not_evaluable_parameter_count": 0,
            "source_public_scorecard_sha256": sha256_path(root / "CYCLE_NAVIGATOR_SCORECARD.json"),
            "current_frozen_claim_count": len(ids),
        }
        if (any(k not in score or score[k] != v for k, v in required_gap.items())
                or current.get("source_machine_package_sha256_at_materialization") != ptr["machine_package_sha256"]
                or (current.get("iso_year"), current.get("iso_week"), current.get("issue_number")) != (2027, 1, 41)):
            raise SystemExit("INTERNAL_PRECISION_W53_INVALID_UNAVAILABLE")
    expected = [] if gap else expected_parameter_ids(read_json(prior))
    rows = score.get("parameter_scores") or []
    got = [r.get("parameter_id") for r in rows]
    if got != expected:
        raise SystemExit(f"INTERNAL_PRECISION_SCORE_COVERAGE_ORDER_MISMATCH:{got}!={expected}")
    if int(score.get("mature_parameter_count", -1)) != len(expected) or int(score.get("accounted_parameter_count", -1)) != len(expected):
        raise SystemExit("INTERNAL_PRECISION_MATURE_COUNT_MISMATCH")
    if not gap and float(score.get("mature_coverage_pct", -1)) != 100.0:
        raise SystemExit("INTERNAL_PRECISION_COVERAGE_NOT_100")
    for row in rows:
        if row.get("status") not in {"SUPPORTED", "MIXED", "CONTRADICTED", "NOT_EVALUABLE"}:
            raise SystemExit("INTERNAL_PRECISION_BAD_STATUS")
        expected_score = {"SUPPORTED": 100.0, "MIXED": 50.0, "CONTRADICTED": 0.0, "NOT_EVALUABLE": None}[row["status"]]
        if expected_score is None:
            if row.get("score") is not None:
                raise SystemExit("INTERNAL_PRECISION_NULL_SCORE_REQUIRED")
        elif float(row.get("score")) != expected_score:
            raise SystemExit("INTERNAL_PRECISION_SCORE_STATUS_MISMATCH")
    if any("alias" in key for key in (score.get("family_scores") or {})):
        raise SystemExit("INTERNAL_PRECISION_ALIAS_LEAKED_TO_FAMILY_HEADLINE")

    box = (root / "CYCLE_NAVIGATOR_INTERNAL_PRECISION_BOX.md").read_text().splitlines()
    if len(box) > 9:
        raise SystemExit("INTERNAL_PRECISION_BOX_TOO_LONG")
    for token in ("Weekly structural", "Regime", "ETH/BTC", "Breadth", "Rotation", "Altseason", "D1–2", "D3–4", "D5–7", "Self-critique"):
        if not any(token in line for line in box):
            raise SystemExit("INTERNAL_PRECISION_BOX_TOKEN_MISSING:" + token)

    summary_path = repo / "05_CYCLE_NAVIGATOR/track_record/CN_INTERNAL_PRECISION_LEDGER.jsonl"
    param_path = repo / "05_CYCLE_NAVIGATOR/track_record/CN_INTERNAL_PARAMETER_LEDGER.jsonl"
    if not summary_path.exists() or not param_path.exists():
        raise SystemExit("INTERNAL_PRECISION_LEDGER_MISSING")
    summary = read_jsonl(summary_path)
    params = read_jsonl(param_path)
    score_keys = [r.get("score_key") for r in summary]
    claim_keys = [r.get("claim_id") for r in params]
    if len(score_keys) != len(set(score_keys)):
        raise SystemExit("INTERNAL_PRECISION_SUMMARY_LEDGER_DUPLICATE")
    if len(claim_keys) != len(set(claim_keys)):
        raise SystemExit("INTERNAL_PRECISION_PARAMETER_LEDGER_DUPLICATE")
    if gap:
        for record in summary + params:
            if ((record.get("completed_iso_year"), record.get("completed_iso_week")) == (2026, 53)
                    and record.get("source") != "MATURED_LONG_HORIZON_INTERNAL_SCORER"):
                raise SystemExit("INTERNAL_PRECISION_W53_LEDGER_CONFLICT")
        print(json.dumps({"status": "UNAVAILABLE", "reason": MISSED_W53, "current_claims": len(ids)}))
        return
    current_score_key = f"Y{score['completed_iso_year']}-W{int(score['completed_iso_week']):02d}-CN{score['issue_scored']}"
    if current_score_key not in score_keys:
        raise SystemExit("INTERNAL_PRECISION_SUMMARY_ROW_MISSING")
    prior_sha = sha256_path(prior)
    current_param_rows = parameter_rows_for_week(params, completed_year, completed_week, int(score["issue_scored"]))
    if len(current_param_rows) != len(expected):
        raise SystemExit("INTERNAL_PRECISION_PARAMETER_LEDGER_WEEK_COVERAGE_MISMATCH")
    if any(r.get("source_prior_public_freeze_sha256") != prior_sha for r in current_param_rows):
        raise SystemExit("INTERNAL_PRECISION_PARAMETER_SOURCE_HASH_MISMATCH")

    print(json.dumps({
        "status": "PASS",
        "week_dir": ptr["week_dir"],
        "issue": ptr["issue_number"],
        "mature_parameter_count": len(expected),
        "parameter_ledger_rows": len(params),
        "summary_ledger_rows": len(summary),
        "box_lines": len(box),
    }, sort_keys=True))


if __name__ == "__main__":
    main()
