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


def verify_frozen_raw(repo, freeze, week):
    """Use only the four files that the preceding Master Monday actually froze."""
    year, number = week
    label = f"{year:04d}/W{number:02d}"
    prefix = "03_DAILY_CAPTURE_LOGS/weekly/"
    files = ("LATEST_WEEKLY_CALIBRATION.json", label + ".json",
             label + "/WEEKLY_SEQUENCE_FACTS.json", label + "/WEEKLY_HOURLY_ENRICHED.csv")
    bridge = freeze.get("weekly_capture_bridge")
    proof = bridge.get("source_readback") if isinstance(bridge, dict) else None
    require(isinstance(proof, dict) and proof.get("contract") == "MASTER_MONDAY_RAW_READBACK_v1"
            and (proof.get("iso_year"), proof.get("iso_week")) == week, "RAW_BINDING")
    rows = proof.get("artifacts")
    require(isinstance(rows, list) and len(rows) == len(files), "RAW_FILES")
    for row, name in zip(rows, files):
        path = repo / (prefix + name)
        require(isinstance(row, dict) and row.get("path") == prefix + name
                and path.is_file() and not path.is_symlink() and path.resolve() == repo.resolve() / (prefix + name)
                and digest(path.read_bytes()) == row.get("sha256"), "RAW_SOURCE_CHANGED")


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
    # Earlier historical freezes predate source_readback and remain replayable.
    if week >= (2026, 53):
        verify_frozen_raw(repo, freeze, week)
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
