"""D4 PR-B: the pre-POST guard wired into five POST sites and the capability-routed override declaration.

Offline: socket.socket, socket.create_connection and urllib.request.urlopen raise for the whole module; every
transport is a recording fake. Proves, per wired site:
  * OFF (env unset) and WARN produce byte-identical request bytes and byte-identical receipts/records;
  * WARN writes exactly one MODEL_ROUTE_GUARD_V1 stderr line and nothing else changes;
  * ENFORCE stops a bad route before the fake transport is called (where a bad route can reach the site).
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import runpy
import socket
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.api_agent import api_gateway  # noqa: E402
from scripts.api_agent import capability_routed_api_gateway as crg  # noqa: E402
from scripts.api_agent import meme_alpha_runtime as meme  # noqa: E402
from scripts.api_agent import pdlt_gateway as pdlt  # noqa: E402
from scripts.api_agent import recoverable_responses_v1 as recoverable  # noqa: E402

ENV = "MODEL_ROUTE_GUARD_MODE"
FIXED_NOW = 1_800_000_000.0
REGISTRY_PATH = ROOT / "research/api_agent/API_TASK_REGISTRY_v1.json"
GW_TASK = "DAILY_DIRECTOR_SHADOW"


class NetworkForbidden(AssertionError):
    pass


def _no_network(*args, **kwargs):
    raise NetworkForbidden("network access attempted in an offline test")


_PATCHES = [
    mock.patch.object(socket, "socket", _no_network),
    mock.patch.object(socket, "create_connection", _no_network),
    mock.patch.object(urllib.request, "urlopen", _no_network),
]


def setUpModule():
    for p in _PATCHES:
        p.start()


def tearDownModule():
    for p in reversed(_PATCHES):
        p.stop()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def env_for(mode: str | None) -> dict:
    env = {k: v for k, v in os.environ.items() if k != ENV}
    env["OPENAI_API_KEY"] = "offline-test-placeholder"
    if mode is not None:
        env[ENV] = mode
    return env


def guard_lines(text: str) -> list[dict]:
    return [json.loads(line.split(" ", 1)[1]) for line in text.splitlines() if line.startswith("MODEL_ROUTE_GUARD_V1 ")]


def tree_bytes(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


class _Http:
    def __init__(self, body: dict):
        self._raw = json.dumps(body).encode()

    def read(self, *args):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ---------------------------------------------------------------------------------------------------- gateway
class GatewayWiringTest(unittest.TestCase):
    def run_gateway(self, mode, *, model=None, registry_override=None):
        registry = json.loads(REGISTRY_PATH.read_text())
        task_cfg = registry["tasks"][GW_TASK]
        if model is not None:
            task_cfg["model"] = model
        if registry_override:
            task_cfg.update(registry_override)
        sent = []

        def fake_call_api(api_key, payload, timeout_seconds=180):
            sent.append(api_gateway.canonical_bytes(payload))
            return {"id": "resp_offline", "usage": {"input_tokens": 0, "output_tokens": 0},
                    "output_text": json.dumps(api_gateway.blocked_output("offline_fake", GW_TASK))}

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            reg = tmp / "registry.json"
            reg.write_text(json.dumps(registry))
            (tmp / "prompt.txt").write_text("offline prompt")
            (tmp / "context.json").write_text(json.dumps({"rows": [1, 2, 3]}))
            out = tmp / "out"
            argv = ["api_gateway.py", "--task", GW_TASK, "--registry", str(reg), "--prompt-file", str(tmp / "prompt.txt"),
                    "--context-file", str(tmp / "context.json"), "--output-dir", str(out),
                    "--intended-write-prefix", task_cfg["allowed_write_prefix"]]
            err, stdout = io.StringIO(), io.StringIO()
            error = None
            with mock.patch.dict(os.environ, env_for(mode), clear=True), mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(api_gateway, "call_api", fake_call_api), mock.patch("time.time", return_value=FIXED_NOW), \
                    contextlib.redirect_stderr(err), contextlib.redirect_stdout(stdout):
                try:
                    api_gateway.main()
                except BaseException as exc:  # noqa: BLE001
                    error = exc
            files = tree_bytes(out) if out.exists() else {}
        return {"sent": sent, "files": files, "stderr": err.getvalue(), "error": error}

    def test_off_and_warn_are_byte_identical(self):
        off = self.run_gateway(None)
        warn = self.run_gateway("WARN")
        self.assertIsNone(off["error"])
        self.assertIsNone(warn["error"])
        self.assertEqual(len(off["sent"]), 1)
        self.assertEqual([sha(b) for b in off["sent"]], [sha(b) for b in warn["sent"]])
        self.assertEqual(off["files"], warn["files"])
        self.assertEqual(set(off["files"]), {"output.json", "receipt.json"})
        self.assertEqual(guard_lines(off["stderr"]), [])
        lines = guard_lines(warn["stderr"])
        self.assertEqual(len(lines), 1)
        self.assertEqual((lines[0]["site"], lines[0]["task"], lines[0]["mode"]), ("scripts/api_agent/api_gateway.py", GW_TASK, "WARN"))

    def test_unknown_model_off_pays_before_failing(self):
        # The finding: with the guard OFF the paid POST happens, then estimate_cost raises and no receipt is written.
        off = self.run_gateway(None, model="gpt-9-luna")
        self.assertEqual(len(off["sent"]), 1)
        self.assertIsInstance(off["error"], KeyError)
        self.assertNotIn("receipt.json", off["files"])

    def test_unknown_model_warn_still_sends_but_logs(self):
        warn = self.run_gateway("WARN", model="gpt-9-luna")
        self.assertEqual(len(warn["sent"]), 1)
        line = guard_lines(warn["stderr"])[0]
        self.assertEqual((line["verdict"], line["action"]), ("BLOCK", "WARN"))
        self.assertIn("UNKNOWN_MODEL", line["reasons"])

    def test_unknown_model_enforce_blocks_before_post(self):
        enforce = self.run_gateway("ENFORCE", model="gpt-9-luna")
        self.assertEqual(enforce["sent"], [])
        self.assertEqual(type(enforce["error"]).__name__, "ModelRouteBlocked")
        self.assertTrue({"UNKNOWN_MODEL", "NO_PRICING_PROFILE", "HIDDEN_FALLBACK"} <= set(enforce["error"].decision["reasons"]))
        self.assertEqual(enforce["files"], {})

    def test_hidden_fallback_enforce_blocks_before_post(self):
        other = json.loads(REGISTRY_PATH.read_text())["model_refresh"]["latest_verified_ids"]["sol"]
        enforce = self.run_gateway("ENFORCE", model=other)
        self.assertEqual(enforce["sent"], [])
        self.assertIn("HIDDEN_FALLBACK", enforce["error"].decision["reasons"])

    def test_declared_capability_override_is_not_hidden(self):
        other = json.loads(REGISTRY_PATH.read_text())["model_refresh"]["latest_verified_ids"]["sol"]
        warn = self.run_gateway("WARN", model=other, registry_override={"route_override": "CAPABILITY_ROUTED_QUALIFIED_OVERRIDE"})
        line = guard_lines(warn["stderr"])[0]
        self.assertNotIn("HIDDEN_FALLBACK", line["reasons"])
        self.assertEqual(line["override"], "CAPABILITY_ROUTED_QUALIFIED_OVERRIDE")

    def test_dry_run_never_calls_the_guard(self):
        registry = json.loads(REGISTRY_PATH.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "registry.json").write_text(json.dumps(registry))
            (tmp / "p.txt").write_text("x")
            (tmp / "c.json").write_text("{}")
            argv = ["api_gateway.py", "--task", GW_TASK, "--registry", str(tmp / "registry.json"), "--prompt-file", str(tmp / "p.txt"),
                    "--context-file", str(tmp / "c.json"), "--output-dir", str(tmp / "o"),
                    "--intended-write-prefix", registry["tasks"][GW_TASK]["allowed_write_prefix"], "--dry-run"]
            err = io.StringIO()
            with mock.patch.dict(os.environ, env_for("ENFORCE"), clear=True), mock.patch.object(sys, "argv", argv), \
                    contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                api_gateway.main()
        self.assertEqual(guard_lines(err.getvalue()), [])


# ------------------------------------------------------------------------------------------ capability routed
class CapabilityRoutedWiringTest(unittest.TestCase):
    def run_routed(self, mode, effective_model):
        registry = json.loads(REGISTRY_PATH.read_text())
        policy = json.loads((ROOT / "research/api_agent/CAPABILITY_ROUTING_POLICY_v1.json").read_text())
        sent = []

        def fake_call_api(api_key, payload, timeout_seconds=180):
            sent.append(api_gateway.canonical_bytes(payload))
            return {"id": "resp_offline", "usage": {"input_tokens": 0, "output_tokens": 0},
                    "output_text": json.dumps(api_gateway.blocked_output("offline_fake", GW_TASK))}

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "p.txt").write_text("offline prompt")
            (tmp / "c.json").write_text(json.dumps({"rows": [1]}))
            err = io.StringIO()
            with mock.patch.dict(os.environ, env_for(mode), clear=True), mock.patch.object(crg.api_gateway, "call_api", fake_call_api), \
                    mock.patch("time.time", return_value=FIXED_NOW), contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                crg.run_gateway_with_effective_registry(
                    task=GW_TASK, registry=registry, effective={"model": effective_model, "reasoning_effort": "medium"},
                    policy=policy, prompt_file=tmp / "p.txt", context_file=tmp / "c.json", output_dir=tmp / "o",
                    intended_write_prefix=registry["tasks"][GW_TASK]["allowed_write_prefix"], dry_run=False)
            files = tree_bytes(tmp / "o")
        return sent, files, guard_lines(err.getvalue())

    def test_override_is_declared_and_off_warn_identical(self):
        registry = json.loads(REGISTRY_PATH.read_text())
        baseline = registry["tasks"][GW_TASK]["model"]
        other = registry["model_refresh"]["latest_verified_ids"]["terra"]
        self.assertNotEqual(baseline, other)
        off = self.run_routed(None, other)
        warn = self.run_routed("WARN", other)
        self.assertEqual([sha(b) for b in off[0]], [sha(b) for b in warn[0]])
        self.assertEqual(off[1], warn[1])
        self.assertEqual(off[2], [])
        self.assertEqual(len(warn[2]), 1)
        self.assertEqual(warn[2][0]["override"], "CAPABILITY_ROUTED_QUALIFIED_OVERRIDE")
        self.assertNotIn("HIDDEN_FALLBACK", warn[2][0]["reasons"])
        same = self.run_routed("WARN", baseline)
        self.assertIsNone(same[2][0]["override"])
        self.assertNotIn("HIDDEN_FALLBACK", same[2][0]["reasons"])


# ------------------------------------------------------------------------------------------------ recoverable
class RecoverableWiringTest(unittest.TestCase):
    def payload(self, model="gpt-6.1-sol"):
        return {"model": model, "reasoning": {"effort": "max"}, "background": True, "store": True,
                "input": [{"role": "user", "content": "offline"}]}

    def run_start(self, mode):
        sent = []

        def fake_post(request, timeout=None):
            sent.append(request.data)
            return _Http({"id": "resp_offline1234", "status": "queued"})

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "transport"
            err = io.StringIO()
            with mock.patch.dict(os.environ, env_for(mode), clear=True), contextlib.redirect_stderr(err):
                handle = recoverable.start(self.payload(), "offline-test-placeholder", out, post=fake_post)
            files = {p.name: p.read_bytes() for p in sorted(out.iterdir())}
        return sent, handle, files, guard_lines(err.getvalue())

    def test_off_and_warn_are_byte_identical(self):
        off, warn = self.run_start(None), self.run_start("WARN")
        self.assertEqual(len(off[0]), 1)
        self.assertEqual(off[0], warn[0])
        self.assertEqual(off[1], warn[1])
        self.assertEqual(off[2], warn[2])
        self.assertEqual(off[3], [])
        self.assertEqual([(l["site"], l["action"]) for l in warn[3]], [("scripts/api_agent/recoverable_responses_v1.py", warn[3][0]["action"])])

    def test_a_guard_block_happens_before_the_claim_and_the_post(self):
        # Both admitted Sol MAX models qualify today, so the order is proven with a refusing guard: the one-use claim
        # file is never written and no POST happens, so a later qualified run is not locked out.
        posts = []
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "transport"

            def refuse(site, payload, **kw):
                raise RuntimeError("MODEL_ROUTE_BLOCKED")

            with mock.patch.dict(os.environ, env_for("ENFORCE"), clear=True), \
                    mock.patch.object(recoverable, "_model_route_guard", refuse), self.assertRaises(RuntimeError):
                recoverable.start(self.payload(), "offline-test-placeholder", out, post=lambda *a, **k: posts.append(a))
            self.assertFalse(out.exists())
        self.assertEqual(posts, [])


# ----------------------------------------------------------------------------------------------- meme runtime
class MemeRuntimeWiringTest(unittest.TestCase):
    POLICY = json.loads((ROOT / "research/api_agent/meme_alpha/MEME_ALPHA_RUNTIME_POLICY_v1.json").read_text())

    @classmethod
    def setUpClass(cls):
        # The receipt records task_path, so every mode reads the same task file.
        cls._task_dir = tempfile.TemporaryDirectory()
        cls.task = Path(cls._task_dir.name) / "task.json"
        cls.task.write_text(json.dumps({"status": "QUEUED", "subject": "offline wallet provenance"}))

    @classmethod
    def tearDownClass(cls):
        cls._task_dir.cleanup()

    def run_analyze(self, mode, model=None):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            task = self.task
            meme.analyze(task, self.POLICY, tmp / "dry", dry_run=True, enable_web=False, model=model)
            canned = (tmp / "dry" / "output.json").read_text()
            sent = []

            def fake_call_api(api_key, payload):
                sent.append(meme.canonical_bytes(payload))
                return {"id": "resp_offline", "usage": {"input_tokens": 0, "output_tokens": 0}, "output_text": canned}

            err = io.StringIO()
            error = None
            with mock.patch.dict(os.environ, env_for(mode), clear=True), mock.patch.object(meme, "call_api", fake_call_api), \
                    mock.patch("time.time", return_value=FIXED_NOW), contextlib.redirect_stderr(err):
                try:
                    meme.analyze(task, self.POLICY, tmp / "out", dry_run=False, enable_web=False, model=model)
                except BaseException as exc:  # noqa: BLE001
                    error = exc
            files = tree_bytes(tmp / "out") if (tmp / "out").exists() else {}
        return sent, files, guard_lines(err.getvalue()), error

    def test_off_and_warn_are_byte_identical(self):
        off, warn = self.run_analyze(None), self.run_analyze("WARN")
        self.assertIsNone(off[3])
        self.assertIsNone(warn[3])
        self.assertEqual(len(off[0]), 1)
        self.assertEqual([sha(b) for b in off[0]], [sha(b) for b in warn[0]])
        self.assertEqual(off[1], warn[1])
        self.assertIn("receipt.json", off[1])
        self.assertEqual(off[2], [])
        self.assertEqual(len(warn[2]), 1)
        self.assertEqual(warn[2][0]["expected_model"], self.POLICY["model_policy"]["default_model"])

    def test_enforce_blocks_unknown_cli_model_before_post(self):
        sent, files, _, error = self.run_analyze("ENFORCE", model="gpt-9-luna")
        self.assertEqual(sent, [])
        self.assertEqual(type(error).__name__, "ModelRouteBlocked")
        self.assertTrue({"UNKNOWN_MODEL", "NO_PRICING_PROFILE", "HIDDEN_FALLBACK"} <= set(error.decision["reasons"]))
        self.assertNotIn("receipt.json", files)

    def test_off_unknown_cli_model_fails_open_at_zero_cost(self):
        # The finding: with the guard OFF an unknown model is sent and priced at 0.0.
        sent, files, _, error = self.run_analyze(None, model="gpt-9-luna")
        self.assertIsNone(error)
        self.assertEqual(len(sent), 1)
        self.assertIn("receipt.json", files)
        self.assertEqual(meme.estimate_model_cost("gpt-9-luna", 1_000_000, 1_000_000), 0.0)

    def test_enforce_blocks_cli_override_as_hidden_fallback(self):
        other = json.loads(REGISTRY_PATH.read_text())["model_refresh"]["latest_verified_ids"]["sol"]
        sent, _, _, error = self.run_analyze("ENFORCE", model=other)
        self.assertEqual(sent, [])
        self.assertIn("HIDDEN_FALLBACK", error.decision["reasons"])


# ------------------------------------------------------------------------------------------------------- pdlt
class PdltWiringTest(unittest.TestCase):
    CONFIG = ROOT / "research/experiments/pdlt_v1_1/PDLT_CONFIG_v1_1.json"

    def run_main(self, mode, config=None):
        forecast = {"prediction_valid": False, "p_pullback_72h": 0.0, "p_heavy_pullback_7d": 0.0,
                    "p_persistent_distribution_14d": 0.0, "expected_lead_time_hours": 0.0, "exit_risk_0_100": 0.0,
                    "top_3_evidence_fields": [], "falsifier": "OFFLINE", "abstain_reason": "OFFLINE"}
        sent = []

        def fake_call(payload):
            sent.append(pdlt.canonical(payload))
            return {"id": "resp_offline", "usage": {"input_tokens": 0, "output_tokens": 0}, "output_text": json.dumps(forecast)}

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            cfg_path = tmp / "cfg.json"
            cfg_path.write_text(json.dumps(config if config is not None else json.loads(self.CONFIG.read_text())))
            (tmp / "ctx.json").write_text(json.dumps({"asset": "OFFLINE", "rows": []}))
            argv = ["pdlt_gateway.py", "--config", str(cfg_path), "--context", str(tmp / "ctx.json"), "--arm", "C",
                    "--output-dir", str(tmp / "out")]
            err = io.StringIO()
            error = None
            with mock.patch.dict(os.environ, env_for(mode), clear=True), mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(pdlt, "call", fake_call), mock.patch("time.time", return_value=FIXED_NOW), \
                    contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                try:
                    pdlt.main()
                except BaseException as exc:  # noqa: BLE001
                    error = exc
            files = tree_bytes(tmp / "out") if (tmp / "out").exists() else {}
        return sent, files, guard_lines(err.getvalue()), error

    def test_off_and_warn_are_byte_identical(self):
        off, warn = self.run_main(None), self.run_main("WARN")
        self.assertIsNone(off[3])
        self.assertIsNone(warn[3])
        self.assertEqual(len(off[0]), 1)
        self.assertEqual([sha(b) for b in off[0]], [sha(b) for b in warn[0]])
        self.assertEqual(off[1], warn[1])
        self.assertEqual(off[2], [])
        self.assertEqual(len(warn[2]), 1)
        self.assertIn("PINNED_LEGACY", warn[2][0]["reasons"])

    def test_enforce_blocks_an_unpinned_config_model_before_post(self):
        cfg = json.loads(self.CONFIG.read_text())
        cfg["openai"]["forward_model"] = "gpt-9-terra"
        sent, files, _, error = self.run_main("ENFORCE", config=cfg)
        self.assertEqual(sent, [])
        self.assertEqual(type(error).__name__, "ModelRouteBlocked")
        self.assertIn("UNKNOWN_MODEL", error.decision["reasons"])
        self.assertEqual(files, {})


# -------------------------------------------------------------------------------------------------- benchmark
class BenchmarkWiringTest(unittest.TestCase):
    SCRIPT = ROOT / "scripts/api_agent/openai_sol_token_benchmark.py"

    def run_script(self, mode, bench_model=None):
        sent = []

        def fake_urlopen(request, timeout=None):
            sent.append(request.data)
            return _Http({"model": "offline", "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}})

        env = env_for(mode)
        env.pop("OPENAI_BENCH_MODEL", None)
        if bench_model is not None:
            env["OPENAI_BENCH_MODEL"] = bench_model
        err, out = io.StringIO(), io.StringIO()
        error = None
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(urllib.request, "urlopen", fake_urlopen), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            try:
                runpy.run_path(str(self.SCRIPT), run_name="__main__")
            except BaseException as exc:  # noqa: BLE001
                error = exc
        printed = [json.loads(line) for line in out.getvalue().splitlines() if line.startswith("{")]
        for row in printed:
            row.pop("latency_ms", None)
        return sent, printed, guard_lines(err.getvalue()), error

    def test_off_and_warn_are_byte_identical(self):
        off, warn = self.run_script(None), self.run_script("WARN")
        self.assertIsNone(off[3])
        self.assertIsNone(warn[3])
        self.assertEqual(len(off[0]), 1)
        self.assertEqual(off[0], warn[0])
        self.assertEqual(off[1], warn[1])
        self.assertEqual(off[2], [])
        self.assertEqual(len(warn[2]), 1)
        self.assertIn("UNKNOWN_MODEL", warn[2][0]["reasons"])

    def test_enforce_blocks_default_and_env_override_before_post(self):
        sent, printed, _, error = self.run_script("ENFORCE")
        self.assertEqual((sent, printed), ([], []))
        self.assertIn("UNKNOWN_MODEL", error.decision["reasons"])
        other = json.loads(REGISTRY_PATH.read_text())["model_refresh"]["latest_verified_ids"]["luna"]
        sent, printed, _, error = self.run_script("ENFORCE", bench_model=other)
        self.assertEqual((sent, printed), ([], []))
        self.assertIn("HIDDEN_FALLBACK", error.decision["reasons"])


# ---------------------------------------------------------------------------------------------- wiring shape
class WiringShapeTest(unittest.TestCase):
    WIRED = {
        "scripts/api_agent/api_gateway.py",
        "scripts/api_agent/recoverable_responses_v1.py",
        "scripts/api_agent/meme_alpha_runtime.py",
        "scripts/api_agent/pdlt_gateway.py",
        "scripts/api_agent/openai_sol_token_benchmark.py",
    }

    def test_off_returns_before_loading_the_guard(self):
        for module in (api_gateway, recoverable, meme, pdlt):
            with mock.patch.dict(os.environ, env_for(None), clear=True), \
                    mock.patch("importlib.util.spec_from_file_location", side_effect=AssertionError("loaded while OFF")):
                self.assertIsNone(module._model_route_guard("site", {"model": "x"}))

    def test_guard_path_resolves_from_each_wired_file(self):
        for rel in self.WIRED:
            text = (ROOT / rel).read_text()
            self.assertIn('"model_guard/model_route_guard_v1.py"', text, rel)
            self.assertTrue((ROOT / rel).resolve().parents[1].joinpath("model_guard/model_route_guard_v1.py").is_file())
            self.assertEqual(text.count("guard_post("), 1, rel)


if __name__ == "__main__":
    unittest.main()
