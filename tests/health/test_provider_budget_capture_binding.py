import copy
import hashlib
import io
import tarfile
import unittest
import warnings
import zipfile
from datetime import datetime, timezone

from scripts.health import provider_budget_capture_binding as bind
from scripts.health import provider_budget_status as budget

RUN = 51653131398
ATTEMPT = 1
RUN_KEY = "gh-51653131398-1"
HEAD = "1" * 40
COMMIT = "2" * 40
MAIN = "3" * 40
NOW = datetime(2026, 12, 24, 19, 34, 35, tzinfo=timezone.utc)
PATH = "03_DAILY_CAPTURE_LOGS/captures/2026/12/24/193234_gh-51653131398-1.json"


def compare(base, head):
    return {"base_commit": {"sha": base}, "merge_base_commit": {"sha": base},
            "status": "ahead", "ahead_by": 1, "total_commits": 1,
            "commits": [{"sha": head}]}


def zbytes(entries):
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for name, value in entries:
                z.writestr(name, value)
    return buf.getvalue()


def packet_hash(p):
    p["status_sha256"] = bind.sha256(budget.canon({k: v for k, v in p.items() if k != "status_sha256"}))
    return p


def fixture(passed=False):
    repo = {"id": bind.REPO_ID, "full_name": bind.REPO_NAME}
    run = {"id": RUN, "run_attempt": ATTEMPT, "workflow_id": bind.WORKFLOW_ID,
           "path": bind.WORKFLOW_PATH, "event": "schedule", "head_branch": "main",
           "status": "completed", "conclusion": "success", "head_sha": HEAD,
           "repository": repo, "head_repository": repo,
           "run_started_at": "2026-12-24T19:29:49Z", "updated_at": "2026-12-24T19:32:54Z"}
    code = 0 if passed else 1
    entries = [("collector-status.json", budget.canon({"cfgi_sentiment": code}))]
    files = []
    if passed:
        billing = {"credits_remaining": 45271, "credits_used": 30, "expected_credits": 30,
                   "attempt_count": 1, "provider_credit_header_observations": [
                       {"attempt": 1, "credits_remaining_header": 45271, "credits_used_header": 30}]}
        snap = {"contract": "CFGI_OWNER_SNAPSHOT_v3", "source": "CFGI_V3", "timeframe": "4h",
                "retrieved_at_utc": "2026-12-24T19:32:30Z", "rows": [{"symbol": "MARKET"}],
                "fields": ["score"], "billing": billing}
        snap_raw = budget.canon(snap)
        receipt = {"contract": "CFGI_OWNER_RECEIPT_v3", "status": "PASS", "timeframe": "4h",
                   "retrieved_at_utc": snap["retrieved_at_utc"], "row_count": 1,
                   "fields": ["score"], "sha256": bind.sha256(snap_raw), "billing": billing}
        entries += [(bind.SNAPSHOT, snap_raw), (bind.RECEIPT, budget.canon(receipt))]
        files = [{"path": name, "bytes": len(raw), "sha256": bind.sha256(raw)}
                 for name, raw in entries[1:]]
    plan = {"contract": "DAILY_LIVE_ANCHOR_EXECUTION_PLAN_v2", "run_id": RUN_KEY, "trigger": "schedule",
            "planned_at_utc": "2026-12-24T19:31:28Z", "frozen_before_owner_execution": True,
            "outcome_independent": True, "intent_basis": "WORKFLOW_TRIGGER_AND_SLOW_MACRO_DECISION_ONLY",
            "expected_owner_statuses": {"cfgi_sentiment": "PASS"}}
    plan["plan_sha256"] = bind.sha256(budget.canon(plan))
    capture = {"contract": "DAILY_LIVE_ANCHOR_INDEX_v3", "run_id": RUN_KEY, "trigger": "schedule",
               "captured_at_utc": "2026-12-24T19:32:34Z", "execution_plan": plan,
               "owners": [{"owner_id": "cfgi_sentiment", "owner_class": "DAILY_CONTEXT",
                   "collector_exit_code": code, "status": "PASS" if passed else "FAIL",
                   "file_count": len(files), "total_bytes": sum(f["bytes"] for f in files), "files": files}]}
    raw = budget.canon(capture)
    source_commit = {"sha": COMMIT, "commit": {"committer": {"date": "2026-12-24T19:32:35Z",
                     "email": "framework-data-bot@users.noreply.github.com"}},
                     "files": [{"filename": PATH, "status": "added", "sha": bind.git_blob(raw)}]}
    artifact = {"name": f"daily-live-anchor-{RUN}-{ATTEMPT}", "id": 17794089298, "expired": False,
                "created_at": "2026-12-24T19:32:49Z",
                "workflow_run": {"id": RUN, "repository_id": bind.REPO_ID,
                  "head_repository_id": bind.REPO_ID, "head_branch": "main", "head_sha": HEAD}}
    metadata = dict(run=run, expected_run=RUN, expected_attempt=ATTEMPT, capture_raw=raw,
                    capture_path=PATH, source_commit=source_commit, source_compare=compare(HEAD, COMMIT),
                    main_sha=MAIN, main_compare=compare(COMMIT, MAIN),
                    artifacts={"total_count": 1, "artifacts": [artifact]})
    return metadata, entries


def with_zip(md, entries):
    md = copy.deepcopy(md)
    raw = zbytes(entries)
    a = md["artifacts"]["artifacts"][0]
    a["size_in_bytes"] = len(raw)
    a["digest"] = "sha256:" + bind.sha256(raw)
    return md, raw


class ProviderBudgetCaptureBindingTests(unittest.TestCase):
    def make(self, passed=False):
        md, entries = fixture(passed)
        return with_zip(md, entries)

    def test_exact_positive_and_failed_zip_route(self):
        for passed, result in ((True, "PASS"), (False, "UNKNOWN")):
            with self.subTest(passed=passed):
                md, raw = self.make(passed)
                p = bind.materialize(artifact_raw=raw, now=NOW, **md)
                self.assertEqual(p["source_run_id"], RUN_KEY)
                self.assertEqual(p["status"], result)
                self.assertEqual(p["source_binding"]["capture_git_blob"], bind.git_blob(md["capture_raw"]))
                self.assertEqual(p["source_binding"]["artifact_digest"], "sha256:" + bind.sha256(raw))
                self.assertFalse(p["authority"]["provider_retry_authority"])
                if not passed:
                    self.assertIsNone(p["providers"]["CFGI"]["retrieved_at_utc"])
                    self.assertIsNone(p["providers"]["CFGI"]["credits_remaining"])
                    self.assertEqual(p["failed_attempt"]["contract"], "CFGI_OWNER_ATTEMPT_NONPASS_v1")

    def test_reject_wrong_native_run_attempt_artifact_head_or_repository(self):
        mutations = [
            lambda m: m.update(expected_attempt=2),
            lambda m: m["run"].update(run_attempt=True),
            lambda m: m["run"].update(path=".github/workflows/other.yml"),
            lambda m: m["run"].update(conclusion="cancelled"),
            lambda m: m["run"]["repository"].update(id=42),
            lambda m: m["artifacts"]["artifacts"][0].update(name=f"daily-live-anchor-{RUN}-2"),
            lambda m: m["artifacts"].update(total_count=2),
            lambda m: m["artifacts"]["artifacts"].append(copy.deepcopy(m["artifacts"]["artifacts"][0])) or m["artifacts"].update(total_count=2),
            lambda m: m["artifacts"]["artifacts"][0]["workflow_run"].update(head_sha="f"*40),
            lambda m: m["artifacts"]["artifacts"][0].update(expired=True),
        ]
        for i, mutate in enumerate(mutations):
            with self.subTest(i=i):
                md, raw = self.make()
                mutate(md)
                with self.assertRaises(ValueError):
                    bind.materialize(artifact_raw=raw, now=NOW, **md)

    def test_reject_bad_original_source_custody(self):
        mutations = [
            lambda m: m.update(capture_path=PATH.replace("193234", "193235")),
            lambda m: m["source_commit"]["files"][0].update(status="modified"),
            lambda m: m["source_commit"]["files"][0].update(sha="f"*40),
            lambda m: m["source_compare"].update(ahead_by=2),
            lambda m: m["main_compare"]["merge_base_commit"].update(sha="0"*40),
            lambda m: m["main_compare"]["commits"][0].update(sha="0"*40),
            lambda m: m["source_commit"]["commit"]["committer"].update(date="2026-12-24T20:00:00Z"),
            lambda m: m["source_commit"]["commit"]["committer"].update(email="unknown"),
        ]
        for i, mutate in enumerate(mutations):
            with self.subTest(i=i):
                md, raw = self.make()
                mutate(md)
                with self.assertRaises(ValueError):
                    bind.materialize(artifact_raw=raw, now=NOW, **md)

    def test_reject_zip_digest_duplicate_traversal_and_status_contradiction(self):
        md, raw = self.make()
        with self.assertRaises(ValueError):
            bind.materialize(artifact_raw=raw + b"bad", now=NOW, **md)
        for entries in ([], [("collector-status.json", b'{"cfgi_sentiment":0}')],
                        [("collector-status.json", b'{"cfgi_sentiment":true}')],
                        [("collector-status.json", b'{"cfgi_sentiment":0,"cfgi_sentiment":1}')],
                        [("collector-status.json", b'{"cfgi_sentiment":1}'), (bind.RECEIPT, b"{}")],
                        [("collector-status.json", b'{"cfgi_sentiment":1}'), ("../bad", b"no")],
                        [("collector-status.json", b'{"cfgi_sentiment":1}'), ("collector-status.json", b"{}")]):
            md, _ = fixture()
            md, raw = with_zip(md, entries)
            with self.assertRaises(ValueError):
                bind.materialize(artifact_raw=raw, now=NOW, **md)

    def test_positive_source_missing_receipt_and_tampered_pair_fail(self):
        md, entries = fixture(True)
        for altered in ([x for x in entries if x[0] != bind.RECEIPT],
                        [(k, v + b" " if k == bind.RECEIPT else v) for k, v in entries],
                        [(k, v + b" " if k == bind.SNAPSHOT else v) for k, v in entries]):
            clone, raw = with_zip(md, altered)
            with self.assertRaises(ValueError):
                bind.materialize(artifact_raw=raw, now=NOW, **clone)

    def test_metadata_failed_diagnostic_can_never_be_latest(self):
        md, _ = self.make()
        p = bind.diagnose_failed_capture(now=NOW, **md)
        self.assertEqual(p["status"], "UNKNOWN")
        self.assertEqual(p["diagnostic_binding"]["artifact_body_attested"], False)
        self.assertNotIn("source_binding", p)
        with self.assertRaises(ValueError):
            bind.latest_action(p, None)

    def test_legacy_cold_order_requires_exact_original_bytes_and_old_latest(self):
        md, entries = fixture(True)
        md, _ = with_zip(md, entries)
        files = {k: v for k, v in entries if k.startswith(bind.OWNER_DIR)}
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w:gz") as tar:
            for name, raw in files.items():
                member = tarfile.TarInfo(name)
                member.size = len(raw)
                tar.addfile(member, io.BytesIO(raw))
        arc = archive.getvalue()
        archive_path = f"03_DAILY_CAPTURE_LOGS/raw/2026/12/24/cfgi-owner-output-anchor-{RUN}-{ATTEMPT}.tar.gz"
        manifest_path = f"03_DAILY_CAPTURE_LOGS/raw/2026/12/24/RAW_MANIFEST_anchor-{RUN}-{ATTEMPT}.json"
        manifest = budget.canon({"contract": "RAW_OWNER_PAYLOAD_MANIFEST_v2",
            "run_id": f"anchor-{RUN}-{ATTEMPT}", "retention": "PERMANENT_GIT_COLD_LANE",
            "archives": [{"owner_dir": "cfgi-owner-output", "archive_path": archive_path,
                "archive_bytes": len(arc), "archive_sha256": bind.sha256(arc),
                "source_bytes": sum(map(len, files.values())), "members": [
                    {"path": k, "bytes": len(v), "sha256": bind.sha256(v)} for k, v in files.items()]}]})
        for path, data in ((archive_path, arc), (manifest_path, manifest)):
            md["source_commit"]["files"].append({"filename": path, "sha": bind.git_blob(data), "status": "added"})
        previous = budget.build(bind.parse(files[bind.RECEIPT]), f"gh-{RUN}", now=NOW)
        proof = bind.qualify_legacy_order(previous=previous, manifest_raw=manifest, archive_raw=arc, **md)
        self.assertFalse(proof["actions_zip_body_attested"])
        self.assertEqual(proof["legacy_status_sha256"], previous["status_sha256"])
        tamper = copy.deepcopy(previous)
        tamper["providers"]["CFGI"]["credits_remaining"] = 1
        with self.assertRaises(ValueError):
            bind.qualify_legacy_order(previous=packet_hash(tamper), manifest_raw=manifest, archive_raw=arc, **md)
        with self.assertRaises(ValueError):
            bind.qualify_legacy_order(previous=previous, manifest_raw=manifest, archive_raw=arc+b"x", **md)
        ambiguous = copy.deepcopy(md)
        a = dict(ambiguous["artifacts"]["artifacts"][0], name=f"daily-live-anchor-{RUN}-2")
        ambiguous["artifacts"]["artifacts"].append(a)
        ambiguous["artifacts"]["total_count"] = 2
        with self.assertRaises(ValueError):
            bind.qualify_legacy_order(previous=previous, manifest_raw=manifest, archive_raw=arc, **ambiguous)
        other, raw = self.make()
        newer = bind.materialize(artifact_raw=raw, now=NOW, **other)
        self.assertEqual(bind.latest_action(newer, previous), "HOLD_LEGACY_ORDER_UNPROVEN")
        legacy_source = dict(md, manifest_raw=manifest, archive_raw=arc)
        self.assertEqual(bind.latest_action(newer, previous, legacy_source=legacy_source), "NOOP_LEGACY_SAME_ATTEMPT")
        newer["source_run_id"] = newer["source_binding"]["source_run_id"] = f"gh-{RUN+1}-1"
        newer["source_binding"]["capture_recorded_at_utc"] = "2026-12-24T19:33:34Z"
        self.assertEqual(bind.latest_action(packet_hash(newer), previous, legacy_source=legacy_source), "WRITE_NEWER_BOUND")
        with self.assertRaises((ValueError, TypeError)):
            bind.latest_action(newer, previous, legacy_source=proof)
        bad_source = dict(legacy_source, archive_raw=arc + b"x")
        with self.assertRaises(ValueError):
            bind.latest_action(newer, previous, legacy_source=bad_source)

    def test_latest_precedence_duplicate_older_equal_and_unbound_legacy(self):
        md, raw = self.make()
        p = bind.materialize(artifact_raw=raw, now=NOW, **md)
        self.assertEqual(bind.latest_action(p, None), "WRITE_FIRST_BOUND")
        self.assertEqual(bind.latest_action(p, p), "NOOP_IDENTICAL_ATTEMPT")
        q = copy.deepcopy(p)
        q["source_binding"]["capture_sha256"] = "f"*64
        with self.assertRaises(ValueError):
            bind.latest_action(packet_hash(q), p)
        q = copy.deepcopy(p)
        q["source_run_id"] = q["source_binding"]["source_run_id"] = "gh-51653131397-1"
        q["source_binding"]["capture_recorded_at_utc"] = "2026-12-24T19:30:00Z"
        self.assertEqual(bind.latest_action(packet_hash(q), p), "NOOP_OLDER_CAPTURE")
        self.assertEqual(bind.latest_action(p, q), "WRITE_NEWER_BOUND")
        q["source_binding"]["capture_recorded_at_utc"] = p["source_binding"]["capture_recorded_at_utc"]
        self.assertEqual(bind.latest_action(packet_hash(q), p), "HOLD_EQUAL_CLOCK_DIFFERENT_ATTEMPT")
        q = copy.deepcopy(p)
        q.pop("source_binding")
        self.assertEqual(bind.latest_action(p, packet_hash(q)), "HOLD_LEGACY_ORDER_UNPROVEN")


if __name__ == "__main__":
    unittest.main()
