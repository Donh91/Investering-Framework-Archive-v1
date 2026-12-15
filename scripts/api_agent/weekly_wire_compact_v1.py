"""WEEKLY_WIRE_COMPACT_v1: the compact form of the weekly calibration context that is sent to the model.

Owner decision 2026-12-15: the weekly calibration runs on GPT-6.2 Sol High (or a newer priced Sol) under a USD 15
monthly lane and the unchanged USD 3 single-request cap. The W50 context was 416,884 input tokens, which prices above
USD 3 on Sol 6.2. This module keeps the analytical content and removes what the model does not reason on:

1. Provenance offload. Strings that are pure hex digests (32-128 hex) or repository paths (three or more segments)
   are removed from the wire and listed in a manifest with their JSON pointer. In a dict the key is dropped; in a list
   the item becomes "ref:<10 hex>". Nothing analytical is a digest or a path; the receipt still binds the FULL
   context hash, and the manifest is kept with the run artifact.
2. Numbers. Floats are rounded to 6 significant digits. Integers, booleans, null and strings are unchanged.
3. Table encoding (lossless). A list of at least 4 objects is written as a table, so field names appear once:
   {"encoding": "COLUMNS_v1", "constant": {...}, "columns": [...], "rows": [[...], ...]}. Nested objects become dotted
   columns. A list is left as is when a key contains "." or a value is the absent marker; every table is checked to
   decode back to the exact list before it is used.

Top-level lane keys are kept, so evidence keys in the model's answer still name supplied lanes. Pure stdlib, no I/O.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

CONTRACT = "WEEKLY_WIRE_COMPACT_v1"
ROWS = "COLUMNS_v1"
SEP = "."
ABSENT = "__absent__"
MIN_ROWS = 4
HEX = re.compile(r"\A[0-9a-f]{32,128}\Z")
PATH = re.compile(r"\A[\w.\-]+(?:/[\w.\-]+){2,}\Z")
HOW_TO_READ = (
    "Compact wire form of the frozen weekly context. A list encoded as COLUMNS_v1 is a table: each item of 'rows' is "
    "one original list element, its values aligned with 'columns'; 'constant' holds columns that have the same value "
    "in every row. A dotted column a.b is field b inside object a. The string '__absent__' means the field is not "
    "present in that row. "
    "Digests and repository paths were removed as provenance and are bound by the receipt's full context hash; "
    "'ref:' items stand for such removed values. Floats are rounded to 6 significant digits."
)
_MISSING = object()


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _is_provenance(value: Any) -> bool:
    return isinstance(value, str) and bool(HEX.match(value) or PATH.match(value))


def _ref(value: str) -> str:
    return "ref:" + hashlib.sha256(value.encode()).hexdigest()[:10]


def offload(value: Any, manifest: list[dict[str, str]], pointer: str = "") -> Any:
    """Remove provenance strings and round floats; record each removed value with its JSON pointer."""
    if isinstance(value, bool) or value is None or isinstance(value, int):
        return value
    if isinstance(value, float):
        return float(f"{value:.6g}")
    if isinstance(value, str):
        if _is_provenance(value):
            manifest.append({"pointer": pointer, "value": value, "ref": _ref(value)})
            return _ref(value)
        return value
    if isinstance(value, dict):
        out = {}
        for key in sorted(value):
            child = f"{pointer}/{key}"
            if _is_provenance(value[key]):
                manifest.append({"pointer": child, "value": value[key], "ref": _ref(value[key])})
                continue
            out[key] = offload(value[key], manifest, child)
        return out
    if isinstance(value, list):
        return [offload(item, manifest, f"{pointer}/{index}") for index, item in enumerate(value)]
    raise TypeError(f"unsupported JSON value at {pointer or '/'}: {type(value).__name__}")


def _flatten(row: dict[str, Any], prefix: str = "") -> dict[str, Any] | None:
    """Nested non-empty objects become dotted columns. None if a key would make the dotted name ambiguous."""
    out: dict[str, Any] = {}
    for key, value in row.items():
        if SEP in key or not key:
            return None
        if isinstance(value, dict) and value:
            inner = _flatten(value, prefix + key + SEP)
            if inner is None:
                return None
            out.update(inner)
        else:
            out[prefix + key] = value
    return out


def encode_rows(rows: list[Any]) -> Any:
    """A list of at least MIN_ROWS objects becomes a table. Returns the list unchanged when it cannot be exact."""
    if not (isinstance(rows, list) and len(rows) >= MIN_ROWS and all(isinstance(r, dict) for r in rows)):
        return rows
    flat = [_flatten(r) for r in rows]
    if any(f is None for f in flat) or any(v == ABSENT for f in flat for v in f.values()):
        return rows
    columns = sorted(set().union(*flat))
    constant = {}
    for column in columns:
        values = [f.get(column, _MISSING) for f in flat]
        if all(v is not _MISSING for v in values) and all(_canon(v) == _canon(values[0]) for v in values):
            constant[column] = values[0]
    varying = [c for c in columns if c not in constant]
    table = [[f.get(c, ABSENT) for c in varying] for f in flat]
    encoded = {"encoding": ROWS, "constant": constant, "columns": varying, "rows": table}
    if decode_rows(encoded) != rows:  # exactness check; never ship a table that does not restore the list
        return rows
    return encoded


def decode_rows(value: Any) -> Any:
    """Exact inverse of encode_rows for one level."""
    if not (isinstance(value, dict) and value.get("encoding") == ROWS):
        return value
    out = []
    for cells in value["rows"]:
        flat = dict(value["constant"])
        flat.update({c: v for c, v in zip(value["columns"], cells) if v != ABSENT})
        row: dict[str, Any] = {}
        for column in sorted(flat):
            *parents, leaf = column.split(SEP)
            node = row
            for part in parents:
                node = node.setdefault(part, {})
            node[leaf] = flat[column]
        out.append(row)
    return out


def _encode_tree(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _encode_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return encode_rows([_encode_tree(v) for v in value])
    return value


def decode_tree(value: Any) -> Any:
    if isinstance(value, dict):
        if value.get("encoding") == ROWS:
            return [decode_tree(r) for r in decode_rows(value)]
        return {k: decode_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [decode_tree(v) for v in value]
    return value


def compact(context: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (wire_context, manifest). The wire keeps every top-level lane key and adds a 'wire' header."""
    if not isinstance(context, dict):
        raise TypeError("context must be a JSON object")
    full_sha = hashlib.sha256((_canon(context) + "\n").encode()).hexdigest()
    removed: list[dict[str, str]] = []
    offloaded = offload(context, removed)
    wire = _encode_tree(offloaded)
    tables = True
    if decode_tree(wire) != offloaded:  # e.g. source data that itself looks like a table; send it unencoded
        wire, tables = offloaded, False
    wire["wire"] = {"contract": CONTRACT, "how_to_read": HOW_TO_READ, "full_context_sha256": full_sha,
                    "offloaded_provenance_count": len(removed), "tables": tables}
    manifest = {"contract": CONTRACT + "_MANIFEST", "full_context_sha256": full_sha, "offloaded": removed}
    return wire, manifest
