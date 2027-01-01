"""Local Git histories and deliberate refusals for the offline hourly reader."""
import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from scripts.learning import learning_input_snapshot as reader


class LearningInputSnapshotTests(unittest.TestCase):
    day = reader.ROOT + "/2027/01/2027-01-01.csv"
    old_at = "2027-01-01T09:12:46.6237061Z"
    stage = "2027-01-01T10:06:20Z"
    late_at = "2027-01-01T10:15:45.3538635Z"

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.root), *args],
            env={"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "Test",
                 "GIT_AUTHOR_EMAIL": "test@example.invalid", "GIT_COMMITTER_NAME": "Test",
                 "GIT_COMMITTER_EMAIL": "test@example.invalid",
                 # Deliberately earlier than the receipts.
                 "GIT_AUTHOR_DATE": "2027-01-01T01:00:00Z", "GIT_COMMITTER_DATE": "2027-01-01T01:00:00Z"},
        ).decode().strip()

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q", "--template=")
        for module in (reader.spot, reader.compass):
            self.put(module.__name__.replace(".", "/") + ".py", Path(module.__file__).read_bytes())
        self.commit("two actual readers")
        self.jobs = {}
        self.first = self.publish(9)

    def publish(self, end, *, change=None, csv_change=None):
        hour = f"{end:02d}"
        records = [{"fixture": "original", "hour": end}]
        suffix = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()[:12]
        run = f"HOURLY_SEQUENCE_20270101T{hour}1000Z_{suffix}"
        path = f"{reader.ROOT}/runs/2027/01/01/{hour}1000_{run}.json"
        rows = [f"2027-01-01T{i:02d}:00:00Z,2027-01-01T{i+1:02d}:00:00Z,PASS,2,1,0.5\n"
                for i in range(7, end)]
        if csv_change:
            csv_change(rows)
        data = ("timestamp_utc,source_window_end_utc,spot_status,btc_close,eth_close,ethbtc_close\n"
                + "".join(rows)).encode()
        shared = dict(run_id=run, retrieved_at_utc=f"2027-01-01T{hour}:10:00Z", status="COMPLETE",
                      window_start_utc=f"2027-01-01T{end-2:02d}:00:00Z", requested_hours=2,
                      window_end_utc=f"2027-01-01T{hour}:00:00Z", spot_complete_hours=2,
                      directional_summary_sha256="1"*64)
        pointer = dict(shared, contract="HOURLY_SEQUENCE_LATEST_POINTER_v2_2", run_path=path)
        source = dict(logical_path="HOURLY_SEQUENCE_ROOT/2027/01/2027-01-01.csv", bytes=len(data),
                      raw_payload_sha256=hashlib.sha256(data).hexdigest())
        receipt = dict(shared, contract="HOURLY_SEQUENCE_CAPTURE_v2_2", spot_status="PASS",
                       source_records=records, permanent_outputs=[self.day], permanent_output_receipts=[source],
                       forward_fill=False, interpolation=False)
        if change:
            change(pointer, receipt)
        self.put(self.day, data)
        self.put(reader.POINTER, json.dumps(pointer).encode())
        self.put(path, json.dumps(receipt).encode())
        parent = self.git("rev-parse", "HEAD")
        tip = self.commit(f"data: materialize hourly sequence {end}")
        update = reader.MainUpdate(end, 100 + end, parent, tip, self.old_at if end == 9 else self.late_at)
        self.jobs[tip] = dict(
            n=end, id=100 + end, status="completed", conclusion="success",
            observed=[dict(name=name, status="completed", conclusion="success") for name in (
                "Run actions/checkout@v4", "Preflight actual newly completed owner hour")],
            jobClock=[f"2027-01-01T{hour}:08:00Z", f"2027-01-01T{hour}:17:00Z"],
            checkout=[dict(sha=parent, row=1, at=f"2027-01-01T{hour}:09:58Z")],
            commits=[dict(commit=tip[:11], run=str(end), at=f"2027-01-01T{hour}:12:15Z", row=2)],
            moves=[dict(before=parent[:11], after=tip[:11], at=update.observed_at, row=3)],
        )
        return update

    def read(self, update, *, checkout=None, at=None, cutoff=None):
        return reader.read_hourly_snapshot(
            self.root, checkout=checkout or update.commit, update=update,
            receipt=self.jobs.get(update.commit, self.jobs[self.first.commit]),
            observed_at=at or update.observed_at, cutoff=cutoff or self.stage,
        )

    def test_checked_out_bytes_survive_head_and_worktree_drift(self):
        original = self.read(self.first)
        self.put("other.txt", b"unrelated")
        other = self.commit("unrelated")
        same = self.read(self.first, checkout=other)
        self.assertNotEqual(same.checkout_tree, original.checkout_tree)
        self.assertEqual(same.hourly_tree, original.hourly_tree)
        late = self.publish(10)
        self.put(self.day, b"uncommitted")
        self.assertEqual(original, self.read(self.first))
        later = self.read(late, cutoff=self.late_at)
        self.assertTrue(later.read_bytes(self.day).startswith(original.read_bytes(self.day)))
        self.assertEqual(len(later.opens), len(original.opens))
        self.assertNotEqual(later.opens, original.opens)
        self.assertNotEqual(original.manifest, later.manifest)
        with self.assertRaises(KeyError):
            original.read_bytes("other.txt")

    def test_pre_cutoff_close_with_late_main_receipt_is_refused(self):
        late = self.publish(10)
        with self.assertRaisesRegex(ValueError, "late main"):
            self.read(late)
        with self.assertRaisesRegex(ValueError, "late main"):
            self.read(late, at=self.stage)
        with self.assertRaisesRegex(ValueError, "late main"):
            self.read(late, cutoff="2027-01-01T10:15:45.3538634Z")
        with self.assertRaisesRegex(ValueError, "changed hourly tree"):
            self.read(self.first, checkout=late.commit, at=self.late_at, cutoff=self.late_at)

    def test_restored_bytes_do_not_cancel_an_intervening_change(self):
        original = self.read(self.first)
        self.put(self.day, b"changed")
        self.commit("different")
        self.put(self.day, original.read_bytes(self.day))
        restored = self.commit("restored")
        self.assertEqual(self.git("rev-parse", restored + "^{tree}"), original.checkout_tree)
        with self.assertRaisesRegex(ValueError, "changed hourly tree"):
            self.read(self.first, checkout=restored)

    def test_unlisted_tree_member_blocks_reuse(self):
        self.put(reader.ROOT + "/new.json", b"{}")
        changed = self.commit("additional input")
        with self.assertRaisesRegex(ValueError, "changed hourly tree"):
            self.read(self.first, checkout=changed)

    def test_changed_reader_is_refused(self):
        self.put("scripts/learning/compass_outcomes.py", b"")
        changed = self.commit("changed reader")
        with self.assertRaisesRegex(ValueError, "reader version"):
            self.read(self.first, checkout=changed)

    def test_unobserved_or_wrong_update_is_refused(self):
        for change in (dict(job=False), dict(run=0), dict(run=10), dict(parent=self.first.commit),
                       dict(commit="HEAD"), dict(commit=self.first.commit[:8]),
                       dict(observed_at="2027-01-01T09:12:46"), dict(observed_at="2027-01-01T09:00:00Z")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.read(replace(self.first, **change))

    def test_plausible_local_clock_cannot_replace_the_hosted_update(self):
        late = self.publish(10)
        claimed = replace(late, observed_at="2027-01-01T10:12:16Z")
        with self.assertRaisesRegex(ValueError, "inconsistent main receipt"):
            self.read(claimed, cutoff=claimed.observed_at)

    def test_unverified_job_is_refused(self):
        self.jobs[self.first.commit]["conclusion"] = "cancelled"
        with self.assertRaisesRegex(ValueError, "unverified hourly job"):
            self.read(self.first)

    def test_capture_after_local_commit_is_refused(self):
        self.jobs[self.first.commit]["commits"][0]["at"] = "2027-01-01T09:09:59Z"
        with self.assertRaisesRegex(ValueError, "capture later"):
            self.read(self.first)

    def test_missing_evidence_never_reads_the_current_file(self):
        self.jobs[self.first.commit].pop("moves")
        with self.assertRaisesRegex(ValueError, "incomplete archived input"):
            self.read(self.first)

    def test_complete_spot_remains_usable_with_partial_derivatives(self):
        def partial(pointer, receipt):
            pointer["status"] = receipt["status"] = "PARTIAL"
        update = self.publish(10, change=partial)
        self.assertEqual(len(self.read(update, cutoff=self.late_at).opens), 2)

    def test_duplicate_main_update_is_refused(self):
        moves = self.jobs[self.first.commit]["moves"]
        moves.append(moves[0])
        with self.assertRaisesRegex(ValueError, "ambiguous hosted event"):
            self.read(self.first)

    def test_wrong_selected_close_is_refused_even_when_times_match(self):
        actual = reader.compass.load_hourly

        def wrong_value(*args, **kwargs):
            rows = actual(*args, **kwargs)
            rows[-1]["ethbtc"] = 0.6
            return rows

        with patch.object(reader.compass, "load_hourly", wrong_value):
            with self.assertRaisesRegex(ValueError, "spot close disagreement"):
                self.read(self.first)

    def test_missing_reader_row_is_refused(self):
        with patch.object(reader.compass, "load_hourly", return_value=[]):
            with self.assertRaisesRegex(ValueError, "membership disagreement"):
                self.read(self.first)

    def assert_refusal(self, reason, **kwargs):
        late = self.publish(10, **kwargs)
        with self.assertRaisesRegex(ValueError, reason):
            self.read(late, cutoff=self.late_at)

    def test_incomplete_day_set(self):
        self.assert_refusal("incomplete day", change=lambda p, r: r.update(permanent_output_receipts=[]))

    def test_duplicate_output(self):
        self.assert_refusal("duplicate or unrelated", change=lambda p, r: r["permanent_output_receipts"].extend(
            r["permanent_output_receipts"][:]))

    def test_unchanged_length_different_digest(self):
        self.assert_refusal("whole source bytes", change=lambda p, r: r["permanent_output_receipts"][0].update(
            raw_payload_sha256="0"*64))

    def test_pointer_and_receipt_disagree(self):
        self.assert_refusal("mixed pointer", change=lambda p, r: r.update(window_end_utc=self.stage))

    def test_wrong_receipt_path(self):
        self.assert_refusal("wrong receipt path", change=lambda p, r: p.update(run_path="../current.json"))

    def test_wrong_source_identity(self):
        self.assert_refusal("wrong source identity", change=lambda p, r: r.update(source_records=[{"hour": 7}]))

    def test_missing_source_declaration(self):
        self.assert_refusal("different declared", change=lambda p, r: r.update(permanent_outputs=[]))

    def test_interpolation_is_refused(self):
        self.assert_refusal("unproven spot", change=lambda p, r: r.update(interpolation=True))

    def test_missing_or_inconsistent_clock_is_refused(self):
        self.assert_refusal("explicit UTC", csv_change=lambda rows: rows.__setitem__(
            -1, rows[-1].replace("2027-01-01T10:00:00Z", "")))

    def test_duplicate_time_is_refused(self):
        self.assert_refusal("membership disagreement", csv_change=lambda rows: rows.append(rows[-1]))

    def test_nonfinite_close_is_refused(self):
        self.assert_refusal("spot close disagreement", csv_change=lambda rows: rows.__setitem__(
            -1, rows[-1].replace("0.5", "nan")))

    def test_unexplained_staged_identity_on_unchanged_parent(self):
        self.jobs[self.first.commit]["commits"][0]["commit"] = "0123456789a"
        with self.assertRaisesRegex(ValueError, "staged commit"):
            self.read(self.first)

    def test_first_push_cannot_be_replaced_by_a_later_push(self):
        moves = self.jobs[self.first.commit]["moves"]
        moves.insert(0, dict(row=3, before="1" * 11, after="2" * 11, at=self.old_at))
        with self.assertRaisesRegex(ValueError, "first main update"):
            self.read(self.first)

    def test_capture_cannot_predate_owner_checkout(self):
        self.jobs[self.first.commit]["checkout"][0]["at"] = "2027-01-01T09:11:00Z"
        with self.assertRaisesRegex(ValueError, "capture before checkout"):
            self.read(self.first)

    def test_capture_fraction_cannot_be_lost_at_commit_boundary(self):
        def fractional(pointer, receipt):
            pointer["retrieved_at_utc"] = receipt["retrieved_at_utc"] = "2027-01-01T10:10:00.1234568Z"

        update = self.publish(10, change=fractional)
        self.jobs[update.commit]["commits"][0]["at"] = "2027-01-01T10:10:00.1234567Z"
        with self.assertRaisesRegex(ValueError, "capture later than staged commit"):
            self.read(update, cutoff=self.late_at)

    def test_capture_fraction_cannot_precede_observed_checkout(self):
        def fractional(pointer, receipt):
            pointer["retrieved_at_utc"] = receipt["retrieved_at_utc"] = "2027-01-01T10:10:00.1234567Z"

        update = self.publish(10, change=fractional)
        self.jobs[update.commit]["checkout"][0]["at"] = "2027-01-01T10:10:00.1234568Z"
        with self.assertRaisesRegex(ValueError, "capture before checkout"):
            self.read(update, cutoff=self.late_at)

    def check_bindings(self, original, through, *pairs):
        return reader.verify_hourly_bindings(
            self.root, snapshot=original, receipt=self.jobs[self.first.commit],
            through=through, references=pairs,
        )

    def test_whole_file_references_survive_unrelated_publication(self):
        original = self.read(self.first)
        day = original.read_bytes(self.day)
        pair = (self.day, hashlib.sha256(day).hexdigest())
        self.put("market/other.json", b"{}")
        parent = self.commit("unrelated market output")
        self.put("research/result.json", b"{}")
        result = self.commit("separate publication")
        self.put(self.day, b"dirty worktree")
        for revision in (original.checkout, parent, result):
            with self.subTest(revision=revision):
                self.assertEqual(self.check_bindings(original, revision, pair, pair),
                                 ((self.day, len(day), pair[1]),))

    def test_missing_day_or_mixed_hash_is_refused(self):
        original = self.read(self.first)
        pair = (self.day, hashlib.sha256(original.read_bytes(self.day)).hexdigest())
        for pairs in ((), (pair, (self.day, "0"*64)),
                      ((self.day, "a"*64),), ((self.day, None),), ((self.day[:-5]+"2.csv", pair[1]),),
                      (("other/" + self.day, pair[1]),), ((self.day.replace("/01/", "/02/"), pair[1]),)):
            with self.subTest(pairs=pairs), self.assertRaises(ValueError):
                self.check_bindings(original, original.checkout, *pairs)

    def test_wrong_snapshot_cannot_validate_a_correct_day(self):
        original = self.read(self.first)
        pair = (self.day, hashlib.sha256(original.read_bytes(self.day)).hexdigest())
        for wrong in (replace(original, files=()), replace(original, hourly_tree="1"*40),
                      replace(original, opens=original.opens[:-1])):
            with self.assertRaisesRegex(ValueError, "snapshot mismatch"):
                self.check_bindings(wrong, original.checkout, pair)

    def test_later_day_bytes_do_not_retroactively_qualify(self):
        original = self.read(self.first)
        old = (self.day, hashlib.sha256(original.read_bytes(self.day)).hexdigest())
        later = self.publish(10)
        new = (self.day, hashlib.sha256((self.root/self.day).read_bytes()).hexdigest())
        for pair in (old, new):
            with self.assertRaisesRegex(ValueError, "input changed"):
                self.check_bindings(original, later.commit, pair)
        with self.assertRaisesRegex(ValueError, "source digest"):
            self.check_bindings(original, original.checkout, new)

    def test_reader_change_and_restore_still_blocks_reuse(self):
        original = self.read(self.first)
        pair = (self.day, hashlib.sha256(original.read_bytes(self.day)).hexdigest())
        name = "scripts/learning/compass_outcomes.py"
        raw = (self.root/name).read_bytes()
        self.put(name, raw + b"\n")
        self.commit("changed reader")
        self.put(name, raw)
        final = self.commit("restored reader")
        with self.assertRaisesRegex(ValueError, "input changed"):
            self.check_bindings(original, final, pair)

    def test_earlier_or_unpinned_tip_is_refused(self):
        original = self.read(self.first)
        pair = (self.day, hashlib.sha256(original.read_bytes(self.day)).hexdigest())
        for tip in (self.first.parent, original.checkout[:11], "HEAD", "0"*40):
            with self.subTest(tip=tip), self.assertRaises(ValueError):
                self.check_bindings(original, tip, pair)

    def test_actual_published_parent_required_after_rebase(self):
        self.put("unrelated", b"moved")
        parent = self.commit("unrelated before push")
        late = self.publish(10)
        self.jobs[late.commit]["checkout"][0]["sha"] = self.first.commit
        self.jobs[late.commit]["commits"][0]["commit"] = "0123456789a"
        self.assertEqual(self.read(late, cutoff=self.late_at).update.parent, parent)
        with self.assertRaisesRegex(ValueError, "missing or ambiguous hosted event"):
            self.read(replace(late, parent=self.first.commit), cutoff=self.late_at)


if __name__ == "__main__":
    unittest.main()
