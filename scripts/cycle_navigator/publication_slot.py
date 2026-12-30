"""Verify the immutable Monday run slot and its FINAL/MM lineage before publication."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.daily_capture.build_weekly_market_close_package import verify_existing_final

MM_POINTER = Path("research/api_agent/outputs/weekly/LATEST_MASTER_MONDAY_DELIVERY_POINTER.json")
CN_POINTER = Path("05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json")


def read(path):
    return json.loads(path.read_bytes())


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def require(condition, reason):
    if not condition:
        raise ValueError("CN_PUBLICATION_SLOT_" + reason)


def source_week(created_at):
    slot = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    require(slot.tzinfo is not None, "TIMEZONE_MISSING")
    monday = slot.astimezone(ZoneInfo("Europe/Copenhagen")).date()
    require(monday.weekday() == 0, "MONDAY_UNBOUND")
    return slot.astimezone(timezone.utc), (monday - timedelta(days=7)).isocalendar()[:2]


def verify(repo, pointer_path, created_at):
    slot, week = source_week(created_at)
    year, number = week
    label = f"{year}/W{number:02d}"
    mm = read(repo / pointer_path)
    require(mm.get("contract") == "MASTER_MONDAY_DELIVERY_POINTER_v1", "MM_CONTRACT")
    require((mm.get("iso_year"), mm.get("iso_week")) == week, "MM_WRONG_WEEK")
    final = verify_existing_final(slot, repo / "03_DAILY_CAPTURE_LOGS/weekly_close")
    require((final["iso_year"], final["iso_week"]) == week, "FINAL_WRONG_WEEK")
    preflight = Path("research/master_monday_preflight")
    fp = read(repo / preflight / "LATEST_MASTER_MONDAY_FREEZE_POINTER.json")
    folder = preflight / "frozen" / label
    require(fp.get("contract") == "MASTER_MONDAY_FREEZE_POINTER_v2" and fp.get("week_dir") == str(folder), "FREEZE_POINTER")
    freeze = read(repo / folder / "WEEKLY_EVIDENCE_FREEZE.json")
    frozen_id = freeze.get("freeze_sha256")
    require((freeze.get("iso_year"), freeze.get("iso_week")) == week and (fp.get("iso_year"), fp.get("iso_week")) == week, "FREEZE_WEEK")
    require(frozen_id == digest(canonical({**freeze, "freeze_sha256": None})) == mm.get("freeze_sha256") == fp.get("freeze_sha256"), "FREEZE_HASH")
    bound = freeze["final_week_close"]
    require(bound.get("package_sha256") == final["sha256"] and repo / bound["package_path"] == Path(final["source_path"]), "FINAL_BINDING")
    final_pointer = Path("03_DAILY_CAPTURE_LOGS/weekly_close/LATEST_WEEKLY_MARKET_CLOSE.json")
    require(bound.get("pointer_path") == str(final_pointer) and bound.get("pointer_sha256") == digest((repo / final_pointer).read_bytes()), "FINAL_POINTER")
    directory = Path("research/api_agent/outputs/weekly") / label
    machine = directory / "MASTER_MONDAY_MACHINE_PACKAGE.json"
    report = directory / "MASTER_MONDAY_REPORT.md"
    require(mm.get("machine_package_path") == str(machine) and mm.get("report_path") == str(report) and (repo / report).is_file(), "MM_PATH")
    package = read(repo / machine)
    identity = package.pop("package_sha256", None)
    require(identity == digest(canonical(package)) == mm.get("machine_package_sha256"), "MM_HASH")
    require(package.get("freeze_sha256") == frozen_id and (package.get("iso_year"), package.get("iso_week")) == week, "MM_BINDING")
    prior_path = repo / CN_POINTER
    target = slot.astimezone(ZoneInfo("Europe/Copenhagen")).date().isocalendar()[:2]
    if prior_path.exists():
        prior = read(prior_path)
        prior_target = (prior["iso_year"], prior["iso_week"])
        require(prior_target <= target, "NEWER_FORECAST_EXISTS")
        same_source = (prior.get("completed_source_year"), prior.get("completed_source_week")) == week
        require(same_source == (prior_target == target), "EXISTING_WEEK")
        if prior_target != target:
            require(prior.get("master_monday_pointer_sha256") != digest((repo / pointer_path).read_bytes()), "EXISTING_MM_BINDING")
        if prior_target == target:
            expected = Path("05_CYCLE_NAVIGATOR/weekly") / f"{target[0]}/W{target[1]:02d}"
            require(prior.get("week_dir") == str(expected) and (prior.get("completed_source_year"), prior.get("completed_source_week")) == week, "EXISTING_WEEK")
            require(prior.get("master_monday_pointer_sha256") == digest((repo / pointer_path).read_bytes()), "EXISTING_MM_BINDING")
            require(prior.get("forecast_freeze_sha256") == digest((repo / expected / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json").read_bytes()), "EXISTING_FREEZE")
            require(prior.get("machine_package_sha256") == digest((repo / expected / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json").read_bytes()), "EXISTING_MACHINE")


def verify_late_scheduled_noop(repo, pointer_path, created_at, *, event_name, run_attempt):
    """Recognize a late scheduled duplicate, never grant an issuance slot.

    The run's intended Monday is unbound. Only the already committed current
    local week may be read back. Use its recorded issuance clock solely to
    reverify existing lineage; never substitute it into a publisher's clock.
    Caller must skip every producer/dispatch step and run read-only validation.
    """
    if event_name != "schedule" or run_attempt != "1":
        return False
    slot = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    require(slot.tzinfo is not None, "TIMEZONE_MISSING")
    local = slot.astimezone(ZoneInfo("Europe/Copenhagen"))
    if local.weekday() == 0:
        return False
    target = local.date().isocalendar()[:2]
    year, number = target
    directory = Path("05_CYCLE_NAVIGATOR/weekly") / f"{year}/W{number:02d}"
    prior = read(repo / CN_POINTER)
    require(prior.get("contract") == "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1", "LATE_CN_CONTRACT")
    require((prior.get("iso_year"), prior.get("iso_week")) == target and prior.get("week_dir") == str(directory), "LATE_CN_WEEK")
    require(prior.get("status") in {"READY", "DEGRADED"}, "LATE_CN_STATUS")
    require((repo / CN_POINTER).read_bytes() == (repo / directory / "CYCLE_NAVIGATOR_DELIVERY_POINTER.json").read_bytes(), "LATE_CN_POINTER")
    machine_path = directory / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
    machine_raw = (repo / machine_path).read_bytes()
    machine_hash = digest(machine_raw)
    require(prior.get("machine_package_sha256") == machine_hash, "LATE_CN_MACHINE")
    machine = json.loads(machine_raw)
    require(machine.get("contract") == "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1", "LATE_MACHINE_CONTRACT")
    require(machine.get("status") == prior.get("status") and machine.get("status_reason_codes") == prior.get("status_reason_codes"), "LATE_MACHINE_STATUS")
    require((machine.get("issue_number"), machine.get("public_issue_number")) == (prior.get("issue_number"), prior.get("public_issue_number")), "LATE_MACHINE_ISSUE")
    receipt = machine.get("consumer_receipt") or {}
    require(receipt.get("contract") == "CONSUMER_RECEIPT_v1"
            and receipt.get("consumer") == "CYCLE_NAVIGATOR"
            and receipt.get("consumption_state") == prior.get("consumer_receipt_state") == "VERIFIED"
            and receipt.get("status") == prior.get("consumer_receipt_status") == "PASS"
            and receipt.get("manifest_freshness_status") == "PASS", "LATE_CONSUMER")
    # The original receipt must still bind every required consumed MM file;
    # a VERIFIED flag alone cannot certify later-mutated report/scorecard bytes.
    source_year, source_number = (local.date() - timedelta(days=7)).isocalendar()[:2]
    mm_directory = Path("research/api_agent/outputs/weekly") / f"{source_year}/W{source_number:02d}"
    expected_paths = {
        "MASTER_MONDAY_DELIVERY_POINTER": MM_POINTER,
        "MASTER_MONDAY_MACHINE_PACKAGE": mm_directory / "MASTER_MONDAY_MACHINE_PACKAGE.json",
        "MASTER_MONDAY_REPORT": mm_directory / "MASTER_MONDAY_REPORT.md",
        "MASTER_MONDAY_CALIBRATION_SCORECARD": mm_directory / "MASTER_MONDAY_CALIBRATION_SCORECARD.json",
        "MASTER_MONDAY_OPERATIONAL_TRANSLATION": mm_directory / "MASTER_MONDAY_OPERATIONAL_TRANSLATION.json",
    }
    verified = receipt.get("verified_evidence")
    require(isinstance(verified, dict) and set(verified) == set(expected_paths), "LATE_CONSUMER_EVIDENCE")
    for key, path in expected_paths.items():
        entry = verified[key]
        require(isinstance(entry, dict) and entry.get("path") == str(path)
                and (repo / path).is_file() and entry.get("sha256") == digest((repo / path).read_bytes()), "LATE_CONSUMER_EVIDENCE")
    require(machine.get("source_manifest_sha256") == digest((repo / directory / "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json").read_bytes()), "LATE_SOURCE_MANIFEST")
    generated = machine.get("generated_unix")
    require(type(generated) is int, "LATE_ISSUANCE_CLOCK")
    issued = datetime.fromtimestamp(generated, timezone.utc)
    require(issued <= slot and issued.astimezone(ZoneInfo("Europe/Copenhagen")).date().isocalendar()[:2] == target, "LATE_ISSUANCE_CLOCK")
    # Strict original Monday, FINAL, MM, freeze and machine verification.
    verify(repo, pointer_path, issued.isoformat())
    strategic = Path("04_MARKET_LEARNING/handlekompas/strategic")
    sp = read(repo / strategic / "LATEST_STRATEGIC_COMPASS.json")
    require(sp.get("contract") == "STRATEGIC_COMPASS_LATEST_POINTER_v1" and sp.get("source_binding_status") == "VERIFIED", "LATE_STRATEGIC_POINTER")
    anchor_path = Path(sp["anchor_path"])
    require(not anchor_path.is_absolute() and ".." not in anchor_path.parts and anchor_path.is_relative_to(strategic / "anchors"), "LATE_STRATEGIC_PATH")
    anchor = read(repo / anchor_path)
    require(anchor.get("contract") == "STRATEGIC_COMPASS_ANCHOR_v1" and anchor.get("source_binding_status") == "VERIFIED" and anchor.get("anchor_id") == sp.get("anchor_id"), "LATE_STRATEGIC_ANCHOR")
    # Same canonical encoding as strategic_compass.digest, not the CN encoding.
    payload = {k: v for k, v in anchor.items() if k != "anchor_sha256"}
    seal = digest((json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode())
    require(anchor.get("anchor_sha256") == sp.get("anchor_sha256") == seal, "LATE_STRATEGIC_HASH")
    bound = (anchor.get("source_bindings") or {}).get("cycle_navigator") or {}
    require(bound.get("sha256") == bound.get("expected_package_sha256") == sp.get("cn_expected_package_sha256") == machine_hash and bound.get("path") == str(machine_path) and (bound.get("iso_year"), bound.get("iso_week")) == target and (bound.get("issue_number"), bound.get("public_issue_number")) == (prior.get("issue_number"), prior.get("public_issue_number")), "LATE_STRATEGIC_BINDING")
    return True
