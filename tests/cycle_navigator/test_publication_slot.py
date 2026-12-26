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


def make_repo(root):
    wk = {"iso_year": 2026, "iso_week": 48}
    common = {**wk, "final": True, "close_mode": "FINAL_COMPLETED_ISO_WEEK", "completeness": "COMPLETE"}
    syms = ["BTCUSDT", "ETHBTC", "ETHUSDT"]
    end = "2026-11-30T00:00:00Z"
    folder = "03_DAILY_CAPTURE_LOGS/weekly_close/2026/W48"
    close_path = folder + "/WEEKLY_MARKET_CLOSE_PACKAGE.json"
    close = write(root, close_path, {**common, "contract": "WEEKLY_MARKET_CLOSE_PACKAGE_v3", "window_start_utc": "2026-11-23T00:00:00Z", "window_end_utc": end, "generated_at_utc": end, "symbols": {s: {"hour_count": 168, "expected_hour_count": 168, "completeness": "PASS"} for s in syms}})
    write(root, folder + "/WEEKLY_MARKET_CLOSE_RECEIPT.json", {**common, "contract": "WEEKLY_MARKET_CLOSE_RECEIPT_v3", "generated_at_utc": end, "sha256": close, "status": "PASS", "symbols": syms})
    final_path = "03_DAILY_CAPTURE_LOGS/weekly_close/LATEST_WEEKLY_MARKET_CLOSE.json"
    ptr = write(root, final_path, {**common, "contract": "WEEKLY_MARKET_CLOSE_POINTER_v3", "sha256": close, "status": "PASS", "path": "weekly_close/2026/W48/WEEKLY_MARKET_CLOSE_PACKAGE.json", "window_end_utc": end})
    frozen_dir = "research/master_monday_preflight/frozen/2026/W48"
    freeze = {**wk, "contract": "WEEKLY_ORCHESTRATION_FREEZE_v5", "freeze_sha256": None, "final_week_close": {"package_path": close_path, "package_sha256": close, "pointer_path": final_path, "pointer_sha256": ptr}}
    ident = digest(canonical(freeze))
    write(root, frozen_dir + "/WEEKLY_EVIDENCE_FREEZE.json", {**freeze, "freeze_sha256": ident})
    write(root, "research/master_monday_preflight/LATEST_MASTER_MONDAY_FREEZE_POINTER.json", {**wk, "contract": "MASTER_MONDAY_FREEZE_POINTER_v2", "week_dir": frozen_dir, "freeze_sha256": ident})
    directory = "research/api_agent/outputs/weekly/2026/W48/"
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


class LateScheduleNoopTests(unittest.TestCase):
    LATE = "2026-12-01T04:55:44Z"
    DIRECTORY = "05_CYCLE_NAVIGATOR/weekly/2026/W49"
    STRATEGIC = "04_MARKET_LEARNING/handlekompas/strategic/"
    ANCHOR = STRATEGIC + "anchors/2026/11/30/SC-fixture.json"

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.repo = make_repo(Path(work.name))
        manifest_hash = write(self.repo, self.DIRECTORY + "/CYCLE_NAVIGATOR_SOURCE_MANIFEST.json", {"test_fixture": True})
        freeze_hash = write(self.repo, self.DIRECTORY + "/CYCLE_NAVIGATOR_FORECAST_FREEZE.json", {"scoring_contract": "CN_PUBLIC_CONTINUITY_v1"})
        mm_base = Path("research/api_agent/outputs/weekly/2026/W48")
        for name in ("MASTER_MONDAY_CALIBRATION_SCORECARD", "MASTER_MONDAY_OPERATIONAL_TRANSLATION"):
            write(self.repo, mm_base / (name + ".json"), {"fixture": name})
        mm_paths = {"MASTER_MONDAY_DELIVERY_POINTER": MM_POINTER,
                    "MASTER_MONDAY_MACHINE_PACKAGE": mm_base / "MASTER_MONDAY_MACHINE_PACKAGE.json",
                    "MASTER_MONDAY_REPORT": mm_base / "MASTER_MONDAY_REPORT.md",
                    "MASTER_MONDAY_CALIBRATION_SCORECARD": mm_base / "MASTER_MONDAY_CALIBRATION_SCORECARD.json",
                    "MASTER_MONDAY_OPERATIONAL_TRANSLATION": mm_base / "MASTER_MONDAY_OPERATIONAL_TRANSLATION.json"}
        self.consumer = {"contract": "CONSUMER_RECEIPT_v1", "consumer": "CYCLE_NAVIGATOR",
                         "consumption_state": "VERIFIED", "status": "PASS", "manifest_freshness_status": "PASS",
                         "expected_evidence": list(mm_paths), "verified_evidence": {key: {"path": str(path), "sha256": digest((self.repo / path).read_bytes())} for key,path in mm_paths.items()}}
        machine_hash = write(self.repo, self.DIRECTORY + "/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json", {
            "contract": "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1", "generated_unix": 1796000400,
            "issue_number": 37, "public_issue_number": 36, "status": "DEGRADED",
            "status_reason_codes": ["COVERAGE_LIMITATION"], "consumer_receipt": self.consumer,
            "source_manifest_sha256": manifest_hash,
        })
        self.pointer = {"contract": "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1", "iso_year": 2026, "iso_week": 49,
                        "completed_source_year": 2026, "completed_source_week": 48, "week_dir": self.DIRECTORY,
                        "forecast_freeze_sha256": freeze_hash, "machine_package_sha256": machine_hash,
                        "master_monday_pointer_sha256": digest((self.repo / MM_POINTER).read_bytes()),
                        "issue_number": 37, "public_issue_number": 36, "status": "DEGRADED",
                        "status_reason_codes": ["COVERAGE_LIMITATION"], "consumer_receipt_state": "VERIFIED", "consumer_receipt_status": "PASS"}
        write(self.repo, CN_POINTER, self.pointer)
        write(self.repo, self.DIRECTORY + "/CYCLE_NAVIGATOR_DELIVERY_POINTER.json", self.pointer)
        anchor = {"contract": "STRATEGIC_COMPASS_ANCHOR_v1", "anchor_id": "SC-fixture", "source_binding_status": "VERIFIED",
                  "source_bindings": {"cycle_navigator": {"iso_year": 2026, "iso_week": 49,
                  "path": self.DIRECTORY + "/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json", "sha256": machine_hash,
                  "expected_package_sha256": machine_hash, "issue_number": 37, "public_issue_number": 36}}}
        anchor_id = digest(canonical(anchor))
        write(self.repo, self.ANCHOR, {**anchor, "anchor_sha256": anchor_id})
        write(self.repo, self.STRATEGIC + "LATEST_STRATEGIC_COMPASS.json", {
            "contract": "STRATEGIC_COMPASS_LATEST_POINTER_v1", "anchor_id": "SC-fixture", "anchor_path": self.ANCHOR,
            "anchor_sha256": anchor_id, "cn_expected_package_sha256": machine_hash, "source_binding_status": "VERIFIED"})

    def late(self, created_at=None, event_name="schedule", run_attempt="1"):
        from scripts.cycle_navigator import publication_slot
        return publication_slot.verify_late_scheduled_noop(self.repo, MM_POINTER, created_at or self.LATE,
                                                         event_name=event_name, run_attempt=run_attempt)

    def test_completed_late_schedule_is_read_only(self):
        before = {p: p.read_bytes() for p in self.repo.rglob("*") if p.is_file()}
        self.assertTrue(self.late())
        self.assertEqual(before, {p: p.read_bytes() for p in self.repo.rglob("*") if p.is_file()})

    def test_monday_keeps_ordinary_path(self):
        self.assertFalse(self.late(SLOT))
        verify(self.repo, MM_POINTER, SLOT)

    def test_only_first_scheduled_attempt(self):
        for event, attempt in [("workflow_run", "1"), ("workflow_dispatch", "1"), ("schedule", "2"), ("", "1"), ("schedule", "")]:
            with self.subTest(event=event, attempt=attempt):
                self.assertFalse(self.late(event_name=event, run_attempt=attempt))
                with self.assertRaisesRegex(ValueError, "MONDAY_UNBOUND"):
                    verify(self.repo, MM_POINTER, self.LATE)

    def test_wrong_week_never_skips(self):
        for time in ["2026-12-08T04:55:44Z", "2026-11-24T04:55:44Z"]:
            with self.subTest(time=time), self.assertRaises(ValueError):
                self.late(time)

    def test_missing_or_changed_artifacts_never_skip(self):
        for path in [CN_POINTER, self.DIRECTORY + "/CYCLE_NAVIGATOR_DELIVERY_POINTER.json", self.DIRECTORY + "/CYCLE_NAVIGATOR_FORECAST_FREEZE.json",
                     self.DIRECTORY + "/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json", self.DIRECTORY + "/CYCLE_NAVIGATOR_SOURCE_MANIFEST.json",
                     self.STRATEGIC + "LATEST_STRATEGIC_COMPASS.json", self.ANCHOR, MM_POINTER]:
            with self.subTest(path=path):
                p = self.repo / path
                original = p.read_bytes()
                for changed in [None, b'{}\n']:
                    try:
                        if changed is None:
                            p.unlink()
                        else:
                            p.write_bytes(changed)
                        with self.assertRaises((ValueError, KeyError, OSError, SystemExit)):
                            self.late()
                    finally:
                        p.write_bytes(original)

    def test_changed_anchor_with_old_seal_never_skips(self):
        p = self.repo / self.ANCHOR
        v = json.loads(p.read_bytes())
        v["unexpected"] = True
        write(self.repo, self.ANCHOR, v)
        with self.assertRaisesRegex(ValueError, "LATE_STRATEGIC_HASH"):
            self.late()

    def test_blocked_pointer_never_skips(self):
        for status in ("BLOCKED", "UNKNOWN"):
            write(self.repo, CN_POINTER, {**self.pointer, "status": status})
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "LATE_CN_STATUS"):
                self.late()

    def rebind_machine(self, **changes):
        path = self.repo / self.DIRECTORY / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
        machine = {**json.loads(path.read_bytes()), **changes}
        machine_hash = write(self.repo, self.DIRECTORY + "/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json", machine)
        ptr = {**self.pointer, "machine_package_sha256": machine_hash}
        write(self.repo, CN_POINTER, ptr)
        write(self.repo, self.DIRECTORY + "/CYCLE_NAVIGATOR_DELIVERY_POINTER.json", ptr)
        anchor = json.loads((self.repo / self.ANCHOR).read_bytes())
        anchor.pop("anchor_sha256")
        anchor["source_bindings"]["cycle_navigator"].update(sha256=machine_hash, expected_package_sha256=machine_hash)
        seal = digest(canonical(anchor))
        write(self.repo, self.ANCHOR, {**anchor, "anchor_sha256": seal})
        strategic_path = self.STRATEGIC + "LATEST_STRATEGIC_COMPASS.json"
        sp = json.loads((self.repo / strategic_path).read_bytes())
        write(self.repo, strategic_path, {**sp, "anchor_sha256": seal, "cn_expected_package_sha256": machine_hash})

    def test_resealed_wrong_issuance_clock_never_skips(self):
        # Valid-looking hashes do not make a late or future clock a Monday.
        for generated in (1796086800, 1796173200, 1795395600, True, None, "1796000400"):
            with self.subTest(generated=generated):
                self.rebind_machine(generated_unix=generated)
                with self.assertRaisesRegex(ValueError, "LATE_ISSUANCE_CLOCK|MONDAY_UNBOUND"):
                    self.late()

    def test_resealed_unverified_consumer_never_skips(self):
        self.rebind_machine(consumer_receipt={"contract": "CONSUMER_RECEIPT_v1", "consumption_state": "UNKNOWN"})
        with self.assertRaisesRegex(ValueError, "LATE_CONSUMER"):
            self.late()

    def test_existing_strict_late_rejection_is_unchanged(self):
        with self.assertRaisesRegex(ValueError, "MONDAY_UNBOUND"):
            verify(self.repo, MM_POINTER, self.LATE)


    def test_receipt_must_be_pass_not_just_verified_label(self):
        for key, wrong in (("status", "FAIL"), ("consumer", "OTHER"), ("manifest_freshness_status", "FAIL")):
            self.rebind_machine(consumer_receipt={**self.consumer, key: wrong})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "LATE_CONSUMER"):
                self.late()

    def test_receipt_must_bind_original_mm_report_and_other_evidence(self):
        for key in ("MASTER_MONDAY_REPORT", "MASTER_MONDAY_CALIBRATION_SCORECARD", "MASTER_MONDAY_OPERATIONAL_TRANSLATION"):
            p = self.repo / self.consumer["verified_evidence"][key]["path"]
            original = p.read_bytes()
            try:
                p.write_bytes(b"changed")
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "LATE_CONSUMER_EVIDENCE"):
                    self.late()
            finally:
                p.write_bytes(original)

    def test_omitted_or_relocated_consumer_evidence_never_skips(self):
        entries = self.consumer["verified_evidence"]
        for bad in ({k:v for k,v in entries.items() if k != "MASTER_MONDAY_REPORT"},
                    {**entries, "MASTER_MONDAY_REPORT": {**entries["MASTER_MONDAY_REPORT"], "path": "wrong.md"}}):
            self.rebind_machine(consumer_receipt={**self.consumer, "verified_evidence": bad})
            with self.assertRaisesRegex(ValueError, "LATE_CONSUMER_EVIDENCE"):
                self.late()
