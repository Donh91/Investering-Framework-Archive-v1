"""Offline controls for complete native coverage. Never invoke a workflow."""
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts.governance import s1_native_privacy_scan_step_v1 as step
from tests.governance.test_s1_native_privacy_scan_step_v1 import Fixture, git

scan = step.scanner
LABEL = "OWNER" + "_" + "ONLY"


def stream(data, n=65536, oid=None, size=None):
    return scan.NativeText(lambda: (data[i:i+n] for i in range(0, len(data), n)), oid, size)


class CompleteText(unittest.TestCase):
    def test_canonical_digest_and_exact_rules_with_unaligned_unicode(self):
        doc = ('{"måned":"α😀","note":"ordinary, then ' + LABEL + '"}\n').encode()
        for n in (1, 2, 3, 5, 31, 64):
            field = stream(doc, n)
            actual = scan._native_hash({"q": [field, "x", None, False]}, {})
            normal = {"q": [doc.decode(), "x", None, False]}
            want = json.dumps(normal, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode()
            self.assertEqual(actual, hashlib.sha256(want).hexdigest())
            self.assertEqual(field.hits, {"EXPLICIT_PRIVATE_DESIGN"})
            self.assertEqual(field.receipt["sha256"], hashlib.sha256(doc).hexdigest())

    def test_all_original_rules_against_whole_field_oracle(self):
        samples = [
            "-----BEGIN " + "PRIVATE" + " KEY-----",
            "gh" + "p_" + "a" * 16,
            "AK" + "IA" + "X" * 16,
            "Sign" + "ature=" + "X" * 9,
            "## " + "Owner" + " only",
            "api" + "_key" + " " * 1100 + "=" + " " * 1030 + "u" * 19,
            "seed" + " phrase:" + " abc " * 6,
            "local ordinary text", "A" + LABEL, LABEL + "7", "a;## " + "Owner" + " only",
        ]
        observed = set()
        with patch.object(scan, "MAX_TEXT_BYTES", 4096):
            for token in samples:
                for offset in (-6, -1, 0, 3):
                    raw = ("p;" * 1400 + " " * (1290 + offset) + "\n" + token + ";end").encode()
                    # Also test a real line ending, external to the safe separator.
                    for raw in (raw, raw.replace(b";end", b"\n}")):
                        oracle = {k for k, p in scan.KNOWN_SECRET_OR_RESTRICTED_DESIGN
                                  if p.search(raw.decode())}
                        field = stream(raw, 983)
                        field.consume([0])
                        self.assertGreater(field.windows, 1)
                        self.assertLessEqual(field.peak, 4096)
                        self.assertEqual(field.hits, oracle)
                        observed.update(field.hits)
        self.assertEqual(observed, step.CONTENT_RULES)

    def test_never_certify_a_prefix_or_an_unbounded_span(self):
        data = b"line;\n" * 17000
        for field in [stream(data + b"\xe2"), stream(data + b"\0"), stream(data, oid="a"*40, size=len(data)),
                      stream(data, oid=step.git_blob_sha(data), size=len(data)+1),
                      stream(b"a" * (scan.MAX_TEXT_BYTES + 1))]:
            with self.assertRaises((scan.StreamIncomplete, UnicodeError)):
                field.consume([0])
            self.assertIsNone(field.receipt)
        with patch.object(scan, "PR_BUDGET", len(data)*2-1):
            with self.assertRaises(scan.StreamIncomplete):
                scan._native_hash({"a": stream(data)}, {"old": stream(data)})
        with patch.object(scan, "FIELD_BUDGET", len(data)-1):
            with self.assertRaises(scan.StreamIncomplete):
                stream(data).consume([0])
        with patch.object(scan, "KNOWN_SECRET_OR_RESTRICTED_DESIGN", ()):
            with self.assertRaises(scan.StreamIncomplete):
                scan._native_hash({"a":stream(data)}, {})

    def test_disagreeing_patch_reads_or_late_child_failure_block(self):
        def fail():
            yield b"ok;\n"
            raise RuntimeError("child failed")
        for again in ([b"ok"], [b"NO;\n"], [b"ok;\nmore"], fail()):
            with patch.object(step, "_blocks", side_effect=[[b"ok;\n"], again]):
                field = scan.NativeText(lambda:step._patch(None, ()))
                with self.assertRaises(RuntimeError):
                    field.consume([0])
                self.assertIsNone(field.receipt)

    def test_native_cli_rejects_late_content_even_on_deletion(self):
        # Each file has many complete safe boundaries. Only the last line is marked.
        before = ('{"a":1}\n' * 70000) + LABEL + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            fx = Fixture(tmp, lambda f: git(f.repo, "rm", "-q", "docs/gone.md"),
                         base_files={"docs/gone.md":before})
            rc, out, logs = fx.cli()
            self.assertEqual((rc, out["result"]), (1, "RESTRICTED_CONTENT"))
            self.assertNotIn(LABEL, logs)
            row = out["byte_coverage"][0]
            self.assertGreater(row["patch"]["bytes"], scan.MAX_TEXT_BYTES)
            self.assertEqual(row["pre"]["sha256"], hashlib.sha256(before.encode()).hexdigest())
            self.assertNotIn("post", row)

    def test_native_cli_accepts_verified_text_only_with_old_content_scanned(self):
        clean = '{"a":1}\n' * 70000
        with tempfile.TemporaryDirectory() as tmp:
            fx = Fixture(tmp, lambda f:f.write("README.md", clean))
            rc, out, _ = fx.cli()
            self.assertEqual((rc, out["result"]), (0, "NO_RESTRICTED_CONTENT"))
            self.assertEqual(out["byte_coverage"][0]["post"]["bytes"], len(clean))
        # A heading on the old side is a line marker in the source image.
        # Git's deletion prefix changes that line, so scanning the old bytes matters.
        with tempfile.TemporaryDirectory() as tmp:
            previous = "## " + "Owner" + " only\n"
            fx = Fixture(tmp, lambda f:f.write("README.md", clean),
                         base_files={"README.md":previous})
            delta = git(fx.repo,"diff",fx.base,fx.head)
            self.assertFalse(any(r.search(delta) for _,r in scan.KNOWN_SECRET_OR_RESTRICTED_DESIGN))
            rc, out, _ = fx.cli()
            self.assertEqual((rc, out["result"]), (1, "RESTRICTED_CONTENT"))
            self.assertEqual(out["scanner_result"]["findings_count"], 1)

    def test_regular_json_input_cannot_supply_a_verified_stream(self):
        item = {"patch":{"receipt":{"bytes":7}}, "content":"test", "head_sha":"a"*40}
        self.assertEqual(scan.scan_pr({"files":[item]})["result"], "UNKNOWN")
        self.assertEqual(scan.scan_pr({"files":[stream(b"text")]})["result"], "UNKNOWN")

    def test_identical_short_per_file_repeats_are_not_whole_diff_proof(self):
        # A deterministic short read at a per-file boundary could repeat exactly.
        with tempfile.TemporaryDirectory() as tmp:
            fx = Fixture(tmp, lambda f:f.write("README.md", "ordinary change\n"))
            blocks = step._blocks
            def short(repository, args):
                if "--" in args and "diff" in args and "--numstat" not in args:
                    yield b"".join(blocks(repository, args))[:-4]
                else:
                    yield from blocks(repository, args)
            with patch.object(step, "_blocks", side_effect=short):
                actual = step.run_step(str(fx.repo),fx.env())
            self.assertEqual(actual["result"],"UNKNOWN")
            self.assertNotIn("byte_coverage",actual)
