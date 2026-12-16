from pathlib import Path
import tempfile
import unittest
from runpy import run_path
from types import SimpleNamespace

# The repository's native test runner uses pytest importlib mode and
# deliberately does not add each test directory to sys.path.
_fixture = SimpleNamespace(
    **run_path(str(Path(__file__).with_name("_s1_publication_rehearsal.py")))
)
CONFIG = _fixture.CONFIG
RehearsalEvidence = _fixture.RehearsalEvidence
capture = _fixture.capture
demo_held_publisher = _fixture.demo_held_publisher
verify = _fixture.verify
git = _fixture.git

class Envelope(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.r = Path(self.t.name)
        git(self.r, "init", "-q")
        git(self.r, "config", "user.name", "Fixture")
        git(self.r, "config", "user.email", "fixture@example.invalid")
        (self.r / "tracked").write_bytes(b"old")
        git(self.r, "add", "tracked")
        git(self.r, "commit", "-qm", "base")
        (self.r / "tracked").write_bytes(b"new")
        (self.r / "added").write_bytes(b"\0" * 100 + b"x")
        git(self.r, "add", "tracked", "added")
        self.allowed = {"tracked", "added"}
    def test_roundtrip(self):
        before = (self.r / ".git/index").read_bytes()
        m, p = capture(self.r, self.allowed)
        self.assertEqual(verify(self.r, m, p, self.allowed), m)
        self.assertEqual(m["paths"], ["added", "tracked"])
        self.assertEqual((self.r / ".git/index").read_bytes(), before)
        self.assertEqual(git(self.r, "write-tree").decode().strip(), m["expected_tree"])
    def test_corruption(self):
        m, p = capture(self.r, self.allowed)
        with self.assertRaisesRegex(ValueError, "PAYLOAD_HASH_MISMATCH"):
            verify(self.r, m, p + b"x", self.allowed)
    def test_wrong_tree(self):
        m, p = capture(self.r, self.allowed)
        with self.assertRaisesRegex(ValueError, "MANIFEST_MISMATCH"):
            verify(self.r, {**m, "expected_tree": m["base_tree"]}, p, self.allowed)
    def test_base_drift(self):
        m, p = capture(self.r, self.allowed)
        git(self.r, "commit", "-qm", "different base")
        with self.assertRaisesRegex(ValueError, "BASE_TREE_DRIFT"):
            verify(self.r, m, p, self.allowed)
    def test_disallowed(self):
        with self.assertRaisesRegex(ValueError, "STAGED_PATH_NOT_ALLOWED"):
            capture(self.r, {"tracked"})
    def test_symlink(self):
        (self.r / "link").symlink_to("tracked")
        git(self.r, "add", "link")
        with self.assertRaisesRegex(ValueError, "NON_REGULAR"):
            capture(self.r, self.allowed | {"link"})

class HeldWorkflowRehearsal(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.r = Path(work.name)
    # Origin: 533c36a3. Check actual stage entry points, not unrelated YAML steps.
    def test_actual_stage_and_deferral(self):
        source = Path(__file__).resolve().parents[2] / ".github" / "workflows"
        for index, file in enumerate(CONFIG):
            with self.subTest(publisher=file):
                repo = self.r / str(index)
                repo.mkdir()
                git(repo, "init", "-q")
                git(repo, "config", "user.name", "Fixture")
                git(repo, "config", "user.email", "fixture@example.invalid")
                git(repo, "commit", "--allow-empty", "-qm", "fixture")
                initial = git(repo, "rev-parse", "HEAD")
                base = git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
                if "throughput" in file:
                    folder = CONFIG[file][2][0]
                    paths = [folder+"/"+suffix for suffix in ("2026/12/2026-12-15.json","2026/12/2026-12-15.md","LATEST.json","LATEST.md")] + ["LATEST_MACHINE_THROUGHPUT.json"]
                else:
                    paths = ["04_MARKET_LEARNING/handlekompas/LATEST.json"]
                for n,path in enumerate(paths):
                    p = repo / path
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(("fixture %s\n"%n).encode())
                archive = self.r / ("out"+str(index))
                result = demo_held_publisher(repo, source / file, set(paths), RehearsalEvidence(True, base), archive)
                self.assertEqual(result["publication_state"], "DEFERRED")
                self.assertFalse(result["push_permitted"])
                self.assertFalse(result["follow_on_permitted"])
                self.assertFalse(result["release_authorized"])
                self.assertEqual(git(repo, "rev-parse", "HEAD"), initial)
                with self.assertRaises(FileExistsError):
                    demo_held_publisher(repo, source / file, set(paths), RehearsalEvidence(True, base), archive)
