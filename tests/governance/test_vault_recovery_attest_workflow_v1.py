"""WO-VA1 workflow contract: only the trusted main event can receive the read token."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/vault-recovery-attest.yml"
GUARD = ("github.repository == 'Donh91/Investering-Framework-Archive-v1' && "
         "github.ref == 'refs/heads/main' && (github.event_name == 'workflow_dispatch' || "
         "(github.event_name == 'issue_comment' && github.event.issue.number == 1593 && "
         "github.event.comment.user.login == 'framework-vault-receipts[bot]' && "
         "github.event.comment.user.type == 'Bot' && "
         "github.event.comment.performed_via_github_app.id == 5759401 && "
         "startsWith(github.event.comment.body, '<!-- VAULT_FINAL_REF_RECEIPT_v1:')))")


class VaultAttestWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.raw = WORKFLOW.read_text(encoding="utf-8")
        self.doc = yaml.safe_load(self.raw)
        self.assertEqual(set(self.doc["jobs"]), {"attest"})
        self.job = self.doc["jobs"]["attest"]

    def test_exact_triggers_and_permissions(self):
        self.assertEqual(self.doc.get("on", self.doc.get(True)),
                         {"issue_comment": {"types": ["created"]}, "workflow_dispatch": None})
        self.assertEqual(self.doc["permissions"], {})
        self.assertEqual(self.job["permissions"], {"contents": "read", "issues": "write"})
        self.assertEqual(self.doc["concurrency"], {"group": "vault-recovery-attest", "cancel-in-progress": False})
        self.assertEqual(self.job["environment"], "vault-attest")
        self.assertEqual(self.job["runs-on"], "ubuntu-latest")
        self.assertEqual(self.job["timeout-minutes"], 10)

    def test_exact_guard(self):
        self.assertEqual(" ".join(self.job["if"].split()), GUARD)
        self.assertNotIn("continue-on-error", self.job)
        self.assertNotIn("env", self.job)
        self.assertNotIn("env", self.doc)

    def test_secret_only_at_isolated_step_and_pinned_checkout(self):
        steps = self.job["steps"]
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[0], {"uses": "actions/checkout@11d5960a326750d5838078e36cf38b85af677262",
                                   "with": {"ref": "${{ github.sha }}", "persist-credentials": False}})
        self.assertEqual(steps[1], {"name": "GET-only attest, one comment on #1593",
                                   "env": {"VAULT_ATTEST_READ_TOKEN": "${{ secrets.VAULT_ATTEST_READ_TOKEN_SECRET }}",
                                           "GH_TOKEN": "${{ github.token }}",
                                           "TRIGGER_COMMENT_ID": "${{ github.event.comment.id }}"},
                                   "run": "python3 -I -B scripts/governance/vault_recovery_attest_run_v1.py"})
        self.assertEqual(self.raw.count("secrets."), 1)
        self.assertEqual(self.raw.count("VAULT_ATTEST_READ_TOKEN_SECRET"), 1)


if __name__ == "__main__":
    unittest.main()
