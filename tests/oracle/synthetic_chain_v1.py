"""SYNTHETIC ORACLE chain builder for offline tests. Test-only, never production.

One world, every hop real code except the transports, which are in-memory fakes:

  issuer:      the original weekly issuer (finalize_strategic) on the synthetic
               StrategicNativeIssuerTests capture, frozen into a W51 package, published
               by a synthetic Pages run (pages_run_id, attempt 1) whose CN publication
               receipt comment the existing consumer reads (_receipt_frozen_targets);
  binding:     strategic_compass_outcomes.oracle_settlement_binding (forecast by hash);
  producer:    settlement_producer_v1 through FixtureKlineSource, written to a temp tree;
  custody:     the custody_receipt_v1 `plan` CLI builds the receipt for the settlement
               run (run_id / run_attempt / job); a fake read-only API serves the comment,
               runs and jobs; a snapshot reads the temp tree;
  settlement:  the real read_verified_oracle_settlement, then settle_receipt_target with
               the owner call plumbed exactly as PR #2472 does.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import tempfile
import unittest
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts.cycle_navigator.price_input_attestation import _canonical
from scripts.data_ping.truth_integrity import GitHubObject
from scripts.learning import forecast_settlement_price_owner as owner
from scripts.learning import strategic_compass_outcomes as scm
from scripts.oracle import custody_receipt_v1 as cr
from scripts.oracle import settlement_producer_v1 as sp

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PATH = Path(__file__).resolve().with_name("fixtures") / "SYNTHETIC_ORACLE_CHAIN_v1.json"
SYNTHETIC_HEADER = "SYNTHETIC_TEST_ONLY_NOT_PRODUCTION"
PRODUCTION_PATHS = (cr.EVIDENCE_ROOT, cr.RAW_ROOT, "04_MARKET_LEARNING/handlekompas/strategic/outcomes")
REPO = cr.COMPASS_OUTCOMES_RECEIPTS.repository
EXPECTED = cr.COMPASS_OUTCOMES_RECEIPTS
BOT = {"login": "github-actions[bot]", "id": 41898282, "type": "Bot"}
UTC = timezone.utc


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def at(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def load_fixture() -> dict:
    doc = json.loads(FIXTURE_PATH.read_text())
    if doc.get("fixture") != SYNTHETIC_HEADER or "SYNTHETIC" not in FIXTURE_PATH.name:
        raise AssertionError("fixture is not labelled SYNTHETIC")
    return doc


def production_state() -> dict:
    """What exists under the production ORACLE paths of THIS checkout (tests assert it never changes)."""
    state = {}
    for relative in PRODUCTION_PATHS:
        path = ROOT / relative
        state[relative] = sorted(p.relative_to(ROOT).as_posix() for p in path.rglob("*")) if path.exists() else None
    return state


def bot_comment(cid: int, issue: int, body: str, posted: datetime) -> dict:
    return {"id": cid, "user": dict(BOT), "performed_via_github_app": {"slug": "github-actions"},
            "html_url": f"https://github.com/{REPO}/issues/{issue}#issuecomment-{cid}",
            "created_at": iso(posted), "updated_at": iso(posted), "body": body}


class FixtureKlineSource:
    """Offline fake KlineSource: answers ONLY an exact owner request URL with the
    bytes Binance's public klines endpoint returns for that minute. No network."""

    def __init__(self, observations: dict, *, overrides: dict | None = None):
        self.observations = copy.deepcopy(observations)
        self.overrides = overrides or {}
        self.calls: list[str] = []

    def get(self, request_url: str) -> sp.KlineResponse:
        self.calls.append(request_url)
        base, _, query = request_url.partition("?")
        params = dict(urllib.parse.parse_qsl(query, strict_parsing=True))
        if base != owner.BINANCE_BASE or set(params) != {"symbol", "interval", "startTime", "endTime", "limit"} \
                or params["interval"] != "1m" or params["limit"] != "1" \
                or int(params["endTime"]) != int(params["startTime"]) + 59_999:
            raise LookupError("not an owner request")
        symbol = params["symbol"]
        if symbol not in self.observations:
            raise LookupError("no synthetic observation for this symbol")
        row = self.observations[symbol]
        opened = int(params["startTime"])
        payload = json.dumps([[opened, row["close"], row["close"], row["close"], row["close"], "1.0",
                               opened + 59_999, "1.0", 1, "0.5", "0.5", "0"]]).encode()
        response = sp.KlineResponse(request_url=request_url, raw=payload, retrieved_at=at(row["retrieved_at_utc"]))
        override = self.overrides.get(symbol)
        return override(response) if override else response


class FakeApi:
    """Read-only GET fake for the four fixed custody endpoints."""

    def __init__(self, routes: dict):
        self.routes = routes
        self.calls: list[str] = []

    def get_json(self, path: str):
        self.calls.append(path)
        if path not in self.routes:
            raise LookupError("no fixture route")
        return copy.deepcopy(self.routes[path])


def step(number: int, name: str, window: list[str]) -> dict:
    return {"number": number, "name": name, "status": "completed", "conclusion": "success",
            "started_at": window[0], "completed_at": window[1]}


class Chain:
    """One synthetic chain inside `repo` (a temporary directory)."""

    def __init__(self, repo: Path, asset: str = "BTC", days: int = 14):
        from tests.cycle_navigator.test_oracle_strategic_native import StrategicNativeIssuerTests
        self.fx = load_fixture()
        self.repo = Path(repo)
        self.asset, self.days = asset, str(days)
        pub, run = self.fx["issuer_publication"], self.fx["settlement_run"]
        self.week = self.fx["week"]
        prefix = "05_CYCLE_NAVIGATOR/weekly/2026/W51/"
        issuer = StrategicNativeIssuerTests()
        issuer.setUp()
        value = issuer.run_finalizer(issuer.proof())   # the original issuer, synthetic capture
        freeze = value["forecast_freeze"]
        block = freeze["strategic_forward_path_v2"]
        self.frozen_forecast_rows = block["assets"]
        self.issued = datetime.fromtimestamp(issuer.generated, UTC)
        self.checked = self.issued + timedelta(seconds=pub["cdn_checked_after_issue_seconds"])
        self.published = self.checked + timedelta(seconds=pub["comment_posted_after_check_seconds"])
        self.freeze_sha = hashlib.sha256(_canonical(freeze)).hexdigest()
        manifest = {"contract": "CYCLE_NAVIGATOR_SOURCE_MANIFEST_v1", "issuer_method": value["issuer_method"],
                    "issue_number": 38, "public_issue_number": 38, "target_iso_year": 2026, "target_iso_week": 51,
                    "strategic_forward_path_v2": {"payload_sha256": hashlib.sha256(_canonical(block)).hexdigest(),
                                                  "source_proof": block["source_proof"]}}
        manifest_sha = hashlib.sha256(_canonical(manifest)).hexdigest()
        package = {**value, "contract": "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1", "generated_unix": issuer.generated,
                   "source_manifest_sha256": manifest_sha}
        pointer = {"contract": "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1", "issue_number": 38, "public_issue_number": 38,
                   "status": package["status"], "week_dir": prefix.rstrip("/"), "iso_year": 2026, "iso_week": 51,
                   "machine_package_sha256": hashlib.sha256(_canonical(package)).hexdigest(),
                   "forecast_freeze_sha256": self.freeze_sha}
        site = {"contract": "CN_SITE_PUBLIC_FREEZE_RECEIPT_v1", "status": "SITE_FROZEN_SOURCE_OF_RECORD",
                "forecast_week": self.week, "machine_issue_number": 38, "public_issue_number": 38,
                "frozen_unix": issuer.generated, "source_forecast_freeze_path": prefix + "CYCLE_NAVIGATOR_FORECAST_FREEZE.json",
                "source_forecast_freeze_sha256": self.freeze_sha, "source_manifest_sha256": manifest_sha}
        self.historical = {}
        for name, doc in (("FORECAST_FREEZE", freeze), ("SOURCE_MANIFEST", manifest), ("MACHINE_PACKAGE", package),
                          ("DELIVERY_POINTER", pointer), ("SITE_PUBLIC_FREEZE_RECEIPT", site)):
            relative = prefix + "CYCLE_NAVIGATOR_" + name + ".json"
            self.historical[relative] = _canonical(doc)
            (self.repo / relative).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / relative).write_bytes(self.historical[relative])
        # The legacy parents exist on main; the producer creates only the ORACLE leaves.
        for parent in ("research/framework_memory/settlement_evidence", "research/framework_memory/settlement_raw"):
            (self.repo / parent).mkdir(parents=True, exist_ok=True)
        (self.repo / scm.ROOT).mkdir(parents=True, exist_ok=True)

        self.proof = {"contract": scm.RECEIPT_CONTRACT, "status": "COMPLETE_VERIFIED", "week": self.week,
                      "original_issued_at_utc": iso(self.issued), "cdn_checked_at_utc": iso(self.checked),
                      "source_freeze_sha256": self.freeze_sha, "public_issue_number": 38,
                      "site_checkout_sha": pub["site_checkout_sha"], "pages_run_id": pub["pages_run_id"],
                      "asset_count_verified": 28,
                      "source_to_cdn_sha256": {"data/latest.json": "a" * 64, "data/publication-lineage.json": "b" * 64,
                                               "data/public-freezes/2026/W51/CN38_PUBLIC_FREEZE.json": "c" * 64},
                      "authority": "PUBLIC_DELIVERY_ONLY_NO_FORECAST_SKILL_OR_PORTFOLIO_AUTHORITY",
                      "source_owner": "Archive #1516", "closure_owner": "Archive #1593"}
        body = (f"<!-- {scm.RECEIPT_CONTRACT}:{self.week} -->\n\n~~~json\n"
                + json.dumps(self.proof, sort_keys=True, separators=(",", ":")) + "\n~~~\n")
        self.publication = bot_comment(pub["comment_id"], EXPECTED.admission_issue, body, self.published)
        # The consumer also pins the comment's REST issue URL. Take that value from main's own
        # consumer test helper instead of restating it here.
        from types import SimpleNamespace
        from tests.learning.test_strategic_compass_outcomes import ReceiptDrivenFollowupTests
        helper = SimpleNamespace(proof=self.proof, module=scm, posted=self.published, week=self.week)
        self.publication["issue_url"] = ReceiptDrivenFollowupTests.comment(helper)["issue_url"]
        self.pages_run = {
            "id": pub["pages_run_id"], "name": EXPECTED.issuer_workflow_name, "path": EXPECTED.issuer_workflow_path,
            "workflow_id": EXPECTED.issuer_workflow_id, "event": pub["pages_run_event"], "head_branch": "main",
            "head_sha": pub["site_checkout_sha"], "run_attempt": 1, "status": "completed", "conclusion": "success",
            "run_started_at": iso(self.issued + timedelta(seconds=pub["pages_run_started_after_issue_seconds"])),
            "created_at": iso(self.issued + timedelta(seconds=pub["pages_run_started_after_issue_seconds"])),
            "updated_at": iso(self.published + timedelta(seconds=pub["pages_run_ended_after_post_seconds"])),
            "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}

        self.run_fx = run
        self.settlement_run = {
            "id": run["run_id"], "name": EXPECTED.workflow_name, "path": EXPECTED.workflow_path,
            "workflow_id": EXPECTED.workflow_id, "event": run["event"], "head_branch": "main",
            "head_sha": run["head_sha"], "run_attempt": run["run_attempt"], "status": "completed",
            "conclusion": "success", "run_started_at": run["run_started_at"], "created_at": run["run_started_at"],
            "updated_at": run["run_updated_at"], "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
        self.mature_job = {
            "id": run["job_id"], "run_id": run["run_id"], "run_attempt": run["run_attempt"], "name": run["job"],
            "head_sha": run["head_sha"], "head_branch": "main", "status": "completed", "conclusion": "success",
            "started_at": run["job_started_at"], "completed_at": run["job_completed_at"],
            "workflow_name": EXPECTED.workflow_name,
            "steps": [step(1, "Set up job", [run["job_started_at"], run["job_started_at"]]),
                      step(3, "Mature eligible outcomes only", [run["job_started_at"], run["producer_step"][0]]),
                      step(4, "Produce ORACLE settlement evidence", run["producer_step"]),
                      step(9, "Commit mature outcomes with remote readback", run["commit_step"]),
                      step(10, EXPECTED.step_name, run["receipt_step"])]}
        self.jobs = {"total_count": 1, "jobs": [self.mature_job]}
        self.receipt_fx = self.fx["settlement_receipt"]
        self.as_of = at(self.fx["settle_as_of_utc"])
        self.produce_as_of = at(run["producer_step"][1])
        self.source = FixtureKlineSource(self.fx["observations"])
        self.receipt_body_override = None
        self.receipt_edits = []
        self.extra_receipts = []
        self.snapshot_ancestors = {run["head_sha"]}

    # ------------------------------------------------------------------ hop 1: issuer publication -> cohort
    @contextlib.contextmanager
    def consumer_transport(self):
        """The existing consumer's network/git seams, answered offline."""
        def receipt_api(path):
            if path == f"actions/runs/{self.pages_run['id']}":
                return copy.deepcopy(self.pages_run)
            raise LookupError(path)
        with mock.patch.object(scm, "_receipt_api", side_effect=receipt_api), \
             mock.patch.object(scm, "_historical_bytes", side_effect=lambda repo, commit, rel: self.historical[rel]), \
             mock.patch.object(scm, "_receipt_ancestor", return_value=None):
            yield

    def cohort(self) -> dict:
        with self.consumer_transport():
            return scm._receipt_frozen_targets(self.repo, self.publication, self.as_of)

    # ------------------------------------------------------------------ hop 2: binding (frozen forecast by hash)
    def bound(self, cohort: dict | None = None) -> dict:
        return (cohort or self.cohort())["targets"][self.asset][self.days]

    def binding(self, cohort: dict | None = None) -> dict:
        cohort = cohort or self.cohort()
        return scm.oracle_settlement_binding(cohort, self.bound(cohort))

    # ------------------------------------------------------------------ hop 3: producer
    def admission(self, binding: dict) -> dict:
        return sp.admission_for_publication(binding, self.publication)

    def produce(self, binding: dict | None = None) -> sp.ProducedSettlement:
        binding = binding or self.binding()
        return sp.produce_oracle_settlement(binding, self.publication, self.source, as_of=self.produce_as_of)

    def write(self, produced: sp.ProducedSettlement) -> str:
        return sp.write_oracle_settlement(self.repo, produced)

    # ------------------------------------------------------------------ hop 4: custody receipt for this run
    def plan_receipt(self, produced_keys: list[str]) -> str:
        work = Path(tempfile.mkdtemp(dir=self.repo.parent))
        run = self.run_fx
        (work / "produced.json").write_bytes(sp.produced_manifest_bytes(
            produced_keys, run_id=run["run_id"], run_attempt=run["run_attempt"]))
        (work / "existing.json").write_text("[]\n")
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cr.main(["plan", "--repo-root", str(self.repo), "--produced", str(work / "produced.json"),
                            "--existing", str(work / "existing.json"), "--repository", REPO,
                            "--issue", str(EXPECTED.receipt_issue), "--workflow-path", EXPECTED.workflow_path,
                            "--run-id", str(run["run_id"]), "--run-attempt", str(run["run_attempt"]),
                            "--job", run["job"], "--event", run["event"], "--head-sha", run["head_sha"],
                            "--out-dir", str(work / "out")])
        if code != 0:
            raise cr.CustodyError(stderr.getvalue().strip())
        files = sorted((work / "out").iterdir())
        if len(files) != 1:
            raise AssertionError("expected exactly one planned receipt")
        return json.loads(files[0].read_text())["body"]

    def receipt_comment(self, body: str) -> dict:
        comment = bot_comment(self.receipt_fx["comment_id"], EXPECTED.receipt_issue,
                              self.receipt_body_override or body, at(self.receipt_fx["posted_at"]))
        for edit in self.receipt_edits:
            edit(comment)
        return comment

    def api(self, body: str) -> FakeApi:
        comment = self.receipt_comment(body)
        run = self.settlement_run
        routes = {f"issues/{EXPECTED.receipt_issue}/comments?per_page=100&page=1":
                      [*copy.deepcopy(self.extra_receipts), comment],
                  f"issues/comments/{comment['id']}": comment,
                  f"issues/comments/{self.publication['id']}": self.publication,
                  f"actions/runs/{self.pages_run['id']}": self.pages_run,
                  f"actions/runs/{run['id']}": run,
                  f"actions/runs/{run['id']}/attempts/{self.run_fx['run_attempt']}/jobs?per_page=100": self.jobs}
        return FakeApi(routes)

    def snapshot(self) -> cr.ReaderSnapshot:
        repo, snapshot_sha = self.repo, self.run_fx["snapshot_commit_sha"]

        def reader(path, commit):
            raw = cr._read_regular(repo, path, max(cr.EVIDENCE_LIMIT, cr.RAW_LIMIT))
            return GitHubObject(path=path, commit_sha=commit, raw=raw, git_blob_sha=cr.git_blob_sha1(raw))

        ancestors = set(self.snapshot_ancestors)
        return cr.ReaderSnapshot(REPO, snapshot_sha, reader,
                                 lambda candidate, tip: tip == snapshot_sha and candidate in ancestors)

    def custody(self, body: str):
        return cr.make_authenticated_custody(self.api(body), self.snapshot(), EXPECTED)

    # ------------------------------------------------------------------ hop 5: settlement via the existing reader
    def owner_read(self, binding: dict, body: str):
        with mock.patch.object(owner, "fetch_bytes", side_effect=AssertionError("unexpected price request")):
            return owner.read_verified_oracle_settlement(self.repo, binding, as_of=self.as_of,
                                                         authenticated_custody=self.custody(body))

    @contextlib.contextmanager
    def plumbed_owner(self, body: str):
        """settle_receipt_target -> _read_owner_oracle_settlement, plumbed exactly as #2472 does."""
        custody = self.custody(body)

        def read(repo, binding, *, as_of):
            return owner.read_verified_oracle_settlement(repo, binding, as_of=as_of, authenticated_custody=custody)
        with mock.patch.object(scm, "_read_owner_oracle_settlement", side_effect=read), \
             mock.patch.object(owner, "fetch_bytes", side_effect=AssertionError("unexpected price request")):
            yield

    def settle(self, body: str, cohort: dict | None = None) -> dict:
        cohort = cohort or self.cohort()
        with self.plumbed_owner(body):
            return scm.settle_receipt_target(self.repo, cohort, self.bound(cohort), as_of=self.as_of)

    def outcome_path(self, cohort: dict | None = None) -> Path:
        identity = self.bound(cohort)["identity"]
        return self.repo / scm.ROOT / identity["outcome_path"]

    def run_all(self) -> dict:
        """Every hop once; returns the intermediate artefacts."""
        cohort = self.cohort()
        binding = self.binding(cohort)
        produced = self.produce(binding)
        write_status = self.write(produced)
        body = self.plan_receipt([produced.target_key])
        return {"cohort": cohort, "binding": binding, "produced": produced, "write_status": write_status,
                "body": body}


class ChainCase(unittest.TestCase):
    """Base case: socket tripwire, production paths unchanged, a fresh temp repo."""

    def setUp(self):
        super().setUp()
        self.tripwire = mock.Mock(side_effect=AssertionError("network attempted in an offline test"))
        self.addCleanup(lambda: self.assertFalse(self.tripwire.called, "network attempted"))
        for target in ("socket.socket.connect", "socket.socket.connect_ex", "socket.getaddrinfo",
                       "socket.create_connection"):
            patcher = mock.patch(target, self.tripwire)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.production_before = production_state()
        self.addCleanup(lambda: self.assertEqual(production_state(), self.production_before,
                                                 "a SYNTHETIC fixture reached a production path"))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()

    def chain(self, asset="BTC", days=14):
        return Chain(self.repo, asset, days)

    def assertCode(self, code, fn):
        try:
            fn()
        except (cr.CustodyError, sp.ProducerError) as exc:
            self.assertEqual((exc.code, str(exc)), (code, code))
            return
        self.fail(f"expected {code}, accepted")
