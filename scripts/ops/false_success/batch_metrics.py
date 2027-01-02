"""Offline candidate replacement for the existing receipt's durable metrics.

Imports the owner's predicates. No publication or scheduling. Reads two Git
trees, retaining only touched names, and streams one blob at a time. Never
interprets a failed Git process as an empty result or missing file.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
from typing import BinaryIO

from scripts.health.build_daily_machine_throughput import (
    EVIDENCE_PREFIXES,
    _is_evidence,
    scalar_leaf_count,
)


def _records(pipe: BinaryIO):
    tail = b""
    while chunk := pipe.read(65536):
        *records, tail = (tail + chunk).split(b"\0")
        yield from records
    if tail:
        raise ValueError("Incomplete tree record")


def _tree(root: Path, sha: str, paths: set[str]) -> dict[str, tuple[bytes, bytes]]:
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("Immutable commit required")
    found = {}
    with subprocess.Popen(["git", "ls-tree", "-r", "-t", "-z", sha, "--", *EVIDENCE_PREFIXES],
                          cwd=root, stdout=subprocess.PIPE) as proc:
        for record in _records(proc.stdout):
            meta, name = record.split(b"\t", 1)
            path = name.decode("utf-8", errors="surrogateescape")
            if path in paths:
                _, kind, oid = meta.split()
                found[path] = kind, oid
        if proc.wait():
            raise RuntimeError("Unable to read complete Git tree")
    return found


def _read_blob(pipe: BinaryIO, oid: bytes) -> bytes:
    header = pipe.readline(128)
    actual, kind, size = header.split()
    if not (header.endswith(b"\n") and actual == oid and kind == b"blob" and size.isdigit()):
        raise ValueError("Git object identity or type mismatch")
    # Same 25 MiB hard block as STORAGE_HEALTH_POLICY_FREE_v1. Fail, never truncate.
    count = int(size)
    if count > 25 * 1024 * 1024:
        raise ValueError("Unexpected oversize evidence blob")
    body = pipe.read(count)
    if len(body) != count or pipe.read(1) != b"\n":
        raise ValueError("Incomplete Git response")
    # Check Git's object framing as well as the receipt's SHA-256 below.
    digest = hashlib.sha1(b"blob " + size + b"\0", usedforsecurity=False)
    digest.update(body)
    if digest.hexdigest().encode() != oid:
        raise ValueError("Git blob content mismatch")
    return body


def durable_metrics(root: Path, start_sha: str, end_sha: str, touched: set[str]) -> dict[str, int]:
    paths = {p for p in touched if _is_evidence(p)}
    before = _tree(root, start_sha, paths)
    after = _tree(root, end_sha, paths)
    modified = len(before.keys() & after.keys())
    total_bytes = scalars = 0
    hashes = set()
    with subprocess.Popen(["git", "cat-file", "--batch"], cwd=root,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        for path, (kind, oid) in after.items():
            if kind != b"blob":
                raise ValueError("Evidence path must be a Git blob")
            proc.stdin.write(oid + b"\n")
            proc.stdin.flush()
            body = _read_blob(proc.stdout, oid)
            total_bytes += len(body)
            hashes.add(hashlib.sha256(body).digest())
            if path.endswith(".json"):
                try:
                    scalars += scalar_leaf_count(json.loads(body))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    pass  # Owner counts invalid JSON bytes but no scalar leaves.
        proc.stdin.close()
        if proc.stdout.read(1) or proc.wait():
            raise RuntimeError("Unexpected response or failed Git batch")
    return {
        "touched_evidence_paths": len(after),
        "created_evidence_paths": len(after) - modified,
        "modified_evidence_paths": modified,
        "unique_end_state_content_hashes": len(hashes),
        "durable_end_state_bytes": total_bytes,
        "normalized_json_scalar_values": scalars,
    }


def new_json_paths(root: Path, start_sha: str, end_sha: str, touched: set[str], prefixes):
    """Same start/end membership test as the learning counters, only for eligible names."""
    prefixes = tuple(prefixes)
    if not all(prefix.startswith(EVIDENCE_PREFIXES) for prefix in prefixes):
        raise ValueError("Prefix outside indexed trees")
    paths = {p for p in touched if p.endswith(".json") and p.startswith(prefixes)}
    return _tree(root, end_sha, paths).keys() - _tree(root, start_sha, paths).keys()
