#!/usr/bin/env python3
"""PROJECT ORACLE #722, requirement R4: read-only inputs for make_authenticated_custody, injected explicitly.

  LocalMainSnapshot  PinnedSnapshot over the job's own full-history checkout of
                     main. It pins one commit at construction: the checkout's
                     HEAD must equal the tracking ref of main AND the run's event
                     SHA (a queued run whose checkout moved past its event is
                     refused, never relabelled). It reads exact blobs of that
                     commit, never the working tree: only the ORACLE evidence and
                     raw-leg paths custody derives from a target key, regular
                     blobs only (no symlink or submodule entry), size checked
                     before the blob is read, the blob id recomputed from the
                     bytes; replacement refs and inherited GIT_* overrides are
                     ignored. Ancestry is answered from the pinned commit.
  CustodyReadApi     ReadOnlyApi: GET only on custody's fixed endpoints, the
                     receipt index listing only for the receipt issue and at most
                     max_comment_pages pages, the same host, headers, timeout and
                     response cap as the existing consumer transport, no
                     credential, no redirect followed, no retry, strict JSON, and
                     a hard per-instance read budget (1..60). A read past the
                     budget is ORACLE_CUSTODY_API_BUDGET_EXHAUSTED, without a read.
                     Within one instance (one invocation) a run or attempt-jobs
                     readback that is finished and successful is kept, as raw
                     bytes up to MAX_COMPLETED_METADATA_BYTES, and served again as
                     a fresh parse without a read: the invocation verifies every
                     target against the state of that first readback, and a
                     rerun started after it is seen by the next invocation.
                     Receipt listings and comment bodies are always read again.
  CountedCustody    the authenticated_custody callable with an explicit tally:
                     verified, no receipt yet, deferred (budget), errors by code,
                     reads. A runner prints summary(); nothing is truncated or
                     reported as an empty success.
  consumer_custody   builds the three for one consumer invocation. A snapshot
                     refusal becomes the same typed reason for every target, with
                     no API read.

Not proven here: that the local clone is the remote main (the tracking ref is
what the checkout fetched), or which run posted a comment (Option A residual).
Adapted from candidates CP041 (#2479/7540126578) and CP042 (#2479/7540203378).
Reachable only by explicit injection, e.g. strategic_compass_outcomes.main(
authenticated_custody=...); no flag or variable selects it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.oracle import custody_receipt_v1 as custody  # noqa: E402

# The REST base of the existing consumer transport (strategic_compass_outcomes._receipt_api): GET only, no credential.
_API_ROOT = "https://api.github.com/repos/"
USER_AGENT = "CN-original-outcome-writer"
TIMEOUT_SECONDS = 8
RESPONSE_LIMIT = 4_000_000
MAX_READS = 60
# One invocation; bound retained raw bytes independently of the read budget.
MAX_COMPLETED_METADATA_BYTES = 4_000_000
VCS_TIMEOUT_SECONDS = 5
TRACKING_REF = "refs/remotes/origin/main"
BUDGET_EXHAUSTED = "ORACLE_CUSTODY_API_BUDGET_EXHAUSTED"


def _require(ok: Any, code: str) -> None:
    custody._require(ok, code)


# ------------------------------------------------------------------------------------------------- snapshot
@dataclass(frozen=True)
class SnapshotObject:
    path: str
    commit_sha: str
    raw: bytes
    git_blob_sha: str


def _object_limit(path: Any) -> int:
    """Only custody's own derived paths: evidence/<key>.json or raw/<key>/<leg>.json for a leg of that key."""
    bad = "ORACLE_CUSTODY_SNAPSHOT_PATH_INVALID"
    _require(isinstance(path, str), bad)
    folder, _, name = path.rpartition("/")
    stem = name[:-len(".json")] if name.endswith(".json") else ""
    _require(stem, bad)
    try:
        if folder == custody.EVIDENCE_ROOT and path == custody.evidence_path(stem):
            return custody.EVIDENCE_LIMIT
        parent, _, key = folder.rpartition("/")
        if parent == custody.RAW_ROOT and path == custody.raw_path(key, stem):
            return custody.RAW_LIMIT
    except custody.CustodyError:
        pass
    raise custody.CustodyError(bad)


def _vcs_env() -> dict[str, str]:
    # A step-level GIT_DIR, GIT_OBJECT_DIRECTORY, ... must not redirect the object store this reads.
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


class LocalMainSnapshot:
    """custody.PinnedSnapshot over a local checkout, pinned to one commit at construction."""

    def __init__(self, root: Path | str, event_sha: str, *,
                 expected: custody.ExpectedCustody = custody.COMPASS_OUTCOMES_RECEIPTS):
        _require(isinstance(expected, custody.ExpectedCustody), "ORACLE_CUSTODY_EXPECTED_INVALID")
        _require(custody._hex(event_sha, 40), "ORACLE_CUSTODY_ARGUMENT_INVALID")
        self.repository = expected.repository
        self._root = Path(root).resolve()
        top = self._out("rev-parse", "--show-toplevel").rstrip(b"\n")
        _require(top and Path(os.fsdecode(top)).resolve() == self._root, "ORACLE_CUSTODY_SNAPSHOT_INVALID")
        head = self._commit("HEAD")
        main = self._commit(TRACKING_REF)
        _require(head == main, "ORACLE_CUSTODY_SNAPSHOT_NOT_MAIN")
        _require(head == event_sha, "ORACLE_CUSTODY_SNAPSHOT_EVENT_DRIFT")
        self.commit_sha = head

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        # The argv stays a literal list inside the call: the S1 isolation derivation must see that the command is git.
        try:
            return subprocess.run(["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(self._root), *args],
                                  capture_output=True, timeout=VCS_TIMEOUT_SECONDS, check=False, env=_vcs_env())
        except (OSError, subprocess.SubprocessError):
            raise custody.CustodyError("ORACLE_CUSTODY_SNAPSHOT_READ_FAILED") from None

    def _out(self, *args: str) -> bytes:
        proc = self._run(*args)
        _require(proc.returncode == 0, "ORACLE_CUSTODY_SNAPSHOT_READ_FAILED")
        return proc.stdout

    def _commit(self, ref: str) -> str:
        sha = self._out("rev-parse", "--verify", "--quiet", ref + "^{commit}").decode("ascii", "replace").strip()
        _require(custody._hex(sha, 40), "ORACLE_CUSTODY_SNAPSHOT_INVALID")
        return sha

    def read_object(self, path: str) -> SnapshotObject:
        limit = _object_limit(path)
        bad = "ORACLE_CUSTODY_SNAPSHOT_INVALID"
        row = self._out("ls-tree", "-z", "--full-tree", self.commit_sha, "--", path)
        _require(row.endswith(b"\0") and row.count(b"\0") == 1, bad)        # exactly one entry, or missing
        meta, tab, name = row[:-1].partition(b"\t")
        fields = meta.split(b" ")
        _require(tab == b"\t" and name == path.encode() and len(fields) == 3, bad)
        mode, kind, oid = fields
        _require(mode in (b"100644", b"100755") and kind == b"blob", bad)    # no symlink, submodule or tree
        oid = oid.decode("ascii", "replace")
        _require(custody._hex(oid, 40), bad)
        size = self._out("cat-file", "-s", oid).strip()
        _require(size.isdigit() and 0 < int(size) <= limit, bad)             # before the blob is read
        raw = self._out("cat-file", "blob", oid)
        _require(len(raw) == int(size) and custody.git_blob_sha1(raw) == oid, bad)
        return SnapshotObject(path=path, commit_sha=self.commit_sha, raw=raw, git_blob_sha=oid)

    def is_ancestor(self, candidate_sha: str) -> bool:
        _require(custody._hex(candidate_sha, 40), "ORACLE_CUSTODY_ARGUMENT_INVALID")
        proc = self._run("merge-base", "--is-ancestor", candidate_sha, self.commit_sha)
        _require(proc.returncode in (0, 1), "ORACLE_CUSTODY_SNAPSHOT_READ_FAILED")
        return proc.returncode == 0


# --------------------------------------------------------------------------------------------- read-only API
class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect surfaces as an HTTP error (then ORACLE_CUSTODY_API_UNAVAILABLE), never a second request."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class CustodyReadApi:
    """custody.ReadOnlyApi with a hard read budget for one invocation."""

    def __init__(self, *, max_reads: int, expected: custody.ExpectedCustody = custody.COMPASS_OUTCOMES_RECEIPTS,
                 opener: Any = None):
        _require(isinstance(expected, custody.ExpectedCustody), "ORACLE_CUSTODY_EXPECTED_INVALID")
        _require(type(max_reads) is int and 1 <= max_reads <= MAX_READS, "ORACLE_CUSTODY_ARGUMENT_INVALID")
        _require(opener is None or callable(getattr(opener, "open", None)), "ORACLE_CUSTODY_ARGUMENT_INVALID")
        self._root = _API_ROOT + expected.repository + "/"
        self._listing = re.compile(r"issues/%d/comments\?per_page=100&page=([1-9][0-9]?)" % expected.receipt_issue)
        self._max_pages = expected.max_comment_pages
        self._opener = opener if opener is not None else urllib.request.build_opener(_RefuseRedirects())
        self.max_reads = max_reads
        self.reads = 0
        self.refused_over_budget = 0
        self.failures = 0
        self._completed_metadata: dict[str, bytes] = {}
        self._completed_metadata_bytes = 0

    def url(self, path: str) -> str:
        return self._root + path

    @staticmethod
    def _is_completed_metadata(path: str, value: Any) -> bool:
        # Receipt listings and exact comment bodies are always fresh. Only
        # transport metadata shared by targets in this invocation is eligible.
        if not isinstance(value, dict):
            return False
        if custody._API_PATHS[2].fullmatch(path):
            return value.get("status") == "completed" and value.get("conclusion") == "success"
        if custody._API_PATHS[3].fullmatch(path):
            jobs = value.get("jobs")
            return bool(isinstance(jobs, list) and jobs and all(
                isinstance(job, dict) and job.get("status") == "completed"
                and isinstance(job.get("conclusion"), str) for job in jobs))
        return False

    def get_json(self, path: str) -> Any:
        bad = "ORACLE_CUSTODY_API_PATH_INVALID"
        _require(isinstance(path, str) and any(p.fullmatch(path) for p in custody._API_PATHS), bad)
        if custody._API_PATHS[0].fullmatch(path):
            page = self._listing.fullmatch(path)
            _require(page is not None and int(page[1]) <= self._max_pages, bad)
        invalid = "ORACLE_CUSTODY_API_RESPONSE_INVALID"
        cached = self._completed_metadata.get(path)
        if cached is not None:
            # Fresh parsed copy; no target can mutate another target's evidence.
            return custody._strict_json(cached, invalid, invalid)
        if self.reads >= self.max_reads:
            self.refused_over_budget += 1
            raise custody.CustodyError(BUDGET_EXHAUSTED)
        url = self.url(path)
        request = urllib.request.Request(url, method="GET", headers={"Accept": "application/vnd.github+json",
                                                                      "User-Agent": USER_AGENT})
        self.reads += 1
        try:
            with self._opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                _require(getattr(response, "status", None) == 200 and response.geturl() == url, invalid)
                raw = response.read(RESPONSE_LIMIT + 1)
            _require(isinstance(raw, bytes) and 0 < len(raw) <= RESPONSE_LIMIT, invalid)
            value = custody._strict_json(raw, invalid, invalid)
            if (self._is_completed_metadata(path, value)
                    and self._completed_metadata_bytes + len(raw) <= MAX_COMPLETED_METADATA_BYTES):
                self._completed_metadata[path] = raw
                self._completed_metadata_bytes += len(raw)
            return value
        except custody.CustodyError:
            self.failures += 1
            raise
        except Exception:
            self.failures += 1
            raise custody.CustodyError("ORACLE_CUSTODY_API_UNAVAILABLE") from None


# ------------------------------------------------------------------------------------------- counted custody
class CountedCustody:
    """The authenticated_custody callable for read_verified_oracle_settlement, tallying every target call."""

    def __init__(self, inner: Callable[..., Any], *, api: CustodyReadApi | None = None):
        _require(callable(inner), "ORACLE_CUSTODY_ARGUMENT_INVALID")
        self._inner = inner
        self.api = api
        self.custody_verified = 0
        self.no_receipt = 0
        self.deferred = 0
        self.errors: dict[str, int] = {}

    def __call__(self, repo: Path, binding: Mapping[str, Any], *, as_of):
        try:
            pins = self._inner(repo, binding, as_of=as_of)
        except custody.CustodyError as exc:
            if exc.code == BUDGET_EXHAUSTED:
                self.deferred += 1
            else:
                self.errors[exc.code] = self.errors.get(exc.code, 0) + 1
            raise
        if pins is None:
            self.no_receipt += 1
        else:
            self.custody_verified += 1
        return pins

    def counts(self) -> dict:
        api = self.api
        return {"custody_verified": self.custody_verified, "no_receipt": self.no_receipt, "deferred": self.deferred,
                "errors": dict(sorted(self.errors.items())), "reads": api.reads if api else 0,
                "max_reads": api.max_reads if api else 0,
                "refused_over_budget": api.refused_over_budget if api else 0}

    def summary(self) -> str:
        return "ORACLE_CUSTODY_COUNTS " + json.dumps(self.counts(), sort_keys=True, separators=(",", ":"))


_WINDOW_CURSOR = "ORACLE_CUSTODY_WINDOW_CURSOR_v1"


def read_custody_window(repo: Path, bindings: Sequence[Mapping[str, Any]], *, as_of,
                        reader: CountedCustody, cursor: Mapping[str, str] | None = None,
                        verified_prior: Callable[..., Mapping[str, Any] | None] | None = None) -> dict:
    """Offline opt-in traversal of a fixed, already admitted cohort; the verifier stays unchanged.

    Cursor records work attempted, not authority or completed settlement. The caller must supply
    an independent, verified prior advancing window on resume; a cursor alone cannot prove coverage.
    No disk state, workflow connection, or cached proof
    across invocations. After a sweep, a new pass may recheck still-pending/rejected targets.
    """
    bad = "ORACLE_CUSTODY_ARGUMENT_INVALID"
    _require(isinstance(reader, CountedCustody) and isinstance(reader.api, CustodyReadApi)
             and reader.api.reads == 0 and reader.api.refused_over_budget == 0, bad)
    _require(isinstance(bindings, (list, tuple)) and len(bindings) <= 256, bad)
    by_key = {}
    for binding in bindings:
        _require(isinstance(binding, Mapping), bad)
        key = binding.get("target_key")
        _require(isinstance(key, str) and custody._TARGET_KEY.fullmatch(key) and key not in by_key, bad)
        try:
            by_key[key] = json.loads(custody._canonical(dict(binding)))
        except (TypeError, ValueError, OverflowError):
            raise custody.CustodyError(bad) from None
    keys = sorted(by_key)
    digest = hashlib.sha256(custody._canonical([by_key[key] for key in keys]).encode("ascii")).hexdigest()
    after = None
    if cursor is not None:
        _require(isinstance(cursor, Mapping)
                 and set(cursor) == {"contract", "queue_sha256", "after_target_key"}
                 and cursor["contract"] == _WINDOW_CURSOR and cursor["queue_sha256"] == digest
                 and isinstance(cursor["after_target_key"], str) and cursor["after_target_key"] in by_key
                 and cursor["after_target_key"] != keys[-1], "ORACLE_CUSTODY_BINDING_MISMATCH")
        after = cursor["after_target_key"]
        # Obtain the last verified advancing boundary independently of the supplied position.
        # No production provider exists in this offline candidate. Absence or doubt stops resume.
        unverified = "ORACLE_CUSTODY_ADMISSION_UNVERIFIED"
        _require(callable(verified_prior), unverified)
        try:
            prior = verified_prior(repo, queue_sha256=digest, as_of=as_of)
        except Exception:
            raise custody.CustodyError(unverified) from None
        _require(isinstance(prior, Mapping) and prior.get("state") == "CONTINUE"
                 and prior.get("queue_sha256") == digest and prior.get("pass_complete") is False
                 and prior.get("cursor") == {"contract": _WINDOW_CURSOR, "queue_sha256": digest,
                                             "after_target_key": after}
                 and prior.get("budget_deferred_target") == keys[keys.index(after) + 1], unverified)

    attempts, deferred = [], None
    for key in keys[0 if after is None else keys.index(after) + 1:]:
        try:
            proof = reader(repo, by_key[key], as_of=as_of)
        except custody.CustodyError as exc:
            if exc.code == BUDGET_EXHAUSTED:
                deferred = key   # next invocation retries this exact key, not the following one
                break
            status = exc.code
        else:
            status = "NO_RECEIPT" if proof is None else "VERIFIED"
        attempts.append((key, status))
        after = key

    next_cursor = None if deferred is None or after is None else {
        "contract": _WINDOW_CURSOR, "queue_sha256": digest, "after_target_key": after,
    }
    return {
        "state": ("PASS_INSPECTED" if deferred is None else
                  "CONTINUE" if attempts else "BLOCKED_BUDGET_NO_PROGRESS"),
        "pass_complete": deferred is None,
        "queue_sha256": digest,
        "cursor": next_cursor,
        "attempts": attempts,
        "budget_deferred_target": deferred,
    }


def _refusing(code: str) -> Callable[..., Any]:
    def refused(repo, binding, *, as_of):
        raise custody.CustodyError(code)
    return refused


def consumer_custody(repo_root: Path | str, *, event_sha: str, max_reads: int, opener: Any = None,
                     expected: custody.ExpectedCustody = custody.COMPASS_OUTCOMES_RECEIPTS) -> CountedCustody:
    """make_authenticated_custody(CustodyReadApi, LocalMainSnapshot, expected), counted. A snapshot
    refusal is that typed code for every target, with no API read."""
    try:
        snapshot = LocalMainSnapshot(repo_root, event_sha, expected=expected)
    except custody.CustodyError as exc:
        return CountedCustody(_refusing(exc.code))
    api = CustodyReadApi(max_reads=max_reads, expected=expected, opener=opener)
    return CountedCustody(custody.make_authenticated_custody(api, snapshot, expected), api=api)
