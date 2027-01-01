"""No-network publication prechecks against a synthetic settled source week."""
import json
from pathlib import Path

import tempfile
import unittest

from scripts.cycle_navigator.publication_slot import CN_POINTER, MM_POINTER, canonical, digest, source_week, verify

SLOT = "2026-11-30T01:40:00Z"


def write(root, path, value):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(canonical(value))
    return digest(target.read_bytes())


def make_repo(root, *, rollover=False, proof=None):
    wk = {"iso_year": 2026, "iso_week": 53 if rollover else 48}
    label = "2026/W53" if rollover else "2026/W48"
    start = "2026-12-28T00:00:00Z" if rollover else "2026-11-23T00:00:00Z"
    common = {**wk, "final": True, "close_mode": "FINAL_COMPLETED_ISO_WEEK", "completeness": "COMPLETE"}
    syms = ["BTCUSDT", "ETHBTC", "ETHUSDT"]
    end = "2027-01-04T00:00:00Z" if rollover else "2026-11-30T00:00:00Z"
    folder = f"03_DAILY_CAPTURE_LOGS/weekly_close/{label}"
    close_path = folder + "/WEEKLY_MARKET_CLOSE_PACKAGE.json"
    close = write(root, close_path, {**common, "contract": "WEEKLY_MARKET_CLOSE_PACKAGE_v3", "window_start_utc": start, "window_end_utc": end, "generated_at_utc": end, "symbols": {s: {"hour_count": 168, "expected_hour_count": 168, "completeness": "PASS"} for s in syms}})
    write(root, folder + "/WEEKLY_MARKET_CLOSE_RECEIPT.json", {**common, "contract": "WEEKLY_MARKET_CLOSE_RECEIPT_v3", "generated_at_utc": end, "sha256": close, "status": "PASS", "symbols": syms})
    final_path = "03_DAILY_CAPTURE_LOGS/weekly_close/LATEST_WEEKLY_MARKET_CLOSE.json"
    ptr = write(root, final_path, {**common, "contract": "WEEKLY_MARKET_CLOSE_POINTER_v3", "sha256": close, "status": "PASS", "path": f"weekly_close/{label}/WEEKLY_MARKET_CLOSE_PACKAGE.json", "window_end_utc": end})
    frozen_dir = f"research/master_monday_preflight/frozen/{label}"
    freeze = {**wk, "contract": "WEEKLY_ORCHESTRATION_FREEZE_v5", "freeze_sha256": None, "final_week_close": {"package_path": close_path, "package_sha256": close, "pointer_path": final_path, "pointer_sha256": ptr}}
    if proof is not None:
        freeze["weekly_capture_bridge"] = {"source_readback": proof}
    ident = digest(canonical(freeze))
    write(root, frozen_dir + "/WEEKLY_EVIDENCE_FREEZE.json", {**freeze, "freeze_sha256": ident})
    write(root, "research/master_monday_preflight/LATEST_MASTER_MONDAY_FREEZE_POINTER.json", {**wk, "contract": "MASTER_MONDAY_FREEZE_POINTER_v2", "week_dir": frozen_dir, "freeze_sha256": ident})
    directory = f"research/api_agent/outputs/weekly/{label}/"
    machine, report = directory + "MASTER_MONDAY_MACHINE_PACKAGE.json", directory + "MASTER_MONDAY_REPORT.md"
    package = {**wk, "freeze_sha256": ident, "scorecard": {"status": "UNAVAILABLE_API_CONTRACT"}, "c5": {"status": "UNAVAILABLE"}}
    package_hash = digest(canonical(package))
    write(root, machine, {**package, "package_sha256": package_hash})
    (root / report).write_text("test fixture")
    write(root, MM_POINTER, {**wk, "contract": "MASTER_MONDAY_DELIVERY_POINTER_v1", "machine_package_path": machine, "report_path": report, "machine_package_sha256": package_hash, "freeze_sha256": ident})
    return root


class PublicationSlotTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.repo = make_repo(Path(work.name))

    def test_valid_slot_without_optional_sections(self):
        repo = self.repo
        verify(repo, MM_POINTER, SLOT)


    def test_rejects_unbound_pointer(self):
        repo = self.repo
        original = json.loads((repo / MM_POINTER).read_bytes())
        for changes in [{"iso_week": 47}, {"iso_week": 49}, {"iso_year": 2025}, {"contract": None}, {"freeze_sha256": "bad"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                write(repo, MM_POINTER, {**original, **changes})
                verify(repo, MM_POINTER, SLOT)


    def test_missing_pointer(self):
        repo = self.repo
        (repo / MM_POINTER).unlink()
        with self.assertRaises(FileNotFoundError):
            verify(repo, MM_POINTER, SLOT)


    def test_rollover(self):
        assert source_week("2027-01-04T01:40:00Z")[1] == (2026, 53)
        assert source_week("2025-12-29T01:40:00Z")[1] == (2025, 52)


    def test_duplicate_and_partial_recovery(self):
        repo = self.repo
        directory = "05_CYCLE_NAVIGATOR/weekly/2026/W49"
        frozen = directory + "/CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
        identity = write(repo, frozen, {"test_fixture": True})
        machine = write(repo, directory + "/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json", {"test_fixture": True})
        write(repo, CN_POINTER, {"iso_year": 2026, "iso_week": 49, "completed_source_year": 2026, "completed_source_week": 48, "week_dir": directory, "forecast_freeze_sha256": identity, "machine_package_sha256": machine, "master_monday_pointer_sha256": digest((repo / MM_POINTER).read_bytes())})
        # Missing strategic anchor can be recovered downstream from this exact freeze.
        for _ in range(2):
            verify(repo, MM_POINTER, SLOT)
        assert digest((repo / frozen).read_bytes()) == identity
        write(repo, frozen, {"changed": True})
        with self.assertRaisesRegex(ValueError, "EXISTING_FREEZE"):
            verify(repo, MM_POINTER, SLOT)


class MasterMondayRolloverTests(unittest.TestCase):
    slot = "2027-01-04T01:40:00Z"

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        rows = []
        for name in ("LATEST_WEEKLY_CALIBRATION.json", "2026/W53.json", "2026/W53/WEEKLY_SEQUENCE_FACTS.json",
                     "2026/W53/WEEKLY_HOURLY_ENRICHED.csv"):
            path = "03_DAILY_CAPTURE_LOGS/weekly/" + name
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"timestamp_utc,btc_close,eth_close\n" if name.endswith(".csv")
                             else canonical({"iso_year": 2026, "iso_week": 53, "file": name}))
            rows.append({"path": path, "sha256": digest(file.read_bytes())})
        self.proof = {"contract": "MASTER_MONDAY_RAW_READBACK_v1", "iso_year": 2026, "iso_week": 53,
                      "artifacts": rows}
        write(self.root, CN_POINTER, {"iso_year": 2026, "iso_week": 52, "completed_source_year": 2026,
                                     "completed_source_week": 51, "master_monday_pointer_sha256": "earlier"})

    def test_w01_uses_frozen_w53_and_refuses_a_second_generation(self):
        make_repo(self.root, rollover=True, proof=self.proof)
        for row in self.proof["artifacts"]:
            with self.subTest(file=row["path"]):
                verify(self.root, MM_POINTER, self.slot)
                path = self.root / row["path"]
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "RAW_SOURCE_CHANGED"):
                    verify(self.root, MM_POINTER, self.slot)
                path.write_bytes(original)
        verify(self.root, MM_POINTER, self.slot)

    def test_no_incomplete_or_wrong_generation_even_when_refrozen(self):
        rows = self.proof["artifacts"]
        for name, proof in (("absent", None), ("wrong_week", {**self.proof, "iso_week": 52}),
                            ("missing", {**self.proof, "artifacts": rows[:-1]}),
                            ("duplicated", {**self.proof, "artifacts": [rows[1], *rows[1:]]})):
            with self.subTest(reason=name):
                make_repo(self.root, rollover=True, proof=proof)
                with self.assertRaisesRegex(ValueError, "CN_PUBLICATION_SLOT_RAW_"):
                    verify(self.root, MM_POINTER, self.slot)
