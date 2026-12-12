"""Offline attestation contract tests. No network or credentials."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import unittest

from scripts.governance.vault_recovery_attest_v1 import (
    ARCHIVE, VAULT, APP_ID, BOT_ID, FINAL, NATIVE, RULESET_PINS, WORKFLOW, verify_pair,
)

SRC, TREE, SNAP, MAIN = ("a"*40, "b"*40, "c"*40, "d"*40)
DIGEST = "e"*64
STAMP = "2026-12-03T00:38:44Z"
TS = "2026-12-03T00:40:00Z"
NOW = datetime(2026, 12, 3, 8, tzinfo=timezone.utc)
ROOT = f"https://api.github.com/repos/{ARCHIVE}/issues/1593"
STAGE = "refs/heads/agent/task-20261203-recovery-47004020852-1"
REF = "refs/heads/backup/vault-final-20261203-47004020852-1"


def comment(cid, marker, payload):
    return {"id": cid, "issue_url": ROOT, "created_at": TS, "updated_at": TS,
            "user": {"id": BOT_ID, "login": "framework-vault-receipts[bot]", "type": "Bot"},
            "performed_via_github_app": {"id": APP_ID, "slug": "framework-vault-receipts"},
            "body": f"<!-- {marker}:47004020852-1 -->\n\n~~~json\n{json.dumps(payload)}\n~~~\n"}


def evidence():
    core = {"run_id": "47004020852", "run_attempt": "1", "snapshot_commit": SNAP,
            "source_sha": SRC, "source_tree_sha": TREE, "manifest_sha256": DIGEST}
    n = {**core, "schema": NATIVE, "verified_at_utc": STAMP, "restore": "PASS_ALL_FILES_AND_GIT_TREE",
         "snapshot_ref": STAGE, "manifest_identity": "manifests/2026-12-03-run-47004020852-1__snapshot-manifest.json"}
    f = {**core, "schema": FINAL, "verified_at_utc": TS, "original_native_comment_id": 41,
         "ruleset_id": 26489349, "final_ref": REF, "final_state": "CREATED_BY_THIS_FINALIZER"}
    br = lambda ref: {"ref": ref, "object": {"sha": SNAP, "type": "commit"}}
    rule = lambda i, ref, types: {"id": i, "target": "branch", "enforcement": "active",
                "bypass_actors": [], "conditions": {"ref_name": {"include": [ref], "exclude": []}},
                "rules": [{"type": k} for k in types]}
    return dict(native=comment(41, NATIVE, n), final=comment(42, FINAL, f),
                run={"id": 47004020852, "run_attempt": 1, "path": WORKFLOW, "status": "completed",
                     "conclusion": "success", "repository": {"full_name": VAULT}},
                jobs={"total_count": 2, "jobs": [{"name": k, "status": "completed", "conclusion": "success"}
                                                 for k in ("snapshot", "publish_archive_receipt")]},
                stage=br(STAGE), seal=br(REF), manifest_digest=DIGEST,
                manifest={"source_sha": SRC, "source_tree_sha": TREE},
                source={"sha": SRC, "commit": {"tree": {"sha": TREE}}},
                main=MAIN, comparison={"status": "ahead", "merge_base_commit": {"sha": SRC}},
                rulesets=[rule(26489349, "refs/heads/backup/vault-final-*", ("update","deletion","non_fast_forward")),
                          rule(26439078, "refs/heads/agent/task-*", ("deletion","non_fast_forward")),
                          rule(24772605, "refs/heads/main", ("deletion","non_fast_forward"))])


class AttestTests(unittest.TestCase):
    def assert_rejects(self, reason, change):
        data = evidence()
        change(data)
        self.assertIn(reason, verify_pair(data, NOW))

    def test_valid(self):
        self.assertEqual([], verify_pair(evidence(), NOW))

    def test_expired_at_exactly_24h(self):
        t = datetime.fromisoformat("2026-12-04T00:38:44+00:00")
        self.assertIn("FRESHNESS", verify_pair(evidence(), t))

    def test_incomplete_or_wrong_attempt(self):
        for key, v in (("conclusion","failure"), ("run_attempt",2), ("status","in_progress"),
                       ("path",".github/workflows/other.yml")):
            with self.subTest(key=key):
                self.assert_rejects("RUN", lambda d: d["run"].update({key:v}))

    def test_job_failure_and_incomplete(self):
        self.assert_rejects("JOBS", lambda d: d["jobs"]["jobs"][0].update(conclusion="failure"))
        self.assert_rejects("JOBS", lambda d: d["jobs"].update(total_count=3))

    def test_ref_mismatch(self):
        self.assert_rejects("SEALED_REF", lambda d: d["seal"]["object"].update(sha=MAIN))
        self.assert_rejects("STAGING_REF", lambda d: d["stage"].update(ref=REF))

    def test_manifest(self):
        self.assert_rejects("MANIFEST", lambda d: d.update(manifest_digest=TREE))
        self.assert_rejects("MANIFEST", lambda d: d["manifest"].update(source_sha=MAIN))

    def test_source(self):
        self.assert_rejects("ANCESTRY", lambda d: d["comparison"].update(status="diverged"))
        self.assert_rejects("SOURCE_TREE", lambda d: d["source"]["commit"]["tree"].update(sha=MAIN))

    def test_rules(self):
        self.assert_rejects("RULESETS", lambda d: d["rulesets"][0].update(bypass_actors=[{}]))
        self.assert_rejects("RULESETS", lambda d: d["rulesets"][0].update(enforcement="disabled"))
        self.assert_rejects("RULESETS", lambda d: d["rulesets"][0]["rules"].pop())
        self.assert_rejects("RULESETS", lambda d: d["rulesets"][0]["conditions"]["ref_name"]["exclude"].append(REF))

    def test_forged_and_edited_comment(self):
        self.assert_rejects("RECEIPTS", lambda d: d["final"].update(performed_via_github_app=None))
        self.assert_rejects("RECEIPTS", lambda d: d["final"]["user"].update(type="User"))
        self.assert_rejects("RECEIPTS", lambda d: d["final"].update(updated_at="2026-12-03T00:41:00Z"))

    def test_pair_identity(self):
        self.assert_rejects("PAIR", lambda d: d["final"].update(body=d["final"]["body"].replace(
            '"original_native_comment_id": 41', '"original_native_comment_id": 99')))
        self.assert_rejects("PAIR", lambda d: d["final"].update(body=d["final"]["body"].replace(DIGEST, "f"*64)))

    def test_missing_source_inputs_fail(self):
        self.assert_rejects("RUN", lambda d: d.update(run={"status": 404}))
        self.assert_rejects("MANIFEST", lambda d: d.update(manifest=None))



def read_only_view(data):
    """What a read-only (non-admin) token sees: no bypass_actors, its own bypass type."""
    for r in data["rulesets"]:
        r.pop("bypass_actors")
        r["current_user_can_bypass"] = "never"
        r["updated_at"] = RULESET_PINS[r["id"]][2]
    return data


class LiveWireTests(unittest.TestCase):
    """Production wire shapes read back 2026-12-03 (Bridge CUSTODY-UNBLOCK-20261203)."""

    def test_same_second_seal_and_comment(self):
        # Live: final verified_at 00:40:35.324589, comment created_at 00:40:35Z.
        data = evidence()
        data["final"]["body"] = data["final"]["body"].replace(TS, "2026-12-03T00:40:35.324589+00:00")
        for k in ("created_at", "updated_at"):
            data["final"][k] = "2026-12-03T00:40:35Z"
        self.assertNotIn("FRESHNESS", verify_pair(data, NOW))

    def test_seal_after_publish_second_still_rejected(self):
        data = evidence()
        data["final"]["body"] = data["final"]["body"].replace(TS, "2026-12-03T00:40:01.000001+00:00")
        self.assertIn("FRESHNESS", verify_pair(data, NOW))

    def test_main_ruleset_live_pattern(self):
        self.assertEqual([], verify_pair(evidence(), NOW))
        data = evidence()
        data["rulesets"][2]["conditions"]["ref_name"]["include"] = ["refs/heads/other"]
        self.assertIn("RULESETS", verify_pair(data, NOW))

    def test_read_only_token_view_qualifies_only_when_unchanged(self):
        self.assertEqual([], verify_pair(read_only_view(evidence()), NOW))
        for change in (lambda r: r.update(updated_at="2026-12-04T00:00:00Z"),
                       lambda r: r.update(current_user_can_bypass="always"),
                       lambda r: r.update(current_user_can_bypass="pull_requests_only"),
                       lambda r: r.pop("current_user_can_bypass"),
                       lambda r: r.pop("updated_at")):
            for i in range(3):
                with self.subTest(ruleset=i):
                    data = read_only_view(evidence())
                    change(data["rulesets"][i])
                    self.assertIn("RULESETS", verify_pair(data, NOW))

    def test_visible_bypass_list_still_decides(self):
        data = read_only_view(evidence())
        data["rulesets"][0]["bypass_actors"] = [{"actor_type": "Integration", "actor_id": 1}]
        self.assertIn("RULESETS", verify_pair(data, NOW))

class ConsumerTests(unittest.TestCase):
    def evidence(self):
        from scripts.governance.vault_recovery_attest_v1 import ATTEST_WORKFLOW
        run = dict(id=555, run_attempt=1, path=ATTEST_WORKFLOW, head_branch="main", status="completed",
                   conclusion="success", repository={"full_name": ARCHIVE}, event="issue_comment",
                   head_sha=MAIN, run_started_at="2026-12-03T00:39:00Z", updated_at="2026-12-03T00:41:00Z")
        c = dict(issue_url=ROOT, created_at=TS, updated_at=TS,
                 user={"login": "github-actions[bot]", "id": 41898282, "type": "Bot"})
        p = dict(verdict="PASS", release_permission=False, final_comment_id=42, attest_run_id=555,
                 attest_run_attempt=1, attest_workflow_path=ATTEST_WORKFLOW, attest_workflow_sha=MAIN,
                 attest_event="issue_comment", snapshot_at_utc=STAMP)
        return c, p, run

    def prove(self, c, p, r, found=TREE, pinned=TREE, final=42):
        from scripts.governance.vault_recovery_attest_v1 import verify_attest_run
        return verify_attest_run(c, p, r, found, pinned, NOW, final)

    def test_native_provenance(self):
        self.assertTrue(self.prove(*self.evidence()))

    def test_bot_is_not_enough(self):
        for k, v in (("path",".github/workflows/other.yml"), ("run_attempt",2), ("conclusion","failure"),
                     ("head_branch","different"), ("event","push"), ("updated_at","2026-12-03T00:39:05Z")):
            with self.subTest(key=k):
                c, p, r = self.evidence()
                r[k] = v
                self.assertFalse(self.prove(c, p, r))

    def test_unpinned_superseded_or_edited(self):
        self.assertFalse(self.prove(*self.evidence(), found=SNAP))
        self.assertFalse(self.prove(*self.evidence(), final=43))
        c, p, r = self.evidence()
        c["updated_at"] = "2026-12-03T00:40:01Z"
        self.assertFalse(self.prove(c, p, r))
