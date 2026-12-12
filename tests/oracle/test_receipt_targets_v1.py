"""Offline tests: ORACLE #722 R3, due (binding, publication) targets from the existing receipt reader.

receipt_targets_v1 composes the consumer's own functions read-only
(_receipt_frozen_targets, _oracle_time, oracle_settlement_binding); the consumer
module is not edited. Its selection must equal the consumer's receipt_followup
selection, stderr included, on the five collections of candidate CP040
(#2479/7539856981): normal, duplicate, malformed with ordinary comments,
conflicting receipts, empty. Then the R2 + R3 + producer composition runs end to
end through the owner transport (fake urlopen), the custody verifier and the
existing owner reader, to MATURED. SYNTHETIC fixtures only; network tripwired.
"""
from __future__ import annotations

import copy
import hashlib
import inspect
import io
import json
from contextlib import redirect_stderr
from datetime import timedelta
from unittest import mock

from scripts.learning import forecast_settlement_price_owner as owner
from scripts.learning import strategic_compass_outcomes as scm
from scripts.oracle import custody_receipt_v1 as cr
from scripts.oracle import receipt_targets_v1 as rt
from scripts.oracle import settlement_producer_v1 as sp
from tests.oracle import synthetic_chain_v1 as syn
from tests.oracle.test_owner_kline_source_v1 import FakeUrlopen, kline_bytes

ROOT = syn.ROOT
SOURCE = ROOT / "scripts/oracle/receipt_targets_v1.py"
# The consumer's selection code this module mirrors (main 44401bed / cd2c6949, blob afa49667).
# A change in the consumer fails here first, so the parity below is re-reviewed, never assumed.
PINNED_SELECTION = {
    "receipt_followup": "cbd90a56c34c42151d51878407a81bf89018613a59c53b015131742a9e73f762",
    "_oracle_time": "654647dbfc9f88f4fc122819bff30db1cf3aed6fe542ea5ed315ff854397d156",
}


class ReceiptCase(syn.ChainCase):
    def setUp(self):
        super().setUp()
        self.c = self.chain()
        self.cutoff = syn.at(self.c.run_fx["producer_step"][0])
        with self.c.consumer_transport():
            self.cohort = scm._receipt_frozen_targets(self.repo, self.c.publication, self.c.as_of)

    def key(self, asset, days):
        return self.cohort["targets"][asset][str(days)]["identity"]["target_key"]

    def binding_for(self, asset, days):
        return scm.oracle_settlement_binding(self.cohort, self.cohort["targets"][asset][str(days)])

    def comment(self, **changes):
        comment = copy.deepcopy(self.c.publication)
        comment.update(changes)
        return comment

    def collections(self):
        pub = self.c.publication
        conflicting = self.comment(id=pub["id"] + 1)
        malformed = self.comment(body="<!-- CN_MONDAY_PAGES_DELIVERY_v1:2026-W51 -->\nnot a receipt\n")
        ordinary = self.comment(body="An ordinary comment.")
        return {
            "normal": [pub],
            "duplicate": [pub, copy.deepcopy(pub)],
            "malformed_and_ordinary": [malformed, ordinary, None, pub],
            "conflicting": [pub, conflicting],
            "empty": [],
        }


class ParityTests(ReceiptCase):
    """Same selection as the consumer's own receipt_followup, same stderr, same order."""

    def owner_selection(self, comments, now):
        calls = []

        def record(repo, cohort, bound, *, as_of, authenticated_custody=None):
            calls.append((copy.deepcopy(cohort), copy.deepcopy(bound), as_of))
            return {"recorded": bound["identity"]["target_key"]}
        err = io.StringIO()
        with self.c.consumer_transport(), mock.patch.object(scm, "settle_receipt_target", side_effect=record), \
                redirect_stderr(err):
            rows = scm.receipt_followup(self.repo, now, comments)
        self.assertEqual(rows, [{"recorded": b["identity"]["target_key"]} for _, b, _ in calls])
        return calls, err.getvalue()

    def oracle_selection(self, comments, now):
        err = io.StringIO()
        with self.c.consumer_transport(), redirect_stderr(err):
            selected = rt.receipt_due_candidates(self.repo, now, comments)
        return selected, err.getvalue()

    def test_selection_and_stderr_equal_the_consumer_on_five_collections(self):
        nows = {"none_due": syn.at("2026-12-20T00:00:00Z"), "as_of": self.c.as_of,
                "later": syn.at("2027-01-12T00:00:00Z")}
        seen_counts = set()
        for name, comments in self.collections().items():
            for label, now in nows.items():
                with self.subTest(collection=name, now=label):
                    expected, expected_err = self.owner_selection(comments, now)
                    selected, err = self.oracle_selection(comments, now)
                    self.assertEqual([(cohort, bound, now) for cohort, bound, _ in selected], expected)
                    self.assertEqual(err, expected_err)
                    for cohort, _, comment in selected:      # the original comment object, kept with its cohort
                        self.assertIn(comment, comments)
                        self.assertTrue(any(comment is c for c in comments))
                        self.assertEqual(comment["id"], cohort["receipt_id"])
                    seen_counts.add((name, label, len(selected), err))
        # The collections do exercise every branch (otherwise parity would be vacuous).
        self.assertIn(("normal", "as_of", 3, ""), seen_counts)
        self.assertIn(("normal", "later", 9, ""), seen_counts)
        self.assertIn(("duplicate", "as_of", 3, ""), seen_counts)
        self.assertIn(("conflicting", "as_of", 0, "ORACLE_RECEIPT_CONFLICT\n"), seen_counts)
        self.assertIn(("malformed_and_ordinary", "as_of", 3,
                       "ORACLE_RECEIPT_UNAVAILABLE:ValueError\nORACLE_RECEIPT_UNAVAILABLE:AttributeError\n"), seen_counts)
        self.assertIn(("empty", "as_of", 0, ""), seen_counts)
        self.assertIn(("normal", "none_due", 0, ""), seen_counts)

    def test_a_target_key_in_two_weeks_is_selected_once_like_the_consumer(self):
        # Two receipts for different weeks that carry the same target keys: no conflict
        # (different weeks), but the consumer settles each key once, from the earliest week.
        pub = self.c.publication
        later = self.comment(id=pub["id"] + 7)
        later_cohort = {**copy.deepcopy(self.cohort), "week": "2026-W52", "receipt_id": later["id"]}
        cohorts = {pub["id"]: self.cohort, later["id"]: later_cohort}

        def frozen(repo, comment, now):
            return copy.deepcopy(cohorts[comment["id"]])
        comments = [later, pub]                            # list order is not week order
        with mock.patch.object(scm, "_receipt_frozen_targets", side_effect=frozen):
            for now in (self.c.as_of, syn.at("2027-01-12T00:00:00Z")):
                with self.subTest(now=now.isoformat()):
                    expected, expected_err = self.owner_selection(comments, now)
                    selected, err = self.oracle_selection(comments, now)
                    self.assertEqual([(cohort, bound, now) for cohort, bound, _ in selected], expected)
                    self.assertEqual(err, expected_err)
                    keys = [bound["identity"]["target_key"] for _, bound, _ in selected]
                    self.assertEqual(len(keys), len(set(keys)))
                    self.assertTrue(all(cohort["week"] == "2026-W51" and comment is pub
                                        for cohort, _, comment in selected))
            self.assertEqual(len(selected), 9)

    def test_duplicate_keeps_the_last_identical_comment(self):
        pub, again = self.c.publication, copy.deepcopy(self.c.publication)
        selected, _ = self.oracle_selection([pub, again], self.c.as_of)
        self.assertTrue(all(comment is again for _, _, comment in selected))

    def test_source_failure_isolation_equals_the_consumer(self):
        comments = [self.c.publication]
        with mock.patch.object(scm, "_receipt_api", side_effect=LookupError("down")):
            calls = []
            err_owner, err_oracle = io.StringIO(), io.StringIO()
            with mock.patch.object(scm, "_historical_bytes", side_effect=lambda r, c, rel: self.c.historical[rel]), \
                    mock.patch.object(scm, "_receipt_ancestor", return_value=None), \
                    mock.patch.object(scm, "settle_receipt_target", side_effect=lambda *a, **k: calls.append(a)), \
                    redirect_stderr(err_owner):
                scm.receipt_followup(self.repo, self.c.as_of, comments)
            with mock.patch.object(scm, "_historical_bytes", side_effect=lambda r, c, rel: self.c.historical[rel]), \
                    mock.patch.object(scm, "_receipt_ancestor", return_value=None), redirect_stderr(err_oracle):
                selected = rt.receipt_due_candidates(self.repo, self.c.as_of, comments)
        self.assertEqual((calls, selected), ([], []))
        self.assertEqual(err_oracle.getvalue(), err_owner.getvalue())
        self.assertEqual(err_oracle.getvalue(), "ORACLE_RECEIPT_UNAVAILABLE:LookupError\n")

    def test_the_mirrored_consumer_selection_is_pinned(self):
        for name, digest in PINNED_SELECTION.items():
            source = inspect.getsource(getattr(scm, name))
            self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), digest, name)


class SelectionTests(ReceiptCase):
    def select(self, comments=None, cutoff=None):
        with self.c.consumer_transport():
            return rt.select_production_targets(self.repo, cutoff or self.cutoff,
                                                [self.c.publication] if comments is None else comments)

    def due_keys(self):
        return sorted(self.key(asset, 14) for asset in ("BTC", "ETH", "ETHBTC"))

    def assertAccounted(self, selection):
        keys = [b["target_key"] for b, _ in selection["targets"]]
        parts = [keys, selection["already_present"], selection["deferred"], sorted(selection["errors"])]
        flat = [k for part in parts for k in part]
        self.assertEqual(len(flat), len(set(flat)), "a key in two buckets")
        self.assertEqual(sorted(flat), self.due_keys())

    def test_due_targets_are_owner_bindings_with_their_own_publication_comment(self):
        selection = self.select()
        self.assertEqual(selection["targets"], [(self.binding_for(a, 14), self.c.publication)
                                                for a in ("BTC", "ETH", "ETHBTC")])
        self.assertTrue(all(comment is self.c.publication for _, comment in selection["targets"]))
        self.assertEqual((selection["already_present"], selection["deferred"], selection["errors"]), ([], [], {}))
        self.assertEqual(selection["counts"], {"due": 3, "selected": 3, "already_present": 0, "deferred": 0,
                                               "failed": 0})
        self.assertAccounted(selection)

    def test_not_due_targets_are_not_selected(self):
        early = owner.parse_dt(self.binding_for("BTC", 14)["target_at_utc"]) - timedelta(milliseconds=1)
        selection = self.select(cutoff=early)
        self.assertEqual((selection["targets"], selection["counts"]["due"]), ([], 0))

    def test_verified_stored_evidence_is_already_present_and_corrupt_is_an_error(self):
        btc, eth = self.binding_for("BTC", 14), self.binding_for("ETH", 14)
        self.c.write(self.c.produce(btc))
        self.c.write(self.c.produce(eth))
        raw = self.repo / cr.raw_path(eth["target_key"], "ETHUSDT")
        raw.write_bytes(raw.read_bytes().replace(b"10.75", b"10.76"))
        selection = self.select()
        self.assertEqual(selection["already_present"], [btc["target_key"]])
        self.assertEqual(selection["errors"], {eth["target_key"]: "ORACLE_PRODUCER_EXISTING_EVIDENCE_INVALID"})
        self.assertEqual([b["target_key"] for b, _ in selection["targets"]], [self.key("ETHBTC", 14)])
        self.assertAccounted(selection)

    def test_admission_is_recomputed_from_the_comment_and_isolated_per_target(self):
        # Accepted by the consumer's census (it does not read these fields), refused by admission v1.
        for name, changes in (("no_actions_app", {"performed_via_github_app": None}),
                              ("wrong_location", {"html_url": "https://github.com/x/y/issues/1#issuecomment-1"})):
            with self.subTest(case=name):
                selection = self.select([self.comment(**changes)])
                self.assertEqual(selection["targets"], [])
                self.assertEqual(selection["errors"], {k: "ORACLE_PRODUCER_ADMISSION_INVALID" for k in self.due_keys()})
                self.assertAccounted(selection)

    def test_a_binding_failure_is_isolated_to_its_target(self):
        real, bad = scm.oracle_settlement_binding, self.key("ETH", 14)

        def binding(cohort, bound):
            if bound["identity"]["target_key"] == bad:
                raise ValueError("ORACLE_SETTLEMENT_PUBLICATION_MISMATCH")
            return real(cohort, bound)
        with mock.patch.object(scm, "oracle_settlement_binding", side_effect=binding):
            selection = self.select()
        self.assertEqual(selection["errors"], {bad: "ORACLE_PRODUCER_BINDING_INVALID"})
        self.assertEqual(len(selection["targets"]), 2)
        self.assertAccounted(selection)

    def test_capacity_defers_explicitly_and_stored_history_never_starves_new_targets(self):
        with mock.patch.object(sp, "MAX_TARGETS", 2):
            selection = self.select()
            self.assertEqual([b["target_key"] for b, _ in selection["targets"]], self.due_keys()[:2])
            self.assertEqual(selection["deferred"], self.due_keys()[2:])
            self.assertEqual(selection["counts"]["deferred"], 1)
            self.assertAccounted(selection)
            # Once the first is stored and verifies, it no longer takes a slot: nothing is deferred.
            self.c.write(self.c.produce(self.binding_for("BTC", 14)))
            selection = self.select()
            self.assertEqual(selection["already_present"], [self.key("BTC", 14)])
            self.assertEqual([b["target_key"] for b, _ in selection["targets"]], self.due_keys()[1:])
            self.assertEqual(selection["deferred"], [])
            self.assertAccounted(selection)

    def test_oldest_targets_come_first(self):
        later = syn.at("2027-01-05T00:00:00Z")      # 14d and 21d due
        with mock.patch.object(sp, "MAX_TARGETS", 3):
            selection = self.select(cutoff=later)
        self.assertEqual([b["target_key"] for b, _ in selection["targets"]], self.due_keys())
        self.assertEqual(sorted(selection["deferred"]), sorted(self.key(a, 21) for a in ("BTC", "ETH", "ETHBTC")))

    def test_arguments(self):
        self.assertCode("ORACLE_PRODUCER_ARGUMENT_INVALID",
                        lambda: rt.select_production_targets(self.repo, self.cutoff.replace(tzinfo=None), []))


class ProduceFromReceiptsTests(ReceiptCase):
    """R2 + R3 + the producer batch, then the existing custody verifier and owner reader."""

    def setUp(self):
        super().setUp()
        self.reads = 0
        urls = {owner.binance_request(s, owner.parse_dt(self.binding_for(a, 14)["target_at_utc"]))[0]
                for a in ("BTC", "ETH", "ETHBTC") for s in sp.LEGS[a]}
        self.events: list[str] = []
        self.fake = FakeUrlopen({u: kline_bytes(u) for u in urls}, self.events)
        patcher = mock.patch.object(owner.urllib.request, "urlopen", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def clock(self):
        def read():
            self.reads += 1
            return self.cutoff + timedelta(milliseconds=self.reads)
        return sp.AcquisitionClock(self.cutoff, read)

    def run_once(self):
        with self.c.consumer_transport():
            return rt.produce_from_receipts(self.repo, [self.c.publication], cutoff=self.cutoff, clock=self.clock())

    def test_end_to_end_to_matured_and_a_rerun_fetches_nothing(self):
        keys = sorted(self.key(a, 14) for a in ("BTC", "ETH", "ETHBTC"))
        result = self.run_once()
        self.assertEqual(result["statuses"], {k: "CREATED" for k in keys})
        self.assertEqual((result["created"], result["errors"], result["deferred"]), (keys, {}, []))
        self.assertEqual(result["fetches"], 4)                     # BTCUSDT and ETHUSDT, twice each
        self.assertEqual(result["counts"], {"due": 3, "selected": 3, "already_present": 0, "deferred": 0,
                                            "failed": 0, "created": 3})
        self.assertEqual({r[0] for r in self.fake.requests}, {"GET"})
        self.assertTrue(all(r[1].startswith(owner.BINANCE_BASE + "?") for r in self.fake.requests))
        # The run-bound produced list, then custody and settlement of the BTC 14d target.
        manifest = sp.produced_manifest_bytes(result["created"], run_id=self.c.run_fx["run_id"], run_attempt=1)
        self.assertEqual(cr.parse_produced(manifest, run_id=self.c.run_fx["run_id"], run_attempt=1), keys)
        body = self.c.plan_receipt([self.key("BTC", 14)])
        settled = self.c.settle(body)
        self.assertEqual((settled["status"], settled["storage_status"]), ("MATURED", "CREATED"))
        self.assertEqual(settled["actual_close"], 125.5)
        legs = json.loads((self.repo / cr.evidence_path(self.key("BTC", 14))).read_text())["legs"]
        self.assertEqual(legs["BTCUSDT"]["source_retrieved_at_utc"], owner.iso(self.cutoff + timedelta(milliseconds=2)))
        before = len(self.fake.requests)
        again = self.run_once()
        self.assertEqual(again["statuses"], {k: "ALREADY_PRESENT" for k in keys})
        self.assertEqual((again["created"], again["fetches"], len(self.fake.requests)), ([], 0, before))

    def test_a_failed_leg_fails_only_its_targets_with_no_retry(self):
        eth_url = owner.binance_request("ETHUSDT", owner.parse_dt(self.binding_for("ETH", 14)["target_at_utc"]))[0]
        del self.fake.answers[eth_url]
        result = self.run_once()
        btc, eth, ethbtc = (self.key(a, 14) for a in ("BTC", "ETH", "ETHBTC"))
        self.assertEqual(result["statuses"], {btc: "CREATED", eth: "FAILED", ethbtc: "FAILED"})
        self.assertEqual(result["errors"], {eth: "ORACLE_PRODUCER_SOURCE_UNAVAILABLE",
                                            ethbtc: "ORACLE_PRODUCER_SOURCE_UNAVAILABLE"})
        self.assertEqual([r[1] for r in self.fake.requests].count(eth_url), 2)   # once per target, no retry
        self.assertFalse((self.repo / cr.evidence_path(ethbtc)).exists())
        self.assertFalse((self.repo / cr.raw_path(ethbtc, "BTCUSDT")).exists())

    def test_selection_buckets_reach_the_result(self):
        self.c.write(self.c.produce(self.binding_for("BTC", 14)))
        with mock.patch.object(sp, "MAX_TARGETS", 1):
            result = self.run_once()
        btc, eth, ethbtc = (self.key(a, 14) for a in ("BTC", "ETH", "ETHBTC"))
        self.assertEqual(result["statuses"], {btc: "ALREADY_PRESENT", eth: "CREATED", ethbtc: "DEFERRED"})
        self.assertEqual(result["deferred"], [ethbtc])
        self.assertEqual(result["counts"], {"due": 3, "selected": 1, "already_present": 1, "deferred": 1,
                                            "failed": 0, "created": 1})


class BoundaryTests(ReceiptCase):
    def test_no_network_environment_or_cli_in_the_selector(self):
        text = SOURCE.read_text()
        for forbidden in ("urlopen", "urllib", "fetch_bytes", "_receipt_api", "_receipt_documents", "socket",
                          "subprocess", "environ", "getenv", "argparse", "sys.argv"):
            self.assertNotIn(forbidden, text)
