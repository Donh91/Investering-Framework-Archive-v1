"""WEEKLY_WIRE_COMPACT_v1: the compact, lossless form of the weekly calibration context that is sent to the model.

Owner decision 2026-12-15: the weekly calibration runs on GPT-6.2 Sol High under a USD 15 monthly lane and the
unchanged USD 3 single-request cap. This module makes the request smaller without changing any analytical value:

1. Provenance offload, by explicit field name only. A value is moved to the manifest only when its key is in
   PROVENANCE_KEYS (file/receipt pointers and file/receipt digests) AND the value has the shape of a digest or a
   file path (or is a list of such strings). Nothing is moved because a value merely looks like a path or a hash:
   an analytical field such as "instrument": "BTC/USD/1h", or a hash stored under an asset key, stays on the wire.
   The receipt binds the FULL context hash; the manifest lists every moved value with its JSON pointer.
2. Numbers, strings, booleans and null are never changed. Floats keep their exact repr (1.0000001 stays 1.0000001).
3. Table encoding (lossless). A list of at least MIN_ROWS objects is written as a table, so field names appear once:
   {"__wire_table__": "COLUMNS_v1", "constant": {...}, "columns": [...], "rows": [[...], ...]}. Nested objects become
   dotted columns. A list is left as is when a key is empty or contains ".", or a value equals the absent marker.
   Tables are decoded only when the marker AND the exact typed shape match. If any source object already contains
   the marker key, no tables are written at all and the header says so (the reader then decodes nothing). The full
   wire is checked to decode back to the offloaded context before it is used (otherwise the plain offloaded form is
   sent).

Top-level lane keys that carry analysis are kept, so evidence keys in the model's answer still name supplied lanes.
Pure stdlib, no I/O.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

CONTRACT = "WEEKLY_WIRE_COMPACT_v1"
TABLE = "COLUMNS_v1"
MARKER = "__wire_table__"
SEP = "."
ABSENT = "__absent__"
MIN_ROWS = 4
TABLE_KEYS = {MARKER, "constant", "columns", "rows"}
HEADER = "__wire_header__"

# Explicitly approved provenance fields: pointers to files/receipts and digests of files/receipts/requests.
# Identity fingerprints that analysis may group on (methodology/semantic fingerprints, membership/row signatures)
# and generic keys such as "path" are deliberately NOT listed and always stay on the wire.
PROVENANCE_KEYS = frozenset({
    "source_path", "forecast_path", "evidence_path", "source_capture_paths", "receipt_path",
    "official_forecast_path", "official_outcome_path", "shadow_forecast_path", "shadow_outcome_path",
    "anchor_path", "enriched_hourly_path", "sequence_facts_path", "cn_source_manifest_path",
    "outcome_sha256", "source_raw_sha256", "source_sha256", "evidence_sha256", "forecast_sha256",
    "output_sha256", "receipt_sha256", "official_outcome_sha256", "shadow_outcome_sha256", "baseline_sha256",
    "anchor_sha256", "content_sha256", "registry_sha256", "freeze_sha256", "package_sha256",
    "source_rows_sha256", "cn_expected_package_sha256", "declared_output_hash", "context_hash", "output_hash",
    "prompt_hash", "request_hash", "blob_sha", "commit",
})
DIGEST = re.compile(r"\A[0-9a-f]{40,128}\Z")
FILE_PATH = re.compile(r"\A/?[\w.\-]+(?:/[\w.\-]+)+\Z")
_OFFLOAD_NOTE = ("File/receipt paths and digests under these keys were moved to a manifest and are bound by the "
                 "receipt's full context hash: " + ", ".join(sorted(PROVENANCE_KEYS)) + ".")
HOW_TO_READ = (
    "Compact wire form of the frozen weekly context; every analytical value is unchanged. An object with "
    "'__wire_table__': 'COLUMNS_v1' is a table: each item of 'rows' is one original list element, its values aligned "
    "with 'columns'; 'constant' holds columns that have the same value in every row. A dotted column a.b is field b "
    "inside object a. The string '__absent__' means the field is not present in that row. " + _OFFLOAD_NOTE
)
HOW_TO_READ_NO_TABLES = (
    "Wire form of the frozen weekly context; every analytical value is unchanged and no table encoding is used, so "
    "every object is exactly as in the source. " + _OFFLOAD_NOTE
)
_MISSING = object()


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _is_provenance_value(value: Any) -> bool:
    def one(v: Any) -> bool:
        return isinstance(v, str) and bool(DIGEST.match(v) or FILE_PATH.match(v))
    if isinstance(value, list):
        return bool(value) and all(one(v) for v in value)
    return one(value)


def offload(value: Any, manifest: list[dict[str, Any]], pointer: str = "") -> Any:
    """Move approved provenance fields to the manifest. Every other value is returned unchanged."""
    if isinstance(value, dict):
        out = {}
        for key in sorted(value):
            escaped = key.replace("~", "~0").replace("/", "~1")
            child = f"{pointer}/{escaped}"
            if key in PROVENANCE_KEYS and _is_provenance_value(value[key]):
                manifest.append({"pointer": child, "value": value[key]})
                continue
            out[key] = offload(value[key], manifest, child)
        return out
    if isinstance(value, list):
        return [offload(item, manifest, f"{pointer}/{index}") for index, item in enumerate(value)]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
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


def _is_table(value: Any) -> bool:
    """True only for the exact typed shape encode_rows writes."""
    if not (isinstance(value, dict) and set(value) == TABLE_KEYS and value[MARKER] == TABLE):
        return False
    columns, rows, constant = value["columns"], value["rows"], value["constant"]
    return (isinstance(constant, dict) and isinstance(columns, list) and all(isinstance(c, str) and c for c in columns)
            and len(set(columns)) == len(columns) and not set(columns) & set(constant)
            and isinstance(rows, list) and all(isinstance(r, list) and len(r) == len(columns) for r in rows))


def encode_rows(rows: Any) -> Any:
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
    encoded = {MARKER: TABLE, "constant": constant, "columns": varying,
               "rows": [[f.get(c, ABSENT) for c in varying] for f in flat]}
    if _canon(decode_rows(encoded)) != _canon(rows):  # never ship a table that does not restore the list exactly
        return rows
    return encoded


def decode_rows(value: Any) -> Any:
    """Exact inverse of encode_rows for one level; anything that is not an exact table is returned unchanged."""
    if not _is_table(value):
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
                if not isinstance(node, dict):
                    return value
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
    if _is_table(value):
        return [decode_tree(r) for r in decode_rows(value)]
    if isinstance(value, dict):
        return {k: decode_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [decode_tree(v) for v in value]
    return value


def _has_marker(value: Any) -> bool:
    if isinstance(value, dict):
        return MARKER in value or any(_has_marker(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_marker(v) for v in value)
    return False


def compact(context: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (wire_context, manifest). The wire adds a '__wire_header__' entry; analytical values are unchanged."""
    if not isinstance(context, dict):
        raise TypeError("context must be a JSON object")
    if HEADER in context:
        raise ValueError("WIRE_HEADER_COLLISION")
    full_sha = hashlib.sha256((_canon(context) + "\n").encode()).hexdigest()
    removed: list[dict[str, Any]] = []
    offloaded = offload(context, removed)
    tables = not _has_marker(offloaded)
    wire = _encode_tree(offloaded) if tables else offloaded
    if tables:
        try:
            # Canonical JSON comparison, so 1, 1.0 and true are never confused.
            exact = _canon(decode_tree(wire)) == _canon(offloaded)
        except (KeyError, TypeError, ValueError, AttributeError):
            exact = False
        if not exact:
            wire, tables = offloaded, False
    wire = dict(wire)
    wire[HEADER] = {"contract": CONTRACT, "how_to_read": HOW_TO_READ if tables else HOW_TO_READ_NO_TABLES, "full_context_sha256": full_sha,
                    "offloaded_provenance_count": len(removed), "tables": tables}
    manifest = {"contract": CONTRACT + "_MANIFEST", "full_context_sha256": full_sha, "offloaded": removed}
    return wire, manifest
