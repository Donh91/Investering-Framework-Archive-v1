"""Default-off proof: with both switches '0', this PR changes no existing output byte.

This PR edits no existing file. The remaining ways it could change production
behaviour are (a) an existing entry point importing the new scripts/oracle
modules, or (b) those modules changing shared state when imported. A child
interpreter runs the EXISTING entry points on SYNTHETIC inputs twice:

  before: every import of scripts.oracle* is blocked and recorded;
  after:  both new oracle modules are imported first.

Each run hashes:
  1. the weekly issuer's assemble_weekly_package (the CN publication transaction);
  2. the legacy settlement owner CLI (forecast_settlement_price_owner.main) on a
     FROZEN_FORECAST_v1 fixture: stdout and every written byte;
  3. the strategic consumer CLI (strategic_compass_outcomes.main), native and with
     an explicit freeze pin, on a reader repo holding planted ORACLE evidence of
     exactly the shape the new producer writes: stdout, stderr and the whole tree;
  4. settle_receipt_target and read_verified_oracle_settlement on that evidence
     with no custody: nothing settles, nothing is written.

The before and after records must be identical, and no existing entry point
may try to import scripts.oracle. Two sensitivity controls show the harness
sees the switches: CN_EXPERIMENTAL_STRATEGIC_V2='1' changes the issuer bytes,
and CN_ORACLE_RECEIPT_FOLLOWUP='1' (under the native Actions context) changes the
consumer's stderr. Network is tripwired in the child; price and API seams raise.
Passing here is not production evidence.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.learning import forecast_settlement_price_owner as owner
from scripts.learning import strategic_compass_outcomes as scm
from scripts.oracle import settlement_producer_v1 as sp
from tests.oracle import synthetic_chain_v1 as syn

ROOT = syn.ROOT
FLAGS = ("CN_EXPERIMENTAL_STRATEGIC_V2", "CN_ORACLE_RECEIPT_FOLLOWUP")
LEGACY_NOW = "2026-08-15T14:03:00Z"

CHILD = r'''
import contextlib, hashlib, importlib.abc, io, json, os, shutil, socket, sys
from datetime import datetime, timezone
from pathlib import Path

root, mode, inputs, work = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
sys.path.insert(0, str(root))
blocked = []


class BlockOracle(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "scripts.oracle" or name.startswith("scripts.oracle."):
            blocked.append(name)
            raise ImportError("blocked: " + name)
        return None


def tripwire(*args, **kwargs):
    raise RuntimeError("OFFLINE_TRIPWIRE")


for name in ("connect", "connect_ex"):
    setattr(socket.socket, name, tripwire)
socket.getaddrinfo = tripwire
socket.create_connection = tripwire

if mode == "before":
    sys.meta_path.insert(0, BlockOracle())
elif mode == "after":
    import scripts.oracle.custody_receipt_v1  # noqa: F401
    import scripts.oracle.settlement_producer_v1  # noqa: F401
else:
    raise SystemExit("bad mode")

from scripts.cycle_navigator import build_weekly_cycle_navigator as issuer
from scripts.learning import forecast_settlement_price_owner as owner
from scripts.learning import strategic_compass_outcomes as scm
from tests.cycle_navigator.test_oracle_strategic_native import StrategicNativeIssuerTests

owner.fetch_bytes = tripwire
scm._receipt_api = tripwire
spec = json.loads((inputs / "spec.json").read_text())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def tree(path):
    rows = []
    for p in sorted(path.rglob("*")):
        rel = p.relative_to(path).as_posix()
        rows.append([rel, "link" if p.is_symlink() else sha(p.read_bytes()) if p.is_file() else "dir"])
    return sha(json.dumps(rows).encode())


def captured(fn):
    out, err = io.StringIO(), io.StringIO()
    status = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            fn()
        except SystemExit as exc:
            status = exc.code
        except Exception as exc:  # recorded, compared like any output
            status = type(exc).__name__ + ":" + str(exc)
    return {"status": status, "stdout": out.getvalue(), "stderr": err.getvalue()}


record = {}

fx = StrategicNativeIssuerTests()
fx.setUp()
manifest = {"contract": "CYCLE_NAVIGATOR_SOURCE_MANIFEST_v1", "issuer_method": fx.value["issuer_method"],
            "issue_number": 38, "public_issue_number": 38}
package = issuer.assemble_weekly_package(
    fx.value, manifest, fx.capture, fx.proof(), generated_unix=fx.generated, target_year=2026, target_week=51,
    public_issue=38, strategic_enabled=os.environ.get("CN_EXPERIMENTAL_STRATEGIC_V2") == "1")
record["issuer"] = sha(issuer.canonical_bytes(list(package)))

legacy = work / "legacy"
shutil.copytree(inputs / "legacy", legacy)
here = os.getcwd()
os.chdir(legacy)
sys.argv = ["forecast_settlement_price_owner.py", "--forecast-root", "forecasts", "--output-root", "evidence",
            "--raw-root", "raw", "--fixture-dir", "fixtures", "--now-utc", spec["legacy_now"]]
record["legacy"] = captured(owner.main)
os.chdir(here)
record["legacy"]["tree"] = tree(legacy)

for label, extra in (("consumer_native", []), ("consumer_pinned", ["--followup-freeze", spec["pin"]])):
    repo = work / label
    shutil.copytree(inputs / "reader", repo)
    sys.argv = ["strategic_compass_outcomes.py", "--repo-root", str(repo), "--now-utc", spec["now"], *extra]
    record[label] = captured(scm.main)
    record[label]["tree"] = tree(repo)

repo = work / "settle"
shutil.copytree(inputs / "reader", repo)
now = datetime.strptime(spec["now"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
row = scm.settle_receipt_target(repo, spec["cohort"], spec["bound"], as_of=now)
record["settle"] = {"row": row, "tree": tree(repo)}
record["owner_read"] = repr(owner.read_verified_oracle_settlement(repo, spec["binding"], as_of=now))
record["reader_input_tree"] = tree(inputs / "reader")
record["blocked"] = blocked
print(json.dumps(record, sort_keys=True))
'''


def build_inputs(base: Path) -> Path:
    """SYNTHETIC inputs, built in the parent (which may import the new modules)."""
    inputs = base / "inputs"
    reader = inputs / "reader"
    reader.mkdir(parents=True)
    chain = syn.Chain(reader, "BTC", 14)
    cohort = chain.cohort()
    binding = chain.binding(cohort)
    # Planted ORACLE evidence + raw legs, exactly as the new producer writes them.
    assert sp.write_oracle_settlement(reader, chain.produce(binding)) == "CREATED"
    legacy = inputs / "legacy"
    (legacy / "forecasts").mkdir(parents=True)
    (legacy / "fixtures").mkdir()
    forecast = {"contract": "FROZEN_FORECAST_v1", "forecast_id": "synthetic-default-off-1",
                "settlement_contract_version": owner.SETTLEMENT_CONTRACT, "metric_path": "spot.BTCUSDT.close",
                "outcome_due_utc": "2026-08-15T14:01:34Z"}
    (legacy / "forecasts" / "synthetic-default-off-1.json").write_text(json.dumps(forecast))
    opened = owner.unix_ms(owner.last_closed_minute_open(owner.parse_dt(forecast["outcome_due_utc"])))
    (legacy / "fixtures" / "BINANCE_SPOT_1M__BTCUSDT.json").write_text(
        json.dumps([[opened, "100", "103", "99", "102", "1", opened + 59_999, "0", 1, "0", "0", "0"]]))
    spec = {"fixture": syn.SYNTHETIC_HEADER, "now": syn.iso(chain.as_of), "legacy_now": LEGACY_NOW,
            "pin": f"{chain.week}:{chain.freeze_sha}", "cohort": cohort, "bound": chain.bound(cohort),
            "binding": binding}
    (inputs / "spec.json").write_text(json.dumps(spec, sort_keys=True))
    return inputs


def run_child(root: Path, mode: str, inputs: Path, base: Path, flags: dict[str, str]) -> dict:
    """One child interpreter. The work dir path is fixed per base so outputs that
    embed a path compare equal across runs."""
    child = base / "child.py"
    child.write_text(CHILD)
    work = base / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(base), "PYTHONHASHSEED": "0", "TZ": "UTC",
           "PYTHONDONTWRITEBYTECODE": "1", "LC_ALL": "C.UTF-8",
           # The native Actions context the consumer's own switch requires, so '1' would act.
           "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": scm.CN_RECEIPT_REPO,
           "GITHUB_WORKFLOW": "Official Compass Outcomes", "GITHUB_REF": "refs/heads/main",
           "GITHUB_EVENT_NAME": "schedule", **flags}
    proc = subprocess.run([sys.executable, "-s", "-P", str(child), str(root), mode, str(inputs), str(work)],
                          cwd=base, env=env, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise AssertionError(f"child failed ({mode}): {proc.stderr[-4000:]}")
    return json.loads(proc.stdout)


class DefaultOffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.production_before = syn.production_state()
        cls.base = Path(tempfile.mkdtemp(prefix="oracle-default-off-"))
        cls.inputs = build_inputs(cls.base)
        off = {flag: "0" for flag in FLAGS}
        cls.before = run_child(ROOT, "before", cls.inputs, cls.base, off)
        cls.after = run_child(ROOT, "after", cls.inputs, cls.base, off)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, ignore_errors=True)
        assert syn.production_state() == cls.production_before, "a SYNTHETIC input reached a production path"

    def test_no_existing_entry_point_imports_the_new_modules(self):
        self.assertEqual(self.before["blocked"], [])

    def test_outputs_are_byte_identical_before_and_after(self):
        self.assertEqual(self.before, self.after)

    def test_planted_evidence_settles_nothing_without_custody(self):
        for record in (self.before, self.after):
            self.assertEqual(record["owner_read"], "None")
            self.assertEqual(record["settle"]["row"]["status"], "PENDING_ORIGINAL_SOURCE_ADMISSION")
            for label in ("consumer_native", "consumer_pinned"):
                self.assertEqual(record[label]["status"], 0)
                self.assertEqual(record[label]["stderr"], "")
                self.assertEqual(record[label]["tree"], record["reader_input_tree"])
            self.assertEqual(record["settle"]["tree"], record["reader_input_tree"])
            pinned = json.loads(record["consumer_pinned"]["stdout"])["exact_targets_v2"]
            self.assertTrue(pinned)
            self.assertEqual({row["status"] for row in pinned}, {"PENDING_ORIGINAL_SOURCE_ADMISSION"})
            self.assertNotIn("exact_targets_v2", json.loads(record["consumer_native"]["stdout"]))
            self.assertEqual(record["legacy"]["status"], 0)
            self.assertEqual(json.loads(record["legacy"]["stdout"])["counts"], {"CREATED": 1})

    def test_sensitivity_controls_see_each_switch(self):
        strategic = run_child(ROOT, "after", self.inputs, self.base,
                              {"CN_EXPERIMENTAL_STRATEGIC_V2": "1", "CN_ORACLE_RECEIPT_FOLLOWUP": "0"})
        self.assertNotEqual(strategic["issuer"], self.after["issuer"])
        self.assertEqual({k: v for k, v in strategic.items() if k != "issuer"},
                         {k: v for k, v in self.after.items() if k != "issuer"})
        followup = run_child(ROOT, "after", self.inputs, self.base,
                             {"CN_EXPERIMENTAL_STRATEGIC_V2": "0", "CN_ORACLE_RECEIPT_FOLLOWUP": "1"})
        self.assertEqual(followup["consumer_native"]["stderr"], "ORACLE_RECEIPT_FOLLOWUP_UNAVAILABLE:RuntimeError\n")
        self.assertEqual(followup["consumer_native"]["tree"], followup["reader_input_tree"])
        self.assertEqual(followup["issuer"], self.after["issuer"])


if __name__ == "__main__":
    unittest.main()
