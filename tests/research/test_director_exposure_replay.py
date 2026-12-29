"""Offline exposure checks. No dates, outcomes or examples are written to the archive."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.api_agent.augment_director_learning_context import experiment_learning
from scripts.research import director_exposure_replay as replay

TIP = "1580191fe598a1173ab3f66c2bd95860ddc81e97"


def raw(obj):
    return json.dumps(obj, sort_keys=True).encode()


def packet(tick, ids=range(30), changed=(), protected=(), drift=False, increment=1,
           contract="EXPERIMENT_OUTCOME_COUNTS_v2", response=None):
    rows = [{"candidate_id": f"EC-{i:020x}", "state": replay.PRIORITY[i % 2] if i in protected
             else replay.PRIORITY[-1], "kind": "TEST", "title": "case",
             "observation_count": 4, "matured_outcome_count": 1 + (increment if i in changed else 0)} for i in ids]
    reg = raw({"contract": "EXPERIMENT_LIFECYCLE_REGISTRY_v1",
               "outcome_count_contract": contract,
               "authority": "SHADOW_ONLY_NO_AUTOMATIC_PROMOTION", "candidate_count": len(rows),
               "state_counts": Counter(row["state"] for row in rows), "candidates": rows,
               "generated_at_utc": f"2026-01-01T00:00:{tick:02d}Z"})
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "registry.json"
        path.write_bytes(reg)
        examples = experiment_learning(path)
    if drift:
        examples["decision_relevant_matured_examples"].reverse()
    ctx = raw({"experiment_learning": examples, "learning_context_provenance": [
        {"field": "experiment_learning", "path": replay.REGISTRY, "sha256": hashlib.sha256(reg).hexdigest()}]})
    out = raw({"status": "READY", "forecast_candidates": []} if response is None else response)
    receipt = raw({"contract": "API_AGENT_RECEIPT_v3", "task": "DAILY_DIRECTOR_SHADOW",
                   "status": "PASS", "response_id": "test", "created_unix": 1767225600 + tick,
                   "context_hash": hashlib.sha256(ctx).hexdigest(), "output_hash": hashlib.sha256(out).hexdigest()})
    return reg, ctx, receipt, out


def snap(*args, **kwargs):
    return replay.snapshot(*packet(*args, **kwargs))


class DirectorExposureReplay(unittest.TestCase):
    def test_priority_and_deferred_at_cutoff(self):
        before = snap(0)
        after = snap(1, changed=range(28), protected=(28, 29))
        result = replay.replay([before, after])
        self.assertEqual(result["immediate"]["shadow"]["increase"], 18)
        self.assertEqual(result["shadow_outstanding"], 10)
        self.assertEqual(result["decision_quality"], "UNKNOWN")
        self.assertEqual(result["economic_effect"], "UNKNOWN")
        next_run = snap(2, changed=range(28), protected=(28, 29))
        result = replay.replay([before, after, next_run])
        self.assertEqual(result["shadow_seen_later"], 10)
        self.assertEqual(result["shadow_outstanding"], 0)
        self.assertEqual(result["changes"], {"increase": 28, "entry": 0})

    def test_only_same_pool_increases_have_an_explicit_baseline(self):
        old = {"state": replay.PRIORITY[-1], "matured_outcome_count": 5}
        current = dict(old, matured_outcome_count=8)
        supported = dict(old, state=replay.PRIORITY[0])
        self.assertEqual(replay.change_fields(old, current), {
            "change": "increase", "previous_matured_outcome_count": 5, "matured_outcome_delta": 3})
        self.assertEqual(replay.change_fields(None, current), {"change": "entry"})
        self.assertEqual(replay.change_fields(supported, current), {"change": "entry"})
        self.assertEqual(replay.change_fields(old, supported), {})
        self.assertEqual(replay.change_fields(old, old), {})
        with self.assertRaisesRegex(ValueError, "count reversal"):
            replay.change_fields(current, old)
        self.assertEqual(replay.compact_size(["ø"]), 6)

    def test_reentry_after_gap_cannot_use_an_old_display(self):
        before = snap(0)
        displaced = snap(1, changed=range(1, 21))
        back = snap(2, changed=range(21))
        report = replay.replay([before, displaced, back])
        # ID 0 was absent from the intervening shadow list, but present in the registry.
        self.assertEqual(report["immediate"]["shadow"]["increase"], 21)
        self.assertEqual(report["adjacent_increases"], {"actual": 20, "shadow": 19, "both": 19})
        sizes = report["compact_list_utf8_bytes"]
        tag_size = replay.compact_size({"change": "increase", "previous_matured_outcome_count": 1,
                                        "matured_outcome_delta": 1}) - 1
        self.assertEqual(sizes["shadow_with_changes"] - sizes["shadow"], 21 * tag_size)

    def test_new_entry_is_not_a_known_delta(self):
        result = replay.replay([snap(0), snap(1, ids=range(31), changed=(29,))])
        self.assertEqual(result["changes"], {"increase": 1, "entry": 1})
        self.assertEqual(result["immediate"]["actual"], {"increase": 0, "entry": 0})
        self.assertEqual(result["immediate"]["shadow"], result["changes"])

    def test_unshown_values_remain_unresolved(self):
        result = replay.replay([snap(0), snap(1, changed=range(30)),
                                snap(2, changed=range(30), protected=range(20, 30))])
        self.assertEqual(result["shadow_unresolved"], 10)
        self.assertEqual(result["shadow_seen_later"], 0)

    def test_superseded_value_is_unresolved_at_cutoff(self):
        runs = [snap(0, ids=range(21), protected=range(20)),
                snap(1, ids=range(21), protected=range(20), changed=(20,)),
                snap(2, ids=range(21), protected=range(20), changed=(20,), increment=2)]
        cutoff = replay.replay(runs)
        self.assertEqual((cutoff["shadow_unresolved"], cutoff["shadow_outstanding"]), (1, 1))
        # Releasing all 20 protected rows also creates 20 entries. The older
        # count uses one slot, leaving exactly one new entry for the next run.
        runs.append(snap(3, ids=range(21), changed=(20,), increment=2))
        later = replay.replay(runs)
        self.assertEqual((later["shadow_unresolved"], later["shadow_seen_later"]), (1, 1))
        self.assertEqual(later["changes"], {"increase": 2, "entry": 20})
        self.assertEqual(later["immediate"]["shadow"], {"increase": 0, "entry": 19})
        self.assertEqual(later["shadow_outstanding"], 1)
        final = replay.replay(runs + [snap(4, ids=range(21), changed=(20,), increment=2)])
        self.assertEqual((final["shadow_unresolved"], final["shadow_seen_later"]), (1, 2))
        self.assertEqual((final["shadow_deferred"], final["shadow_outstanding"]), (3, 0))

    def test_receipt_pass_is_separate_from_output_status_and_mentions(self):
        shown, extra, hidden = (f"EC-{i:020x}" for i in (0, 1, 29))
        reply = {"status": "DEGRADED", "forecast_candidates": [{"rationale": f"{shown} {hidden}"}],
                 "summary": f"{shown} {extra}x prefix{extra}"}
        report = replay.replay([snap(0), snap(1, changed=(0, 29), response=reply)])
        self.assertEqual(report["actual_responses"], {
            "status_counts": {"READY": 1, "DEGRADED": 1}, "forecast_slots": 1,
            "displayed_ids_mentioned": 1, "changed_displayed_ids_mentioned": 1})
        self.assertEqual(report["decision_quality"], "UNKNOWN")
        self.assertEqual(report["economic_effect"], "UNKNOWN")
        no_change = replay.replay([snap(0), snap(1, response=reply)])
        self.assertEqual(no_change["actual_responses"]["changed_displayed_ids_mentioned"], 0)

    def test_whole_run_usage_is_distinct_from_example_bytes(self):
        def measured(tick, **changes):
            reg, ctx, receipt, out = packet(tick)
            record = {**json.loads(receipt), "response_id": f"r{tick}", "response_ids": [f"r{tick}"],
                      "attempt_count": 1, "input_tokens": 400, "output_tokens": 30,
                      "estimated_cost_usd": 0.00012345, **changes}
            return replay.snapshot(reg, ctx, raw(record), out)

        self.assertEqual(replay.receipt_usage([]), {"status": "UNAVAILABLE"})
        before = measured(0)
        retried = measured(1, response_ids=["attempt", "r1"], attempt_count=2)
        report = replay.replay([before, retried])
        self.assertEqual(report["actual_receipt_usage"], {
            "status": "REPORTED", "attempts": 3, "input_tokens": 800,
            "output_tokens": 60, "estimated_cost_usd": "0.00024690"})
        self.assertNotIn("shadow_receipt_usage", report)
        for bad in [snap(1), measured(1, input_tokens=True), measured(1, output_tokens=0),
                    measured(1, estimated_cost_usd=float("nan")), measured(1, estimated_cost_usd=-1),
                    measured(1, attempt_count=True), measured(1, response_ids=["different"]),
                    measured(1, response_ids=["r0", "r1"], attempt_count=2),
                    measured(1, response_ids=["r1", "r1"], attempt_count=2)]:
            limited = replay.replay([before, bad])
            self.assertEqual(limited["actual_receipt_usage"], {"status": "UNAVAILABLE"})
            self.assertEqual(limited["immediate"], report["immediate"])

    def test_decoded_id_boundaries_include_control_whitespace(self):
        first, second, other = (f"EC-{i:020x}" for i in range(3))
        reply = {"status": "BLOCKED", "forecast_candidates": [],
                 "summary": f"first\n{first}", "uncertainties": [f"second\t{second}", {other: None}]}
        self.assertEqual(replay.output_summary(raw(reply)), ("BLOCKED", 0, {first, second}))

    def test_unknown_output_is_not_zero_even_with_matching_digest(self):
        for response in ({}, {"status": "PASS", "forecast_candidates": []},
                         {"status": "READY", "forecast_candidates": [None]},
                         {"status": "READY", "forecast_candidates": {}}):
            with self.assertRaises(ValueError):
                snap(1, response=response)
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            replay.output_summary(b'{"status":"READY","status":"BLOCKED","forecast_candidates":[]}')

    def test_refuse_mixed_bytes_and_projection(self):
        original = packet(1)
        for i in (0, 1, 3):
            mixed = list(original)
            mixed[i] += b" "
            with self.assertRaises(ValueError):
                replay.snapshot(*mixed)
        with self.assertRaisesRegex(ValueError, "projection"):
            snap(1, drift=True)
        for version in (None, "EXPERIMENT_OUTCOME_COUNTS_v1"):
            with self.assertRaisesRegex(ValueError, "count contract"):
                snap(1, contract=version)
        with self.assertRaisesRegex(ValueError, "missing maturity"):
            snap(1, changed=(0,), increment=-1)
        with self.assertRaisesRegex(ValueError, "identity"):
            snap(1, ids=[0, 0])
        with self.assertRaises(ValueError):
            replay._unique([("count", 1), ("count", 2)])
        self.assertFalse(replay._integer(True))

    def test_unsafe_history_is_not_zero(self):
        before = snap(1, changed=(29,))
        for bad in [before, snap(2), snap(2, ids=range(29))]:
            with self.assertRaises(ValueError):
                replay.replay([before, bad])
        with self.assertRaises(ValueError):
            replay.replay([before])
        with self.assertRaises(ValueError):
            list(replay.history("main", 60))

    def test_frozen_sixty_publications_in_full_checkout(self):
        # The existing full-suite job checks out complete history. Allow offline source tarballs.
        if subprocess.run(["git", "cat-file", "-e", TIP + "^{commit}"],
                          capture_output=True).returncode:
            self.skipTest("historical Director publications not installed")
        report = replay.replay(replay.history(TIP, 60))
        self.assertEqual((report["runs"], report["slots_per_lane"]), (60, 1200))
        self.assertEqual(report["actual_receipt_usage"], {
            "status": "REPORTED", "attempts": 60, "input_tokens": 2877909,
            "output_tokens": 171398, "estimated_cost_usd": "0.37348990"})
        self.assertEqual(report["unique"], {"actual": 23, "shadow": 283})
        self.assertEqual(report["changes"], {"increase": 155, "entry": 126})
        self.assertEqual(report["immediate"], {"actual": {"increase": 17, "entry": 3},
                                              "shadow": {"increase": 155, "entry": 104}})
        self.assertEqual(report["adjacent_increases"], {"actual": 17, "shadow": 17, "both": 10})
        sizes = report["compact_list_utf8_bytes"]
        self.assertEqual((sizes["actual"], sizes["shadow"]), (268177, 268284))
        self.assertEqual(sizes["shadow_with_changes"], 282628)
        self.assertEqual(report["actual_responses"], {
            "status_counts": {"DEGRADED": 60}, "forecast_slots": 110,
            "displayed_ids_mentioned": 0, "changed_displayed_ids_mentioned": 0})
        self.assertEqual((report["shadow_deferred"], report["shadow_seen_later"]), (22, 22))
        self.assertEqual((report["shadow_outstanding"], report["shadow_unresolved"]), (0, 0))

    def test_published_director_bindings_exclude_standing_retests(self):
        """A visible proposal, a fresh candidate ID and a direct freeze are different counts."""
        import sys
        from datetime import datetime, timedelta
        from unittest.mock import patch

        # The binding owner adds its local experiment imports to the module search path.
        with patch.object(sys, "path", list(sys.path)):
            from scripts.api_agent import materialize_director_confidence_binding as owner

        cases = (
            ("9dd2af449244998b138ee4aabd7d55fed05facc4", ["EXP-FC-9434d88b0acfbe04ec51", "EXP-FC-9cfda2834b42d8ecafc1"]),
            ("04515121e199ccf508020e8b954069a548c1d81d", ["EXP-FC-7b05e0314d3c84b23ae5", "EXP-FC-e82e9190c8e8235a7cb9"]),
            ("487f4a8cd3ba0e3aa867468ae3ec5167200183eb", []),
            ("de3d754d4752150557dfb9ad82a06c514ccdc708", []),
            (TIP, []),
        )
        for rev, _ in cases:
            for version in (rev, rev + "^"):
                if subprocess.run(["git", "--no-replace-objects", "cat-file", "-e", version + "^{commit}"],
                                  capture_output=True, timeout=15).returncode:
                    self.skipTest("archived Director publications not installed")
        forecasts = "research/framework_memory/forecast_memory/"
        receipts = "research/api_agent/confidence_bindings/"
        census = "research/experiment_lifecycle/proposal_slot_census/"
        same_target = same_direction = 0

        for rev, direct in cases:
            with self.subTest(rev=rev), TemporaryDirectory() as folder:
                def read(path):
                    return replay._git("show", rev + ":" + path)

                paths = replay._git("diff-tree", "-r", "--no-commit-id", "--name-only",
                                    "--no-renames", "--diff-filter=A", rev + "^", rev, "--",
                                    forecasts, receipts, census).decode().splitlines()
                binding_path, = [p for p in paths if p.startswith(receipts) and "/DCB-" in p]
                census_path, = [p for p in paths if p.startswith(census) and "/PSC-" in p]
                binding = json.loads(read(binding_path), object_pairs_hook=replay._unique)
                batch = json.loads(read(census_path), object_pairs_hook=replay._unique)
                self.assertEqual(batch["batch_status"], "VALID_OBSERVED_BATCH")
                self.assertTrue(batch["complete_for_observed_batch"])
                source = binding["source"]
                slots = [s for s in batch["slots"] if s["origin_family"] == "model_forecast"]
                self.assertEqual(len(slots), 2)
                self.assertEqual(sorted(s["candidate_id"] for s in slots), binding["emitted_candidate_ids"])
                docs = {}
                for key in ("output", "context", "receipt"):
                    path = source["daily_" + key + "_path"]
                    self.assertEqual(Path(path).parent.as_posix(), batch["source_batch_path"])
                    payload = read(path)
                    # Compare the byte receipt and the UTF-8 object digest to their own owners.
                    self.assertEqual(hashlib.sha256(payload).hexdigest(), batch["binding"][key + "_sha256"])
                    docs[key] = json.loads(payload, object_pairs_hook=replay._unique)
                    self.assertEqual(owner.sha(docs[key]), source["daily_" + key + "_sha256"])

                # An empty direct list is meaningful only with the complete original freeze set.
                added = [p for p in paths if p.startswith(forecasts) and "/EXP-FC-" in p]
                self.assertEqual(len(added), 5)
                proposals = docs["output"]["forecast_candidates"]
                self.assertEqual(len(proposals), 2)
                captured = source["source_captured_at_utc"]
                window = owner.lifecycle.sha({"run": source["source_run_id"], "captured": captured})[:20]
                producer = dict(batch["binding"]["producer_source"], source_run_id=source["source_run_id"])
                for path in added:
                    payload = read(path)
                    fc = json.loads(payload, object_pairs_hook=replay._unique)
                    self.assertEqual(fc["contract"], "FROZEN_FORECAST_v1")
                    self.assertEqual(fc["forecast_id"], Path(path).stem)
                    self.assertEqual(fc["frozen_at_utc"], captured)
                    self.assertEqual(fc["causal_event_window_id"], window)
                    key = fc["source_candidate_id"]
                    fid = owner.lifecycle.sha({"candidate_id": key, "window": window})[:20]
                    oid = owner.lifecycle.sha({"candidate_id": key, "captured": captured, "source": producer})[:20]
                    self.assertEqual(fc["forecast_id"], "EXP-FC-" + fid)
                    self.assertEqual(fc["source_observation_id"], "EO-" + oid)
                    target = Path(folder) / Path(path).name
                    self.assertFalse(target.exists())
                    target.write_bytes(payload)
                    proposal, = [p for p in proposals if "market_metrics." + p["metric_path"] == fc["metric_path"]]
                    due = datetime.fromisoformat(captured.replace("Z", "+00:00")) + timedelta(days=proposal["horizon_days"])
                    if due == datetime.fromisoformat(fc["outcome_due_utc"].replace("Z", "+00:00")):
                        same_target += 1
                        same_direction += int(proposal["direction"] == fc["direction"])

                result = owner.build_binding(**docs, forecast_root=Path(folder),
                                             output_path=source["daily_output_path"],
                                             context_path=source["daily_context_path"],
                                             receipt_path=source["daily_receipt_path"])
                self.assertEqual(result, binding)
                self.assertEqual(result["emitted_forecast_ids"], direct)
        # Both relaxed joins over-attribute. These counts describe the fixture only.
        self.assertEqual((same_target, same_direction), (22, 9))
