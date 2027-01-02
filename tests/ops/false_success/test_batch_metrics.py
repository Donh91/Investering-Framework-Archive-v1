"""Parity with the existing builder and failure controls for the Git stream."""
import hashlib
from io import BytesIO
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.health import build_daily_machine_throughput as owner
from scripts.ops.false_success import batch_metrics as batch


class BatchMetrics(unittest.TestCase):
    def test_owner_parity(self):
        with tempfile.TemporaryDirectory() as workdir:
            root = Path(workdir)

            def git(*args):
                return subprocess.check_output(["git", "-c", "user.name=Test",
                                                "-c", "user.email=test@example.invalid",
                                                *args], cwd=root).decode().strip()

            git("init", "--quiet")
            folder = root / "03_DAILY_CAPTURE_LOGS"
            folder.mkdir()
            (folder / "changed.json").write_bytes(b"null")
            (folder / "removed").write_bytes(b"gone")
            git("add", ".")
            git("commit", "-qm", "before")
            start = git("rev-parse", "HEAD")
            (folder / "removed").unlink()
            (folder / "changed.json").write_bytes(b'[null, {"k":42}]')
            (folder / "duplicate object.json").write_bytes(b'[null, {"k":42}]')
            (folder / "bad.json").write_bytes(b"bad")
            (folder / "binary.json").write_bytes(b"\xff\x00\n")
            (folder / "empty").write_bytes(b"")
            (folder / "LATEST.json").write_bytes(b"false")
            (root / "unrelated.json").write_bytes(b"true")
            git("add", ".")
            git("commit", "-qm", "after")
            end = git("rev-parse", "HEAD")
            paths = owner._touched_paths(root, start, end)
            result = batch.durable_metrics(root, start, end, paths)
            self.assertEqual(result, owner._durable_metrics(root, start, end, paths))
            self.assertEqual(result["unique_end_state_content_hashes"], 4)
            self.assertEqual(result["modified_evidence_paths"], 1)
            self.assertEqual(result["created_evidence_paths"], 4)
            self.assertEqual(result["normalized_json_scalar_values"], 4)

    def test_truncated_or_mixed_streams_are_fatal(self):
        oid = hashlib.sha1(b"blob 3\0abc", usedforsecurity=False).hexdigest().encode()
        with self.assertRaises(ValueError):
            list(batch._records(BytesIO(b"first\x00unfinished")))
        for bad in (b"3\nab", b"3\nabc", b"3\nxyz\n", b"-1\n", b"26214401\n"):
            with self.subTest(payload=bad), self.assertRaises(ValueError):
                batch._read_blob(BytesIO(oid + b" blob " + bad), oid)
        with self.assertRaises(ValueError):
            batch._read_blob(BytesIO(oid + b" blob 3\nabc\n"), b"0" * 40)
        with self.assertRaises(ValueError):
            batch._tree(Path("."), "main", set())


if __name__ == "__main__":
    unittest.main()


class LearningTests(unittest.TestCase):
    def test_existing_deleted_added_and_outside(self):
        with tempfile.TemporaryDirectory() as workdir:
            root = Path(workdir)

            def git(*args):
                return subprocess.check_output(["git", "-c", "user.name=Test",
                                                "-c", "user.email=test@example.invalid",
                                                *args], cwd=root).decode().strip()

            git("init", "--quiet")
            prefix = "research/experiment_lifecycle/candidates/"
            folder = root / prefix
            folder.mkdir(parents=True)
            (folder/"keep.json").write_text("{}")
            (folder/"gone.json").write_text("{}")
            git("add", ".")
            git("commit", "-qm", "before")
            before = git("rev-parse", "HEAD")
            (folder/"gone.json").rename(folder/"new.json")
            (folder/"keep.json").write_text("[]")
            (folder/"skip.txt").write_text("{}")
            git("add", ".")
            git("commit", "-qm", "after")
            after = git("rev-parse", "HEAD")
            paths = {prefix+p for p in ("gone.json", "new.json", "keep.json", "skip.txt")}
            self.assertEqual(batch.new_json_paths(root, before, after, paths, [prefix]),
                             {prefix+"new.json"})
            with self.assertRaises(ValueError):
                batch.new_json_paths(root, before, after, paths, ["outside/"])
