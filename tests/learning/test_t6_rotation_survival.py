from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.learning.t6_rotation_survival import operate


def packet(ethbtc: float, delta: float, *, breadth=0.5, btc_d=55.0, deployment=None, btc_etf=None, eth_etf=None, stamp="2026-09-09T01:00:00Z"):
    return {
        "contract": "AUTO_MARKET_STATE_PACKET_v1",
        "generated_at_utc": stamp,
        "normalized_state": {
            "scalar_values": {
                "ethbtc": ethbtc,
                "breadth_advance_ratio": breadth,
                "btc_dominance_pct": btc_d,
                "btc_etf_musd": btc_etf,
                "eth_etf_musd": eth_etf,
            },
            "entry_signal_reference": {} if deployment is None else {"state": deployment},
        },
        "deltas_since_prior_auto_packet": {"ethbtc": {"absolute": delta}},
    }


def cadence(level=0.03):
    return {
        "cadence_contract": "ADAPTIVE_ROTATION_CADENCE_v1",
        "authority": "OPERATIONAL_SAMPLING_ONLY_NON_BINDING",
        "registered_ethbtc_level_read_only": level,
    }


class T6RotationSurvivalTests(unittest.TestCase):
    def test_first_cross_freezes_immutable_baseline_with_missing_axes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            result = operate(packet(0.0301, 0.0002, deployment=None, btc_etf=None, eth_etf=None), cadence(), root)
            self.assertEqual(result["event"], "FIRST_CROSS_FROZEN")
            seq = result["active_sequence_id"]
            baseline = json.loads((root / "sequences" / seq / "BASELINE.json").read_text())
            self.assertEqual(baseline["benchmark"], "FIRST_ETHBTC_CROSS")
            self.assertTrue(baseline["right_censored"])
            self.assertFalse(baseline["axes_at_freeze"]["deployment"]["available"])
            self.assertFalse(baseline["axes_at_freeze"]["flow"]["available"])
            self.assertIsNone(baseline["delay_cost"])
            self.assertIsNone(baseline["failure_outcome"])
            self.assertFalse(baseline["authority"]["portfolio_action"])

    def test_missing_prior_delta_cannot_create_retrospective_cross(self):
        with tempfile.TemporaryDirectory() as td:
            p = packet(0.031, 0.0)
            p["deltas_since_prior_auto_packet"] = {}
            result = operate(p, cadence(), Path(td))
            self.assertEqual(result["event"], "NO_ELIGIBLE_FIRST_CROSS")
            self.assertIsNone(result["active_sequence_id"])

    def test_zero_or_negative_inferred_prior_not_a_first_cross(self):
        for delta in (0.0301, 0.0401):
            with self.subTest(delta=delta), tempfile.TemporaryDirectory() as td:
                root=Path(td)
                result=operate(packet(0.0301,delta),cadence(),root)
                self.assertEqual(result["event"],"NO_ELIGIBLE_FIRST_CROSS")
                self.assertIsNone(result["active_sequence_id"])
                obs=json.loads(Path(result["observation_path"]).read_text())
                self.assertIsNone(obs["prior_ethbtc"])
                self.assertFalse(obs["first_cross_detected"])
                self.assertFalse(obs["authority"]["portfolio_action"])
                self.assertFalse((root/"sequences").exists())

    def test_nonpositive_current_and_nonfinite_level_fail_before_any_write(self):
        for bad_current in (0.0,-0.01,float("nan"),float("inf")):
            with self.subTest(bad_current=bad_current), tempfile.TemporaryDirectory() as td:
                root=Path(td)
                with self.assertRaisesRegex(ValueError,"ethbtc_required"):
                    operate(packet(bad_current,0.0002),cadence(),root)
                self.assertEqual(list(root.rglob("*.json")),[])
        for bad_level in (float("nan"),float("inf"),float("-inf"),-0.03):
            with self.subTest(bad_level=bad_level), tempfile.TemporaryDirectory() as td:
                root=Path(td)
                with self.assertRaisesRegex(ValueError,"registered_level_required"):
                    operate(packet(0.0301,0.0002),cadence(bad_level),root)
                self.assertEqual(list(root.rglob("*.json")),[])

    def test_invalid_later_ethbtc_does_not_close_real_frozen_sequence(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            first=operate(packet(0.0301,0.0002),cadence(),root)
            before={p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob("*.json")}
            with self.assertRaisesRegex(ValueError,"ethbtc_required"):
                operate(packet(-0.001,-0.0311,stamp="2026-09-10T01:00:00Z"),cadence(),root)
            self.assertEqual({p.relative_to(root).as_posix():p.read_bytes()
                              for p in root.rglob("*.json")},before)
            self.assertEqual(json.loads((root/"STATE.json").read_text())["active_sequence_id"],
                             first["active_sequence_id"])

    def test_active_sequence_appends_observation_without_rewriting_baseline(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            first = operate(packet(0.0301, 0.0002), cadence(), root)
            seq = first["active_sequence_id"]
            baseline_path = root / "sequences" / seq / "BASELINE.json"
            before = baseline_path.read_bytes()
            later = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
            result = operate(later, cadence(), root)
            self.assertEqual(result["event"], "ACTIVE_SEQUENCE_OBSERVATION")
            self.assertEqual(before, baseline_path.read_bytes())

    def test_reversal_closes_state_without_manufacturing_outcome(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            first = operate(packet(0.0301, 0.0002), cadence(), root)
            seq = first["active_sequence_id"]
            result = operate(packet(0.0298, -0.0003, stamp="2026-09-10T01:00:00Z"), cadence(), root)
            self.assertEqual(result["event"], "ETHBTC_REVERSAL_OBSERVED")
            state = json.loads((root / "STATE.json").read_text())
            self.assertIsNone(state["active_sequence_id"])
            baseline = json.loads((root / "sequences" / seq / "BASELINE.json").read_text())
            self.assertIsNone(baseline["failure_outcome"])
            self.assertIsNone(baseline["exit_side_outcome"])

    def test_cadence_authority_must_remain_non_binding(self):
        with tempfile.TemporaryDirectory() as td:
            bad = cadence()
            bad["authority"] = "MARKET_RULE"
            with self.assertRaises(ValueError):
                operate(packet(0.0301, 0.0002), bad, Path(td))


    def test_identical_replay_after_reversal_preserves_immutable_observation_and_state(self):
        """Production failure: old reversal recomputed from already-closed STATE."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            operate(packet(0.0301, 0.0002), cadence(), root)
            reversal = packet(0.02963, -0.00047, stamp="2026-09-10T01:00:00Z")
            first = operate(reversal, cadence(), root)
            frozen = (root / "observations" / Path(first["observation_path"]).name).read_bytes()
            state_before = (root / "STATE.json").read_bytes()
            latest_before = (root / "LATEST.json").read_bytes()
            self.assertEqual(first["event"], "ETHBTC_REVERSAL_OBSERVED")
            self.assertEqual(operate(reversal, cadence(), root), first)
            self.assertEqual((root / "STATE.json").read_bytes(), state_before)
            self.assertEqual((root / "LATEST.json").read_bytes(), latest_before)
            self.assertEqual((root / "observations" / Path(first["observation_path"]).name).read_bytes(), frozen)

    def test_replay_changed_cadence_cannot_silently_reuse_original_observation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sample = packet(0.0301, 0.0002)
            operate(sample, cadence(), root)
            state_before = (root / "STATE.json").read_bytes()
            with self.assertRaisesRegex(ValueError, "immutable_conflict"):
                operate(sample, cadence(0.0298), root)
            self.assertEqual((root / "STATE.json").read_bytes(), state_before)

    def test_replay_corrupt_frozen_object_fails_closed_without_state_change(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sample = packet(0.0301, 0.0002)
            result = operate(sample, cadence(), root)
            observation_path = Path(result["observation_path"])
            frozen = json.loads(observation_path.read_text())
            frozen["current_ethbtc"] = 0.09999
            observation_path.write_text(json.dumps(frozen))
            state_before = (root / "STATE.json").read_bytes()
            with self.assertRaisesRegex(ValueError, "immutable_conflict"):
                operate(sample, cadence(), root)
            self.assertEqual((root / "STATE.json").read_bytes(), state_before)

    def test_replay_missing_latest_pointer_is_never_inferred_or_regenerated(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sample = packet(0.0301, 0.0002)
            operate(sample, cadence(), root)
            (root / "LATEST.json").unlink()
            state_before = (root / "STATE.json").read_bytes()
            with self.assertRaisesRegex(ValueError, "t6_replay_latest_pointer_missing"):
                operate(sample, cadence(), root)
            self.assertEqual((root / "STATE.json").read_bytes(), state_before)

    def test_valid_replay_preserves_all_supported_nonreversal_states(self):
        for mode in ("no_cross", "first_cross", "active"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                sample = packet(0.029, 0.0) if mode == "no_cross" else packet(0.0301, 0.0002)
                result = operate(sample, cadence(), root)
                if mode == "active":
                    sample = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
                    result = operate(sample, cadence(), root)
                before = {p: p.read_bytes() for p in root.rglob("*.json")}
                self.assertEqual(operate(sample, cadence(), root), result)
                self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_replay_rejects_corrupted_consequential_latest_fields(self):
        for field, value in (("event", "NO_ELIGIBLE_FIRST_CROSS"),
                             ("active_sequence_id", None),
                             ("authority", {"binding": True})):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                sample = packet(0.0301, 0.0002)
                operate(sample, cadence(), root)
                latest_path = root / "LATEST.json"
                latest = json.loads(latest_path.read_text())
                latest[field] = value
                latest_path.write_text(json.dumps(latest))
                before = {p: p.read_bytes() for p in root.rglob("*.json")}
                with self.assertRaisesRegex(ValueError, "t6_replay_latest_pointer_mismatch"):
                    operate(sample, cadence(), root)
                self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_replay_rejects_state_that_disagrees_with_frozen_event(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sample = packet(0.0301, 0.0002)
            operate(sample, cadence(), root)
            state_path = root / "STATE.json"
            state = json.loads(state_path.read_text())
            state["active_sequence_id"] = None
            state_path.write_text(json.dumps(state))
            before = {p: p.read_bytes() for p in root.rglob("*.json")}
            with self.assertRaisesRegex(ValueError, "t6_replay_state_mismatch"):
                operate(sample, cadence(), root)
            self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_stale_older_source_replay_does_not_rewind_newer_latest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            old = packet(0.0301, 0.0002)
            operate(old, cadence(), root)
            later = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
            operate(later, cadence(), root)
            state_before = (root / "STATE.json").read_bytes()
            latest_before = (root / "LATEST.json").read_bytes()
            with self.assertRaisesRegex(ValueError, "t6_replay_latest_pointer_mismatch"):
                operate(old, cadence(), root)
            self.assertEqual((root / "STATE.json").read_bytes(), state_before)
            self.assertEqual((root / "LATEST.json").read_bytes(), latest_before)

    def test_replay_rejects_corrupt_active_sequence_clock_and_source(self):
        for mode in ("first_cross", "active"):
            for field, value in (("sequence_start_utc", "2027-01-01T00:00:00Z"),
                                 ("source_packet_sha256", "0" * 64)):
                with self.subTest(mode=mode, field=field), tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    sample = packet(0.0301, 0.0002)
                    operate(sample, cadence(), root)
                    if mode == "active":
                        sample = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
                        operate(sample, cadence(), root)
                    state_path = root / "STATE.json"
                    state = json.loads(state_path.read_text())
                    state[field] = value
                    state_path.write_text(json.dumps(state))
                    before = {p: p.read_bytes() for p in root.rglob("*.json")}
                    with self.assertRaisesRegex(ValueError, "t6_replay_state_mismatch"):
                        operate(sample, cadence(), root)
                    self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_replay_rejects_corrupt_or_missing_active_baseline(self):
        for mode in ("missing", "clock", "source"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                sample = packet(0.0301, 0.0002)
                result = operate(sample, cadence(), root)
                path = root / "sequences" / result["active_sequence_id"] / "BASELINE.json"
                if mode == "missing":
                    path.unlink()
                else:
                    baseline = json.loads(path.read_text())
                    baseline["sequence_start_utc" if mode == "clock" else "source_packet_sha256"] = "2027-01-01T00:00:00Z" if mode == "clock" else "0" * 64
                    path.write_text(json.dumps(baseline))
                before = {p: p.read_bytes() for p in root.rglob("*.json")}
                with self.assertRaisesRegex(ValueError, "t6_replay_state_mismatch|t6_replay_first_source_packet_mismatch"):
                    operate(sample, cadence(), root)
                self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_reversal_replay_rejects_corrupt_closure_clock_and_source(self):
        for field, value in (("closed_at_utc", "2027-01-01T00:00:00Z"),
                             ("source_packet_sha256", "0" * 64),
                             ("last_closed_sequence_id", "T6-wrong"),
                             ("closure_reason", "OTHER")):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                operate(packet(0.0301, 0.0002), cadence(), root)
                sample = packet(0.0298, -0.0003, stamp="2026-09-10T01:00:00Z")
                operate(sample, cadence(), root)
                state_path = root / "STATE.json"
                state = json.loads(state_path.read_text())
                state[field] = value
                state_path.write_text(json.dumps(state))
                before = {p: p.read_bytes() for p in root.rglob("*.json")}
                with self.assertRaisesRegex(ValueError, "t6_replay_state_mismatch"):
                    operate(sample, cadence(), root)
                self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_replay_rejects_corruption_of_complete_frozen_baseline(self):
        # Previously all of these passed because only id, level and clock were
        # checked; no immutable market axes, first-cross or outcome placeholders.
        corruptions = [
            ("axes_at_freeze", lambda x: x["ETHBTC"].update(value=999.0)),
            ("axes_at_freeze", lambda x: x["breadth"].update(value=0.91)),
            ("axes_at_freeze", lambda x: x["flow"].update(available=True, value={"btc_etf_musd": 999.0})),
            ("first_cross", lambda x: x.update(cross_ethbtc=999.0)),
            ("right_censored", lambda x: None),
            ("failure_outcome", lambda x: "CLAIMED_FAILURE"),
            ("benchmark", lambda x: "DIFFERENT_EVENT"),
            ("missingness_policy", lambda x: "INFER_MISSING"),
        ]
        for mode in ("first_cross", "active", "reversal"):
            for field, edit in corruptions:
                with self.subTest(mode=mode, field=field, edit=str(edit)), tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    first_packet = packet(0.0301, 0.0002)
                    first = operate(first_packet, cadence(), root)
                    sample = first_packet
                    if mode == "active":
                        sample = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
                        operate(sample, cadence(), root)
                    if mode == "reversal":
                        sample = packet(0.0298, -0.0003, stamp="2026-09-10T01:00:00Z")
                        operate(sample, cadence(), root)
                    path = root / "sequences" / first["active_sequence_id"] / "BASELINE.json"
                    baseline = json.loads(path.read_text())
                    if field in ("right_censored", "failure_outcome", "benchmark", "missingness_policy"):
                        baseline[field] = {
                            "right_censored": False, "failure_outcome": "CLAIMED_FAILURE",
                            "benchmark": "DIFFERENT_EVENT", "missingness_policy": "INFER_MISSING",
                        }[field]
                    else:
                        edit(baseline[field])
                    path.write_text(json.dumps(baseline))
                    before = {p: p.read_bytes() for p in root.rglob("*.json")}
                    with self.assertRaisesRegex(ValueError, "t6_replay_state_mismatch"):
                        operate(sample, cadence(), root)
                    self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_replay_rejects_coordinated_first_observation_and_baseline_mutation(self):
        # Both derivatives can agree while disagreeing with the original packet.
        for mode in ("first_cross", "active", "reversal"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                first_packet = packet(0.0301, 0.0002)
                first = operate(first_packet, cadence(), root)
                sample = first_packet
                if mode == "active":
                    sample = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
                    operate(sample, cadence(), root)
                elif mode == "reversal":
                    sample = packet(0.0298, -0.0003, stamp="2026-09-10T01:00:00Z")
                    operate(sample, cadence(), root)
                path = root / "sequences" / first["active_sequence_id"] / "BASELINE.json"
                original = Path(first["observation_path"])
                base = json.loads(path.read_text())
                frozen = json.loads(original.read_text())
                base["axes_at_freeze"]["breadth"]["value"] = 0.99
                frozen["axes"]["breadth"]["value"] = 0.99
                path.write_text(json.dumps(base))
                original.write_text(json.dumps(frozen))
                before = {p: p.read_bytes() for p in root.rglob("*.json")}
                with self.assertRaisesRegex(ValueError, "t6_replay_first_source_packet_mismatch|immutable_conflict"):
                    operate(sample, cadence(), root)
                self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_archived_original_packet_preserves_legacy_replay_without_backfill(self):
        from scripts.learning.t6_rotation_survival import canon
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            root = repo / "research/framework_memory/rotation_survival_forward_rows"
            initial = packet(0.0301, 0.0002)
            first = operate(initial, cadence(), root)
            seq = first["active_sequence_id"]
            local_packet = root / "sequences" / seq / "SOURCE_PACKET.json"
            original_bytes = local_packet.read_bytes()
            archive = (repo / "04_MARKET_LEARNING/entry_signals/auto_market_state/runs"
                       / "2026/09/09/010000_real_source.json")
            archive.parent.mkdir(parents=True, exist_ok=True)
            archive.write_bytes(original_bytes)
            local_packet.unlink()
            self.assertEqual(operate(initial, cadence(), root), first)
            self.assertFalse(local_packet.exists(), "do not backfill historical source snapshots")
            archive.write_bytes(canon({**initial, "new_unverified_field": 1}))
            with self.assertRaisesRegex(ValueError, "t6_replay_first_source_packet_mismatch"):
                operate(initial, cadence(), root)
            archive.unlink()
            with self.assertRaisesRegex(ValueError, "t6_replay_first_source_packet_missing"):
                operate(initial, cadence(), root)

    def test_replay_rejects_missing_or_tampered_original_source_packet(self):
        for mode in ("missing", "changed"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                first_packet = packet(0.0301, 0.0002)
                first = operate(first_packet, cadence(), root)
                source = root / "sequences" / first["active_sequence_id"] / "SOURCE_PACKET.json"
                self.assertTrue(source.is_file())
                if mode == "missing":
                    source.unlink()
                    expected = "t6_replay_first_source_packet_missing"
                else:
                    altered = json.loads(source.read_text())
                    altered["normalized_state"]["scalar_values"]["breadth_advance_ratio"] = 0.99
                    source.write_text(json.dumps(altered))
                    expected = "t6_replay_first_source_packet_mismatch"
                before = {p: p.read_bytes() for p in root.rglob("*.json")}
                with self.assertRaisesRegex(ValueError, expected):
                    operate(first_packet, cadence(), root)
                self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_replay_rejects_missing_or_mutated_first_cross_observation(self):
        for mode in ("missing", "changed_axes", "changed_packet", "changed_cross"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                initial = packet(0.0301, 0.0002)
                first = operate(initial, cadence(), root)
                later = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
                operate(later, cadence(), root)
                first_path = Path(first["observation_path"])
                if mode == "missing":
                    first_path.unlink()
                else:
                    observation = json.loads(first_path.read_text())
                    if mode == "changed_axes":
                        observation["axes"]["ETHBTC"]["value"] = 999.0
                    elif mode == "changed_packet":
                        observation["source_packet_sha256"] = "0" * 64
                    else:
                        observation["prior_ethbtc"] = 0.032
                    first_path.write_text(json.dumps(observation))
                before = {p: p.read_bytes() for p in root.rglob("*.json")}
                with self.assertRaisesRegex(ValueError, "t6_replay_state_mismatch|t6_replay_first_source_packet_mismatch"):
                    operate(later, cadence(), root)
                self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_replay_fails_on_tampered_event_fields_even_with_new_pointer_hash(self):
        for mode in ("no_cross", "first_cross", "active", "reversal"):
            for field, replacement in (
                ("active_sequence_id_before", "T6-ffffffffffffffff"),
                ("right_censored", "tampered"),
                ("time_in_state_days", 999.0),
                ("sequence_id", "T6-ffffffffffffffff"),
            ):
                with self.subTest(mode=mode, field=field), tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    if mode == "no_cross":
                        sample = packet(0.0299, 0.0001)
                        result = operate(sample, cadence(), root)
                    else:
                        initial = packet(0.0301, 0.0002)
                        result = operate(initial, cadence(), root)
                        sample = initial
                        if mode == "active":
                            sample = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
                            result = operate(sample, cadence(), root)
                        if mode == "reversal":
                            sample = packet(0.0298, -0.0003, stamp="2026-09-10T01:00:00Z")
                            result = operate(sample, cadence(), root)
                    obs_path = Path(result["observation_path"])
                    frozen = json.loads(obs_path.read_text())
                    old = frozen.get(field, "__ABSENT__")
                    if old == replacement:
                        continue
                    frozen[field] = replacement
                    obs_path.write_text(json.dumps(frozen))
                    latest_path = root / "LATEST.json"
                    latest = json.loads(latest_path.read_text())
                    from scripts.learning.t6_rotation_survival import sha
                    latest["observation_sha256"] = sha(frozen)
                    latest_path.write_text(json.dumps(latest))
                    before = {p: p.read_bytes() for p in root.rglob("*.json")}
                    with self.assertRaisesRegex(ValueError, "t6_replay_frozen_observation_schema_mismatch|t6_replay_event_fields_mismatch|t6_replay_state_mismatch|t6_replay_latest_pointer_mismatch"):
                        operate(sample, cadence(), root)
                    self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_legitimate_event_derived_replays_remain_idempotent(self):
        for mode in ("no_cross", "first_cross", "active", "reversal"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                sample = packet(0.0299, 0.0001) if mode == "no_cross" else packet(0.0301, 0.0002)
                result = operate(sample, cadence(), root)
                if mode in ("active", "reversal"):
                    sample = (packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
                              if mode == "active" else
                              packet(0.0298, -0.0003, stamp="2026-09-10T01:00:00Z"))
                    result = operate(sample, cadence(), root)
                before = {p: p.read_bytes() for p in root.rglob("*.json")}
                self.assertEqual(operate(sample, cadence(), root), result)
                self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_valid_first_cross_replay_preserves_next_fresh_elapsed_time(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sample = packet(0.0301, 0.0002)
            first = operate(sample, cadence(), root)
            self.assertEqual(operate(sample, cadence(), root), first)
            later = operate(packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z"), cadence(), root)
            observation = json.loads(Path(later["observation_path"]).read_text())
            self.assertEqual(observation["time_in_state_days"], 1.0)


    def test_frozen_first_observation_rejects_added_fields_even_without_value_change(self):
        for field, value in (("right_censored", None), ("right_censored", True),
                             ("failure_outcome", "CLAIMED_FAILURE"), ("extra_field", 1)):
            for event in ("active", "reversal", "first_replay"):
                with self.subTest(field=field, value=value, event=event), tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    initial = packet(0.0301, 0.0002)
                    first = operate(initial, cadence(), root)
                    first_path = Path(first["observation_path"])
                    frozen = json.loads(first_path.read_text())
                    self.assertNotIn(field, frozen)
                    frozen[field] = value
                    first_path.write_text(json.dumps(frozen))
                    # Adversary also updates the public pointer hash, so the
                    # source/frozen-schema guard, not a stale-pointer shortcut,
                    # must independently detect the added outcome field.
                    from scripts.learning.t6_rotation_survival import sha
                    ptr_path = root / "LATEST.json"
                    ptr = json.loads(ptr_path.read_text())
                    ptr["observation_sha256"] = sha(frozen)
                    ptr_path.write_text(json.dumps(ptr))
                    before = {p: p.read_bytes() for p in root.rglob("*.json")}
                    if event == "first_replay":
                        next_packet = initial
                    elif event == "reversal":
                        next_packet = packet(0.0298, -0.0003, stamp="2026-09-10T01:00:00Z")
                    else:
                        next_packet = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
                    with self.assertRaisesRegex(ValueError,
                            "t6_replay_frozen_first_schema_mismatch|t6_replay_frozen_observation_schema_mismatch|immutable_conflict"):
                        operate(next_packet, cadence(), root)
                    self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_fresh_active_and_reversal_reject_corrupted_frozen_baseline(self):
        for event in ("active", "reversal"):
            for field in ("source_packet_sha256", "axes_at_freeze", "sequence_start_utc"):
                with self.subTest(event=event, field=field), tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    first = operate(packet(0.0301, 0.0002), cadence(), root)
                    baseline_path = root / "sequences" / first["active_sequence_id"] / "BASELINE.json"
                    baseline = json.loads(baseline_path.read_text())
                    if field == "axes_at_freeze":
                        baseline[field]["breadth"]["value"] = 0.99
                    else:
                        baseline[field] = "0" * 64 if field == "source_packet_sha256" else "2027-01-01T00:00:00Z"
                    baseline_path.write_text(json.dumps(baseline))
                    before = {p: p.read_bytes() for p in root.rglob("*.json")}
                    sample = (packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
                              if event == "active" else
                              packet(0.0298, -0.0003, stamp="2026-09-10T01:00:00Z"))
                    with self.assertRaisesRegex(ValueError,
                            "t6_replay_state_mismatch|t6_replay_first_source_packet_mismatch"):
                        operate(sample, cadence(), root)
                    self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, before)

    def test_replayed_active_observation_rejects_unexpected_maturity_field(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            operate(packet(0.0301, 0.0002), cadence(), root)
            sample = packet(0.0304, 0.0003, stamp="2026-09-10T01:00:00Z")
            latest = operate(sample, cadence(), root)
            obs_path = Path(latest["observation_path"])
            frozen = json.loads(obs_path.read_text())
            frozen["failure_outcome"] = "BACKFILLED"
            obs_path.write_text(json.dumps(frozen))
            pointer_path = root / "LATEST.json"
            pointer = json.loads(pointer_path.read_text())
            from scripts.learning.t6_rotation_survival import sha
            pointer["observation_sha256"] = sha(frozen)
            pointer_path.write_text(json.dumps(pointer))
            with self.assertRaisesRegex(ValueError, "t6_replay_frozen_observation_schema_mismatch"):
                operate(sample, cadence(), root)


    def test_unseen_older_packet_cannot_rewind_latest_or_close_sequence(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            operate(packet(0.0301, 0.0002), cadence(), root)
            current = packet(0.0304, 0.0003, stamp="2026-09-11T01:00:00Z")
            latest = operate(current, cadence(), root)
            frozen = {p: p.read_bytes() for p in root.rglob("*.json")}
            # A distinct Sep 10 source was never observed: it is NOT an
            # idempotent replay and must not overwrite the newer Sep 11 row.
            late_reversal = packet(0.0297, -0.0004, stamp="2026-09-10T01:00:00Z")
            with self.assertRaisesRegex(ValueError, "t6_fresh_packet_time_regression"):
                operate(late_reversal, cadence(), root)
            self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, frozen)
            self.assertEqual(json.loads((root / "LATEST.json").read_text()), latest)

    def test_unseen_equal_timestamp_with_different_source_is_not_a_replay(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            operate(packet(0.0301, 0.0002), cadence(), root)
            original = packet(0.0304, 0.0003, stamp="2026-09-11T01:00:00Z")
            operate(original, cadence(), root)
            frozen = {p: p.read_bytes() for p in root.rglob("*.json")}
            alternate = packet(0.0305, 0.0004, stamp="2026-09-11T01:00:00Z")
            with self.assertRaisesRegex(ValueError, "t6_fresh_packet_time_regression"):
                operate(alternate, cadence(), root)
            self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, frozen)

    def test_new_packet_rejects_missing_or_rehashed_latest_pointer(self):
        for kind in ("missing", "wrong_sha", "wrong_event"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                operate(packet(0.0301, 0.0002), cadence(), root)
                ptr_path = root / "LATEST.json"
                if kind == "missing":
                    ptr_path.unlink()
                else:
                    ptr = json.loads(ptr_path.read_text())
                    if kind == "wrong_sha":
                        ptr["observation_sha256"] = "0" * 64
                    else:
                        ptr["event"] = "UNKNOWN"
                    ptr_path.write_text(json.dumps(ptr))
                frozen = {p: p.read_bytes() for p in root.rglob("*.json")}
                sample = packet(0.0304, 0.0003, stamp="2026-09-11T01:00:00Z")
                with self.assertRaisesRegex(ValueError, "t6_fresh_latest_pointer_missing|t6_fresh_latest_pointer_mismatch"):
                    operate(sample, cadence(), root)
                self.assertEqual({p: p.read_bytes() for p in root.rglob("*.json")}, frozen)

    def test_strict_monotonic_natural_packet_still_advances(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            operate(packet(0.0301, 0.0002), cadence(), root)
            operate(packet(0.0304, 0.0003, stamp="2026-09-11T01:00:00Z"), cadence(), root)
            latest = operate(packet(0.0306, 0.0002, stamp="2026-09-12T01:00:00Z"), cadence(), root)
            self.assertEqual(latest["event"], "ACTIVE_SEQUENCE_OBSERVATION")
            self.assertEqual(latest["observed_at_utc"], "2026-09-12T01:00:00Z")


class T6SamplingTests(unittest.TestCase):
    def run_cli(self, root, value, level=0.03):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        from unittest.mock import patch
        from scripts.learning.t6_rotation_survival import main

        with tempfile.TemporaryDirectory() as td:
            p, c = Path(td) / "packet.json", Path(td) / "cadence.json"
            p.write_text(json.dumps(value))
            c.write_text(json.dumps(cadence(level)))
            out, log = io.StringIO(), io.StringIO()
            args = ["t6", "--packet", str(p), "--cadence", str(c), "--output-root", str(root)]
            with patch("sys.argv", args), redirect_stdout(out), redirect_stderr(log):
                main()
            self.assertEqual(json.loads(out.getvalue()), json.loads((root / "LATEST.json").read_text()))
            return json.loads(log.getvalue()) if log.getvalue() else None

    def test_interval_is_not_a_new_first_cross_and_replay_is_silent(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            first = operate(packet(0.029, 0.0), cadence(), root)
            now = packet(0.031, 0.0002, stamp="2026-09-10T01:00:00Z")
            audit = self.run_cli(root, now)
            self.assertEqual(audit["status"], "UP_BETWEEN_READINGS_ONLY")
            self.assertEqual(audit["from_observation_sha256"], first["observation_sha256"])
            self.assertEqual(audit["from_utc"], first["observed_at_utc"])
            self.assertEqual(audit["to_utc"], now["generated_at_utc"])
            self.assertIsNone(audit["first_cross_at_utc"])
            self.assertFalse(audit["enrollment_allowed"])
            latest = json.loads((root / "LATEST.json").read_text())
            self.assertEqual(audit["to_observation_sha256"], latest["observation_sha256"])
            self.assertEqual(latest["event"], "NO_ELIGIBLE_FIRST_CROSS")
            self.assertIsNone(latest["active_sequence_id"])
            self.assertFalse((root / "STATE.json").exists())
            self.assertFalse((root / "sequences").exists())
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertIsNone(self.run_cli(root, now))
            self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})

    def test_sampling_is_independent_of_native_enrollment(self):
        for start, end, delta, level, status, native in (
            (0.029, 0.030, 0.001, 0.03, "UP_AND_NATIVE_FREEZE", True),
            (0.029, 0.030, 0.000, 0.03, "UP_BETWEEN_READINGS_ONLY", False),
            (0.030, 0.031, 0.000, 0.03, "NO_UP_AT_ENDPOINTS", False),
            (0.031, 0.032, 0.003, 0.03, "NO_UP_AT_ENDPOINTS", True),
            (0.029, 0.032, 0.000, 0.031, "UNKNOWN", False),
            (0.029, 0.031, None, 0.03, "UNKNOWN", False),
        ):
            with self.subTest(start=start, end=end, delta=delta), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                self.assertEqual(self.run_cli(root, packet(start, 0.0))["status"], "UNKNOWN")
                audit = self.run_cli(root, packet(end, delta, stamp="2026-09-10T02:00:00Z"), level)
                self.assertEqual(audit["status"], status)
                self.assertEqual(audit["event"] == "FIRST_CROSS_FROZEN", native)
                self.assertFalse(audit["enrollment_allowed"])

    def test_damaged_prior_pointer_still_fails_before_logging(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            old = operate(packet(0.029, 0.0), cadence(), root)
            path = Path(old["observation_path"])
            row = json.loads(path.read_text())
            row["current_ethbtc"] = 0.028
            path.write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError, "t6_fresh_latest_pointer_mismatch"):
                self.run_cli(root, packet(0.031, 0.0001, stamp="2026-09-10T02:00:00Z"))
            self.assertEqual(len(list((root / "observations").iterdir())), 1)

    def test_original_packets_distinguish_direct_and_between_readings(self):
        from scripts.learning.t6_rotation_survival import sha

        repo = Path(__file__).resolve().parents[2]
        runs = repo / "04_MARKET_LEARNING/entry_signals/auto_market_state/runs"
        obs = repo / "research/framework_memory/rotation_survival_forward_rows/observations"
        for left, right, expected in (
            (("2026/10/13/035752_562f52cfc8b9.json", "2026-10-13_20377e619c5d90d010c8.json"),
             ("2026/10/13/074509_fcc23e903bb3.json", "2026-10-13_891680879b4adfe824db.json"),
             "UP_AND_NATIVE_FREEZE"),
            (("2026/11/04/091632_e460fed6eed8.json", "2026-11-04_ee582628eb7c82fbfa03.json"),
             ("2026/11/05/073729_2d6be4e4563b.json", "2026-11-05_7f0311d6335c49a2f352.json"),
             "UP_BETWEEN_READINGS_ONLY"),
            (("2026/12/03/001924_647bf56995e3.json", "2026-12-03_8f91680f0f9851c33b31.json"),
             ("2026/12/04/001751_c34f0016d59e.json", "2026-12-04_88f3c06ec5aca6e82ead.json"),
             "UP_BETWEEN_READINGS_ONLY"),
            (("2026/12/09/061459_1d1f8dc6cff0.json", "2026-12-09_54d38577608631b7548f.json"),
             ("2026/12/10/161547_7d992684d6fb.json", "2026-12-10_5d8e9bc50a15057351e2.json"),
             "UP_BETWEEN_READINGS_ONLY"),
        ):
            with self.subTest(right=right), tempfile.TemporaryDirectory() as td:
                for source, recorded in (left, right):
                    value = json.loads((runs / source).read_text())
                    original = json.loads((obs / recorded).read_text())
                    self.assertEqual(sha(value), original["source_packet_sha256"])
                    audit = self.run_cli(Path(td), value, original["registered_ethbtc_level_read_only"])
                    self.assertEqual(audit["event"], original["event"])
                    self.assertEqual(audit["to_observation_sha256"], sha(original))
                self.assertEqual(audit["status"], expected)


if __name__ == "__main__":
    unittest.main()
