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

    def live_fixture(self, passing, outcome="UNKNOWN_DUE_TO_SOURCE_FAILURE", status="DEGRADED"):
        date = "2026-11-28"
        remaining = passing
        rows = []
        total = 0
        for source_id, role, url in adapter.sources_for_date(date):
            passed = role != "PRIMARY" or remaining > 0
            if role == "PRIMARY":
                total += 1
                remaining -= int(passed)
            rows.append({"source_id": source_id, "role": role, "url": url,
                         "status": "PASS" if passed else "FAIL"})
        return {"observation_date_utc": date, "daily_result": outcome, "run_status": status,
                "source_coverage": {"primary_pass": passing, "primary_total": total, "receipts": rows}}

    def test_live_gate_accepts_verified_partial_as_unknown_only(self):
        for count in range(1, 6):
            with self.subTest(count=count):
                self.assertEqual(adapter.verify_live_owner_outcome(self.live_fixture(count), 78), (count, 6))
        for count in (0, 6):
            with self.subTest(count=count), self.assertRaises(ValueError):
                adapter.verify_live_owner_outcome(self.live_fixture(count), 78)
        for result, code in (
            (self.live_fixture(5), 0),
            (self.live_fixture(5, "UNKNOWN_DUE_TO_SOURCE_FAILURE", "PASS"), 78),
            (self.live_fixture(5, "NO_NEW_MATERIAL_CATALYST", "PASS"), 0),
            (self.live_fixture(5, "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY"), 78),
            (self.live_fixture(0, "COLLECTOR_FAILURE"), 2),
        ):
            with self.subTest(result=result["daily_result"], code=code), self.assertRaises(ValueError):
                adapter.verify_live_owner_outcome(result, code)
        self.assertEqual(adapter.verify_live_owner_outcome(
            self.live_fixture(6, "NO_NEW_MATERIAL_CATALYST", "PASS"), 0), (6, 6))
        self.assertEqual(adapter.verify_live_owner_outcome(
            self.live_fixture(6, "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY"), 78), (6, 6))

    def test_live_gate_rejects_contradictory_counts_and_receipts(self):
        for mutate in (
            lambda c: c.update(primary_pass=4),
            lambda c: c.update(primary_total=7),
            lambda c: c["receipts"].pop(),
            lambda c: c["receipts"].__setitem__(-1, c["receipts"][1]),
            lambda c: c["receipts"][-1].update(role="DISCOVERY_ONLY"),
            lambda c: c["receipts"][-1].update(url="https://example.com/wrong"),
            lambda c: c["receipts"][-1].update(status="PASS"),
        ):
            coverage = (result := self.live_fixture(5))["source_coverage"]
            mutate(coverage)
            with self.assertRaises(ValueError):
                adapter.verify_live_owner_outcome(result, 78)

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


    def test_published_outcome_matches_live_gate_for_mixed_primary_coverage(self):
        date = "2026-11-28"
        clock = f"{date}T20:00:00Z"
        urls = {source: url for source, _, url in adapter.sources_for_date(date)}
        path = "/PressRoom/PressReleases/10000-26"
        article = f"https://www.cftc.gov{path}"
        empty = b"<html><title>Press releases</title></html>"
        listing = f'<html><a href="{path}">CFTC publishes digital asset rule</a></html>'.encode()
        detail = (
            f'<html><title>CFTC publishes digital asset rule</title>'
            f'<meta property="article:published_time" content="{date}T13:00:00Z"></html>'
        ).encode()
        cases = (
            ("partial_with_event", {"SEC"}, True, "UNKNOWN_DUE_TO_SOURCE_FAILURE", "DEGRADED", 78),
            ("partial_without_event", {"SEC"}, False, "UNKNOWN_DUE_TO_SOURCE_FAILURE", "DEGRADED", 78),
            ("full_with_event", set(), True, "MATERIAL_CATALYSTS_FOUND", "PASS", 0),
            ("full_without_event", set(), False, "NO_NEW_MATERIAL_CATALYST", "PASS", 0),
            ("total_failure", set(urls) - {"SITUATION_ROOM"}, False, "COLLECTOR_FAILURE", "DEGRADED", 2),
        )
        for name, failed, has_event, outcome, status, code in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                failures = {urls[src] for src in failed}

                def fake_fetch(url, timeout=15):
                    if url in failures:
                        return adapter.owner.FetchResult(url, "FAIL", None, clock, b"", "HTTPError", clock)
                    content = detail if url == article else listing if has_event and url == urls["CFTC"] else empty
                    return adapter.owner.FetchResult(url, "PASS", 200, clock, content, None, clock)

                root = Path(tmp)
                args = ["situation_room_static_daily_adapter", "--output-root", tmp, "--date-utc", date]
                with patch.object(adapter.owner, "fetch", side_effect=fake_fetch), \
                     patch.object(adapter.owner, "utc_now", return_value=clock), \
                     patch("sys.argv", args), patch("builtins.print"):
                    if code == 0:
                        adapter.main()
                    else:
                        with self.assertRaises(SystemExit) as stopped:
                            adapter.main()
                        self.assertEqual(stopped.exception.code, code)
                latest = json.loads((root / "LATEST.json").read_text())
                dated = json.loads(Path(latest["path"]).read_text())
                self.assertEqual((latest["daily_result"], latest["run_status"]), (outcome, status))
                self.assertEqual((dated["daily_result"], dated["run_status"]), (outcome, status))
                self.assertEqual(latest["run_id"], dated["run_id"])
                self.assertEqual(len(dated["events"]), int(has_event))
                if has_event:
                    event = dated["events"][0]
                    self.assertEqual(event["verification_status"], "PRIMARY_SOURCE_VERIFIED")
                    ledger_event = json.loads((root / "EVENT_LEDGER.jsonl").read_text())
                    self.assertEqual(ledger_event["event_id"], event["event_id"])
                    candidate = json.loads((root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl").read_text())
                    self.assertEqual(candidate["event_id"], event["event_id"])
                    self.assertFalse(candidate["admitted_to_N50"])
                    self.assertFalse(candidate["outcome_scoring_authorized"])
                if code == 2:
                    with self.assertRaises(ValueError):
                        adapter.verify_live_owner_outcome(dated, code)
                else:
                    self.assertEqual(adapter.verify_live_owner_outcome(dated, code), (6 - len(failed), 6))
                self.assertFalse(dated["canonical_effect"])


if __name__ == "__main__":
    unittest.main()
