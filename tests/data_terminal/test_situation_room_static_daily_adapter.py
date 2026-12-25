import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.data_terminal import situation_room_static_daily_adapter as adapter


class SituationRoomStaticDailyAdapterTests(unittest.TestCase):
    def test_daily_briefing_url_is_deterministic(self):
        self.assertEqual(
            adapter.daily_briefing_url("2026-08-27"),
            "https://situationroom.space/briefing/2026-08-27",
        )

    def test_sources_replace_only_situation_room_archive(self):
        original = (
            ("SITUATION_ROOM", "DISCOVERY_ONLY", "https://situationroom.space/briefings"),
            ("SEC", "PRIMARY", "https://www.sec.gov/newsroom/press-releases"),
        )
        with patch.object(adapter.owner, "SOURCES", original):
            sources = adapter.sources_for_date("2026-08-27")
        self.assertEqual(
            sources[0],
            ("SITUATION_ROOM", "DISCOVERY_ONLY", "https://situationroom.space/briefing/2026-08-27"),
        )
        self.assertEqual(sources[1], original[1])

    def test_direct_daily_page_is_itself_the_discovery_candidate(self):
        parser = adapter.owner.PageParser()
        parser.feed("<html><head><title>Bitcoin liquidity briefing</title></head></html>")
        rows = list(adapter.direct_daily_candidate_links(
            "SITUATION_ROOM",
            "https://situationroom.space/briefing/2026-08-27",
            parser,
        ))
        self.assertEqual(rows, [(
            "https://situationroom.space/briefing/2026-08-27",
            "Bitcoin liquidity briefing",
        )])

    def test_non_situation_room_sources_keep_v1_candidate_logic(self):
        parser = adapter.owner.PageParser()
        parser.feed('<html><a href="/newsroom/press-releases/2026-test">crypto asset regulation</a></html>')
        rows = list(adapter.direct_daily_candidate_links(
            "SEC",
            "https://www.sec.gov/newsroom/press-releases",
            parser,
        ))
        self.assertEqual(len(rows), 1)
        self.assertIn("/newsroom/press-releases/2026-test", rows[0][0])

    def test_dated_discovery_without_timestamp_cannot_be_silently_no_event(self):
        discovery = {
            "source_id": "SITUATION_ROOM",
            "source_role": "DISCOVERY_ONLY",
            "title": "Bitcoin liquidity briefing",
            "url": "https://situationroom.space/briefing/2026-08-27",
            "event_time_utc": None,
            "event_time_precision": "UNRESOLVED",
            "verification_status": "DISCOVERY_UNVERIFIED",
        }
        result = {
            "daily_result": "NO_NEW_MATERIAL_CATALYST",
            "run_status": "PASS",
            "unverified_discoveries": [discovery],
            "current_unverified_discoveries": [],
        }
        adapter.apply_dated_discovery_fail_closed(result, "2026-08-27")
        self.assertEqual(result["daily_result"], "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY")
        self.assertEqual(result["run_status"], "DEGRADED")
        self.assertEqual(len(result["current_unverified_discoveries"]), 1)
        self.assertEqual(
            result["current_unverified_discoveries"][0]["discovery_date_basis"],
            "DETERMINISTIC_DATED_SOURCE_URL",
        )
        self.assertIsNone(result["current_unverified_discoveries"][0]["event_time_utc"])

    def test_situation_room_retrieval_failure_with_healthy_primaries_matches_live_gate(self):
        result = {
            "daily_result": "NO_NEW_MATERIAL_CATALYST",
            "run_status": "PASS",
            "source_coverage": {
                "primary_pass": 5,
                "primary_total": 5,
                "receipts": [
                    {
                        "source_id": "SITUATION_ROOM",
                        "role": "DISCOVERY_ONLY",
                        "status": "FAIL",
                        "error_class": "URLError",
                    },
                    {"source_id": "SEC", "role": "PRIMARY", "status": "PASS"},
                ],
            },
        }
        adapter.apply_situation_room_retrieval_fail_closed(result)
        self.assertEqual(result["daily_result"], "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY")
        self.assertEqual(result["run_status"], "DEGRADED")
        self.assertGreaterEqual(result["source_coverage"]["primary_pass"], 3)

    def test_successful_situation_room_retrieval_preserves_clean_no_event(self):
        result = {
            "daily_result": "NO_NEW_MATERIAL_CATALYST",
            "run_status": "PASS",
            "source_coverage": {
                "primary_pass": 5,
                "primary_total": 5,
                "receipts": [
                    {"source_id": "SITUATION_ROOM", "role": "DISCOVERY_ONLY", "status": "PASS"},
                ],
            },
        }
        adapter.apply_situation_room_retrieval_fail_closed(result)
        self.assertEqual(result["daily_result"], "NO_NEW_MATERIAL_CATALYST")
        self.assertEqual(result["run_status"], "PASS")

    def test_run_persists_retrieval_provenance_before_single_write(self):
        candidate = {
            "contract": "SITUATION_ROOM_DAILY_OWNER_v1",
            "authority": "RESEARCH_ONLY_NON_CANONICAL",
            "run_id": "SRDO_test",
            "observation_date_utc": "2026-08-27",
            "detection_time_utc": "2026-08-27T08:00:00Z",
            "run_status": "PASS",
            "daily_result": "NO_NEW_MATERIAL_CATALYST",
            "source_coverage": {
                "primary_pass": 5,
                "primary_total": 5,
                "receipts": [{"source_id": "SITUATION_ROOM", "role": "DISCOVERY_ONLY", "status": "PASS"}],
            },
            "events": [],
            "unverified_discoveries": [],
            "current_unverified_discoveries": [],
            "unresolved_candidates": [],
            "market_reaction_observations": [],
            "market_reaction_separate_from_event": True,
            "shared_row_tournament_eligible": False,
            "retroactive_candidate_eligibility": False,
            "canonical_effect": False,
            "market_state_effect": False,
            "portfolio_effect": False,
            "situation_room_role": "DISCOVERY_ONLY",
        }
        with patch.object(adapter.owner, "run", return_value=candidate), \
             patch.object(adapter.owner, "write_outputs", return_value={"status": "WROTE_INCOMING_RECORD", "authoritative_run_id": "SRDO_test"}) as writer:
            out = adapter.run(Path("/tmp/situation-room-test"), "2026-08-27", timeout=1)
        self.assertEqual(out["retrieval"]["strategy"], "DETERMINISTIC_STATIC_DAILY_BRIEFING")
        self.assertTrue(out["retrieval"]["dynamic_archive_shell_not_required"])
        self.assertEqual(
            out["retrieval"]["situation_room_daily_url"],
            "https://situationroom.space/briefing/2026-08-27",
        )
        writer.assert_called_once()
        persisted = writer.call_args.args[1]
        self.assertEqual(persisted["retrieval"], out["retrieval"])
        self.assertEqual(out["persistence_status"], "WROTE_INCOMING_RECORD")
        self.assertEqual(out["authoritative_run_id"], "SRDO_test")


    def test_generic_pass_cannot_mask_static_fail_closed_result_in_real_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generic = {
                "contract": "SITUATION_ROOM_DAILY_OWNER_v1",
                "authority": "RESEARCH_ONLY_NON_CANONICAL",
                "run_id": "GENERIC",
                "observation_date_utc": "2026-08-27",
                "detection_time_utc": "2026-08-27T09:00:00Z",
                "run_status": "PASS",
                "daily_result": "NO_NEW_MATERIAL_CATALYST",
                "events": [],
                "situation_room_role": "DISCOVERY_ONLY",
            }
            adapter.owner.write_outputs(root, generic)
            candidate = {
                "contract": "SITUATION_ROOM_DAILY_OWNER_v1",
                "authority": "RESEARCH_ONLY_NON_CANONICAL",
                "run_id": "STATIC",
                "observation_date_utc": "2026-08-27",
                "detection_time_utc": "2026-08-27T08:00:00Z",
                "run_status": "DEGRADED",
                "daily_result": "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY",
                "source_coverage": {
                    "primary_pass": 5,
                    "primary_total": 5,
                    "receipts": [{"source_id": "SITUATION_ROOM", "role": "DISCOVERY_ONLY", "status": "FAIL"}],
                },
                "events": [],
                "unverified_discoveries": [],
                "current_unverified_discoveries": [],
                "unresolved_candidates": [],
                "market_reaction_observations": [],
                "market_reaction_separate_from_event": True,
                "shared_row_tournament_eligible": False,
                "retroactive_candidate_eligibility": False,
                "canonical_effect": False,
                "market_state_effect": False,
                "portfolio_effect": False,
                "situation_room_role": "DISCOVERY_ONLY",
            }
            with patch.object(adapter.owner, "run", return_value=candidate):
                out = adapter.run(root, "2026-08-27", timeout=1)
            durable = json.loads((root / "2026/08/2026-08-27.json").read_text())
            self.assertEqual(out["persistence_status"], "WROTE_INCOMING_RECORD")
            self.assertEqual(durable["run_id"], "STATIC")
            self.assertEqual(durable["daily_result"], "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY")
            self.assertEqual(durable["collection_route"], "SITUATION_ROOM_STATIC_DATED_OWNER_v1")
            self.assertEqual(durable["retrieval"]["strategy"], "DETERMINISTIC_STATIC_DAILY_BRIEFING")

    def test_primary_source_insufficiency_remains_unknown_and_degraded(self):
        result = {
            "daily_result": "UNKNOWN_DUE_TO_SOURCE_FAILURE",
            "run_status": "DEGRADED",
            "source_coverage": {
                "primary_pass": 2,
                "primary_total": 5,
                "receipts": [
                    {"source_id": "SITUATION_ROOM", "role": "DISCOVERY_ONLY", "status": "FAIL"},
                    {"source_id": "SEC", "role": "PRIMARY", "status": "PASS"},
                    {"source_id": "TREASURY", "role": "PRIMARY", "status": "PASS"},
                ],
            },
        }
        adapter.apply_situation_room_retrieval_fail_closed(result)
        self.assertEqual(result["daily_result"], "UNKNOWN_DUE_TO_SOURCE_FAILURE")
        self.assertEqual(result["run_status"], "DEGRADED")
        self.assertLess(result["source_coverage"]["primary_pass"], 3)

    # NEWS1888_STATIC_DATED_SECOND_FETCH_FALSE_NO_EVENT (signature c92177f7748b9b84cd33):
    # the dated briefing landing succeeds but its second (detail) retrieval fails.

    DATED = "2026-11-17"
    DATED_URL = "https://situationroom.space/briefing/2026-11-17"
    RELEVANT_BRIEFING = b"<html><head><title>Bitcoin liquidity briefing</title></head></html>"

    def fetch_result(self, url, body=b"<html><title>Index</title></html>", status="PASS"):
        return adapter.owner.FetchResult(
            url=url,
            status=status,
            http_status=200 if status == "PASS" else None,
            fetched_at_utc="2026-11-17T08:00:00Z",
            body=body if status == "PASS" else b"",
            error=None if status == "PASS" else "TimeoutError",
            retrieval_end_utc="2026-11-17T08:00:01Z",
        )

    def run_static(self, root, dated_responses, extra=None):
        """Real adapter.run + real owner.run + real writer; only owner.fetch is faked (no network)."""
        calls = []
        responses = list(dated_responses)

        def fake_fetch(url, timeout=15):
            calls.append(url)
            if url == self.DATED_URL:
                return responses.pop(0)
            if extra and url in extra:
                return extra[url]
            return self.fetch_result(url)

        with patch.object(adapter.owner, "fetch", fake_fetch):
            out = adapter.run(root, self.DATED, timeout=1)
        return out, calls

    def test_full_run_dated_detail_fetch_failure_cannot_persist_no_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out, calls = self.run_static(root, [
                self.fetch_result(self.DATED_URL, self.RELEVANT_BRIEFING),
                self.fetch_result(self.DATED_URL, status="FAIL"),
            ])
            self.assertEqual(calls.count(self.DATED_URL), 2)
            durable = json.loads((root / "2026/11/2026-11-17.json").read_text())
            latest = json.loads((root / "LATEST.json").read_text())
            for row in (out, durable, latest):
                self.assertEqual(row["daily_result"], "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY")
                self.assertEqual(row["run_status"], "DEGRADED")
            self.assertEqual(out["persistence_status"], "WROTE_INCOMING_RECORD")
            coverage = durable["source_coverage"]
            self.assertEqual((coverage["primary_pass"], coverage["primary_total"]), (6, 6))
            landing = next(r for r in coverage["receipts"] if r["source_id"] == "SITUATION_ROOM")
            self.assertEqual(landing["status"], "PASS")
            # The failed detail row and its receipt are preserved, never verified or dated.
            [failed] = durable["unverified_discoveries"]
            self.assertEqual(failed["verification_status"], "DISCOVERY_FETCH_FAILED")
            self.assertEqual(failed["url"], self.DATED_URL)
            self.assertEqual(failed["source_receipt"]["status"], "FAIL")
            self.assertEqual(failed["source_receipt"]["error_class"], "TimeoutError")
            self.assertIsNone(failed["event_time_utc"])
            self.assertEqual(failed["event_time_precision"], "UNRESOLVED")
            self.assertNotIn("discovery_date_basis", failed)
            self.assertEqual(durable["events"], [])
            self.assertEqual(durable["current_unverified_discoveries"], [])
            for flag in ("canonical_effect", "market_state_effect", "portfolio_effect"):
                self.assertFalse(durable[flag])
            self.assertFalse((root / "EVENT_LEDGER.jsonl").read_text().strip())

    def test_full_run_successful_irrelevant_detail_preserves_clean_no_event(self):
        neutral = b"<html><head><title>Daily notes</title></head></html>"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out, _ = self.run_static(root, [
                self.fetch_result(self.DATED_URL, neutral),
                self.fetch_result(self.DATED_URL, neutral),
            ])
            latest = json.loads((root / "LATEST.json").read_text())
        for row in (out, latest):
            self.assertEqual(row["daily_result"], "NO_NEW_MATERIAL_CATALYST")
            self.assertEqual(row["run_status"], "PASS")
        self.assertEqual(out["unverified_discoveries"], [])

    def test_full_run_verified_primary_event_survives_dated_detail_failure(self):
        sec_landing = "https://www.sec.gov/newsroom/press-releases"
        sec_item = "https://www.sec.gov/newsroom/press-releases/2026-99-crypto-assets"
        extra = {
            sec_landing: self.fetch_result(
                sec_landing,
                b'<html><a href="/newsroom/press-releases/2026-99-crypto-assets">SEC regulation crypto</a></html>',
            ),
            sec_item: self.fetch_result(
                sec_item,
                b'<html><head><title>SEC proposes Regulation Crypto Assets</title>'
                b'<meta property="article:published_time" content="2026-11-17T15:30:00Z"></head></html>',
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            out, _ = self.run_static(Path(tmp), [
                self.fetch_result(self.DATED_URL, self.RELEVANT_BRIEFING),
                self.fetch_result(self.DATED_URL, status="FAIL"),
            ], extra)
        self.assertEqual(out["daily_result"], "MATERIAL_CATALYSTS_FOUND")
        [event] = out["events"]
        self.assertEqual(event["event_time_utc"], "2026-11-17T15:30:00Z")
        self.assertEqual(event["event_time_precision"], "TIMESTAMP")
        self.assertEqual(event["verification_status"], "PRIMARY_SOURCE_VERIFIED")
        self.assertEqual(event["causal_authority"], "NONE")
        self.assertEqual(out["authority"], "RESEARCH_ONLY_NON_CANONICAL")
        self.assertFalse(out["canonical_effect"])
        self.assertEqual(out["unverified_discoveries"][0]["verification_status"], "DISCOVERY_FETCH_FAILED")

    def fetch_failed_result(self, url, daily_result="NO_NEW_MATERIAL_CATALYST", run_status="PASS"):
        return {
            "daily_result": daily_result,
            "run_status": run_status,
            "unverified_discoveries": [{
                "source_id": "SITUATION_ROOM",
                "source_role": "DISCOVERY_ONLY",
                "url": url,
                "title": "Bitcoin liquidity briefing",
                "event_time_utc": None,
                "event_time_precision": "UNRESOLVED",
                "verification_status": "DISCOVERY_FETCH_FAILED",
                "source_receipt": {"source_id": "SITUATION_ROOM", "status": "FAIL"},
            }],
            "current_unverified_discoveries": [],
        }

    def test_dated_detail_fetch_failure_helper_fails_closed_without_promotion(self):
        result = self.fetch_failed_result(self.DATED_URL)
        adapter.apply_dated_discovery_fail_closed(result, self.DATED)
        self.assertEqual(result["daily_result"], "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY")
        self.assertEqual(result["run_status"], "DEGRADED")
        self.assertEqual(result["current_unverified_discoveries"], [])
        self.assertIsNone(result["unverified_discoveries"][0]["event_time_utc"])
        self.assertEqual(result["unverified_discoveries"][0]["verification_status"], "DISCOVERY_FETCH_FAILED")

    def test_foreign_or_other_date_fetch_failure_is_not_todays_dated_discovery(self):
        for url in (
            "https://situationroom.space/briefing/2026-11-18",
            "https://situationroom.space/briefing/2026-11-16",
            "https://example.com/briefing/2026-11-17",
        ):
            with self.subTest(url=url):
                result = self.fetch_failed_result(url)
                adapter.apply_dated_discovery_fail_closed(result, self.DATED)
                self.assertEqual(result["daily_result"], "NO_NEW_MATERIAL_CATALYST")
                self.assertEqual(result["run_status"], "PASS")
                self.assertEqual(result["current_unverified_discoveries"], [])

    def test_dated_detail_fetch_failure_keeps_stronger_verdicts(self):
        for daily_result, run_status in (
            ("UNKNOWN_DUE_TO_SOURCE_FAILURE", "DEGRADED"),
            ("COLLECTOR_FAILURE", "DEGRADED"),
            ("MATERIAL_CATALYSTS_FOUND", "PASS"),
            ("REVIEW_REQUIRED_UNRESOLVED_CANDIDATES", "DEGRADED"),
        ):
            with self.subTest(daily_result=daily_result):
                result = self.fetch_failed_result(self.DATED_URL, daily_result, run_status)
                adapter.apply_dated_discovery_fail_closed(result, self.DATED)
                self.assertEqual(result["daily_result"], daily_result)
                self.assertEqual(result["run_status"], run_status)


if __name__ == "__main__":
    unittest.main()
