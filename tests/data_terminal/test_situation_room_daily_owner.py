import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.data_terminal import situation_room_daily_owner as owner


class SituationRoomOwnerTests(unittest.TestCase):
    def result(self, url, body=b"<html><title>Index</title></html>", status="PASS"):
        return owner.FetchResult(
            url=url,
            status=status,
            http_status=200 if status == "PASS" else None,
            fetched_at_utc="2026-08-23T20:23:00Z",
            body=body if status == "PASS" else b"",
            error=None if status == "PASS" else "TimeoutError",
        )

    def base_sources(self):
        return (
            ("SITUATION_ROOM", "DISCOVERY_ONLY", "https://situationroom.test/briefings"),
            ("P1", "PRIMARY", "https://p1.test/news"),
            ("P2", "PRIMARY", "https://p2.test/news"),
            ("P3", "PRIMARY", "https://p3.test/news"),
        )

    def test_successful_zero_event_is_not_failure(self):
        def fake_fetch(url, timeout=15):
            return self.result(url)
        with tempfile.TemporaryDirectory() as tmp, patch.object(owner, "SOURCES", self.base_sources()), patch.object(owner, "fetch", fake_fetch):
            result = owner.run(Path(tmp), "2026-08-23")
            self.assertEqual(result["daily_result"], "NO_NEW_MATERIAL_CATALYST")
            self.assertEqual(result["run_status"], "PASS")
            self.assertEqual(result["events"], [])
            self.assertFalse(result["shared_row_tournament_eligible"])

    def test_total_source_failure_is_not_no_event(self):
        def fake_fetch(url, timeout=15):
            return self.result(url, status="FAIL")
        with tempfile.TemporaryDirectory() as tmp, patch.object(owner, "SOURCES", self.base_sources()), patch.object(owner, "fetch", fake_fetch):
            result = owner.run(Path(tmp), "2026-08-23")
            self.assertEqual(result["daily_result"], "COLLECTOR_FAILURE")
            self.assertEqual(result["run_status"], "DEGRADED")

    def test_situation_room_discovery_cannot_self_verify(self):
        landing = b'<html><a href="/briefing/item">Bitcoin liquidity shock</a></html>'
        article = b'<html><head><title>Bitcoin liquidity shock</title><meta property="article:published_time" content="2026-08-23T12:00:00Z"></head></html>'
        def fake_fetch(url, timeout=15):
            if url == "https://situationroom.test/briefings":
                return self.result(url, landing)
            if url == "https://situationroom.test/briefing/item":
                return self.result(url, article)
            return self.result(url)
        with tempfile.TemporaryDirectory() as tmp, patch.object(owner, "SOURCES", self.base_sources()), patch.object(owner, "fetch", fake_fetch):
            result = owner.run(Path(tmp), "2026-08-23")
            self.assertEqual(result["events"], [])
            self.assertEqual(len(result["unverified_discoveries"]), 1)
            self.assertEqual(result["unverified_discoveries"][0]["verification_status"], "DISCOVERY_UNVERIFIED")
            self.assertEqual(result["daily_result"], "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY")
            self.assertEqual(result["run_status"], "DEGRADED")

    def test_discovery_fetch_failure_does_not_veto_clean_primary_no_event(self):
        landing = b'<html><a href="/briefing/item">Bitcoin liquidity shock</a></html>'
        def fake_fetch(url, timeout=15):
            if url == "https://situationroom.test/briefings":
                return self.result(url, landing)
            if url == "https://situationroom.test/briefing/item":
                return self.result(url, status="FAIL")
            return self.result(url)
        with tempfile.TemporaryDirectory() as tmp, patch.object(owner, "SOURCES", self.base_sources()), patch.object(owner, "fetch", fake_fetch):
            result = owner.run(Path(tmp), "2026-08-23")
            self.assertEqual(result["daily_result"], "NO_NEW_MATERIAL_CATALYST")
            self.assertEqual(result["unresolved_candidates"], [])
            self.assertEqual(result["unverified_discoveries"][0]["verification_status"], "DISCOVERY_FETCH_FAILED")

    def test_old_primary_release_with_visible_month_date_does_not_block_today(self):
        landing = b'<html><a href="/crypto">SEC proposes regulation crypto assets</a></html>'
        article = b'<html><head><title>SEC proposes Regulation Crypto Assets</title></head><body>August 18, 2026</body></html>'
        def fake_fetch(url, timeout=15):
            if url == "https://p1.test/news":
                return self.result(url, landing)
            if url == "https://p1.test/crypto":
                return self.result(url, article)
            return self.result(url)
        with tempfile.TemporaryDirectory() as tmp, patch.object(owner, "SOURCES", self.base_sources()), patch.object(owner, "fetch", fake_fetch):
            result = owner.run(Path(tmp), "2026-08-23")
            self.assertEqual(result["daily_result"], "NO_NEW_MATERIAL_CATALYST")
            self.assertEqual(result["unresolved_candidates"], [])
            self.assertEqual(result["events"], [])

    def test_source_specific_candidate_filter_excludes_generic_navigation(self):
        self.assertFalse(owner.source_candidate_allowed("SITUATION_ROOM", "https://situationroom.space/briefings", "https://situationroom.space/about"))
        self.assertTrue(owner.source_candidate_allowed("SITUATION_ROOM", "https://situationroom.space/briefings", "https://situationroom.space/briefing/crypto-liquidity"))
        self.assertFalse(owner.source_candidate_allowed("SEC", "https://www.sec.gov/newsroom/press-releases", "https://www.sec.gov/featured-topics/cybersecurity"))
        self.assertTrue(owner.source_candidate_allowed("SEC", "https://www.sec.gov/newsroom/press-releases", "https://www.sec.gov/newsroom/press-releases/2026-76-sec-proposes-new-regulation-crypto-assets"))
        self.assertFalse(owner.source_candidate_allowed("FEDERAL_RESERVE", "https://www.federalreserve.gov/newsevents/pressreleases.htm", "https://www.federalreserve.gov/newsevents/pressreleases/2026-press-fomc.htm"))
        self.assertTrue(owner.source_candidate_allowed("FEDERAL_RESERVE", "https://www.federalreserve.gov/newsevents/pressreleases.htm", "https://www.federalreserve.gov/newsevents/pressreleases/monetary20260729a.htm"))

    def test_primary_source_can_create_timestamped_research_event(self):
        landing = b'<html><a href="/crypto">SEC proposes regulation crypto assets</a></html>'
        article = b'<html><head><title>SEC proposes Regulation Crypto Assets</title><meta property="article:published_time" content="2026-08-23T15:30:00Z"></head></html>'
        def fake_fetch(url, timeout=15):
            if url == "https://p1.test/news":
                return self.result(url, landing)
            if url == "https://p1.test/crypto":
                return self.result(url, article)
            return self.result(url)
        with tempfile.TemporaryDirectory() as tmp, patch.object(owner, "SOURCES", self.base_sources()), patch.object(owner, "fetch", fake_fetch):
            result = owner.run(Path(tmp), "2026-08-23")
            self.assertEqual(result["daily_result"], "MATERIAL_CATALYSTS_FOUND")
            self.assertEqual(len(result["events"]), 1)
            event = result["events"][0]
            self.assertEqual(event["classification"], "STRUCTURAL")
            self.assertEqual(event["catalyst_subtype"], "REGULATORY_CATALYST")
            self.assertEqual(event["causal_authority"], "NONE")


    def test_occ_genius_final_rule_is_official_research_event(self):
        occ = "https://www.occ.gov/news-events/index-news-events.html"
        bulletin = "https://www.occ.gov/news-issuances/bulletins/2026/bulletin-2026-50.html"
        html = (
            '<html><a href="/news-issuances/bulletins/2026/bulletin-2026-50.html">'
            'GENIUS Act Regulations Final Rule</a></html>'
        ).encode()
        article = (
            '<html><head><title>GENIUS Act Regulations: Final Rule</title></head>'
            '<body>October 21, 2026. Stablecoin implementation rules.</body></html>'
        ).encode()
        sources = (("OCC", "PRIMARY", occ), ("P1", "PRIMARY", "https://p1.test/news"),
                   ("P2", "PRIMARY", "https://p2.test/news"),
                   ("P3", "PRIMARY", "https://p3.test/news"))
        def fake_fetch(url, timeout=15):
            return self.result(url, html if url == occ else article if url == bulletin else b"<html/>")
        with tempfile.TemporaryDirectory() as td, patch.object(owner, "SOURCES", sources), patch.object(owner, "fetch", fake_fetch):
            out = owner.run(Path(td), "2026-10-21")
        self.assertEqual(out["daily_result"], "MATERIAL_CATALYSTS_FOUND")
        self.assertEqual(out["run_status"], "PASS")
        self.assertEqual(len(out["events"]), 1)
        self.assertEqual(out["events"][0]["catalyst_subtype"], "REGULATORY_CATALYST")
        self.assertEqual(out["events"][0]["source_receipts"][0]["url"], bulletin)

    def test_official_source_allowlist_rejects_cross_domain_imitation(self):
        occ = "https://www.occ.gov/news-events/index-news-events.html"
        url = "https://www.occ.gov/news-issuances/news-releases/2026/nr-occ-2026-92.html"
        self.assertTrue(owner.source_candidate_allowed("OCC", occ, url))
        self.assertFalse(owner.source_candidate_allowed("OCC", occ, "https://occ.gov.evil.example/news-issuances/news-releases/2026/fake.html"))
        self.assertFalse(owner.source_candidate_allowed("OCC", occ, "http://www.occ.gov/news-issuances/news-releases/2026/fake.html"))
        self.assertFalse(owner.source_candidate_allowed("OCC", occ, "https://www.occ.gov/about/news.html"))

    def test_china_equity_bear_market_headline_is_discovery_not_trade(self):
        self.assertTrue(owner.relevant("China stock market enters bear market"))
        risk_class, subtype, _, lanes = owner.classify("China stock market enters bear market", "SITUATION_ROOM")
        self.assertEqual(risk_class, "MARKET_RELEVANT")
        self.assertEqual(subtype, "EQUITY_RISK_SPILLOVER")
        self.assertIn("MACRO_RISK", lanes)

    def test_partial_primary_source_failure_cannot_claim_clean_no_event(self):
        sources = (("OCC", "PRIMARY", "https://occ.test/landing"),
                   ("P1", "PRIMARY", "https://p1.test/news"),
                   ("P2", "PRIMARY", "https://p2.test/news"),
                   ("P3", "PRIMARY", "https://p3.test/news"))
        def fake_fetch(url, timeout=15):
            return self.result(url, status="FAIL" if "occ.test" in url else "PASS")
        with tempfile.TemporaryDirectory() as td, patch.object(owner, "SOURCES", sources), patch.object(owner, "fetch", fake_fetch):
            out = owner.run(Path(td), "2026-10-21")
        self.assertEqual(out["source_coverage"]["primary_pass"], 3)
        self.assertEqual(out["source_coverage"]["primary_total"], 4)
        self.assertEqual(out["daily_result"], "UNKNOWN_DUE_TO_SOURCE_FAILURE")
        self.assertEqual(out["run_status"], "DEGRADED")

    def persisted_row(self, run_id, detection, status, daily_result, *, static=False):
        row = {
            "contract": "SITUATION_ROOM_DAILY_OWNER_v1",
            "authority": "RESEARCH_ONLY_NON_CANONICAL",
            "observation_date_utc": "2026-08-27",
            "detection_time_utc": detection,
            "daily_result": daily_result,
            "run_status": status,
            "run_id": run_id,
            "events": [],
            "situation_room_role": "DISCOVERY_ONLY",
        }
        if static:
            row["collection_route"] = "SITUATION_ROOM_STATIC_DATED_OWNER_v1"
            row["retrieval"] = {
                "strategy": "DETERMINISTIC_STATIC_DAILY_BRIEFING",
                "dynamic_archive_shell_not_required": True,
                "situation_room_daily_url": "https://situationroom.space/briefing/2026-08-27",
            }
        return row

    def test_authoritative_static_degraded_supersedes_generic_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generic = self.persisted_row(
                "GENERIC", "2026-08-27T09:00:00Z", "PASS", "NO_NEW_MATERIAL_CATALYST"
            )
            strict = self.persisted_row(
                "STATIC", "2026-08-27T08:00:00Z", "DEGRADED",
                "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY", static=True
            )
            owner.write_outputs(root, generic)
            result = owner.write_outputs(root, strict)
            durable = json.loads((root / "2026/08/2026-08-27.json").read_text())
            latest = json.loads((root / "LATEST.json").read_text())
            self.assertEqual(result["status"], "WROTE_INCOMING_RECORD")
            self.assertEqual(durable["run_id"], "STATIC")
            self.assertEqual(durable["daily_result"], "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY")
            self.assertEqual(durable["retrieval"]["strategy"], "DETERMINISTIC_STATIC_DAILY_BRIEFING")
            self.assertEqual(latest["run_id"], "STATIC")
            displaced = list((root / "superseded").glob("*.json"))
            self.assertTrue(displaced)
            receipt = json.loads(displaced[0].read_text())
            self.assertEqual(receipt["contract"], "SITUATION_ROOM_DISPLACED_RECORD_v1")
            self.assertEqual(receipt["displaced_run_id"], "GENERIC")
            self.assertEqual(receipt["replacement_run_id"], "STATIC")

    def test_generic_pass_cannot_overwrite_authoritative_static_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            strict = self.persisted_row(
                "STATIC", "2026-08-27T08:00:00Z", "DEGRADED",
                "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY", static=True
            )
            generic = self.persisted_row(
                "GENERIC", "2026-08-27T10:00:00Z", "PASS", "NO_NEW_MATERIAL_CATALYST"
            )
            owner.write_outputs(root, strict)
            result = owner.write_outputs(root, generic)
            durable = json.loads((root / "2026/08/2026-08-27.json").read_text())
            self.assertEqual(result["status"], "RETAINED_PRIOR_RECORD")
            self.assertEqual(result["authoritative_run_id"], "STATIC")
            self.assertEqual(durable["run_id"], "STATIC")
            self.assertTrue(owner.is_static_dated_owner(durable))

    def test_event_ledger_is_append_only_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            event = {
                "event_id": "EVT_X",
                "event_family_id": "EVF_X",
                "title": "Test",
                "event_time_utc": "2026-08-23T00:00:00Z",
                "event_time_precision": "DATE_ONLY",
                "detection_time_utc": "2026-08-23T20:23:00Z",
                "classification": "MARKET_RELEVANT",
                "catalyst_subtype": "TEST",
                "confidence": "HIGH_PRIMARY_SOURCE",
                "expected_duration": "HOURS_TO_DAYS",
                "affected_framework_lanes": ["CATALYST_NEWS"],
                "verification_status": "PRIMARY_SOURCE_VERIFIED",
                "source_receipts": [],
                "causal_authority": "NONE",
            }
            result = {
                "observation_date_utc": "2026-08-23",
                "detection_time_utc": "2026-08-23T20:23:00Z",
                "daily_result": "MATERIAL_CATALYSTS_FOUND",
                "run_status": "PASS",
                "run_id": "R1",
                "events": [event],
            }
            owner.write_outputs(root, result)
            result["run_id"] = "R2"
            owner.write_outputs(root, result)
            rows = [json.loads(line) for line in (root / "EVENT_LEDGER.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertFalse(rows[0]["shared_row_tournament_eligible"])


    def test_forward_intake_is_append_only_new_family_and_not_n50(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = {
                "source_id": "TREASURY", "role": "PRIMARY", "status": "PASS",
                "retrieval_end_utc": "2026-11-16T10:00:06Z",
                "sha256": "a" * 64,
                "url": "https://home.treasury.gov/news/press-releases/test",
            }
            event = {
                "event_id": "EVT_FRESH", "event_family_id": "EVF_NEW",
                "verification_status": "PRIMARY_SOURCE_VERIFIED",
                "detection_time_utc": "2026-11-16T10:00:00Z",
                "event_time_utc": "2026-11-16T09:00:00Z",
                "event_time_precision": "TIMESTAMP",
                "source_receipts": [receipt],
            }
            daily = {
                "observation_date_utc": "2026-11-16", "detection_time_utc": "2026-11-16T10:00:00Z",
                "daily_result": "MATERIAL_CATALYSTS_FOUND", "run_status": "PASS",
                "run_id": "R1", "events": [event],
            }
            owner.write_outputs(root, daily)
            intake = root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl"
            rows = [json.loads(line) for line in intake.read_text().splitlines()]
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["first_local_evidence_usable_utc"], "2026-11-16T10:00:06Z")
            self.assertEqual(row["event_family_id"], "EVF_NEW")
            self.assertEqual(row["provider_first_known_utc"], "UNKNOWN")
            self.assertFalse(row["admitted_to_N50"])
            self.assertFalse(row["outcome_scoring_authorized"])
            self.assertIsNone(row["B2_NEWS_EVIDENCE_CARD"])
            # Re-running same evidence and later same-family event cannot expand N.
            daily["observation_date_utc"] = "2026-11-17"
            daily["run_id"] = "R2"
            daily["events"] = [{**event, "event_id": "EVT_SAME_FAMILY"}]
            owner.write_outputs(root, daily)
            self.assertEqual(len(intake.read_text().splitlines()), 1)

    def _transaction_fixture(self):
        receipt = {
            "source_id": "TREASURY", "role": "PRIMARY", "status": "PASS",
            "retrieval_end_utc": "2026-11-16T10:00:06Z",
            "sha256": "a" * 64,
            "url": "https://home.treasury.gov/news/press-releases/test",
        }
        event = {
            "event_id": "EVT_FRESH", "event_family_id": "EVF_NEW",
            "verification_status": "PRIMARY_SOURCE_VERIFIED",
            "detection_time_utc": "2026-11-16T10:00:00Z",
            "event_time_utc": "2026-11-16T09:00:00Z",
            "event_time_precision": "TIMESTAMP",
            "source_receipts": [receipt],
        }
        return {
            "observation_date_utc": "2026-11-16", "detection_time_utc": "2026-11-16T10:00:00Z",
            "daily_result": "MATERIAL_CATALYSTS_FOUND", "run_status": "PASS",
            "run_id": "R1", "events": [event],
        }

    def test_interrupted_owner_publication_retries_original_evidence_once(self):
        for filename in ("LATEST.json", "EVENT_LEDGER.jsonl", "NEWSFT_PROSPECTIVE_INTAKE.jsonl"):
            with self.subTest(boundary=filename), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                daily = self._transaction_fixture()
                original_open = Path.open
                triggered = False

                def interrupt(path, mode="r", *args, **kwargs):
                    nonlocal triggered
                    target = path.name == filename or path.name.startswith("." + filename + ".")
                    if target and any(flag in mode for flag in "wax") and not triggered:
                        triggered = True
                        raise OSError("injected publication interruption")
                    return original_open(path, mode, *args, **kwargs)

                with patch.object(Path, "open", interrupt):
                    with self.assertRaises(OSError):
                        owner.write_outputs(root, daily)
                self.assertTrue(triggered, "publication boundary was not exercised")
                owner.write_outputs(root, daily)
                latest = root / "LATEST.json"
                ledger = root / "EVENT_LEDGER.jsonl"
                intake = root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl"
                self.assertEqual(json.loads(latest.read_text())["run_id"], "R1")
                self.assertEqual(len(ledger.read_text().splitlines()), 1)
                rows = [json.loads(line) for line in intake.read_text().splitlines()]
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["event_family_id"], "EVF_NEW")
                self.assertEqual(rows[0]["source_run_id"], "R1")
                self.assertEqual(rows[0]["first_local_evidence_usable_utc"], "2026-11-16T10:00:06Z")
                self.assertFalse(rows[0]["admitted_to_N50"])
                self.assertFalse(rows[0]["outcome_scoring_authorized"])
                before = [p.read_bytes() for p in (latest, ledger, intake)]
                owner.write_outputs(root, daily)
                self.assertEqual(before, [p.read_bytes() for p in (latest, ledger, intake)])

    def _pause_transaction(self, root, daily):
        original = owner._publication_replace
        def fail_ledger(path, content):
            if path.name == "EVENT_LEDGER.jsonl":
                raise OSError("injected ledger interruption")
            return original(path, content)
        with patch.object(owner, "_publication_replace", side_effect=fail_ledger):
            with self.assertRaises(OSError):
                owner.write_outputs(root, daily)

    def test_conflicting_pending_target_preflights_before_other_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            self._pause_transaction(root, daily)
            ledger = root / "EVENT_LEDGER.jsonl"
            ledger.write_text('{"event_id":"OTHER"}\n')
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            with self.assertRaisesRegex(ValueError, "publication conflict"):
                owner.write_outputs(root, daily)
            self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})

    def test_same_run_changed_evidence_rejected_pending_and_completed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            self._pause_transaction(root, daily)
            changed = {**daily, "detection_time_utc": "2026-11-16T10:01:00Z"}
            before = (root / "OWNER_WRITE_INTENT.json").read_bytes()
            with self.assertRaisesRegex(ValueError, "different evidence"):
                owner.write_outputs(root, changed)
            self.assertEqual(before, (root / "OWNER_WRITE_INTENT.json").read_bytes())
            owner.write_outputs(root, daily)
            receipt = owner._publication_receipt_path(root, "R1")
            before = receipt.read_bytes()
            with self.assertRaisesRegex(ValueError, "completed owner run identity"):
                owner.write_outputs(root, changed)
            self.assertEqual(before, receipt.read_bytes())

    def test_later_run_recovers_original_intake_before_new_family(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            self._pause_transaction(root, daily)
            later = {**daily, "run_id": "R2", "observation_date_utc": "2026-11-17",
                     "events": [{**daily["events"][0], "event_id": "EVT_SAME_FAMILY"}]}
            owner.write_outputs(root, later)
            rows = owner._publication_rows((root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").read_bytes())
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["source_run_id"], "R1")
            self.assertEqual(rows[0]["first_local_evidence_usable_utc"], "2026-11-16T10:00:06Z")
            self.assertEqual(json.loads((root / "LATEST.json").read_bytes())["run_id"], "R2")
            self.assertFalse((root / "OWNER_WRITE_INTENT.json").exists())

    def test_atomic_replace_failure_preserves_pending_and_no_partial_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            replace = owner.os.replace
            def fail_replace(source, dest):
                if Path(dest).name == "EVENT_LEDGER.jsonl":
                    raise OSError("injected replace failure")
                return replace(source, dest)
            with patch.object(owner.os, "replace", side_effect=fail_replace):
                with self.assertRaises(OSError):
                    owner.write_outputs(root, daily)
            self.assertTrue((root / "OWNER_WRITE_INTENT.json").exists())
            self.assertFalse((root / "EVENT_LEDGER.jsonl").exists())
            self.assertFalse((root / "LATEST.json").exists())
            owner.write_outputs(root, daily)
            self.assertEqual(len((root / "EVENT_LEDGER.jsonl").read_text().splitlines()), 1)

    def test_conflicting_terminal_receipt_rejected_before_publication_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            self._pause_transaction(root, daily)
            receipt = owner._publication_receipt_path(root, "R1")
            receipt.parent.mkdir(parents=True)
            receipt.write_text('{"status":"CONFLICT"}\n')
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            with self.assertRaisesRegex(ValueError, "conflicting owner publication receipt"):
                owner.write_outputs(root, daily)
            self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})

    def test_completed_receipt_integrity_is_checked_without_rewriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            owner.write_outputs(root, daily)
            receipt = owner._publication_receipt_path(root, "R1")
            original = json.loads(receipt.read_bytes())
            original["github_main_publication_verified"] = True
            receipt.write_text(json.dumps(original))
            before = receipt.read_bytes()
            with self.assertRaisesRegex(ValueError, "completed owner run identity"):
                owner.write_outputs(root, daily)
            self.assertEqual(before, receipt.read_bytes())

    def test_completed_retry_rejects_lost_or_changed_published_evidence(self):
        for case in ("dated", "latest", "ledger", "intake", "malformed_tail"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                daily = self._transaction_fixture()
                owner.write_outputs(root, daily)
                dated = root / "2026/11/2026-11-16.json"
                if case == "dated":
                    dated.write_bytes(owner._publication_json({**daily, "run_status": "CHANGED"}))
                elif case == "latest":
                    latest = root / "LATEST.json"
                    latest.write_bytes(owner._publication_json({**json.loads(latest.read_bytes()), "run_status": "CHANGED"}))
                elif case == "ledger":
                    (root / "EVENT_LEDGER.jsonl").write_text('{"event_id":"REPLACED"}\n')
                elif case == "intake":
                    (root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").unlink()
                else:
                    ledger = root / "EVENT_LEDGER.jsonl"
                    ledger.write_bytes(ledger.read_bytes() + b"bad")
                before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
                with self.assertRaises(ValueError):
                    owner.write_outputs(root, daily)
                self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})

    def test_completed_retry_preserves_legitimate_later_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            owner.write_outputs(root, daily)
            later = {**daily, "run_id": "R2", "observation_date_utc": "2026-11-17",
                     "events": [{**daily["events"][0], "event_id": "EVT_LATER", "event_family_id": "EVF_LATER"}]}
            owner.write_outputs(root, later)
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            owner.write_outputs(root, daily)
            self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})
            self.assertEqual(json.loads((root / "LATEST.json").read_bytes())["run_id"], "R2")
            self.assertEqual(len(owner._publication_rows((root / "EVENT_LEDGER.jsonl").read_bytes())), 2)

    def test_readback_failure_recovers_committed_target_without_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            read = Path.read_bytes
            failed = False
            def wrong_readback(path):
                nonlocal failed
                data = read(path)
                if path.name == "EVENT_LEDGER.jsonl" and not failed:
                    failed = True
                    return b"incorrect readback"
                return data
            with patch.object(Path, "read_bytes", wrong_readback):
                with self.assertRaisesRegex(OSError, "readback mismatch"):
                    owner.write_outputs(root, daily)
            self.assertTrue(failed)
            self.assertTrue((root / "OWNER_WRITE_INTENT.json").exists())
            self.assertFalse((root / "LATEST.json").exists())
            owner.write_outputs(root, daily)
            self.assertEqual(len((root / "EVENT_LEDGER.jsonl").read_text().splitlines()), 1)
            self.assertEqual(len((root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").read_text().splitlines()), 1)

    def test_terminal_registry_exact_intake_binding_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            owner.write_outputs(root, daily)
            intake = root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl"
            raw = intake.read_bytes()
            row = json.loads(raw)
            blob = owner.hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\x00" + raw).hexdigest()
            terminal = {
                "contract": "NEWSFT_INTAKE_TERMINAL_RECEIPT_v1",
                "authority": owner.AUTHORITY,
                "event_id": row["event_id"], "event_family_id": row["event_family_id"],
                "source_run_id": row["source_run_id"],
                "original_intake_path": "03_DAILY_CAPTURE_LOGS/catalyst_overlay/situation_room/NEWSFT_PROSPECTIVE_INTAKE.jsonl",
                "original_intake_git_blob_sha": blob, "original_intake_line": 1,
                "primary_source_sha256": row["primary_source_sha256"],
                "first_local_evidence_usable_utc": row["first_local_evidence_usable_utc"],
                "recorded_utc": "2026-11-17T10:00:00Z",
                "adjudication_reference": "https://github.com/Donh91/Investering-Framework-Archive-v1/issues/1563#issuecomment-1",
                "status": "MISSED_NO_TIMELY_FREEZE",
                "outcome_retrieval_performed": False, "outcome_scoring_authorized": False,
                "admitted_to_N50": False, "official_compass_effect": False,
                "market_or_portfolio_effect": False,
            }
            path = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
            path.write_bytes(owner._publication_append([terminal]))
            original = path.read_bytes()
            self.assertEqual(owner.validate_newsft_terminal_receipts(root), {"EVF_NEW"})
            self.assertEqual(path.read_bytes(), original)
            later = {**daily, "run_id": "R2", "observation_date_utc": "2026-11-17",
                     "events": [{**daily["events"][0], "event_id": "EVT_SAME_FAMILY"}]}
            owner.write_outputs(root, later)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(intake.read_bytes(), raw)
            path.write_bytes(owner._publication_append([{**terminal, "admitted_to_N50": True}]))
            third = {**later, "run_id": "R3", "observation_date_utc": "2026-11-18"}
            before = (root / "LATEST.json").read_bytes()
            with self.assertRaises(ValueError):
                owner.write_outputs(root, third)
            self.assertEqual((root / "LATEST.json").read_bytes(), before)

    def test_newsft_abstention_requires_census_and_preserves_original_intake(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            owner.write_outputs(root, daily)
            raw = (root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").read_bytes()
            now = owner.datetime.fromisoformat("2026-11-16T14:00:06+00:00")
            # An unknown census is never proof of absence.
            with self.assertRaises(ValueError):
                owner.plan_newsft_abstentions(raw, None, set(), None, now, "a" * 40)
            # Just before the earliest possible outcome: do not close.
            before = owner.datetime.fromisoformat("2026-11-16T14:00:05+00:00")
            self.assertEqual(owner.plan_newsft_abstentions(raw, raw, set(), set(), before, "a" * 40), [])
            # A matching frozen card, even unqualified, prevents auto terminalization.
            self.assertEqual(owner.plan_newsft_abstentions(raw, raw, set(), {"EVF_NEW"}, now, "a" * 40), [])
            # Only a complete, untimed native census and expired opportunity permit abstention.
            rows = owner.plan_newsft_abstentions(raw, raw, set(), set(), now, "a" * 40)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["status"], "ABSTAINED")
            self.assertEqual(row["event_family_id"], "EVF_NEW")
            self.assertEqual(row["earliest_possible_outcome_utc"], "2026-11-16T14:00:06Z")
            self.assertEqual(row["recorded_utc"], "2026-11-16T14:00:06Z")
            self.assertFalse(row["admitted_to_N50"])
            self.assertFalse(row["outcome_retrieval_performed"])
            self.assertFalse(row["outcome_scoring_authorized"])
            path = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
            path.write_bytes(owner._publication_append(rows))
            self.assertEqual(owner.validate_newsft_terminal_receipts(root), {"EVF_NEW"})
            self.assertEqual(owner.plan_newsft_abstentions(raw, raw, {"EVF_NEW"}, set(), now, "a" * 40), [])
            self.assertEqual((root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").read_bytes(), raw)

    def test_newsft_abstention_rejects_modified_prefix_and_uncommitted_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            owner.write_outputs(root, self._transaction_fixture())
            raw = (root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").read_bytes()
            now = owner.datetime.fromisoformat("2026-11-17T10:00:00+00:00")
            self.assertEqual(owner.plan_newsft_abstentions(raw, b"", set(), set(), now, "a" * 40), [])
            with self.assertRaises(ValueError):
                owner.plan_newsft_abstentions(raw, raw.replace(b"EVF_NEW", b"EVF_BAD"), set(), set(), now, "a" * 40)
            with self.assertRaises(ValueError):
                owner.plan_newsft_abstentions(raw, raw, set(), set(), now, "not-a-commit")
            row = json.loads(raw)
            row["B0_HEADLINE_POLARITY"] = "BULLISH"
            changed = owner._publication_append([row])
            with self.assertRaises(ValueError):
                owner.plan_newsft_abstentions(changed, changed, set(), set(), now, "a" * 40)

    def test_newsft_automatic_abstention_receipt_cannot_claim_early_or_scored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            owner.write_outputs(root, self._transaction_fixture())
            raw = (root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").read_bytes()
            now = owner.datetime.fromisoformat("2026-11-17T10:00:00+00:00")
            row = owner.plan_newsft_abstentions(raw, raw, set(), set(), now, "a" * 40)[0]
            target = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
            for change in ({"recorded_utc": "2026-11-16T13:59:59Z"},
                           {"earliest_possible_outcome_utc": "2026-11-16T10:00:07Z"},
                           {"outcome_scoring_authorized": True},
                           {"census_main_sha": "fake"},
                           {"status": "MISSED_NO_TIMELY_FREEZE"}):
                with self.subTest(change=change):
                    target.write_bytes(owner._publication_append([{**row, **change}]))
                    with self.assertRaises(ValueError):
                        owner.validate_newsft_terminal_receipts(root)

    def _native_reconciliation_fixture(self, repo):
        import subprocess
        from scripts.experiments import source_git_anchor
        def git(*args):
            return subprocess.run(("git", "-C", str(repo), *args), check=True,
                                  capture_output=True).stdout.strip().decode()
        git("init", "-b", "main")
        git("config", "user.name", "NEWSFT test fixture")
        git("config", "user.email", "fixture@example.invalid")
        git("remote", "add", "origin", str(repo))
        root = (repo / owner.NEWSFT_INTAKE_PATH).parent
        root.mkdir(parents=True)
        owner.write_outputs(root, self._transaction_fixture())
        card = repo / owner.NEWSFT_FORWARD_ROOT / "2026/10/NEWSFT-20261007-001.json"
        card.parent.mkdir(parents=True)
        card.write_text(json.dumps({"contract": "NEWS_EVIDENCE_CARD_v1",
                                    "row_id": "NEWSFT-20261007-001"}))
        git("add", ".")
        git("commit", "-m", "synthetic native census fixture")
        return root, card, git, patch.object(source_git_anchor, "ALLOWED_ORIGINS", {str(repo)})

    def test_native_reconciliation_census_and_atomic_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            root, card, git, origin = self._native_reconciliation_fixture(repo)
            intake = root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl"
            terminal = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
            raw = intake.read_bytes()
            replace = owner.os.replace
            def fail_before_replace(source, dest):
                if Path(dest) == terminal:
                    raise OSError("injected reconciliation replace failure")
                return replace(source, dest)
            with origin:
                with patch.object(owner.os, "replace", fail_before_replace):
                    with self.assertRaises(OSError):
                        owner.reconcile_newsft_abstentions(repo, root)
                self.assertFalse(terminal.exists())
                result = owner.reconcile_newsft_abstentions(repo, root)
                self.assertEqual(result["terminal_rows_appended"], 1)
                self.assertEqual(result["census_main_sha"], git("rev-parse", "HEAD"))
                self.assertFalse(result["github_main_publication_verified"])
                saved = terminal.read_bytes()
                self.assertEqual(owner.reconcile_newsft_abstentions(repo, root)["terminal_rows_appended"], 0)
                self.assertEqual(terminal.read_bytes(), saved)
                self.assertEqual(intake.read_bytes(), raw)
                self.assertEqual(owner.validate_newsft_terminal_receipts(root), {"EVF_NEW"})

    def test_native_reconciliation_retry_after_terminal_readback_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            root, card, git, origin = self._native_reconciliation_fixture(repo)
            terminal = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
            original = Path.read_bytes
            failed = False
            def wrong_readback(path):
                nonlocal failed
                data = original(path)
                if path == terminal and not failed:
                    failed = True
                    return b"wrong terminal readback"
                return data
            with origin:
                with patch.object(Path, "read_bytes", wrong_readback):
                    with self.assertRaisesRegex(OSError, "readback mismatch"):
                        owner.reconcile_newsft_abstentions(repo, root)
                self.assertTrue(failed)
                before = terminal.read_bytes()
                self.assertEqual(owner.reconcile_newsft_abstentions(repo, root)["terminal_rows_appended"], 0)
                self.assertEqual(terminal.read_bytes(), before)
                self.assertEqual(owner.validate_newsft_terminal_receipts(root), {"EVF_NEW"})

    def test_native_reconciliation_rejects_lost_main_terminal_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            root, card, git, origin = self._native_reconciliation_fixture(repo)
            terminal = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
            with origin:
                owner.reconcile_newsft_abstentions(repo, root)
                before = terminal.read_bytes()
                git("add", str(terminal))
                git("commit", "-m", "synthetic published terminal receipt")
                terminal.unlink()
                with self.assertRaisesRegex(ValueError, "terminal history"):
                    owner.reconcile_newsft_abstentions(repo, root)
                self.assertFalse(terminal.exists())
                terminal.write_bytes(before)
                self.assertEqual(owner.reconcile_newsft_abstentions(repo, root)["terminal_rows_appended"], 0)
                self.assertEqual(terminal.read_bytes(), before)

    def test_native_census_pending_local_freeze_and_changed_card_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            root, card, git, origin = self._native_reconciliation_fixture(repo)
            pending = card.parent / "NEWSFT-pending.json"
            pending.write_text(json.dumps({"contract": "NEWS_EVIDENCE_CARD_v1",
                                           "event_family_id": "EVF_NEW"}))
            terminal = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
            with origin:
                with self.assertRaises(ValueError):
                    owner.reconcile_newsft_abstentions(repo, root)
                self.assertFalse(terminal.exists())
                git("add", str(pending))
                git("commit", "-m", "synthetic matching main card")
                self.assertEqual(owner.reconcile_newsft_abstentions(repo, root)["terminal_rows_appended"], 0)
                pending.write_text("{}")
                with self.assertRaises(ValueError):
                    owner.reconcile_newsft_abstentions(repo, root)
                self.assertFalse(terminal.exists())

    def test_native_census_change_during_reconciliation_blocks_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            root, card, git, origin = self._native_reconciliation_fixture(repo)
            terminal = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
            original = owner.plan_newsft_abstentions
            def change_after_plan(*args, **kwargs):
                rows = original(*args, **kwargs)
                pending = card.parent / "NEWSFT-pending.json"
                pending.write_text(json.dumps({"contract": "NEWS_EVIDENCE_CARD_v1",
                                               "event_family_id": "EVF_NEW"}))
                git("add", str(pending))
                git("commit", "-m", "synthetic concurrent main card")
                return rows
            with origin, patch.object(owner, "plan_newsft_abstentions", change_after_plan):
                with self.assertRaisesRegex(ValueError, "census changed"):
                    owner.reconcile_newsft_abstentions(repo, root)
            self.assertFalse(terminal.exists())

    def test_native_census_rejects_terminal_and_frozen_family_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            root, card, git, origin = self._native_reconciliation_fixture(repo)
            terminal = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
            with origin:
                owner.reconcile_newsft_abstentions(repo, root)
                before = terminal.read_bytes()
                pending = card.parent / "NEWSFT-pending.json"
                pending.write_text(json.dumps({"contract": "NEWS_EVIDENCE_CARD_v1",
                                               "event_family_id": "EVF_NEW"}))
                git("add", str(pending))
                git("commit", "-m", "synthetic conflicting main card")
                with self.assertRaisesRegex(ValueError, "terminal/frozen conflict"):
                    owner.reconcile_newsft_abstentions(repo, root)
                self.assertEqual(terminal.read_bytes(), before)

    def test_legacy_retained_record_without_intent_is_not_backfilled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = self._transaction_fixture()
            dated = root / "2026" / "11" / "2026-11-16.json"
            dated.parent.mkdir(parents=True)
            dated.write_text(json.dumps(daily))
            (root / "EVENT_LEDGER.jsonl").write_text(json.dumps(daily["events"][0]) + "\n")
            owner.write_outputs(root, daily)
            self.assertFalse((root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").exists())
            later = {**daily, "run_id": "R2", "observation_date_utc": "2026-11-17",
                     "events": [{**daily["events"][0], "event_id": "EVT_SAME_FAMILY"}]}
            owner.write_outputs(root, later)
            self.assertFalse((root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").exists())

    def test_forward_intake_drops_unknown_clock_unverified_and_future_claims(self):
        base = {
            "event_id": "EVT_X", "event_family_id": "EVF_X",
            "verification_status": "PRIMARY_SOURCE_VERIFIED",
            "detection_time_utc": "2026-11-16T10:00:00Z",
            "event_time_utc": "2026-11-16T09:00:00Z",
            "event_time_precision": "TIMESTAMP",
            "source_receipts": [{
                "source_id": "TREASURY", "role": "PRIMARY", "status": "PASS",
                "sha256": "a" * 64,
                "url": "https://home.treasury.gov/news/press-releases/test",
                "retrieval_end_utc": "2026-11-16T10:00:06Z",
            }],
        }
        result = {"detection_time_utc": "2026-11-16T10:00:00Z",
                  "run_id": "R1", "observation_date_utc": "2026-11-16"}
        self.assertIsNotNone(owner.prospective_intake_for_verified_event(base, result))
        self.assertIsNone(owner.prospective_intake_for_verified_event(
            {**base, "verification_status": "DISCOVERY_UNVERIFIED"}, result))
        self.assertIsNone(owner.prospective_intake_for_verified_event(
            {**base, "source_receipts": [{**base["source_receipts"][0], "retrieval_end_utc": None}]}, result))
        self.assertIsNone(owner.prospective_intake_for_verified_event(
            {**base, "event_time_utc": "2026-11-18T09:00:00Z"}, result))
        self.assertIsNone(owner.prospective_intake_for_verified_event(
            {**base, "detection_time_utc": "2026-11-15T10:00:00Z"}, result))

    def test_midterm_headline_is_not_lost_before_article_fetch(self):
        text = "Democrats win House and Senate in US midterm elections"
        self.assertTrue(owner.relevant(text))
        self.assertFalse(owner.relevant("How to clean your house before a party"))
        family, subtype, _, lanes = owner.classify(text, "P1")
        self.assertEqual(subtype, "US_ELECTION_POLICY_CONTEXT")
        self.assertIn("MACRO_RISK", lanes)
        self.assertNotEqual(family, "CANONICAL_TRADE_SIGNAL")

    def test_previous_utc_day_requires_genuine_timestamp_and_one_day_bound(self):
        self.assertTrue(owner.event_in_daily_discovery_window(
            "2026-11-03T23:55:00Z", "TIMESTAMP", "2026-11-04"))
        self.assertTrue(owner.event_in_daily_discovery_window(
            "2026-11-04T01:00:00Z", "TIMESTAMP", "2026-11-04"))
        self.assertFalse(owner.event_in_daily_discovery_window(
            "2026-11-03T00:00:00Z", "DATE_ONLY", "2026-11-04"))
        self.assertFalse(owner.event_in_daily_discovery_window(
            "2026-11-02T23:59:59Z", "TIMESTAMP", "2026-11-04"))
        self.assertFalse(owner.event_in_daily_discovery_window(
            "2026-11-05T00:01:00Z", "TIMESTAMP", "2026-11-04"))

    def test_previous_day_primary_discovery_keeps_original_timestamp(self):
        landing = (b'<html><a href="/midterms">Democrats win House and Senate '
                   b'in US midterm elections</a></html>')
        detail = (b'<html><head><title>Democrats win House and Senate in US '
                  b'midterm elections</title>'
                  b'<meta property="article:published_time" '
                  b'content="2026-11-03T23:35:00Z"></head></html>')
        sources = (("P1", "PRIMARY", "https://p1.test/news"),
                   ("P2", "PRIMARY", "https://p2.test/news"),
                   ("P3", "PRIMARY", "https://p3.test/news"))
        def fake_fetch(url, timeout=15):
            if url == "https://p1.test/news":
                return self.result(url, landing)
            if url == "https://p1.test/midterms":
                return self.result(url, detail)
            return self.result(url)
        with tempfile.TemporaryDirectory() as td, patch.object(owner, "SOURCES", sources), patch.object(owner, "fetch", fake_fetch):
            result = owner.run(Path(td), "2026-11-04")
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(result["events"][0]["event_time_utc"], "2026-11-03T23:35:00Z")
        self.assertEqual(result["events"][0]["event_time_precision"], "TIMESTAMP")
        self.assertEqual(result["events"][0]["causal_authority"], "NONE")
        self.assertFalse(result["portfolio_effect"])

    def test_retrieval_completion_clock_distinguishes_known_and_legacy(self):
        old = self.result("https://p1.test/news")
        self.assertIsNone(old.receipt("P1", "PRIMARY")["retrieval_end_utc"])
        completed = owner.FetchResult(
            "https://p1.test/news", "PASS", 200,
            "2026-11-04T15:26:50Z", b"{}",
            None, "2026-11-04T15:26:53Z",
        )
        receipt = completed.receipt("P1", "PRIMARY")
        self.assertEqual(receipt["fetched_at_utc"], "2026-11-04T15:26:50Z")
        self.assertEqual(receipt["retrieval_end_utc"], "2026-11-04T15:26:53Z")
        self.assertEqual(receipt["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
