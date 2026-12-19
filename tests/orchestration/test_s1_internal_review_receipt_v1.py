"""Use actual Ed25519 signatures with ephemeral local test keys."""
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import base64
import subprocess
from tempfile import TemporaryDirectory
import unittest

here = Path(__file__).resolve()
script = here.parents[2] / "scripts/orchestration/s1_internal_review_receipt_v1.py"
if not script.is_file():
    script = here.with_name(script.name)
spec = spec_from_file_location("s1_receipt", script)
mod = module_from_spec(spec)
spec.loader.exec_module(mod)

TARGET = dict(repository_id=42, pull_request=9, base="a"*40, head="b"*40,
              diff_sha256="c"*64, policy_sha256="d"*64)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.key = self.dir / "test-key"
        self.run_openssl("genpkey", "-algorithm", "Ed25519", "-out", self.key)
        self.pub = self.run_openssl("pkey", "-in", self.key, "-pubout", "-outform", "DER")
        self.p = dict(TARGET, schema=mod.SCHEMA, writer_runs=["internal:chief:1"],
                      writer_census_complete=True, review_run="internal:codex:2",
                      request_run="internal:queue:3", review_mode="READ_ONLY",
                      head_observed_at=100, requested_at=101, reviewed_at=102,
                      expires_at=200, verdict="APPROVE")

    def run_openssl(self, *args):
        return subprocess.check_output(["openssl", *map(str, args)], stderr=subprocess.PIPE)

    def signed(self, p):
        f = self.dir / "payload"
        f.write_bytes(mod.canonical(p))
        sig = self.run_openssl("pkeyutl", "-sign", "-inkey", self.key, "-rawin", "-in", f)
        return dict(payload=deepcopy(p), signature=base64.b64encode(sig).decode())

    def check_status(self, receipt, status, **updates):
        params = dict(target=TARGET, public_key=self.pub, now=103, active_veto=False)
        params.update(updates)
        r = mod.assess(receipt, **params)
        self.assertEqual(r["status"], status)
        self.assertEqual(r["next_action"], "NONE")
        self.assertFalse(r["merge_authorized"])
        return r

    def test_exact_internal_review_bound_to_base_head_diff_policy(self):
        r = self.signed(self.p)
        self.assertIn("evidence_sha256", self.check_status(r, "SHADOW_CONTRACT_MATCH"))
        for k in ("base", "head", "diff_sha256", "policy_sha256"):
            self.check_status(r, "REVISION_MISMATCH", target=dict(TARGET, **{k: "e"*len(TARGET[k])}))
        self.check_status(r, "REVISION_MISMATCH", target=dict(TARGET, pull_request=10))

    def test_distinct_codex_writer_chief_reviewer(self):
        p = dict(self.p, writer_runs=["internal:codex:1"], review_run="internal:chief:2")
        self.check_status(self.signed(p), "SHADOW_CONTRACT_MATCH")

    def test_tampered_receipt_and_wrong_key_rejected(self):
        r = self.signed(self.p)
        r["payload"]["review_run"] = "internal:injected:4"
        self.check_status(r, "ISSUER_SIGNATURE_UNPROVEN")
        r = self.signed(self.p)
        other = self.dir / "other"
        self.run_openssl("genpkey", "-algorithm", "Ed25519", "-out", other)
        pub = self.run_openssl("pkey", "-in", other, "-pubout", "-outform", "DER")
        self.check_status(r, "ISSUER_SIGNATURE_UNPROVEN", public_key=pub)

    def test_even_signed_self_review_or_write_mode_cannot_pass(self):
        for delta in (dict(review_run=self.p["writer_runs"][0]),
                      dict(review_run=self.p["request_run"]), dict(review_mode="WRITE")):
            self.check_status(self.signed(dict(self.p, **delta)), "NONWRITER_UNPROVEN")

    def test_incomplete_census_veto_expiry_and_changes_requested(self):
        self.check_status(self.signed(dict(self.p, writer_census_complete=False)), "WRITER_CENSUS_UNPROVEN")
        self.check_status(self.signed(dict(self.p, verdict="REQUEST_CHANGES")), "NO_APPROVAL")
        r = self.signed(self.p)
        self.check_status(r, "VETO_OR_VETO_UNKNOWN", active_veto=None)
        self.check_status(r, "VETO_OR_VETO_UNKNOWN", active_veto=True)
        self.check_status(r, "RECEIPT_TIME_UNPROVEN", now=self.p["expires_at"])
        self.check_status(r, "RECEIPT_TIME_UNPROVEN", now=101)

    def test_projection_runs_actual_s1_c5_without_mutating_current_decision(self):
        def load_decision():
            path = here.parents[2] / "scripts/governance/s1_decision_v1.py"
            spec = spec_from_file_location("s1_decision_for_projection", path)
            module = module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        native = load_decision()
        entry = dict(n=9, head=TARGET["head"], author={"codex": True, "s1": False},
                     review={"codex": {"status": "INADMISSIBLE"}},
                     thin={"claude": "NONE"})
        p = self.signed(self.p)
        def project(item=entry, veto=False):
            return mod.project_c5(item, p, legacy_review_route=native.review_route,
                                  policy=native.RECALL_POLICY, target=TARGET,
                                  public_key=self.pub, now=103, active_veto=veto)
        before = native.review_route(entry, native.RECALL_POLICY)
        original = deepcopy(entry)
        self.assertEqual(before, (None, "C5:independent_review_required"))
        result = project()
        self.assertTrue(result["internal_c5_candidate"])
        self.assertEqual(result["native_c5_gate"], before[1])
        self.assertFalse(result["merge_authorized"])
        self.assertEqual(result["next_action"], "NONE")
        self.assertEqual(entry, original)
        self.assertEqual(native.review_route(entry, native.RECALL_POLICY), before)
        self.assertFalse(project(veto=True)["internal_c5_candidate"])
        self.assertFalse(project(dict(entry, head="e"*40))["internal_c5_candidate"])
        self.assertFalse(project(dict(entry, author={"codex": True, "s1": True}))["internal_c5_candidate"])
        for codex_state in ("FINDINGS", "NOT_PROVEN"):
            other = dict(entry, review={"codex": {"status": codex_state}})
            self.assertEqual(project(other)["status"], "NATIVE_STOP_UNCHANGED")
        other = dict(entry, thin={"claude": "VETO"})
        self.assertEqual(project(other)["native_c5_gate"], "C5:claude_veto")
        for author in ({"s1": False}, {"s1": False, "codex": None},
                       {"s1": False, "codex": 0}):
            unknown = dict(entry, author=author, review={"codex": {"status": "FINAL"}})
            projected = project(unknown)
            self.assertEqual(projected["status"], "CODEX_AUTHORSHIP_UNPROVEN")
            self.assertFalse(projected["internal_c5_candidate"])
        accepted = dict(entry, author={"codex": False, "s1": False},
                        review={"codex": {"status": "FINAL"}})
        self.assertEqual(project(accepted)["status"], "NATIVE_ROUTE_UNCHANGED")

    def test_missing_issuer_failed_closed(self):
        self.check_status(self.signed(self.p), "ISSUER_SIGNATURE_UNPROVEN", public_key=None)


if __name__ == "__main__":
    unittest.main()
