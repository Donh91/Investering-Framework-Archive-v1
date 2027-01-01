"""Synthetic load witness for native receipt followup, never production authority."""
from datetime import timedelta
from pathlib import Path
from unittest import mock
import contextlib
import copy
import io
import unittest

from scripts.learning import strategic_compass_outcomes as scm
from scripts.oracle import custody_receipt_v1 as cr
from tests.oracle.test_custody_window_candidate_v1 import fixtures, reader, AS_OF
from tests.oracle import synthetic_chain_v1 as syn
from tests.oracle.test_custody_receipt_v1 import OfflineCase


class NativeCustodyFairness(OfflineCase):
    def make_cohorts(self, bindings):
        # The real verifier below consumes these exact fixture bindings; the
        # publication census is mocked, not a second or actual issuer.
        targets = {b["target_key"]: {"identity": b} for b in bindings}
        return [{"week": "2026-W51", "targets": {"fixture": targets}}]

    def sweep(self, bindings, routes, snapshot, slot=None, cap=60, comments=None, now=AS_OF):
        readers, opener = reader(routes, snapshot, cap=cap)
        comments = self.make_cohorts(bindings) if comments is None else comments
        calls = []

        def attempt(repo, cohort, target, *, as_of, authenticated_custody):
            binding = target["identity"]
            key = binding["target_key"]
            calls.append(key)
            try:
                pins = authenticated_custody(repo, binding, as_of=as_of)
            except cr.CustodyError as exc:
                status = exc.code
            else:
                status = "VERIFIED" if pins else "NO_RECEIPT"
            return {"target_key": key, "status": status}

        extra = {} if slot is None else {"rotation_slot": slot}
        with mock.patch.object(scm, "_receipt_frozen_targets", side_effect=lambda r,c,n:c), \
             mock.patch.object(scm, "settle_receipt_target", side_effect=attempt), \
             contextlib.redirect_stderr(io.StringIO()):
            rows = scm.receipt_followup(Path("."), now, comments, authenticated_custody=readers, **extra)
        return rows, calls, readers.counts(), opener.calls

    def test_native_fairness_72_all_verified_without_higher_budget(self):
        bindings, routes, snapshot = fixtures(72)
        first = set()
        covered = set()
        counts = []
        old_rows, *_ = self.sweep(bindings, routes, snapshot)
        old = {r["target_key"] for r in old_rows if r["status"] == "VERIFIED"}
        self.assertLess(len(old), 72)
        for slot in range(72):
            rows, calls, count, actual = self.sweep(bindings, routes, snapshot, slot=slot)
            first.add(calls[0])
            self.assertEqual(len(actual), count["reads"])
            self.assertLessEqual(count["reads"], 60)
            self.assertEqual([r["target_key"] for r in rows], [b["target_key"] for b in bindings])
            covered.update(r["target_key"] for r in rows if r["status"] == "VERIFIED")
            counts.append(len(covered))
            if len(covered) == 72:
                break
        self.assertEqual(len(covered), 72)
        self.assertLessEqual(len(counts), 12, counts)
        self.assertGreater(len(first), 1)
        print("ORACLE_SYNTHETIC_ROTATION_COVERAGE", counts)

    def test_narrow_budget_each_key_is_first_within_one_fixed_cycle(self):
        bindings,routes,snapshot=fixtures(24)
        first = set()
        for slot in range(24):
            rows,calls,counts,_=self.sweep(bindings,routes,snapshot,slot=slot,cap=6)
            first.add(calls[0])
            self.assertEqual(next(row["status"] for row in rows if row["target_key"] == calls[0]), "VERIFIED")
            self.assertLessEqual(counts["reads"],6)
            self.assertEqual(len(rows),24)
        self.assertEqual(first,{b["target_key"] for b in bindings})

    def test_no_receipt_edit_and_budget_are_not_authority(self):
        bindings,routes,snapshot=fixtures(13)
        routes["issues/722/comments?per_page=100&page=1"].pop(0)
        from tests.oracle.test_custody_receipt_v1 import RECEIPT_ID
        routes[f"issues/comments/{RECEIPT_ID+1}"]["body"] += "\n"
        rows,_,_,_=self.sweep(bindings,routes,snapshot,slot=0,cap=30)
        status={r["target_key"]:r["status"] for r in rows}
        self.assertEqual(status[bindings[0]["target_key"]],"NO_RECEIPT")
        self.assertEqual(status[bindings[1]["target_key"]],"ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH")
        self.assertIn("ORACLE_CUSTODY_API_BUDGET_EXHAUSTED",status.values())

    def test_duplicate_conflict_future_and_original_order(self):
        bindings,routes,snapshot=fixtures(13)
        valid=self.make_cohorts(bindings)[0]
        conflict={"week":"2026-W52","targets":{"fixture":{"a":{"identity":bindings[0]}}}}
        conflicting={"week":"2026-W52","targets":{}}
        future=dict(bindings[0],target_key="future",target_at_utc=scm._oracle_time(bindings[0]["target_at_utc"]).isoformat().replace("+00:00","Z"))
        future["target_at_utc"]=(AS_OF+timedelta(days=1)).isoformat().replace("+00:00","Z")
        comments=[valid,valid,conflict,conflicting,{"week":"2027-W01","targets":{"fixture":{"a":{"identity":future}}}}]
        rows,calls,_,_=self.sweep(bindings,routes,snapshot,slot=7,comments=comments)
        self.assertEqual([r["target_key"] for r in rows],[b["target_key"] for b in bindings])
        self.assertEqual(len(calls),len(set(calls)))
        self.assertNotEqual(calls,[b["target_key"] for b in bindings])

    def test_empty_singleton_and_invalid_slot(self):
        bindings,routes,snapshot=fixtures(1)
        self.assertEqual(self.sweep(bindings,routes,snapshot,slot=17,comments=[])[0],[])
        self.assertEqual(self.sweep(bindings,routes,snapshot,slot=17)[0][0]["status"],"VERIFIED")
        for slot in (-1,True,"2"):
            with self.assertRaisesRegex(ValueError,"ORACLE_CUSTODY_ROTATION_SLOT_INVALID"):
                self.sweep(bindings,routes,snapshot,slot=slot)

class RotatedOriginalOwnerChain(syn.ChainCase):
    def test_rotated_actual_owner_writes_once_and_fresh_tamper_refuses(self):
        c = self.chain("ETHBTC", 14)
        done = c.run_all()
        routes = c.api(done["body"]).routes
        key = done["binding"]["target_key"]
        def follow(slot, fixture_routes):
            custody, opener = reader(fixture_routes, c.snapshot())
            with c.consumer_transport():
                rows = scm.receipt_followup(c.repo, c.as_of, [c.publication],
                    authenticated_custody=custody, rotation_slot=slot)
            self.assertLessEqual(len(opener.calls), 60)
            return next(row for row in rows if row["target_key"] == key)
        first = follow(7, routes)
        self.assertEqual((first["status"],first["storage_status"]),("MATURED","CREATED"))
        path = c.outcome_path(done["cohort"])
        stored = path.read_bytes()
        repeat = follow(8, routes)
        self.assertEqual(repeat["storage_status"],"DUPLICATE_NOOP")
        corrupt = copy.deepcopy(routes)
        cid = c.receipt_comment(done["body"])["id"]
        # Change only the individual readback, not the listing. Every run
        # must reverify it; a previous successful slot is not authority.
        corrupt[f"issues/comments/{cid}"] = dict(corrupt[f"issues/comments/{cid}"])
        corrupt[f"issues/comments/{cid}"]["body"] += "\n"
        rejected = follow(9, corrupt)
        self.assertEqual(rejected["status"],"PENDING_ORIGINAL_SOURCE_ADMISSION")
        self.assertEqual(rejected["reason"],"ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH")
        self.assertEqual(path.read_bytes(), stored)


if __name__ == "__main__":
    unittest.main()
