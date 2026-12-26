"""Mutants for the public-only shadow verdict; no GitHub calls."""
import copy
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "governance"))
from s1_root_verdict_v1 import build_root_verdict, digest, force_none, REQUIRED

H, M, C = "a"*40, "b"*40, "c"*40
def fixture():
    return {"main": M, "run_id": 1, "run_attempt": 1, "repo": {"identity": True}, "complete": True,
            "pins": {"ok": True, "contract_blob": C}, "verdict": {"source": "OK", "t2": "OK", "main": M, "contract_blob": C, "bootstrap_3b": C},
            "main_moved_during_build": False, "lane": {"state": "ON", "halt": None},
            "rulesets": {"stable": True, "census": []}, "open_intents": [],
            "next": [{"action": "MERGE_IF_CLAUDE_APPROVE", "pr": 9, "head": H}],
            "prs": [{"n": 9, "head": H, "open": [], "writer": None, "paths": ["docs/x.md"], "shrinks": [], "lane": {"eligible": True, "risk_floor": "LOW"},
                     "main_overlap": [], "ci": {"state": "GREEN", "privacy": "NO_RESTRICTED_CONTENT", "checks": {"green": True}, "tuples": {k: {"s": "PASS", "job": 1} for k in REQUIRED}},
                     "review": {"changes_requested": False, "unresolved_p0p1": 0}}]}
class TestRootVerdict(unittest.TestCase):
    def test_clean_shadow_still_no_write(self):
        v = build_root_verdict(fixture())
        self.assertEqual(v["next_action"], "NONE")
        self.assertEqual(v["candidate"]["head"], H)
        self.assertEqual(v["preconditions"]["ci"]["state"], "PASS")
        self.assertEqual(v["preconditions"]["private_approval_and_veto"]["state"], "FAIL")
        d = v.pop("evidence_sha256")
        self.assertEqual(d, digest(v))

    def test_native_review_readiness_is_shadow_and_fails_closed(self):
        b = fixture()
        b["repo"]["id"] = 42
        p = {"reader_verified": True, "complete": True, "active_veto": False,
             "request_id": 30, "head_at": 1, "requested_at": 2,
             "author_ids": [10], "author_app_ids": [20], "eligible_ids": [10, 11],
             "review": {"repo_id": 42, "pr": 9, "head": H, "state": "APPROVED",
                        "review_id": 29, "principal_id": 11, "app_id": None, "submitted_at": 3}}
        b["native_review_proof"] = p
        def state(proof=None):
            v = build_root_verdict(b, native_review_proof=proof)
            self.assertEqual(v["next_action"], "NONE")
            self.assertEqual(v["preconditions"]["execution_authority"]["state"], "FAIL")
            self.assertNotIn("principal_id", json.dumps(v))
            return v["preconditions"]["native_independent_review"]["state"]
        self.assertEqual(state(), "FAIL")  # public brief cannot supply trusted proof
        self.assertEqual(state(p), "PASS")
        q = dict(p, eligible_ids=[11, 12], review=dict(p["review"], principal_id=12))
        first = build_root_verdict(b, native_review_proof=p)
        second = build_root_verdict(b, native_review_proof=q)
        self.assertNotEqual(first["evidence_sha256"], second["evidence_sha256"])
        for key, value in (("reader_verified", False), ("complete", False), ("active_veto", True),
                           ("active_veto", None), ("author_ids", []), ("eligible_ids", None),
                           ("requested_at", 1), ("request_id", True)):
            with self.subTest(key=key):
                self.assertEqual(state(dict(p, **{key: value})), "FAIL")
        for key, value in (("repo_id", 99), ("pr", 35), ("head", M), ("state", "DISMISSED"),
                           ("review_id", True), ("principal_id", 10), ("principal_id", 12),
                           ("app_id", 20), ("submitted_at", 2)):
            with self.subTest(key=key):
                self.assertEqual(state(dict(p, review=dict(p["review"], **{key: value}))), "FAIL")
        b["prs"][0]["review"]["changes_requested"] = True
        self.assertEqual(state(p), "FAIL")

    def test_live_shadow_uses_only_bound_native_choice_not_first_rank(self):
        b = fixture()
        b["thin"] = {"executor": "LIVE"}
        b["ranked"] = [dict(b["next"][0], pr=77), b["next"][0]]
        b["next"] = []
        decision = {"schema": "S1_DECISION_V1", "executor": "LIVE", "action": "MERGE",
                    "main": M, "contract_blob": C, "run_id": 1, "run_attempt": 1, "pr": 9, "head": H}
        b["decision"] = decision  # Embedded purported authority is deliberately ignored.
        self.assertEqual(build_root_verdict(b)["candidate"]["kind"], "NONE")
        shadow = build_root_verdict(b, native_decision=decision)
        self.assertEqual(shadow["candidate"], {"kind": "MERGE", "pr": 9, "head": H})
        self.assertEqual(shadow["preconditions"]["candidate"]["state"], "PASS")
        self.assertEqual(shadow["next_action"], "NONE")
        self.assertEqual(shadow["preconditions"]["execution_authority"]["state"], "FAIL")

        for key, value in (("schema", "unexpected"), ("executor", "SHADOW"), ("main", H),
                           ("contract_blob", H), ("run_id", True), ("run_attempt", 2),
                           ("action", "NOOP"), ("pr", 77), ("head", M)):
            with self.subTest(key=key):
                shadow = build_root_verdict(b, native_decision=dict(decision, **{key: value}))
                self.assertEqual(shadow["candidate"], {"kind": "NONE", "pr": None, "head": None})
                self.assertEqual(shadow["next_action"], "NONE")

    def test_observer_source_and_t2_are_required_without_legacy_paste(self):
        b = fixture()
        b["verdict"]["bootstrap_3b"] = None
        self.assertEqual(build_root_verdict(b)["preconditions"]["pins"]["state"], "FAIL")
        self.assertEqual(build_root_verdict(b, observer_mode=True)["preconditions"]["pins"]["state"], "PASS")
        for key, value in (("source", "SOURCE_UNVERIFIED(3)"), ("t2", "BRIEF_UNVERIFIED(pins)"),
                           ("main", H), ("contract_blob", H), ("bootstrap_3b", C)):
            changed = dict(b, verdict=dict(b["verdict"], **{key: value}))
            with self.subTest(key=key):
                self.assertEqual(build_root_verdict(changed, observer_mode=True)["preconditions"]["pins"]["state"], "FAIL")

    def test_mutants(self):
        mutants = [
            ("pins", lambda b: b["pins"].update(ok=False)),
            ("pins", lambda b: b["verdict"].update(bootstrap_3b="f"*40)),
            ("drift", lambda b: b.update(main_moved_during_build=True)),
            ("complete", lambda b: b.update(complete=False)),
            ("candidate", lambda b: b["next"][0].update(head="d"*40)),
            ("candidate", lambda b: b["prs"].append(copy.deepcopy(b["prs"][0]))),
            ("candidate", lambda b: b["prs"][0].update(open=["BLOCK"])),
            ("lane", lambda b: b["prs"][0]["lane"].update(risk_floor="HIGH_IMPACT")),
            ("lane", lambda b: b["lane"].update(halt=123)),
            ("ci", lambda b: b["prs"][0]["ci"]["tuples"].pop("gate")),
            ("ci", lambda b: b["prs"][0]["ci"]["tuples"]["gate"].update(job=True)),
            ("privacy", lambda b: b["prs"][0].update(gate_stale=["x"])),
            ("public_review", lambda b: b["prs"][0]["review"].update(changes_requested=True)),
            ("public_review", lambda b: b["prs"][0]["review"].update(unresolved_p0p1=False)),
            ("rulesets", lambda b: b["rulesets"].update(stable=False)),
            ("no_intents", lambda b: b.update(open_intents=[1])),
        ]
        for gate, mutate in mutants:
            with self.subTest(gate=gate, mutation=mutate):
                b=fixture(); mutate(b)
                v=build_root_verdict(b)
                self.assertEqual(v["next_action"], "NONE")
                self.assertEqual(v["preconditions"][gate]["state"], "FAIL")
    def test_private_and_untrusted_strings_never_serialized(self):
        b=fixture(); b["prs"][0]["private_review"]="DO_NOT_EMIT"; b["next"][0]["why"]="DO_NOT_EMIT"
        self.assertNotIn("DO_NOT_EMIT", json.dumps(build_root_verdict(b)))
    def test_shrink_recomputes_digest_and_erases_candidate(self):
        v=force_none(build_root_verdict(fixture()))
        self.assertEqual(v["candidate"]["kind"], "NONE")
        self.assertEqual(v.pop("evidence_sha256"), digest(v))
    def test_missing_and_malformed(self):
        for b in (None, [], {}, {"next":[{"action":[],"head":{},"pr":True}]}):
            self.assertEqual(build_root_verdict(b)["next_action"], "NONE")
