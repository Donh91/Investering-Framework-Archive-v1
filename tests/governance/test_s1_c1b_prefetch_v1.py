"""prefetched_trees: one bounded git fetch of C1b's root trees. Whatever goes wrong must end as "not proven" (today's
REST read), inside the limits, from the fixed origin only. Offline: a `git` shim in PATH sends the fixed origin to a local one."""
import glob
import hashlib
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "governance"))
import s1_tick_brief_v1 as B  # noqa: E402

GIT = shutil.which("git")
ORIGIN = "remote.origin.url=https://github.com/Donh91/Investering-Framework-Archive-v1"
SHIM = r'''#!%(python)s
import json, os, resource, subprocess, sys, time
top = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); a = sys.argv[1:]; env = dict(os.environ)
mode, origin, protocol = json.load(open(top + "/plan")); what = next((x for x in ("init", "fetch", "--batch-all-objects", "--batch") if x in a), "?")
open(top + "/log", "a").write(json.dumps([what, a, sorted(env), env.get("GIT_ALLOW_PROTOCOL"), env.get("GIT_NO_LAZY_FETCH"), resource.getrlimit(resource.RLIMIT_FSIZE)]) + "\n")
if mode == "slow-init" and what == "init": time.sleep(1.2)
if what == "fetch":
    a = ["remote.origin.url=" + origin if x == %(origin)r else x for x in a]
    if protocol: env["GIT_ALLOW_PROTOCOL"] = protocol
if what == "fetch" and mode == "partial":
    k = sys.stdin.read().split(); sys.exit(subprocess.run([%(git)r, *a], input="\n".join(k[:3]) + "\n", text=True, env=env).returncode)
if what == "fetch" and mode == "one-more":
    sys.exit(subprocess.run([%(git)r, *a], input=sys.stdin.read() + os.path.basename(open(top + "/more").read()) + "\n", text=True, env=env).returncode)
if what == "fetch" and mode == "helper":                 # a helper that outlives git
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)", top], stdin=subprocess.DEVNULL)
d = next((x[10:] for x in a if x.startswith("--git-dir=")), None) or (a[a.index("-C") + 1] if "-C" in a else a[-1])
if what == "fetch" and mode == "many-files":
    for i in range(4000): open("%%s/objects/extra%%d" %% (d, i), "wb").write(b"x" * 60000); time.sleep(0.001)
if what == "fetch" and mode == "burst":
    for i in range(3): open("%%s/objects/extra%%d" %% (d, i), "wb").write(b"x" * 500000)
r = subprocess.run([%(git)r, *a], stdout=subprocess.PIPE, stdin=sys.stdin, env=env); out = r.stdout
if what == "fetch" and mode == "damaged":
    import glob
    for f in glob.glob(d + "/objects/pack/*.pack"):
        os.chmod(f, 0o600); b = bytearray(open(f, "rb").read()); b[len(b) // 2] ^= 255; open(f, "wb").write(b)
if what == "fetch" and mode == "alternates":
    os.makedirs(d + "/objects/info", exist_ok=True); open(d + "/objects/info/alternates", "w").write(origin + "/.git/objects\n")
if what == "--batch":
    if mode == "flip": b = bytearray(out); b[200] ^= 1; out = bytes(b)
    if mode == "cut": out = out[:len(out) * 2 // 3]
    if mode == "no-last-lf": out = out[:-1]
    if mode == "other-head": out = out.replace(b" tree ", b" blob ", 1)
    if mode == "stray-end": out += b"stray\n"
    if mode == "lf-replaced": n = out.index(b"\n"); n += 1 + int(out[:n].split()[2]); out = out[:n] + b"x" + out[n + 1:]
    if mode == "swapped":
        n = out.index(b"\n"); n += 2 + int(out[:n].split()[2]); m = out.index(b"\n", n); m += 2 + int(out[n:m].split()[2]); out = out[n:m] + out[:n] + out[m:]
    if mode == "endless":
        try:
            while True: sys.stdout.buffer.write(out)
        except OSError: sys.exit(0)
sys.stdout.buffer.write(out); sys.stdout.flush(); sys.exit(3 if what == "fetch" and mode == "fails-after" else r.returncode)
'''


def sh(*a, **k):
    return subprocess.run(a, check=True, capture_output=True, text=True, **k).stdout.strip()


class Prefetch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.top = tempfile.mkdtemp(prefix="prefetch-test-")
        cls.addClassCleanup(shutil.rmtree, cls.top, True)
        who = dict(os.environ, **{f"GIT_{r}_{k}": v for r in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "f"), ("EMAIL", "f@example.invalid"))})
        os.makedirs(cls.top + "/bin")
        Path(cls.top + "/bin/git").write_text(SHIM % {"python": sys.executable, "git": GIT, "origin": ORIGIN})
        os.chmod(cls.top + "/bin/git", 0o755)
        cls.src, cls.keys = {}, {}
        for name, big in (("small", 0), ("big", 9 * 1024 * 1024)):
            src = cls.src[name] = f"{cls.top}/{name}"
            sh(GIT, "init", "-q", src)
            cls.keys[name] = []
            for i in range(6):
                os.makedirs(src + "/scripts/deep", exist_ok=True)
                Path(src + "/scripts/deep/a").write_text(str(i))
                Path(src + "/readme").write_text("x")
                if big and not i:
                    Path(src + "/big").write_bytes(os.urandom(big))
                sh(GIT, "-C", src, "add", "-A")
                sh(GIT, "-C", src, "-c", "commit.gpgsign=false", "commit", "-qm", "c", env=who)
                cls.keys[name].append(sh(GIT, "-C", src, "rev-parse", "HEAD^{tree}"))
            for k in ("allowAnySHA1InWant", "allowFilter"):
                sh(GIT, "-C", src, "config", "uploadpack." + k, "true")
        cls.commit = sh(GIT, "-C", cls.src["small"], "rev-parse", "HEAD")
        cls.want = {}
        for name, keys in cls.keys.items():
            for k in keys:
                rows = dict(reversed(r.split("\t")) for r in sh(GIT, "-C", cls.src[name], "ls-tree", k).splitlines())
                cls.want[k] = tuple(":".join(rows[d].split()[1:]) if d in rows else None for d in B.T3_TREE_DIRS)

    def fetch(self, keys=None, mode="", origin="small", protocol="file", env=None, seconds=None, path=None):
        keys = self.keys["small"] if keys is None else keys
        Path(self.top + "/plan").write_text(json.dumps([mode, self.src.get(origin, origin), protocol]))
        Path(self.top + "/log").write_text("")
        ambient = {"PATH": path or f"{self.top}/bin:{os.environ['PATH']}", "TMPDIR": self.top, **(env or {})}
        before = set(os.listdir(self.top))
        with mock.patch.dict(os.environ, ambient), mock.patch.object(tempfile, "tempdir", self.top), \
             mock.patch.object(B, "PREFETCH_SECONDS", B.PREFETCH_SECONDS if seconds is None else seconds):
            self.started, popen = [], subprocess.Popen
            start = time.monotonic()
            with mock.patch.object(B.subprocess, "Popen", lambda args, **k: self.started.append(args) or popen(args, **k)):
                got = B.prefetched_trees(keys)
            self.took = time.monotonic() - start
        self.calls = [json.loads(line) for line in Path(self.top + "/log").read_text().splitlines()]
        self.assertEqual(set(os.listdir(self.top)), before, "a folder is left behind")
        self.assertEqual({k: self.want.get(k) for k in got}, got, "a wrong entry")
        self.assertLessEqual(sum(c[0] == "fetch" for c in self.calls), 1, "more than one fetch")
        return got

    def nothing(self, **k):
        self.assertEqual(self.fetch(**k), {})

    def test_ordinary_every_tree_is_proven(self):
        self.assertEqual(len(self.fetch()), 6)
        self.assertEqual([c[0] for c in self.calls], ["init", "fetch", "--batch-all-objects", "--batch"])
        self.assertIn("--template=", self.calls[0][1])

    def test_a_subset_that_arrives_is_used_and_the_rest_is_absent(self):
        self.assertEqual(sorted(self.fetch(mode="partial")), sorted(self.keys["small"][:3]))

    def test_nothing_to_ask_or_not_an_id_starts_no_git(self):
        for keys in ([], ["HEAD", "--upload-pack=x", None]):
            self.nothing(keys=keys)
            self.assertEqual(self.calls, [])

    def test_no_git(self):
        self.nothing(path="/nonexistent")

    def test_a_fetch_that_reports_failure_proves_nothing(self):
        self.nothing(mode="fails-after")

    def test_unknown_key(self):
        self.nothing(keys=[*self.keys["small"], "f" * 40])

    # --- exact object set
    def test_an_ignored_filter_below_every_size_limit_is_refused(self):
        sh(GIT, "-C", self.src["small"], "config", "uploadpack.allowFilter", "false")
        self.addCleanup(sh, GIT, "-C", self.src["small"], "config", "uploadpack.allowFilter", "true")
        self.nothing()

    def test_a_commit_id_is_refused_with_its_history(self):
        self.nothing(keys=[self.commit])
        self.nothing(keys=[*self.keys["small"], self.commit])

    def test_one_tree_nobody_asked_for_is_refused(self):
        (Path(self.top) / "more").write_text(self.keys["small"][5])
        self.addCleanup(os.unlink, self.top + "/more")
        self.nothing(keys=self.keys["small"][:3], mode="one-more")

    def test_alternates_are_refused(self):
        self.nothing(mode="alternates")

    # --- byte limits
    def test_a_big_closure_is_stopped_by_the_size_limit(self):
        sh(GIT, "-C", self.src["big"], "config", "uploadpack.allowFilter", "false")
        self.addCleanup(sh, GIT, "-C", self.src["big"], "config", "uploadpack.allowFilter", "true")
        self.nothing(keys=self.keys["big"], origin="big")

    def test_many_small_files_are_stopped_by_the_total(self):
        self.nothing(mode="many-files")
        self.assertLess(self.took, 3)

    def test_a_burst_just_before_the_end_still_counts(self):
        real = time.sleep
        with mock.patch.object(time, "sleep", lambda s: real(1)):    # the loop looks once at the start and once after the end
            self.nothing(mode="burst")
        self.assertEqual(len(self.started), 2)

    def test_the_kernel_caps_every_file_of_every_command(self):
        self.fetch()
        self.assertEqual([c[5] for c in self.calls], [[B.PREFETCH_BYTES] * 2] * 4)

    def test_an_endless_read_back_is_stopped_by_its_exact_size(self):
        self.nothing(mode="endless", seconds=5)
        self.assertLess(self.took, 3)

    def test_a_tree_above_the_limit_is_refused_before_it_is_read(self):
        with mock.patch.object(B, "PREFETCH_TREE", 40):
            self.nothing()
        self.assertNotIn("--batch", [c[0] for c in self.calls])

    # --- complete frames
    def test_a_malformed_read_back_proves_nothing(self):
        for mode in ("flip", "cut", "no-last-lf", "stray-end", "other-head", "lf-replaced", "swapped", "damaged"):
            with self.subTest(mode):
                self.nothing(mode=mode)

    # --- time
    def test_an_expired_deadline_starts_nothing(self):
        for seconds in (0, -5):
            self.nothing(seconds=seconds)
            self.assertEqual(self.started, [])

    def test_time_that_runs_out_on_the_way_starts_no_fetch(self):
        self.nothing(mode="slow-init", seconds=1)
        self.assertEqual(len(self.started), 1)

    def test_an_answer_that_is_ready_after_the_deadline_is_not_used(self):
        """The command ends well, but the deadline passes between the last look and the end: for each of the four commands."""
        for last in (1, 2, 3, 4):
            clock, real, wait, ends = [0.0], time.monotonic, os.waitid, []

            def waitid(*a):
                done = wait(*a)
                if done is not None:
                    ends.append(done)
                    if len(ends) == last:
                        clock[0] = B.PREFETCH_SECONDS
                return done
            with self.subTest(command=last), mock.patch.object(B.os, "waitid", waitid), \
                 mock.patch.object(B, "time", mock.Mock(monotonic=lambda: real() + clock[0], sleep=time.sleep)):
                self.nothing()
                self.assertEqual((len(self.started), len(ends)), (last, last))

    def test_an_origin_that_never_answers_is_stopped_with_its_helpers(self):
        s = socket.socket()
        self.addCleanup(s.close)
        s.bind(("127.0.0.1", 0))
        s.listen(5)
        url = f"http://127.0.0.1:{s.getsockname()[1]}/x"
        self.nothing(origin=url, protocol="http", seconds=1.5, env={"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"})
        self.assertLess(self.took, 2.5)
        self.assertEqual([p for p in map(cmdline, glob.glob("/proc/[0-9]*/cmdline")) if url in p], [])

    def test_a_helper_that_outlives_git_is_killed(self):
        self.assertEqual(len(self.fetch(mode="helper")), 6)
        self.assertEqual([p for p in map(cmdline, glob.glob("/proc/[0-9]*/cmdline")) if "sleep(600)" in p and self.top in p], [])

    # --- fixed origin
    def test_only_the_fixed_origin_and_protocol_are_used(self):
        self.nothing(protocol=None)                              # the shim's file origin, the code's own protocol rule
        init, fetch = self.calls[0], self.calls[1]
        self.assertEqual((fetch[3], init[3]), ("https", ""))
        self.assertEqual([a for a in fetch[1] if "url=" in a], [ORIGIN])

    def test_an_answer_that_sends_us_elsewhere_is_not_followed(self):
        seen = []

        class Redirect(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/other" + self.path)
                self.end_headers()

            def log_message(self, *a):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.nothing(origin=f"http://127.0.0.1:{server.server_port}/x", protocol="http", env={"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"})
        self.assertEqual([p for p in seen if p.startswith("/other")], [])

    def test_the_surrounding_git_setup_has_no_say(self):
        home = tempfile.mkdtemp(dir=self.top)
        self.addCleanup(shutil.rmtree, home)
        os.makedirs(home + "/template/objects/info")
        Path(home + "/template/objects/info/alternates").write_text(self.src["small"] + "/.git/objects\n")
        Path(home + "/.gitconfig").write_text(f'[init]\n\ttemplateDir = {home}/template\n[url "{home}/elsewhere"]\n\tinsteadOf = {self.src["small"]}\n')
        bad = {"HOME": home, "GIT_TEMPLATE_DIR": home + "/template",
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": self.src["big"] + "/.git/objects", "GIT_OBJECT_DIRECTORY": home + "/objects",
               "GIT_DIR": home, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{home}/elsewhere.insteadOf",
               "GIT_CONFIG_VALUE_0": self.src["small"], "GIT_SSL_NO_VERIFY": "1", "GIT_TRACE": home + "/trace", "S1_PROTECTION_READ_TOKEN": "x"}
        self.assertEqual(len(self.fetch(env=bad)), 6)
        for call in self.calls:
            self.assertEqual(set(call[2]) & (set(bad) - {"HOME"}), set())
        self.assertFalse(os.path.exists(home + "/trace") or os.path.exists(home + "/objects"))

    def test_the_read_back_cannot_reach_a_network(self):
        self.fetch()
        for call in self.calls[2:]:
            self.assertEqual(call[3:5], ["", "1"])
            self.assertFalse([a for a in call[1] if "url" in a])

    def test_the_job_token_reaches_only_the_fetch(self):
        self.nothing(mode="", protocol=None)
        with mock.patch.dict(os.environ, {"PATH": f"{self.top}/bin:{os.environ['PATH']}"}):
            Path(self.top + "/log").write_text("")
            B.prefetched_trees(self.keys["small"], "secret")
        calls = [json.loads(line) for line in Path(self.top + "/log").read_text().splitlines()]
        self.assertEqual([c[0] for c in calls if "GIT_CONFIG_VALUE_0" in c[2]], ["fetch"])
        self.assertNotIn("secret", json.dumps([c[1] for c in calls]))


def cmdline(f):
    try:
        return Path(f).read_text().replace("\0", " ")
    except OSError:
        return ""


if __name__ == "__main__":
    unittest.main()
