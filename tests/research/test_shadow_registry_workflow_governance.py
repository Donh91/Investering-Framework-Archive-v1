import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WEEKLY = ROOT / ".github/workflows/shadow-registry-weekly.yml"
GATE = ROOT / ".github/workflows/shadow-registry-gate.yml"


def test_weekly_uses_reviewed_pr_not_direct_main():
    text = WEEKLY.read_text()
    assert "pull-requests: write" in text
    assert "actions: write" in text
    assert "gh pr create" in text
    assert "git push --set-upstream origin \"$BRANCH\"" in text
    assert "git push origin HEAD:main" not in text
    assert "git push origin main" not in text


def test_branch_sync_configures_git_identity_before_merge():
    text = WEEKLY.read_text()
    block = text.split("- name: Select deterministic reviewed-PR branch", 1)[1].split(
        "- name: Validate registry contract", 1
    )[0]
    name = "git config user.name 'framework-data-bot'"
    email = "git config user.email 'framework-data-bot@users.noreply.github.com'"
    merge = "git merge --no-edit origin/main"
    assert name in block
    assert email in block
    assert merge in block
    assert block.index(name) < block.index(merge)
    assert block.index(email) < block.index(merge)


def test_native_branch_gates_are_dispatched_and_bound_to_exact_head():
    text = WEEKLY.read_text()
    for workflow in (
        "shadow-registry-gate.yml",
        "data-architecture-gate.yml",
        "storage-health-gate.yml",
    ):
        assert workflow in text
    assert 'gh workflow run "$wf"' in text
    assert '--ref "$BRANCH"' in text
    assert 'expected_sha="$(git rev-parse HEAD)"' in text
    assert 'actual_sha="$(printf' in text
    assert 'actual_sha" != "$expected_sha' in text
    assert 'gh run watch "$run_id"' in text
    assert "--exit-status" in text
    assert "SHADOW_REGISTRY_NATIVE_BRANCH_GATES_PASS" in text


def test_existing_open_pr_still_runs_native_gates():
    text = WEEKLY.read_text()
    marker = 'SHADOW_REGISTRY_REVIEW_PR_EXISTS number=$pr_number branch=$BRANCH'
    assert marker in text
    tail = text.split(marker, 1)[1]
    assert "gh workflow run" in tail


def test_shadow_registry_gate_runs_workflow_governance_regression():
    text = GATE.read_text()
    assert "test_shadow_registry_workflow_governance.py" in text


def _run_gate_proof(tmp_path, scenario):
    """Run the actual weekly Bash step against local git/gh doubles, without network."""
    import os
    import shutil
    import subprocess
    import sys
    import textwrap

    assert shutil.which("jq"), "the workflow runner must supply jq"
    tail = WEEKLY.read_text().split(
        "- name: Commit branch evidence, open reviewed PR, and require branch gates", 1
    )[1]
    command = textwrap.dedent(tail.split("run: |\n", 1)[1])
    head = "a" * 40
    state = tmp_path / "state.json"
    bindir = tmp_path / "bin"
    bindir.mkdir()
    git = bindir / "git"
    git.write_text(f'#!/bin/sh\nif [ "$1" = rev-parse ]; then echo {head}; fi\n')
    sleep = bindir / "sleep"
    sleep.write_text("#!/bin/sh\nexit 0\n")
    gh = bindir / "gh"
    gh.write_text(f"#!{sys.executable}\n" + textwrap.dedent('''
        import json, os, sys
        from pathlib import Path
        a = sys.argv[1:]
        path = Path(os.environ["TEST_STATE"])
        scenario = os.environ["TEST_SCENARIO"]
        state = json.loads(path.read_text()) if path.exists() else {"views": {}, "dispatch": []}
        if a[:2] == ["pr", "list"]:
            print("2465")
        elif a[:2] == ["workflow", "run"]:
            state["dispatch"].append(a[2])
        elif a[:2] == ["run", "list"]:
            wf = a[a.index("--workflow")+1]
            print(100 + state["dispatch"].index(wf) if wf in state["dispatch"] else 0)
        elif a[:2] == ["run", "watch"]:
            pass
        elif a[:2] == ["run", "view"]:
            count = state["views"].get(a[2], 0) + 1
            state["views"][a[2]] = count
            status, conclusion, event, head = "completed", "success", "workflow_dispatch", "a" * 40
            if scenario == "delay" and a[2] == "100" and count <= 2:
                status, conclusion = ("in_progress" if count == 1 else "completed"), None
            if scenario == "wrong_sha":
                head = "b" * 40
            if scenario == "wrong_event":
                event = "pull_request"
            if scenario == "failure":
                conclusion = "failure"
            if scenario == "missing":
                conclusion = None
            if scenario == "premature_success":
                status = "in_progress"
            print(json.dumps({"status": status, "conclusion": conclusion, "event": event,
                              "headSha": head, "url": "https://example.test/" + a[2]}))
        elif a[:2] == ["pr", "comment"]:
            state["comment"] = a[a.index("--body")+1]
        else:
            raise SystemExit(f"unexpected gh command {a}")
        path.write_text(json.dumps(state))
    '''))
    for binary in (git, sleep, gh):
        binary.chmod(0o700)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}",
           "TEST_STATE": str(state), "TEST_SCENARIO": scenario,
           "GITHUB_REPOSITORY": "example/test", "BRANCH": "automation/shadow-registry-2026-W50",
           "WEEK": "2026-W50", "GITHUB_RUN_ID": "99"}
    result = subprocess.run(["bash", "-c", command], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=20)
    return result, json.loads(state.read_text())


def test_completed_gate_waits_for_terminal_conclusion_and_posts_three_real_lines(tmp_path):
    result, state = _run_gate_proof(tmp_path, "delay")
    assert result.returncode == 0, result.stderr
    assert state["views"] == {"100": 3, "101": 1, "102": 1}
    lines = state["comment"].splitlines()
    assert [line for line in lines if line.startswith("- ")] == [
        f"- {name}: PASS (https://example.test/{100 + i})"
        for i, name in enumerate(state["dispatch"])
    ]
    assert len(state["dispatch"]) == 3
    assert r"\n" not in state["comment"]


def test_gate_receipt_refuses_wrong_binding_and_missing_or_failed_terminal_state(tmp_path):
    for case in ("wrong_sha", "wrong_event", "failure", "missing", "premature_success"):
        here = tmp_path / case
        here.mkdir()
        result, state = _run_gate_proof(here, case)
        assert result.returncode != 0, case
        assert "SHADOW_REGISTRY_GATE_PROOF_INVALID" in result.stderr, case
        assert state["dispatch"] == ["shadow-registry-gate.yml"], case
        assert "comment" not in state, case
