"""Offline staging envelope; neither publication nor a lock."""
from contextlib import contextmanager
from dataclasses import dataclass
import json
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

LIMIT = 16 * 1024 * 1024

def git(repo, *args, env=None, data=None):
    return subprocess.run(["git", "-C", str(repo), *args], input=data,
                          env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=True).stdout

def revision(repo, ref):
    return git(repo, "rev-parse", "--verify", ref).decode().strip()

def checked_paths(raw, allowed):
    paths = sorted(p.decode("utf-8", "strict") for p in raw.rstrip(b"\0").split(b"\0"))
    if not raw or any(p not in allowed for p in paths):
        raise ValueError("STAGED_PATH_NOT_ALLOWED_OR_EMPTY")
    return paths

@contextmanager
def sandbox(repo):
    with TemporaryDirectory(prefix="s1-index-") as directory:
        tmp = Path(directory)
        obj = tmp / "objects"
        obj.mkdir()
        original = Path(git(repo, "rev-parse", "--git-path", "objects").decode().strip())
        if not original.is_absolute():
            original = Path(repo) / original
        env = {**os.environ, "GIT_INDEX_FILE": str(tmp / "index"),
               "GIT_OBJECT_DIRECTORY": str(obj),
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(original.resolve())}
        yield env

def inspect(repo, base, payload, allowed):
    if not isinstance(payload, bytes) or not 0 < len(payload) <= LIMIT:
        raise ValueError("PAYLOAD_SIZE")
    if not isinstance(base, str) or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", base):
        raise ValueError("INVALID_BASE")
    with sandbox(repo) as env:
        git(repo, "read-tree", base, env=env)
        git(repo, "apply", "--cached", "--binary", "--whitespace=nowarn", "-", env=env, data=payload)
        raw = git(repo, "diff", "--cached", "--name-only", "-z", "--no-renames", base, "--", env=env)
        paths = checked_paths(raw, allowed)
        for row in git(repo, "diff", "--cached", "--raw", "-z", "--no-renames", base, "--", env=env).split(b"\0")[::2]:
            if row:
                old_mode, new_mode, *_ = row.split()
                if old_mode[1:] not in {b"000000", b"100644"} or new_mode != b"100644":
                    raise ValueError("NON_REGULAR_OR_REMOVED_PATH")
        tree = git(repo, "write-tree", env=env).decode().strip()
        return dict(contract="S1_STAGED_GIT_PATCH_v1", base_tree=base, expected_tree=tree,
                    paths=paths, payload_sha256=sha256(payload).hexdigest())

def capture(repo, allowed):
    base = revision(repo, "HEAD^{tree}")
    payload = git(repo, "diff", "--cached", "--binary", "--full-index", "--no-renames",
                  "--no-ext-diff", "--no-textconv", base, "--")
    return inspect(repo, base, payload, allowed), payload

def verify(repo, manifest, payload, allowed):
    if revision(repo, "HEAD^{tree}") != manifest["base_tree"]:
        raise ValueError("BASE_TREE_DRIFT")
    if not isinstance(payload, bytes) or len(payload) > LIMIT:
        raise ValueError("PAYLOAD_SIZE")
    if sha256(payload).hexdigest() != manifest["payload_sha256"]:
        raise ValueError("PAYLOAD_HASH_MISMATCH")
    actual = inspect(repo, manifest["base_tree"], payload, allowed)
    if actual != manifest:
        raise ValueError("MANIFEST_MISMATCH")
    return actual


# Source path selection from the existing publishers.
CONFIG = {
    "daily-machine-throughput.yml": ("18aa26966cccc1cc9a9eb0d61692811d1d11909e",
      "Commit receipt with verified readback",
      ["03_WEEKLY_OPERATIONS/automation_receipts/machine_throughput", "LATEST_MACHINE_THROUGHPUT.json"]),
    "native-handlekompas.yml": ("e17fce4c29e5742c45b25b012b5034a04a12a8e7",
      "Commit with remote readback proof", ["04_MARKET_LEARNING/handlekompas"]),
}

@dataclass(frozen=True)
class RehearsalEvidence:
    held: bool
    base_tree: str

def exact_stage(repo, file):
    _original_digest, step, expected = CONFIG[file.name]
    data = file.read_bytes()
    snippet = data.decode().split("- name: " + step + "\n", 1)[1]
    command = snippet.split("          git add ", 1)[1].split("\n          if git diff", 1)[0]
    paths = [p for p in command.split() if p != chr(92)]
    if paths != expected:
        raise ValueError("PUBLISHER_STAGE_SCOPE_CHANGED")
    git(repo, "add", "--", *paths)

def demo_held_publisher(repo, file, allowed, checked, archive):
    if checked.held is not True:
        raise ValueError("REHEARSAL_EXPECTED_HELD")
    exact_stage(repo, file)
    manifest, patch = capture(repo, allowed)
    if manifest["base_tree"] != checked.base_tree:
        raise ValueError("REHEARSAL_BASE_CHANGED")
    # Local fixture only, not a durable or authenticated storage service.
    archive.mkdir()
    (archive / "manifest.json").write_text(json.dumps(manifest, sort_keys=True))
    (archive / "payload.diff").write_bytes(patch)
    verify(repo, json.loads((archive / "manifest.json").read_text()),
           (archive / "payload.diff").read_bytes(), allowed)
    return {"publication_state":"DEFERRED", "push_permitted":False,
            "follow_on_permitted":False, "payload_sha256":sha256(patch).hexdigest(),
            "release_authorized":False}
