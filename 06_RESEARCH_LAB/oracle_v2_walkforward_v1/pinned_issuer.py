"""Load only an explicitly pinned historical research dependency graph.

No checkout, network, or import from the live production package. All source
bytes are verified before any of the archived modules execute.
"""
from __future__ import annotations

import builtins
import hashlib
import os
import re
import subprocess
import sys
import types
import uuid
from pathlib import Path


class BindingError(RuntimeError):
    pass


def git_blob(raw):
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def read_sources(root, commit, pins):
    if not isinstance(commit, str) or re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        raise BindingError("historical commit must be an exact SHA")
    env = dict(os.environ)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    env.update(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")

    def git(*args):
        try:
            return subprocess.run(
                ["git", "--no-replace-objects", "-C", str(Path(root).resolve()), *args],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=15, env=env,
            ).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            raise BindingError("historical Git object unavailable") from exc
    if git("cat-file", "-t", commit).strip() != b"commit":
        raise BindingError("historical object is not a commit")
    sources = {}
    for name, expected in pins.items():
        if (re.fullmatch(r"scripts\.cycle_navigator\.[a-z_][a-z_0-9]*", name) is None
                or re.fullmatch(r"[0-9a-f]{40}", expected) is None):
            raise BindingError("invalid historical module pin")
        path = name.replace(".", "/") + ".py"
        raw = git("cat-file", "blob", f"{commit}:{path}")
        actual = git_blob(raw)
        if actual != expected:
            raise BindingError(f"historical blob mismatch: {path}: {actual} != {expected}")
        sources[name] = raw
    return sources


def load_modules(root, commit, pins):
    sources = read_sources(root, commit, pins)
    prefix = "_oracle_historical_" + uuid.uuid4().hex + "_"
    modules = {}
    private_names = []
    standard_import = builtins.__import__

    def isolated_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level != 0:
            raise BindingError("relative import is not admitted for historical source")
        if name == "scripts" or name.startswith("scripts."):
            if name not in sources or not fromlist:
                raise BindingError(f"unbound historical dependency: {name}")
            return load(name)
        return standard_import(name, globals, locals, fromlist, level)

    def load(name):
        if name in modules:
            return modules[name]
        key = prefix + name.rsplit(".", 1)[-1]
        module = types.ModuleType(key)
        module.__file__ = f"git:{commit}:{name.replace('.', '/')}.py"
        module.__dict__["__builtins__"] = {**vars(builtins), "__import__": isolated_import}
        modules[name] = module
        sys.modules[key] = module  # dataclass/type lookup; never the production module key
        private_names.append(key)
        exec(compile(sources[name], module.__file__, "exec"), module.__dict__)
        return module

    try:
        for name in sources:
            load(name)
    except BaseException:
        for key in private_names:
            sys.modules.pop(key, None)
        raise
    return modules, sources
