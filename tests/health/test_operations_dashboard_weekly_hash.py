from __future__ import annotations

import importlib.util
import json
from pathlib import Path

SCRIPT=Path(__file__).resolve().parents[2]/"scripts/health/build_operations_dashboard.py"
spec=importlib.util.spec_from_file_location("build_operations_dashboard",SCRIPT); module=importlib.util.module_from_spec(spec); assert spec and spec.loader; spec.loader.exec_module(module)


def _semantic_delivery(root: Path):
    # Use the same immutable W51 pair covered by the producer parity test.
    repo = SCRIPT.parents[2]
    pointer = "research/api_agent/outputs/weekly/2026/W51/MASTER_MONDAY_DELIVERY_POINTER.json"
    (root / pointer).parent.mkdir(parents=True)
    (root / pointer).write_bytes((repo / pointer).read_bytes())
    doc = json.loads((root / pointer).read_bytes())
    package = str(Path(pointer).with_name("MASTER_MONDAY_MACHINE_PACKAGE.json"))
    assert doc["machine_package_path"] == package
    (root / package).write_bytes((repo / package).read_bytes())
    return doc, pointer, package


def test_weekly_pointer_accepts_semantic_package_hash(tmp_path: Path) -> None:
    doc, pointer, package = _semantic_delivery(tmp_path)
    value, path, status = module.verified_weekly_target(tmp_path, doc, pointer)
    assert status == "MATCH" and path == package
    assert value["package_sha256"] == doc["machine_package_sha256"]
    assert module.sha256_path(tmp_path / package) != doc["machine_package_sha256"]


def test_weekly_pointer_rejects_wrong_semantic_hash(tmp_path: Path) -> None:
    doc, pointer, package = _semantic_delivery(tmp_path)
    wrong = "0" * 64
    assert doc["machine_package_sha256"] != wrong
    changed = dict(doc, machine_package_sha256=wrong)
    assert module.verified_weekly_target(tmp_path, changed, pointer) == (None, package, "TARGET_HASH_MISMATCH")
    # Keep both declared seals unchanged while altering the copied body.
    body = json.loads((tmp_path / package).read_bytes())
    body["generated_at_utc"] = "2001-01-01T00:00:00Z"
    (tmp_path / package).write_text(json.dumps(body) + "\n", encoding="utf-8")
    assert module.verified_weekly_target(tmp_path, doc, pointer) == (None, package, "TARGET_HASH_MISMATCH")
