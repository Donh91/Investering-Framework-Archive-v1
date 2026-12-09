"""Offline tests: ORACLE #722 custody transport A (run-bound settlement receipt).

Synthetic fixtures only. Nothing here is a production admission, an issuer run,
a settlement or a source receipt. Every test runs with socket connect and DNS
lookups replaced by a tripwire, and the API client and snapshot are in memory.
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts.data_ping.truth_integrity import GitHubObject
from scripts.learning import forecast_settlement_price_owner as owner
from scripts.oracle import custody_receipt_v1 as cr

ROOT = Path(__file__).resolve().parents[2]
UTC = timezone.utc
REPO = "Donh91/Investering-Framework-Archive-v1"
WORKFLOW = ".github/workflows/compass-outcomes.yml"
ISSUED = datetime(2026, 12, 14, 8, 5, tzinfo=UTC)        # Monday of 2026-W51
TARGET = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)        # ceil-hour(ISSUED) + 14 days
RETRIEVED = datetime(2026, 12, 28, 9, 29, 30, tzinfo=UTC)  # inside the mature job, before the receipt step
POSTED = datetime(2026, 12, 28, 9, 32, 15, tzinfo=UTC)   # inside the receipt step window
AS_OF = datetime(2026, 12, 28, 10, 27, tzinfo=UTC)
HEAD = "3c1f" * 10
SNAPSHOT_SHA = "9e2d" * 10
RUN_ID = 48500000001
PAGES_RUN_ID = 48400000001
SITE_SHA = "7b2a" * 10
JOB_ID = 147900000001
RECEIPT_ID = 7700000002
PUBLICATION_ID = 7600000001
EXPECTED = cr.COMPASS_OUTCOMES_RECEIPTS
BOT = {"login": "github-actions[bot]", "id": 41898282, "type": "Bot"}
PRICES = {"BTC": {"BTCUSDT": 100}, "ETH": {"ETHUSDT": 10}, "ETHBTC": {"BTCUSDT": 100, "ETHUSDT": 10}}
PUBLICATION_BODY = ("<!-- CN_MONDAY_PAGES_DELIVERY_v1:2026-W51 -->\n\n~~~json\n"
                    + json.dumps({"contract": "CN_MONDAY_PAGES_DELIVERY_v1", "fixture": "synthetic", "week": "2026-W51"},
                                 sort_keys=True, separators=(",", ":")) + "\n~~~\n")


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    # Independent of the module under test.
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def bot_comment(cid, issue, body, at):
    return {"id": cid, "user": dict(BOT), "performed_via_github_app": {"slug": "github-actions"},
            "html_url": f"https://github.com/{REPO}/issues/{issue}#issuecomment-{cid}",
            "created_at": iso(at), "updated_at": iso(at), "body": body}


def make_binding(asset):
    freeze = sha(b"oracle-test-freeze-" + asset.encode())
    return {"receipt_id": PUBLICATION_ID, "week": "2026-W51", "pages_run_id": PAGES_RUN_ID,
            "site_checkout_sha": SITE_SHA, "machine_issue_number": 39, "public_issue_number": 38,
            "freeze_sha256": freeze, "manifest_sha256": sha(b"manifest"), "package_sha256": sha(b"package"),
            "issued_at_utc": iso(ISSUED), "first_verified_at_utc": iso(ISSUED + timedelta(minutes=15)),
            "target_key": f"CN39-{freeze}-{asset}-14d", "target_at_utc": iso(TARGET), "asset": asset,
            "quote": {"BTC": "USDT", "ETH": "USDT", "ETHBTC": "ETHUSDT/BTCUSDT"}[asset],
            "forecast_sha256": sha(b"forecast-" + asset.encode())}


def make_evidence(binding, admission, prices, retrieved=RETRIEVED):
    raw, legs = {}, {}
    for symbol, price in prices.items():
        url, opened = owner.binance_request(symbol, TARGET)
        payload = json.dumps([[int(opened.timestamp() * 1000), "1", "1", "1", str(price), "1",
                               int(TARGET.timestamp() * 1000) - 1]]).encode()
        obs = owner.parse_binance(payload, symbol, TARGET, opened)
        raw[symbol] = payload
        legs[symbol] = {"source_id": obs["source"], "source_instrument": symbol,
                        "source_candle_open_utc": obs["candle_open_utc"],
                        "source_candle_close_utc": obs["candle_close_utc"], "source_candle_confirmed": True,
                        "source_request_url": url, "source_raw_sha256": sha(payload),
                        "source_raw_bytes": len(payload),
                        "source_retrieved_at_utc": iso(retrieved)}
    doc = {"contract": owner.ORACLE_EVIDENCE_CONTRACT, "owner_contract": owner.OWNER_CONTRACT,
           "settlement_contract_version": owner.ORACLE_SETTLEMENT_CONTRACT,
           "oracle_binding": copy.deepcopy(binding), "admission": copy.deepcopy(admission),
           "legs": legs, "authority": dict(owner.AUTHORITY)}
    doc["evidence_sha256"] = owner.digest(doc)
    return owner.canon(doc), raw


def step(number, name, start, end, conclusion="success"):
    return {"number": number, "name": name, "status": "completed", "conclusion": conclusion,
            "started_at": start, "completed_at": end}


class FakeApi:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get_json(self, path):
        self.calls.append(path)
        if path not in self.routes:
            raise LookupError("no fixture route")
        return copy.deepcopy(self.routes[path])


class World:
    """One synthetic, internally consistent settlement receipt and its readbacks."""

    def __init__(self, asset="ETHBTC"):
        self.binding = make_binding(asset)
        self.key = self.binding["target_key"]
        self.publication = bot_comment(PUBLICATION_ID, 1593, PUBLICATION_BODY, ISSUED + timedelta(minutes=20))
        self.admission = {"receipt_id": PUBLICATION_ID, "receipt_sha256": sha(PUBLICATION_BODY.encode())}
        self.posted = POSTED
        self.as_of = AS_OF
        self.expected = EXPECTED
        self.ancestors = {HEAD}
        self.reported_blobs = {}
        self.reader_commit = None
        self.listing_extra = []
        self.comment_edits = []
        self.readback_edits = []
        self.body_override = None
        self.missing_routes = set()
        self.run = {"id": RUN_ID, "name": "Official Compass Outcomes", "path": WORKFLOW, "workflow_id": 359941388,
                    "event": "schedule", "head_branch": "main", "head_sha": HEAD, "run_attempt": 1,
                    "status": "completed", "conclusion": "success", "run_started_at": "2026-12-28T09:27:10Z",
                    "created_at": "2026-12-28T09:27:10Z", "updated_at": "2026-12-28T09:33:05Z",
                    "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
        # The forecast issuer's publication run (shape read back from the real W50 run 47801159128).
        self.pages_run = {"id": PAGES_RUN_ID, "name": "Deploy Cycle Navigator to GitHub Pages",
                          "path": ".github/workflows/cycle-navigator-pages.yml", "workflow_id": 356736773,
                          "event": "workflow_dispatch", "head_branch": "main", "head_sha": SITE_SHA, "run_attempt": 1,
                          "status": "completed", "conclusion": "success",
                          "run_started_at": iso(ISSUED + timedelta(minutes=18)),
                          "created_at": iso(ISSUED + timedelta(minutes=18)),
                          "updated_at": iso(ISSUED + timedelta(minutes=21)),
                          "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
        steps = [step(1, "Set up job", "2026-12-28T09:28:00Z", "2026-12-28T09:28:01Z"),
                 step(8, "Commit mature outcomes with remote readback", "2026-12-28T09:31:00Z", "2026-12-28T09:32:09Z"),
                 step(9, EXPECTED.step_name, "2026-12-28T09:32:10Z", "2026-12-28T09:32:20Z"),
                 step(10, "Run actions/upload-artifact@v4", "2026-12-28T09:32:21Z", "2026-12-28T09:32:22Z")]

        def job(jid, name, conclusion, start, end, job_steps):
            return {"id": jid, "run_id": RUN_ID, "run_attempt": 1, "name": name, "head_sha": HEAD,
                    "head_branch": "main", "status": "completed", "conclusion": conclusion, "started_at": start,
                    "completed_at": end, "workflow_name": "Official Compass Outcomes", "steps": job_steps}

        self.mature = job(JOB_ID, "mature", "success", "2026-12-28T09:28:00Z", "2026-12-28T09:33:05Z", steps)
        self.jobs = {"total_count": 3, "jobs": [
            job(JOB_ID - 1, "validate", "skipped", "2026-12-28T09:27:58Z", "2026-12-28T09:27:58Z", []),
            self.mature,
            job(JOB_ID + 1, "incident", "skipped", "2026-12-28T09:33:05Z", "2026-12-28T09:33:05Z", [])]}
        self.set_evidence(*make_evidence(self.binding, self.admission, PRICES[asset]))

    def set_evidence(self, evidence_raw, raw):
        self.evidence_raw, self.raw = evidence_raw, dict(raw)
        self.files = {cr.evidence_path(self.key): evidence_raw}
        for symbol, payload in raw.items():
            self.files[cr.raw_path(self.key, symbol)] = payload
        self.fields = dict(
            repository=REPO, workflow_path=WORKFLOW, run_id=RUN_ID, run_attempt=1, job="mature",
            event="schedule", head_sha=HEAD, evidence_git_blob=blob(evidence_raw),
            evidence_bytes_sha256=sha(evidence_raw),
            raw_legs={s: {"git_blob": blob(b), "sha256": sha(b)} for s, b in raw.items()},
            target_key=self.key, target_at_utc=self.binding["target_at_utc"],
            binding_sha256=owner.digest(self.binding), admission=dict(self.admission),
            producer_version=cr.PRODUCER_VERSION)

    def body(self):
        return self.body_override if self.body_override is not None else cr.build_settlement_receipt(**self.fields)

    def comment(self):
        comment = bot_comment(RECEIPT_ID, 722, self.body(), self.posted)
        for edit in self.comment_edits:
            edit(comment)
        return comment

    def api(self):
        listed = self.comment()
        again = copy.deepcopy(listed)
        for edit in self.readback_edits:
            edit(again)
        attempt = self.fields["run_attempt"]
        routes = {"issues/722/comments?per_page=100&page=1": [*copy.deepcopy(self.listing_extra), listed],
                  f"issues/comments/{RECEIPT_ID}": again,
                  f"issues/comments/{PUBLICATION_ID}": self.publication,
                  f"actions/runs/{PAGES_RUN_ID}": self.pages_run,
                  f"actions/runs/{RUN_ID}": self.run,
                  f"actions/runs/{RUN_ID}/attempts/{attempt}/jobs?per_page=100": self.jobs}
        for route in self.missing_routes:
            routes.pop(route, None)
        return FakeApi(routes)

    def snapshot(self):
        files, reported, commit_override = dict(self.files), dict(self.reported_blobs), self.reader_commit

        def reader(path, commit):
            raw = files[path]
            return GitHubObject(path=path, commit_sha=commit_override or commit, raw=raw,
                                git_blob_sha=reported.get(path, blob(raw)))

        ancestors = set(self.ancestors)
        return cr.ReaderSnapshot(REPO, SNAPSHOT_SHA, reader, lambda sha_, tip: tip == SNAPSHOT_SHA and sha_ in ancestors)

    def verify(self):
        return cr.verify_settlement_receipt(self.comment(), self.api(), self.expected, binding=self.binding,
                                            snapshot=self.snapshot(), as_of=self.as_of)

    def write_tree(self, root):
        for relative, payload in self.files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)


class OfflineCase(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.tripwire = mock.Mock(side_effect=AssertionError("network attempted in an offline test"))
        self.addCleanup(lambda: self.assertFalse(self.tripwire.called, "network attempted"))
        for target in ("socket.socket.connect", "socket.socket.connect_ex", "socket.getaddrinfo",
                       "socket.create_connection"):
            patcher = mock.patch(target, self.tripwire)
            patcher.start()
            self.addCleanup(patcher.stop)

    def assertCode(self, code, fn):
        try:
            fn()
        except cr.CustodyError as exc:
            self.assertEqual(exc.code, code, f"expected {code}, got {exc.code}")
            self.assertEqual(str(exc), code)
            return
        self.fail(f"expected {code}, verification accepted")


class ReceiptContractTests(OfflineCase):
    def test_builder_is_deterministic_canonical_and_round_trips(self):
        w = World()
        body = cr.build_settlement_receipt(**w.fields)
        self.assertEqual(body, cr.build_settlement_receipt(**copy.deepcopy(w.fields)))
        self.assertTrue(body.startswith(f"<!-- ORACLE_SETTLEMENT_RECEIPT_v1:{w.key} -->\n\n~~~json\n{{"))
        self.assertTrue(body.endswith("}\n~~~\n"))
        parsed = cr.parse_settlement_receipt(body)
        self.assertEqual(parsed["contract"], "ORACLE_SETTLEMENT_RECEIPT_v1")
        self.assertEqual(parsed["evidence_path"], cr.evidence_path(w.key))
        self.assertEqual(sorted(parsed["raw_legs"]), ["BTCUSDT", "ETHUSDT"])
        self.assertEqual(parsed["authority"], cr.RECEIPT_AUTHORITY)
        payload = body.split("\n")[3]
        self.assertEqual(payload, json.dumps(parsed, sort_keys=True, separators=(",", ":")))

    def test_builder_rejects_inconsistent_fields(self):
        w = World()
        for field, value in (("evidence_path", "research/framework_memory/settlement_evidence/oracle/x.json"),
                             ("raw_legs", {"BTCUSDT": w.fields["raw_legs"]["BTCUSDT"]}),
                             ("head_sha", "XYZ"), ("run_attempt", 0), ("run_id", True),
                             ("workflow_path", "workflows/compass-outcomes.yml"),
                             ("target_at_utc", "2026-12-28 09:00:00"),
                             ("admission", {"receipt_id": PUBLICATION_ID})):
            fields = dict(w.fields, **{field: value})
            with self.subTest(field=field):
                self.assertCode("ORACLE_CUSTODY_RECEIPT_FIELD_INVALID", lambda: cr.build_settlement_receipt(**fields))

    def test_git_blob_matches_git_hash_object(self):
        if shutil.which("git") is None:
            self.skipTest("git binary unavailable")
        for payload in (b"", b"x", World().evidence_raw):
            out = subprocess.run(["git", "hash-object", "--stdin"], input=payload, capture_output=True, check=True)
            self.assertEqual(cr.git_blob_sha1(payload), out.stdout.decode().strip())

    def test_constants_match_the_original_owner(self):
        self.assertEqual(cr.EVIDENCE_ROOT, owner._ORACLE_EVIDENCE_ROOT.as_posix())
        self.assertEqual(cr.RAW_ROOT, owner._ORACLE_RAW_ROOT.as_posix())
        self.assertEqual(cr.LEGS, owner._ORACLE_LEGS)
        w = World()
        self.assertEqual(cr.evidence_path(w.key), (owner._ORACLE_EVIDENCE_ROOT / (w.key + ".json")).as_posix())
        self.assertEqual(cr.raw_path(w.key, "ETHUSDT"), (owner._ORACLE_RAW_ROOT / w.key / "ETHUSDT.json").as_posix())

    def test_fixture_binding_is_valid_for_the_original_owner(self):
        for asset in PRICES:
            target, legs = owner._oracle_validate_binding(make_binding(asset), AS_OF)
            self.assertEqual(target, TARGET)
            self.assertEqual(legs, cr.LEGS[asset])

    def test_every_error_code_is_recorded_by_the_existing_consumer(self):
        # settle_receipt_target keeps str(exc) only when it fullmatches ORACLE_[A-Z_]+.
        self.assertGreater(len(cr.ERROR_CODES), 30)
        for code in cr.ERROR_CODES:
            self.assertRegex(code, r"\AORACLE_CUSTODY_[A-Z_]+\Z")
            error = cr.CustodyError(code)
            self.assertIsInstance(error, ValueError)
            self.assertEqual((str(error), error.code), (code, code))

    def test_expected_policy_is_strict_by_default(self):
        self.assertEqual(EXPECTED.allowed_attempts, frozenset({1}))
        self.assertEqual(EXPECTED.allowed_events, frozenset({"schedule", "workflow_dispatch"}))
        self.assertEqual((EXPECTED.workflow_path, EXPECTED.job_name, EXPECTED.workflow_id),
                         (WORKFLOW, "mature", 359941388))
        self.assertEqual(EXPECTED.issuer_attempts, frozenset({1}))
        self.assertEqual((EXPECTED.issuer_workflow_path, EXPECTED.issuer_workflow_id),
                         (".github/workflows/cycle-navigator-pages.yml", 356736773))
        self.assertFalse(EXPECTED.issuer_events & {"pull_request", "pull_request_target"})
        for change in ({"allowed_events": frozenset({"schedule", "pull_request"})},
                       {"allowed_events": frozenset()}, {"allowed_attempts": frozenset({0})},
                       {"allowed_attempts": frozenset()}, {"workflow_path": "compass-outcomes.yml"},
                       {"receipt_issue": 0}, {"post_slack_seconds": -1}, {"producer_versions": frozenset()},
                       {"issuer_events": frozenset({"pull_request_target"})}, {"issuer_attempts": frozenset()},
                       {"issuer_workflow_path": WORKFLOW}, {"issuer_workflow_id": 359941388}):
            with self.subTest(change=change):
                self.assertCode("ORACLE_CUSTODY_EXPECTED_INVALID", lambda: dataclasses.replace(EXPECTED, **change))


class VerifierPositiveTests(OfflineCase):
    def test_positive_path_returns_frozen_result_and_exact_pins(self):
        w = World()
        api = w.api()
        result = cr.verify_settlement_receipt(w.comment(), api, EXPECTED, binding=w.binding,
                                              snapshot=w.snapshot(), as_of=AS_OF)
        self.assertEqual(result.as_pins(), {
            "binding_sha256": owner.digest(w.binding),
            "admission": w.admission,
            "evidence_bytes_sha256": sha(w.evidence_raw),
            "raw_sha256": {s: sha(b) for s, b in w.raw.items()}})
        self.assertEqual((result.run_id, result.run_attempt, result.job_id, result.receipt_comment_id),
                         (RUN_ID, 1, JOB_ID, RECEIPT_ID))
        self.assertEqual((result.head_sha, result.snapshot_commit_sha), (HEAD, SNAPSHOT_SHA))
        self.assertEqual(result.evidence_git_blob, blob(w.evidence_raw))
        self.assertEqual(result.receipt_body_sha256, sha(w.body().encode()))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            result.run_id = 1
        pins = result.as_pins()
        pins["raw_sha256"]["BTCUSDT"] = "0" * 64
        self.assertEqual(result.as_pins()["raw_sha256"]["BTCUSDT"], sha(w.raw["BTCUSDT"]))
        self.assertEqual(sorted(set(api.calls)), sorted([
            f"actions/runs/{RUN_ID}", f"actions/runs/{RUN_ID}/attempts/1/jobs?per_page=100",
            f"actions/runs/{PAGES_RUN_ID}", f"issues/comments/{PUBLICATION_ID}", f"issues/comments/{RECEIPT_ID}"]))

    def test_single_leg_btc_positive(self):
        w = World("BTC")
        self.assertEqual(sorted(w.verify().as_pins()["raw_sha256"]), ["BTCUSDT"])

    def test_workflow_dispatch_is_allowed(self):
        w = World()
        w.fields["event"] = "workflow_dispatch"
        w.run["event"] = "workflow_dispatch"
        self.assertEqual(w.verify().run_id, RUN_ID)

    def test_attempt_two_only_when_explicitly_configured(self):
        w = World()
        w.expected = dataclasses.replace(EXPECTED, allowed_attempts=frozenset({1, 2}))
        w.fields["run_attempt"] = 2
        w.run["run_attempt"] = 2
        w.mature["run_attempt"] = 2
        self.assertEqual(w.verify().run_attempt, 2)


class VerifierNegativeControls(OfflineCase):
    def control(self, code, mutate, asset="ETHBTC"):
        w = World(asset)
        mutate(w)
        self.assertCode(code, w.verify)

    # (a) comment provenance
    def test_edited_comment(self):
        self.control("ORACLE_CUSTODY_COMMENT_EDITED",
                     lambda w: w.comment_edits.append(lambda c: c.update(updated_at="2026-12-28T09:40:00Z")))

    def test_wrong_author(self):
        self.control("ORACLE_CUSTODY_COMMENT_AUTHOR_INVALID",
                     lambda w: w.comment_edits.append(lambda c: c.update(user={"login": "Donh91", "id": 1, "type": "User"})))

    def test_not_posted_through_the_actions_app(self):
        self.control("ORACLE_CUSTODY_COMMENT_AUTHOR_INVALID",
                     lambda w: w.comment_edits.append(lambda c: c.update(performed_via_github_app=None)))

    def test_comment_on_another_issue(self):
        self.control("ORACLE_CUSTODY_COMMENT_LOCATION_INVALID", lambda w: w.comment_edits.append(
            lambda c: c.update(html_url=f"https://github.com/{REPO}/issues/1593#issuecomment-{RECEIPT_ID}")))

    def test_readback_differs_from_listing(self):
        self.control("ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH",
                     lambda w: w.readback_edits.append(lambda c: c.update(body=c["body"].replace("mature", "matur3"))))

    # (b) canonical body
    def test_duplicate_key(self):
        def mutate(w):
            body = w.body()
            w.body_override = body.replace('{"admission"', '{"run_id":1,"admission"', 1)
        self.control("ORACLE_CUSTODY_BODY_DUPLICATE_KEY", mutate)

    def test_unknown_key(self):
        def mutate(w):
            w.body_override = w.body().replace('{"admission"', '{"activation":true,"admission"', 1)
        self.control("ORACLE_CUSTODY_BODY_UNKNOWN_KEY", mutate)

    def test_missing_key(self):
        def mutate(w):
            parsed = cr.parse_settlement_receipt(w.body())
            del parsed["producer_version"]
            w.body_override = (cr.receipt_marker(w.key) + "\n\n~~~json\n"
                               + json.dumps(parsed, sort_keys=True, separators=(",", ":")) + "\n~~~\n")
        self.control("ORACLE_CUSTODY_BODY_MISSING_KEY", mutate)

    def test_non_canonical_body(self):
        self.control("ORACLE_CUSTODY_BODY_NOT_CANONICAL",
                     lambda w: setattr(w, "body_override", w.body().replace('","', '", "', 1)))

    def test_marker_names_another_target(self):
        self.control("ORACLE_CUSTODY_BODY_FORMAT_INVALID",
                     lambda w: setattr(w, "body_override", w.body().replace("-14d -->", "-21d -->", 1)))

    # policy and binding
    def test_attempt_two_refused_by_default(self):
        def mutate(w):
            w.fields["run_attempt"] = 2
            w.run["run_attempt"] = 2
            w.mature["run_attempt"] = 2
        self.control("ORACLE_CUSTODY_ATTEMPT_NOT_ALLOWED", mutate)

    def test_receipt_names_another_workflow(self):
        self.control("ORACLE_CUSTODY_WORKFLOW_MISMATCH",
                     lambda w: w.fields.update(workflow_path=".github/workflows/cycle-navigator-pages.yml"))

    def test_receipt_names_another_job(self):
        self.control("ORACLE_CUSTODY_JOB_NAME_MISMATCH", lambda w: w.fields.update(job="validate"))

    def test_wrong_event(self):
        def mutate(w):
            w.fields["event"] = "pull_request"
            w.run["event"] = "pull_request"
        self.control("ORACLE_CUSTODY_EVENT_NOT_ALLOWED", mutate)

    def test_producer_version_not_allowed(self):
        self.control("ORACLE_CUSTODY_PRODUCER_NOT_ALLOWED", lambda w: w.fields.update(producer_version="HAND_WRITTEN_v1"))

    def test_receipt_for_another_binding(self):
        def mutate(w):
            other = dict(w.binding, forecast_sha256=sha(b"another forecast"))
            w.fields["binding_sha256"] = owner.digest(other)
        self.control("ORACLE_CUSTODY_BINDING_MISMATCH", mutate)

    def test_posted_before_target(self):
        self.control("ORACLE_CUSTODY_POSTED_BEFORE_TARGET",
                     lambda w: setattr(w, "posted", TARGET - timedelta(minutes=1)))

    def test_posted_after_as_of(self):
        self.control("ORACLE_CUSTODY_POSTED_AFTER_AS_OF",
                     lambda w: setattr(w, "as_of", POSTED - timedelta(seconds=1)))

    # (c) run readback
    def test_rerun_attempt_two_invalidates_attempt_one_receipt(self):
        self.control("ORACLE_CUSTODY_RUN_ATTEMPT_MISMATCH", lambda w: w.run.update(run_attempt=2))

    def test_run_of_another_workflow_path(self):
        self.control("ORACLE_CUSTODY_RUN_WORKFLOW_MISMATCH",
                     lambda w: w.run.update(path=".github/workflows/cycle-navigator-pages.yml"))

    def test_run_of_another_workflow_id(self):
        self.control("ORACLE_CUSTODY_RUN_WORKFLOW_MISMATCH", lambda w: w.run.update(workflow_id=356736773))

    def test_run_wrong_head(self):
        self.control("ORACLE_CUSTODY_RUN_HEAD_MISMATCH", lambda w: w.run.update(head_sha="0" * 40))

    def test_run_not_on_main(self):
        self.control("ORACLE_CUSTODY_RUN_NOT_MAIN", lambda w: w.run.update(head_branch="claude/x"))

    def test_run_failed_conclusion(self):
        self.control("ORACLE_CUSTODY_RUN_NOT_SUCCESS", lambda w: w.run.update(conclusion="failure"))

    def test_run_event_differs_from_receipt(self):
        self.control("ORACLE_CUSTODY_RUN_EVENT_MISMATCH", lambda w: w.run.update(event="workflow_dispatch"))

    def test_run_of_another_repository(self):
        self.control("ORACLE_CUSTODY_RUN_IDENTITY_MISMATCH",
                     lambda w: w.run.update(head_repository={"full_name": "someone/fork"}))

    def test_comment_outside_run_window(self):
        self.control("ORACLE_CUSTODY_RUN_WINDOW_INVALID",
                     lambda w: w.run.update(run_started_at="2026-12-28T09:40:00Z"))

    # (d) jobs readback
    def test_missing_job(self):
        self.control("ORACLE_CUSTODY_JOB_MISSING", lambda w: w.mature.update(name="mature-renamed"))

    def test_failed_job(self):
        self.control("ORACLE_CUSTODY_JOB_NOT_SUCCESS", lambda w: w.mature.update(conclusion="failure"))

    def test_job_of_another_attempt(self):
        self.control("ORACLE_CUSTODY_JOB_IDENTITY_MISMATCH", lambda w: w.mature.update(run_attempt=2))

    def test_incomplete_jobs_listing(self):
        self.control("ORACLE_CUSTODY_JOBS_LISTING_INVALID", lambda w: w.jobs.update(total_count=4))

    def test_receipt_step_missing(self):
        self.control("ORACLE_CUSTODY_STEP_MISSING", lambda w: w.mature["steps"].pop(2))

    def test_receipt_step_failed(self):
        self.control("ORACLE_CUSTODY_STEP_NOT_SUCCESS", lambda w: w.mature["steps"][2].update(conclusion="failure"))

    def test_comment_outside_receipt_step_window(self):
        self.control("ORACLE_CUSTODY_STEP_WINDOW_INVALID",
                     lambda w: setattr(w, "posted", datetime(2026, 12, 28, 9, 28, 30, tzinfo=UTC)))

    # admission
    def test_admission_hash_is_not_the_publication_receipt(self):
        self.control("ORACLE_CUSTODY_ADMISSION_MISMATCH",
                     lambda w: w.fields.update(admission={"receipt_id": PUBLICATION_ID, "receipt_sha256": "d" * 64}))

    def test_publication_receipt_edited(self):
        self.control("ORACLE_CUSTODY_ADMISSION_UNVERIFIED",
                     lambda w: w.publication.update(updated_at="2026-12-20T00:00:00Z"))

    # (f) the forecast issuer's publication run
    def test_issuer_run_of_another_workflow(self):
        self.control("ORACLE_CUSTODY_ISSUER_RUN_WORKFLOW_MISMATCH",
                     lambda w: w.pages_run.update(path=WORKFLOW, workflow_id=359941388))

    def test_issuer_run_rerun_attempt_two(self):
        self.control("ORACLE_CUSTODY_ISSUER_RUN_ATTEMPT_NOT_ALLOWED", lambda w: w.pages_run.update(run_attempt=2))

    def test_issuer_run_pull_request_event(self):
        self.control("ORACLE_CUSTODY_ISSUER_RUN_EVENT_NOT_ALLOWED", lambda w: w.pages_run.update(event="pull_request"))

    def test_issuer_run_built_another_checkout(self):
        self.control("ORACLE_CUSTODY_ISSUER_RUN_HEAD_MISMATCH", lambda w: w.pages_run.update(head_sha="0" * 40))

    def test_issuer_run_not_on_main(self):
        self.control("ORACLE_CUSTODY_ISSUER_RUN_NOT_MAIN", lambda w: w.pages_run.update(head_branch="chatgpt/x"))

    def test_issuer_run_of_a_fork(self):
        self.control("ORACLE_CUSTODY_ISSUER_RUN_IDENTITY_MISMATCH",
                     lambda w: w.pages_run.update(head_repository={"full_name": "someone/fork"}))

    def test_issuer_run_failed(self):
        self.control("ORACLE_CUSTODY_ISSUER_RUN_NOT_SUCCESS", lambda w: w.pages_run.update(conclusion="failure"))

    def test_publication_outside_issuer_run(self):
        self.control("ORACLE_CUSTODY_ISSUER_RUN_WINDOW_INVALID",
                     lambda w: w.pages_run.update(updated_at=iso(ISSUED + timedelta(minutes=10))))

    # (g) observation made inside this job, before the receipt step
    def test_evidence_retrieved_before_this_job_is_a_replay(self):
        def mutate(w):
            w.set_evidence(*make_evidence(w.binding, w.admission, PRICES["ETHBTC"], retrieved=TARGET + timedelta(minutes=1)))
        self.control("ORACLE_CUSTODY_EVIDENCE_NOT_FROM_RUN", mutate)

    def test_evidence_retrieved_after_the_receipt_step_started(self):
        def mutate(w):
            w.set_evidence(*make_evidence(w.binding, w.admission, PRICES["ETHBTC"],
                                          retrieved=datetime(2026, 12, 28, 9, 35, tzinfo=UTC)))
        self.control("ORACLE_CUSTODY_EVIDENCE_NOT_FROM_RUN", mutate)

    # (e) pinned snapshot bytes
    def test_tampered_evidence_byte(self):
        def mutate(w):
            path = cr.evidence_path(w.key)
            w.files[path] = w.files[path].replace(b'"BTCUSDT"', b'"BTCUSDX"', 1)
        self.control("ORACLE_CUSTODY_EVIDENCE_BLOB_MISMATCH", mutate)

    def test_wrong_evidence_blob_in_receipt(self):
        self.control("ORACLE_CUSTODY_EVIDENCE_BLOB_MISMATCH", lambda w: w.fields.update(evidence_git_blob="e" * 40))

    def test_wrong_evidence_sha256_in_receipt(self):
        self.control("ORACLE_CUSTODY_EVIDENCE_SHA_MISMATCH", lambda w: w.fields.update(evidence_bytes_sha256="e" * 64))

    def test_snapshot_reports_a_different_blob_for_the_same_bytes(self):
        self.control("ORACLE_CUSTODY_SNAPSHOT_BLOB_REPORT_MISMATCH",
                     lambda w: w.reported_blobs.update({cr.evidence_path(w.key): "f" * 40}))

    def test_tampered_raw_leg(self):
        def mutate(w):
            path = cr.raw_path(w.key, "ETHUSDT")
            w.files[path] = w.files[path] + b" "
        self.control("ORACLE_CUSTODY_RAW_BLOB_MISMATCH", mutate)

    def test_wrong_raw_sha256_in_receipt(self):
        def mutate(w):
            w.fields["raw_legs"] = copy.deepcopy(w.fields["raw_legs"])
            w.fields["raw_legs"]["BTCUSDT"]["sha256"] = "a" * 64
        self.control("ORACLE_CUSTODY_RAW_SHA_MISMATCH", mutate)

    def test_mixed_snapshot_read(self):
        self.control("ORACLE_CUSTODY_SNAPSHOT_INVALID", lambda w: setattr(w, "reader_commit", "1" * 40))

    def test_run_head_not_in_main_snapshot(self):
        self.control("ORACLE_CUSTODY_HEAD_NOT_ON_MAIN", lambda w: w.ancestors.clear())

    # evidence content agrees with the receipt
    def test_evidence_written_for_another_binding(self):
        def mutate(w):
            other = dict(w.binding, forecast_sha256=sha(b"another forecast"))
            w.set_evidence(*make_evidence(other, w.admission, PRICES["ETHBTC"]))
        self.control("ORACLE_CUSTODY_EVIDENCE_BINDING_MISMATCH", mutate)

    def test_evidence_admission_differs_from_receipt(self):
        def mutate(w):
            evidence_raw, raw = make_evidence(w.binding, {"receipt_id": PUBLICATION_ID, "receipt_sha256": "c" * 64},
                                              PRICES["ETHBTC"])
            admission = dict(w.admission)
            w.set_evidence(evidence_raw, raw)
            w.fields["admission"] = admission
        self.control("ORACLE_CUSTODY_EVIDENCE_ADMISSION_MISMATCH", mutate)

    def test_evidence_leg_hash_differs_from_receipt(self):
        def mutate(w):
            path = cr.raw_path(w.key, "BTCUSDT")
            other = w.files[path].replace(b'"100"', b'"101"')
            w.files[path] = other
            w.fields["raw_legs"] = copy.deepcopy(w.fields["raw_legs"])
            w.fields["raw_legs"]["BTCUSDT"] = {"git_blob": blob(other), "sha256": sha(other)}
        self.control("ORACLE_CUSTODY_EVIDENCE_LEG_MISMATCH", mutate)

    # typed transport failures
    def test_api_failure_is_typed(self):
        self.control("ORACLE_CUSTODY_API_UNAVAILABLE", lambda w: w.missing_routes.add(f"actions/runs/{RUN_ID}"))

    def test_malformed_run_response_is_typed(self):
        def mutate(w):
            w.run = ["not", "a", "run"]
        self.control("ORACLE_CUSTODY_RUN_IDENTITY_MISMATCH", mutate)

    def test_api_path_allowlist(self):
        for path in ("actions/runs/1/logs", "issues/1/comments", "../secrets", "actions/runs/01"):
            with self.subTest(path=path):
                self.assertCode("ORACLE_CUSTODY_API_PATH_INVALID", lambda: cr.api_get(FakeApi({path: {}}), path))


class AdapterTests(OfflineCase):
    def custody(self, w):
        return cr.make_authenticated_custody(w.api(), w.snapshot(), w.expected)

    def test_adapter_signature_matches_the_owner_call(self):
        w = World()
        pins = self.custody(w)(Path("."), dict(w.binding), as_of=AS_OF)
        self.assertEqual(set(pins), {"binding_sha256", "admission", "evidence_bytes_sha256", "raw_sha256"})

    def test_no_receipt_yet_returns_none(self):
        w = World()
        w.missing_routes.add("issues/722/comments?per_page=100&page=1")
        api = FakeApi({"issues/722/comments?per_page=100&page=1": []})
        custody = cr.make_authenticated_custody(api, w.snapshot(), EXPECTED)
        self.assertIsNone(custody(Path("."), dict(w.binding), as_of=AS_OF))
        self.assertEqual(api.calls, ["issues/722/comments?per_page=100&page=1"])

    def test_non_bot_marker_comments_are_ignored(self):
        # The repository is public. A stranger copying the marker or the exact body must not block settlement.
        w = World()
        forged = bot_comment(RECEIPT_ID - 1, 722, w.body(), POSTED)
        forged["user"] = {"login": "stranger", "id": 99, "type": "User"}
        forged["performed_via_github_app"] = None
        w.listing_extra.append(forged)
        self.assertEqual(self.custody(w)(Path("."), dict(w.binding), as_of=AS_OF)["binding_sha256"],
                         owner.digest(w.binding))

    def test_two_bot_receipts_for_one_target_are_ambiguous(self):
        w = World()
        w.listing_extra.append(bot_comment(RECEIPT_ID - 1, 722, w.body(), POSTED))
        self.assertCode("ORACLE_CUSTODY_RECEIPT_AMBIGUOUS",
                        lambda: self.custody(w)(Path("."), dict(w.binding), as_of=AS_OF))

    def test_receipt_of_another_target_is_not_a_candidate(self):
        w = World()
        other = World("BTC")
        api = FakeApi({"issues/722/comments?per_page=100&page=1": [other.comment()]})
        self.assertIsNone(cr.make_authenticated_custody(api, w.snapshot(), EXPECTED)(Path("."), dict(w.binding), as_of=AS_OF))

    def test_comment_listing_is_bounded(self):
        w = World()
        page = [{"id": n, "user": {"login": "x"}, "body": ""} for n in range(100)]
        routes = {f"issues/722/comments?per_page=100&page={n}": page for n in range(1, 51)}
        custody = cr.make_authenticated_custody(FakeApi(routes), w.snapshot(),
                                                dataclasses.replace(EXPECTED, max_comment_pages=3))
        self.assertCode("ORACLE_CUSTODY_PAGE_LIMIT", lambda: custody(Path("."), dict(w.binding), as_of=AS_OF))

    def test_adapter_refuses_missing_dependencies(self):
        w = World()
        self.assertCode("ORACLE_CUSTODY_ARGUMENT_INVALID", lambda: cr.make_authenticated_custody(object(), w.snapshot(), EXPECTED))
        self.assertCode("ORACLE_CUSTODY_ARGUMENT_INVALID", lambda: cr.make_authenticated_custody(w.api(), object(), EXPECTED))
        self.assertCode("ORACLE_CUSTODY_EXPECTED_INVALID", lambda: cr.make_authenticated_custody(w.api(), w.snapshot(), {}))


class OwnerIntegrationTests(OfflineCase):
    """The adapter feeds the real read_verified_oracle_settlement on main."""

    def run_owner(self, w, *, custody=True, tamper=None):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            w.write_tree(repo)
            if tamper:
                tamper(repo)
            kwargs = {"authenticated_custody": cr.make_authenticated_custody(w.api(), w.snapshot(), w.expected)} if custody else {}
            with mock.patch.object(owner, "fetch_bytes", side_effect=AssertionError("unexpected price request")):
                return owner.read_verified_oracle_settlement(repo, w.binding, as_of=AS_OF, **kwargs)

    def test_two_leg_target_is_verified_end_to_end(self):
        w = World("ETHBTC")
        receipt, raw = self.run_owner(w)
        self.assertEqual(owner.canon(receipt), w.evidence_raw)
        self.assertEqual(raw, w.raw)
        self.assertEqual(receipt["admission"], w.admission)

    def test_single_leg_target_is_verified_end_to_end(self):
        w = World("ETH")
        receipt, raw = self.run_owner(w)
        self.assertEqual(sorted(raw), ["ETHUSDT"])

    def test_none_custody_still_returns_none(self):
        self.assertIsNone(self.run_owner(World(), custody=False))

    def test_no_receipt_comment_returns_none(self):
        w = World()
        w.listing_extra = []
        w.comment_edits.append(lambda c: c.update(body="unrelated"))
        self.assertIsNone(self.run_owner(w))

    def test_working_tree_tamper_is_still_caught_by_the_owner(self):
        w = World()

        def tamper(repo):
            path = repo / cr.raw_path(w.key, "BTCUSDT")
            path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "ORACLE_OWNER_CUSTODY_HASH_MISMATCH"):
            self.run_owner(w, tamper=tamper)

    def test_custody_failure_surfaces_as_a_typed_owner_error(self):
        w = World()
        w.run["conclusion"] = "cancelled"
        with self.assertRaisesRegex(ValueError, r"\AORACLE_CUSTODY_RUN_NOT_SUCCESS\Z"):
            self.run_owner(w)


class PosterCliTests(OfflineCase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.w = World()
        self.repo = self.tmp / "repo"
        self.w.write_tree(self.repo)
        self.produced = self.tmp / "produced.json"
        self.produced.write_text(json.dumps({"contract": cr.PRODUCED_CONTRACT, "created": [self.w.key],
                                             "run_id": RUN_ID, "run_attempt": 1}))
        self.existing = self.tmp / "existing.json"
        self.existing.write_text("[]\n[]\n")
        self.out = self.tmp / "out"

    def plan(self, attempt="1"):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cr.main(["plan", "--repo-root", str(self.repo), "--produced", str(self.produced),
                            "--existing", str(self.existing), "--repository", REPO, "--issue", "722",
                            "--workflow-path", WORKFLOW, "--run-id", str(RUN_ID), "--run-attempt", attempt,
                            "--job", "mature", "--event", "schedule", "--head-sha", HEAD, "--out-dir", str(self.out)])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_plan_builds_the_exact_receipt_that_then_verifies(self):
        code, stdout, _ = self.plan()
        self.assertEqual(code, 0)
        written = sorted(self.out.iterdir())
        self.assertEqual([p.name for p in written], [self.w.key + ".json"])
        body = json.loads(written[0].read_text())["body"]
        self.assertEqual(body, self.w.body())
        self.w.body_override = body
        self.assertEqual(self.w.verify().as_pins()["evidence_bytes_sha256"], sha(self.w.evidence_raw))
        self.assertIn("ORACLE_SETTLEMENT_RECEIPT_PLANNED", stdout)

    def test_plan_is_idempotent_for_an_identical_existing_receipt(self):
        self.existing.write_text(json.dumps([self.w.comment()]) + "\n[]\n")
        code, stdout, _ = self.plan()
        self.assertEqual((code, list(self.out.iterdir()) if self.out.exists() else []), (0, []))
        self.assertIn("ORACLE_SETTLEMENT_RECEIPT_ALREADY_POSTED", stdout)

    def test_plan_fails_closed_on_a_different_existing_receipt(self):
        other = World()
        other.fields["run_id"] = RUN_ID - 5
        self.existing.write_text(json.dumps([other.comment()]))
        code, _, stderr = self.plan()
        self.assertEqual(code, 2)
        self.assertIn("ORACLE_CUSTODY_PLAN_CONFLICT", stderr)

    def test_plan_ignores_non_bot_marker_comments(self):
        forged = self.w.comment()
        forged["user"] = {"login": "stranger", "id": 99, "type": "User"}
        forged["body"] = cr.receipt_marker(self.w.key) + "\nforged"
        self.existing.write_text(json.dumps([forged]))
        self.assertEqual(self.plan()[0], 0)
        self.assertEqual(len(list(self.out.iterdir())), 1)

    def test_plan_refuses_attempt_two(self):
        code, _, stderr = self.plan(attempt="2")
        self.assertEqual(code, 2)
        self.assertIn("ORACLE_CUSTODY_ATTEMPT_NOT_ALLOWED", stderr)
        self.assertFalse(self.out.exists())

    def test_plan_refuses_raw_bytes_that_disagree_with_the_evidence(self):
        path = self.repo / cr.raw_path(self.w.key, "ETHUSDT")
        path.write_bytes(path.read_bytes() + b" ")
        code, _, stderr = self.plan()
        self.assertEqual(code, 2)
        self.assertIn("ORACLE_CUSTODY_RAW_SHA_MISMATCH", stderr)

    def test_plan_refuses_a_symlinked_evidence_file(self):
        path = self.repo / cr.evidence_path(self.w.key)
        target = self.tmp / "elsewhere.json"
        target.write_bytes(path.read_bytes())
        path.unlink()
        os.symlink(target, path)
        code, _, stderr = self.plan()
        self.assertEqual(code, 2)
        self.assertIn("ORACLE_CUSTODY_TREE_READ_FAILED", stderr)

    def test_plan_refuses_a_malformed_produced_manifest(self):
        self.produced.write_text(json.dumps({"contract": cr.PRODUCED_CONTRACT, "created": [self.w.key, self.w.key],
                                             "run_id": RUN_ID, "run_attempt": 1}))
        code, _, stderr = self.plan()
        self.assertEqual(code, 2)
        self.assertIn("ORACLE_CUSTODY_PRODUCED_INVALID", stderr)

    def test_plan_refuses_a_produced_list_of_another_run(self):
        self.produced.write_text(json.dumps({"contract": cr.PRODUCED_CONTRACT, "created": [self.w.key],
                                             "run_id": RUN_ID - 1, "run_attempt": 1}))
        code, _, stderr = self.plan()
        self.assertEqual(code, 2)
        self.assertIn("ORACLE_CUSTODY_PRODUCED_RUN_MISMATCH", stderr)
        self.assertFalse(self.out.exists())

    def test_readback_prints_the_posted_line_or_fails(self):
        request = self.tmp / "request.json"
        request.write_text(json.dumps({"body": self.w.body()}))
        readback = self.tmp / "readback.json"
        args = ["readback", "--request", str(request), "--readback", str(readback), "--repository", REPO, "--issue", "722"]
        readback.write_text(json.dumps(self.w.comment()))
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(cr.main(args), 0)
        self.assertEqual(stdout.getvalue().strip(),
                         f"ORACLE_SETTLEMENT_RECEIPT_POSTED_v1 {RECEIPT_ID} {sha(self.w.body().encode())}")
        changed = self.w.comment()
        changed["body"] += " "
        readback.write_text(json.dumps(changed))
        stderr = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(stderr):
            self.assertEqual(cr.main(args), 2)
        self.assertIn("ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH", stderr.getvalue())

    def test_paginated_listing_parser(self):
        self.assertEqual(cr.parse_paginated_listing('[{"id":1}]\n[{"id":2}][]'), [{"id": 1}, {"id": 2}])
        self.assertEqual(cr.parse_paginated_listing(""), [])
        self.assertCode("ORACLE_CUSTODY_PAGE_INVALID", lambda: cr.parse_paginated_listing('{"id":1}'))
        self.assertCode("ORACLE_CUSTODY_PAGE_INVALID", lambda: cr.parse_paginated_listing("[1"))


if __name__ == "__main__":
    unittest.main()
