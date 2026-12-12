"""Offline end-to-end ORACLE chain: one price observation from issuer to settlement.

issuer run (pages_run_id, attempt 1) -> CN publication receipt -> binding (frozen
forecast by hash) -> producer (settlement run_id / run_attempt / job) -> custody
receipt ORACLE_SETTLEMENT_RECEIPT_v1 -> read_verified_oracle_settlement ->
settle_receipt_target -> immutable outcome.

SYNTHETIC fixtures only (tests/oracle/fixtures/SYNTHETIC_ORACLE_CHAIN_v1.json).
Passing here is not production evidence: no real run, comment, price, admission
or settlement exists for any value used. Socket connect and DNS are tripwired.
"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from scripts.learning import forecast_settlement_price_owner as owner
from scripts.learning import strategic_compass_outcomes as scm
from scripts.oracle import custody_receipt_v1 as cr
from scripts.oracle import settlement_producer_v1 as sp
from tests.oracle import synthetic_chain_v1 as syn


ChainCase = syn.ChainCase


class SyntheticFixtureLabelTests(ChainCase):
    def test_fixture_is_labelled_synthetic_in_name_header_and_paths(self):
        doc = syn.load_fixture()
        self.assertIn("SYNTHETIC", syn.FIXTURE_PATH.name)
        self.assertEqual(doc["fixture"], "SYNTHETIC_TEST_ONLY_NOT_PRODUCTION")
        self.assertEqual(tuple(doc["never_written_under"]), syn.PRODUCTION_PATHS)
        self.assertTrue(syn.FIXTURE_PATH.is_relative_to(syn.ROOT / "tests"))

    def test_chain_writes_only_inside_its_temporary_tree(self):
        c = self.chain()
        done = c.run_all()
        written = [done["produced"].evidence_path, *(p for _, p, _ in done["produced"].raw)]
        for relative in written:
            path = (c.repo / relative).resolve()
            self.assertTrue(path.is_file())
            self.assertTrue(path.is_relative_to(self.tmp.resolve()))
            self.assertFalse(path.is_relative_to(syn.ROOT.resolve()))


class EndToEndChainTests(ChainCase):
    def test_one_btc_observation_issuer_to_settled_outcome(self):
        c = self.chain("BTC", 14)
        done = c.run_all()
        cohort, binding, produced, body = done["cohort"], done["binding"], done["produced"], done["body"]

        # hop 1: the issuer's publication run and receipt select this exact frozen week
        self.assertEqual((cohort["week"], cohort["pages_run_id"]), ("2026-W51", c.pages_run["id"]))
        self.assertEqual(cohort["freeze_sha256"], c.freeze_sha)
        # hop 2: the binding names the frozen forecast row by hash, and the issuer's run
        frozen_row = c.frozen_forecast_rows["BTC"]["targets"]["14"]
        self.assertEqual(binding["forecast_sha256"], owner.digest(frozen_row))
        self.assertEqual((binding["pages_run_id"], binding["site_checkout_sha"]),
                         (c.pages_run["id"], c.pages_run["head_sha"]))
        self.assertEqual(binding["target_at_utc"], "2026-12-28T11:00:00Z")
        # hop 3: one observation, the exact closed minute, through the owner request
        url, _ = owner.binance_request("BTCUSDT", owner.parse_dt(binding["target_at_utc"]))
        self.assertEqual(c.source.calls, [url])
        self.assertEqual(done["write_status"], "CREATED")
        evidence = json.loads(produced.evidence_bytes)
        self.assertEqual(evidence["legs"]["BTCUSDT"]["source_candle_open_utc"], "2026-12-28T10:59:00Z")
        self.assertEqual(evidence["legs"]["BTCUSDT"]["source_candle_close_utc"], "2026-12-28T10:59:59.999000Z")
        self.assertEqual(evidence["admission"], {"receipt_id": c.publication["id"],
                                                 "receipt_sha256": cr._sha256(c.publication["body"].encode())})
        # hop 4: the receipt names the settlement run, attempt and job, and verifies
        receipt = cr.parse_settlement_receipt(body)
        self.assertEqual((receipt["run_id"], receipt["run_attempt"], receipt["job"], receipt["event"]),
                         (c.run_fx["run_id"], 1, "mature", "schedule"))
        self.assertEqual(receipt["binding_sha256"], owner.digest(binding))
        api = c.api(body)
        result = cr.verify_settlement_receipt(c.receipt_comment(body), api, syn.EXPECTED, binding=binding,
                                              snapshot=c.snapshot(), as_of=c.as_of)
        self.assertEqual((result.run_id, result.run_attempt, result.job_id),
                         (c.run_fx["run_id"], 1, c.run_fx["job_id"]))
        self.assertIn(f"actions/runs/{c.pages_run['id']}", api.calls)
        # hop 5a: the original owner reader accepts the custody pins and returns the exact bytes
        owner_receipt, raw = c.owner_read(binding, body)
        self.assertEqual(owner.canon(owner_receipt), produced.evidence_bytes)
        self.assertEqual(raw, produced.raw_by_symbol())
        # hop 5b: the existing consumer settles and stores the outcome once
        outcome = c.settle(body, cohort)
        self.assertEqual((outcome["status"], outcome["storage_status"]), ("MATURED", "CREATED"))
        self.assertEqual(outcome["actual_close"], 125.5)
        self.assertEqual(outcome["settlement_evidence_sha256"], evidence["evidence_sha256"])
        self.assertEqual(outcome["forecast"], frozen_row)
        stored = c.outcome_path(cohort).read_bytes()
        self.assertEqual(json.loads(stored)["publication_binding"], binding)
        again = c.settle(body, cohort)
        self.assertEqual(again["storage_status"], "DUPLICATE_NOOP")
        self.assertEqual(c.outcome_path(cohort).read_bytes(), stored)

    def test_two_leg_ethbtc_target_settles_as_a_synchronized_ratio(self):
        c = self.chain("ETHBTC", 14)
        done = c.run_all()
        self.assertEqual(sorted(json.loads(done["produced"].evidence_bytes)["legs"]), ["BTCUSDT", "ETHUSDT"])
        self.assertTrue(all("symbol=ETHBTC" not in call for call in c.source.calls))
        outcome = c.settle(done["body"], done["cohort"])
        self.assertEqual(outcome["status"], "MATURED")
        self.assertAlmostEqual(outcome["actual_close"], 10.75 / 125.5)

    def test_receipt_followup_settles_exactly_the_produced_target(self):
        c = self.chain("BTC", 14)
        done = c.run_all()
        with c.consumer_transport(), c.plumbed_owner(done["body"]):
            rows = scm.receipt_followup(c.repo, c.as_of, [c.publication])
        self.assertEqual([r["target_key"] for r in rows if r["status"] == "MATURED"], [done["binding"]["target_key"]])
        self.assertTrue(all(r["status"] == "PENDING_ORIGINAL_SOURCE_ADMISSION" for r in rows if r["status"] != "MATURED"))
        self.assertEqual(len(list((c.repo / scm.ROOT / "outcomes/exact_targets_v2").iterdir())), 1)

    def test_without_custody_the_same_evidence_settles_nothing(self):
        c = self.chain("BTC", 14)
        done = c.run_all()
        self.assertIsNone(owner.read_verified_oracle_settlement(c.repo, done["binding"], as_of=c.as_of))
        with c.consumer_transport():
            rows = scm.receipt_followup(c.repo, c.as_of, [c.publication])
        self.assertTrue(rows and all(r["status"] == "PENDING_ORIGINAL_SOURCE_ADMISSION" for r in rows))
        self.assertFalse((c.repo / scm.ROOT / "outcomes").exists())

    def test_producer_matches_the_original_owner_source_observation(self):
        # Same bytes through owner.source_observation(fixture_dir) give the same request, candle and close.
        c = self.chain("ETHBTC", 14)
        binding = c.binding()
        produced = c.produce(binding)
        target = owner.parse_dt(binding["target_at_utc"])
        fixtures = self.tmp / "owner-fixtures"
        fixtures.mkdir()
        evidence = json.loads(produced.evidence_bytes)
        for symbol, _, payload in produced.raw:
            (fixtures / f"BINANCE_SPOT_1M__{symbol}.json").write_bytes(payload)
            raw, url, obs = owner.source_observation(owner.SUPPORTED[f"spot.{symbol}.close"], target, fixtures)
            leg = evidence["legs"][symbol]
            self.assertEqual((raw, url), (payload, leg["source_request_url"]))
            self.assertEqual((obs["candle_open_utc"], obs["candle_close_utc"], obs["source"]),
                             (leg["source_candle_open_utc"], leg["source_candle_close_utc"], leg["source_id"]))


# --------------------------------------------------------------------------------------------- rejections
def _produce_fails(code, mutate_source=None, mutate_binding=None, as_of_shift=None):
    def run(case):
        c = case.chain("BTC", 14)
        binding = c.binding()
        if mutate_binding:
            binding = mutate_binding(copy.deepcopy(binding))
        if mutate_source:
            mutate_source(c)
        as_of = c.produce_as_of + (as_of_shift or timedelta(0))
        case.assertCode(code, lambda: sp.produce_oracle_settlement(binding, c.publication, c.source,
                                                                   as_of=as_of))
        case.assertFalse((c.repo / cr.EVIDENCE_ROOT).exists())
    return run


def _settle_fails(code, mutate, asset="BTC"):
    """Full chain; the mutation is applied after production, then the existing consumer
    must record exactly `code` as its pending reason and store nothing."""
    def run(case):
        c = case.chain(asset, 14)
        done = c.run_all()
        state = {"binding": done["binding"], "body": done["body"], "cohort": done["cohort"]}
        mutate(c, state)
        case.assertCode(code, lambda: c.owner_read(state["binding"], state["body"]))
        cohort = copy.deepcopy(state["cohort"])
        for key in ("receipt_id", "week", "pages_run_id", "site_checkout_sha"):
            cohort[key] = state["binding"][key]
        bound = cohort["targets"][asset]["14"]
        if state["binding"]["forecast_sha256"] != done["binding"]["forecast_sha256"]:
            bound["forecast"] = state.get("forecast", bound["forecast"])
        with c.plumbed_owner(state["body"]):
            out = scm.settle_receipt_target(c.repo, cohort, bound, as_of=c.as_of)
        case.assertEqual((out["status"], out.get("reason")), ("PENDING_ORIGINAL_SOURCE_ADMISSION", code))
        case.assertFalse((c.repo / scm.ROOT / "outcomes").exists())
    return run


def _rerun_attempt_two(c, s):
    c.settlement_run["run_attempt"] = 2


def _receipt_from_attempt_two(c, s):
    c.run_fx = dict(c.run_fx, run_attempt=2)
    c.settlement_run["run_attempt"] = 2
    c.mature_job["run_attempt"] = 2
    receipt = cr.parse_settlement_receipt(s["body"])
    s["body"] = cr._render(dict(receipt, run_attempt=2))


def _evidence_from_an_earlier_run(c, s):
    # The evidence (and its receipt) were produced by run R; a later run R' re-posts a receipt naming itself.
    later = {"run_started_at": "2026-12-28T12:27:10Z", "job_started_at": "2026-12-28T12:28:00Z",
             "receipt_step": ["2026-12-28T12:32:10Z", "2026-12-28T12:32:20Z"], "job_completed_at": "2026-12-28T12:33:05Z",
             "run_updated_at": "2026-12-28T12:33:05Z"}
    c.settlement_run.update(run_started_at=later["run_started_at"], updated_at=later["run_updated_at"])
    c.mature_job.update(started_at=later["job_started_at"], completed_at=later["job_completed_at"])
    c.mature_job["steps"][-1].update(started_at=later["receipt_step"][0], completed_at=later["receipt_step"][1])
    c.receipt_fx = dict(c.receipt_fx, posted_at="2026-12-28T12:32:15Z")
    c.as_of = c.as_of + timedelta(hours=1)


def _receipt_names_an_earlier_run(c, s):
    c.receipt_fx = dict(c.receipt_fx, posted_at="2026-12-28T12:32:15Z")
    c.as_of = c.as_of + timedelta(hours=1)


def _replayed_second_bot_receipt(c, s):
    c.extra_receipts.append(syn.bot_comment(c.receipt_fx["comment_id"] + 1, syn.EXPECTED.receipt_issue, s["body"],
                                            syn.at(c.receipt_fx["posted_at"]) + timedelta(minutes=50)))


def _edit_receipt(change):
    def mutate(c, s):
        receipt = cr.parse_settlement_receipt(s["body"])
        s["body"] = cr._render(change(dict(receipt)))
    return mutate


def _raw_tampered_after_receipt(c, s):
    path = c.repo / cr.raw_path(s["binding"]["target_key"], "BTCUSDT")
    path.write_bytes(path.read_bytes().replace(b'"125.5"', b'"126.5"', 1))


def _previous_minute(response):
    row = json.loads(response.raw)[0]
    row[0], row[6] = row[0] - 60_000, row[6] - 60_000
    return sp.KlineResponse(response.request_url, json.dumps([row]).encode(), response.retrieved_at)


def _forecast_changed_after_production(c, s):
    frozen = s["cohort"]["targets"]["BTC"]["14"]["forecast"]
    other = dict(frozen, flat_baseline=frozen["flat_baseline"] * 1.01)   # still a valid row, different hash
    s["forecast"] = other
    s["binding"] = dict(s["binding"], forecast_sha256=owner.digest(other))


def _body_without(field):
    def mutate(c, s):
        receipt = cr.parse_settlement_receipt(s["body"])
        del receipt[field]
        s["body"] = (cr.receipt_marker(receipt["target_key"]) + "\n\n~~~json\n"
                     + json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n~~~\n")
    return mutate


def _body_duplicate_key(c, s):
    s["body"] = s["body"].replace('{"admission"', '{"run_attempt":1,"admission"', 1)


REJECTIONS = {
    # wrong issuer: workflow, repository, ref (settlement run) and the forecast issuer's own run
    "settlement_run_of_another_workflow": _settle_fails("ORACLE_CUSTODY_RUN_WORKFLOW_MISMATCH",
        lambda c, s: c.settlement_run.update(path=syn.EXPECTED.issuer_workflow_path)),
    "receipt_names_another_workflow": _settle_fails("ORACLE_CUSTODY_WORKFLOW_MISMATCH",
        _edit_receipt(lambda r: dict(r, workflow_path=".github/workflows/cycle-navigator-weekly-publication.yml"))),
    "settlement_run_of_a_fork": _settle_fails("ORACLE_CUSTODY_RUN_IDENTITY_MISMATCH",
        lambda c, s: c.settlement_run.update(head_repository={"full_name": "someone/fork"})),
    "receipt_names_another_repository": _settle_fails("ORACLE_CUSTODY_REPOSITORY_MISMATCH",
        _edit_receipt(lambda r: dict(r, repository="someone/fork"))),
    "settlement_run_not_on_main": _settle_fails("ORACLE_CUSTODY_RUN_NOT_MAIN",
        lambda c, s: c.settlement_run.update(head_branch="claude/x")),
    "issuer_run_of_another_workflow": _settle_fails("ORACLE_CUSTODY_ISSUER_RUN_WORKFLOW_MISMATCH",
        lambda c, s: c.pages_run.update(path=syn.EXPECTED.workflow_path)),
    "issuer_run_not_on_main": _settle_fails("ORACLE_CUSTODY_ISSUER_RUN_NOT_MAIN",
        lambda c, s: c.pages_run.update(head_branch="chatgpt/x")),
    "issuer_run_rerun_attempt_two": _settle_fails("ORACLE_CUSTODY_ISSUER_RUN_ATTEMPT_NOT_ALLOWED",
        lambda c, s: c.pages_run.update(run_attempt=2)),
    # observation outside the time window
    "evidence_from_an_earlier_run": _settle_fails("ORACLE_CUSTODY_EVIDENCE_NOT_FROM_RUN", _evidence_from_an_earlier_run),
    "observation_retrieved_before_target": _produce_fails("ORACLE_PRODUCER_OBSERVATION_BEFORE_TARGET",
        mutate_source=lambda c: c.source.observations["BTCUSDT"].update(retrieved_at_utc="2026-12-28T10:59:59Z")),
    "observation_retrieved_after_as_of": _produce_fails("ORACLE_PRODUCER_OBSERVATION_AFTER_AS_OF",
        mutate_source=lambda c: c.source.observations["BTCUSDT"].update(retrieved_at_utc="2026-12-28T11:30:00Z")),
    "producing_before_due": _produce_fails("ORACLE_PRODUCER_NOT_DUE", as_of_shift=-timedelta(hours=1)),
    "candle_of_another_minute": _produce_fails("ORACLE_PRODUCER_SOURCE_REJECTED",
        mutate_source=lambda c: c.source.overrides.update(BTCUSDT=_previous_minute)),
    # wrong target or symbol
    "source_answers_another_symbol": _produce_fails("ORACLE_PRODUCER_REQUEST_MISMATCH", mutate_source=lambda c: c.source.overrides.update(
        BTCUSDT=lambda r: sp.KlineResponse(r.request_url.replace("BTCUSDT", "ETHUSDT"), r.raw, r.retrieved_at))),
    "binding_names_another_target_time": _produce_fails("ORACLE_PRODUCER_BINDING_INVALID",
        mutate_binding=lambda b: dict(b, target_at_utc="2026-12-28T12:00:00Z")),
    "receipt_names_another_target": _settle_fails("ORACLE_CUSTODY_BINDING_MISMATCH",
        _edit_receipt(lambda r: dict(r, target_at_utc="2026-12-28T12:00:00Z"))),
    # forecast or observation hash mismatch
    "forecast_row_changed_after_production": _settle_fails("ORACLE_CUSTODY_BINDING_MISMATCH",
                                                           _forecast_changed_after_production),
    "observation_bytes_changed_after_receipt": _settle_fails("ORACLE_CUSTODY_RAW_BLOB_MISMATCH", _raw_tampered_after_receipt),
    "receipt_observation_hash_differs": _settle_fails("ORACLE_CUSTODY_RAW_SHA_MISMATCH", _edit_receipt(
        lambda r: dict(r, raw_legs={"BTCUSDT": dict(r["raw_legs"]["BTCUSDT"], sha256="a" * 64)}))),
    # reuse or replay from another run or attempt
    "attempt_one_receipt_after_a_rerun": _settle_fails("ORACLE_CUSTODY_RUN_ATTEMPT_MISMATCH", _rerun_attempt_two),
    "receipt_from_attempt_two": _settle_fails("ORACLE_CUSTODY_ATTEMPT_NOT_ALLOWED", _receipt_from_attempt_two),
    "receipt_posted_outside_the_named_run": _settle_fails("ORACLE_CUSTODY_RUN_WINDOW_INVALID", _receipt_names_an_earlier_run),
    "replayed_second_bot_receipt": _settle_fails("ORACLE_CUSTODY_RECEIPT_AMBIGUOUS", _replayed_second_bot_receipt),
    # missing field
    "receipt_missing_a_field": _settle_fails("ORACLE_CUSTODY_BODY_MISSING_KEY", _body_without("job")),
    "binding_missing_a_field": _produce_fails("ORACLE_PRODUCER_BINDING_SCHEMA_INVALID",
        mutate_binding=lambda b: {k: v for k, v in b.items() if k != "forecast_sha256"}),
    # duplicate key
    "receipt_duplicate_json_key": _settle_fails("ORACLE_CUSTODY_BODY_DUPLICATE_KEY", _body_duplicate_key),
}


class ChainRejectionTests(ChainCase):
    def test_every_rejection_is_typed_and_stores_nothing(self):
        self.assertGreaterEqual(len(REJECTIONS), 25)
        for name, run in REJECTIONS.items():
            with self.subTest(name):
                tmp = tempfile.TemporaryDirectory()
                self.addCleanup(tmp.cleanup)
                self.repo = Path(tmp.name) / "repo"
                self.repo.mkdir()
                run(self)

    def test_duplicate_target_in_one_batch(self):
        c = self.chain()
        binding = c.binding()
        pair = (binding, c.publication)
        self.assertCode("ORACLE_PRODUCER_DUPLICATE_TARGET",
                        lambda: sp.produce_due_settlements(c.repo, [pair, pair], c.source, as_of=c.produce_as_of))
        self.assertEqual(c.source.calls, [])

    def test_duplicate_target_in_the_produced_manifest(self):
        c = self.chain()
        key = c.binding()["target_key"]
        self.assertCode("ORACLE_PRODUCER_PRODUCED_INVALID",
                        lambda: sp.produced_manifest_bytes([key, key], run_id=1, run_attempt=1))

    def test_second_different_evidence_for_the_same_key_is_refused(self):
        c = self.chain()
        binding = c.binding()
        self.assertEqual(c.write(c.produce(binding)), "CREATED")
        before = (c.repo / cr.evidence_path(binding["target_key"])).read_bytes()
        c.source.observations["BTCUSDT"]["close"] = "126.0"
        self.assertCode("ORACLE_PRODUCER_WRITE_CONFLICT", lambda: c.write(c.produce(binding)))
        self.assertEqual((c.repo / cr.evidence_path(binding["target_key"])).read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
