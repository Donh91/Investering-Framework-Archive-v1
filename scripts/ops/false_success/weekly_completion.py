"""Read-only operational evidence at a pinned Archive revision. Run with python -m.

Git first-parent times give a local replay proxy, never proof of server acceptance.
All counts refer to published records. No release, trading or scoring authority.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import statistics
import subprocess
import tarfile
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from scripts.master_monday.publish_master_monday_outputs import sha as package_hash
from scripts.remediation.merge_codex_research_intake import task_contract_hash, valid_direct_merge_receipt
from scripts.remediation.merge_codex_research_intake_converged import valid_completion

UTC = timezone.utc
WEEK = timedelta(days=7)
READY = "LATEST_CODEX_READY_TASKS.json"
STATE = "LATEST_CODEX_EXECUTION_STATE.json"
LEDGER = "research/codex/CODEX_EXECUTION_LEDGER.jsonl"
EXPERIMENTS = "research/experiment_lifecycle/LATEST_EXPERIMENT_REGISTRY.json"
ADMISSION = "research/experiment_lifecycle/LATEST_SCIENTIFIC_ADMISSION_REGISTRY.json"
QUALIFIED = "QUALIFIED_FOR_FORWARD_TEST"


def utc(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.utcoffset() is None:
        raise ValueError("Timezone required")
    return t.astimezone(UTC)


def unique(rows, key):
    if not isinstance(rows, list) or any(not r.get(key) for r in rows):
        raise ValueError(f"Missing rows or {key}")
    mapping = {r[key]: r for r in rows}
    if len(mapping) != len(rows):
        raise ValueError(f"Duplicate {key}")
    return mapping


def count(n):
    if type(n) is not int or n < 0:
        raise ValueError("Invalid count")
    return n


def funnel(registry, admission):
    """Use owner labels. Never derive new score eligibility from a matured flag."""
    tasks = unique(registry["candidates"], "candidate_id")
    admitted = unique(admission["candidates"], "candidate_id")
    if (registry["contract"] != "EXPERIMENT_LIFECYCLE_REGISTRY_v1"
            or registry["outcome_count_contract"] != "EXPERIMENT_OUTCOME_COUNTS_v2"
            or admission["contract"] != "EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1"
            or tasks.keys() != admitted.keys()
            or registry["generated_at_utc"] != admission["generated_at_utc"]
            or len(tasks) != count(registry["candidate_count"])
            or len(tasks) != count(admission["candidate_count"])):
        raise ValueError("Registry/admission mismatch")
    qualified = []
    blockers, rejections = Counter(), Counter()
    for cid, row in tasks.items():
        other = admitted[cid]
        if (row["scientific_admission_status"] != other["status"]
                or not row["semantic_fingerprint"]
                or row["semantic_fingerprint"] != other["semantic_fingerprint"]):
            raise ValueError("Unbound admission")
        if other["status"] != QUALIFIED:
            continue
        if other["duplicate_of"] or count(row["scientific_score_eligible_outcome_count"]) > count(row["matured_outcome_count"]):
            raise ValueError("Inconsistent qualified row")
        qualified.append(row)
        for key, n in row["scientific_score_nonadmission_counts_v1"].items():
            if count(n):
                blockers[key] += 1
                rejections[key] += n
    unique(qualified, "semantic_fingerprint")
    return {
        "generated_at": registry["generated_at_utc"],
        "candidates": len(tasks), "distinct_semantics": len({t["semantic_fingerprint"] for t in tasks.values()}),
        "admissions": dict(Counter(r["status"] for r in admitted.values())),
        "qualified": len(qualified),
        "qualified_with_forecasts": sum(bool(r["forecast_ids"]) for r in qualified),
        "qualified_with_matured": sum(r["matured_outcome_count"] > 0 for r in qualified),
        "qualified_censored_only": sum(r["outcome_evidence_state"] == "CENSORED_ONLY" for r in qualified),
        "matured_outcomes": sum(r["matured_outcome_count"] for r in qualified),
        "eligible_outcomes": sum(r["scientific_score_eligible_outcome_count"] for r in qualified),
        "qualified_with_eligible_outcomes": sum(r["scientific_score_eligible_outcome_count"] > 0 for r in qualified),
        "nonadmission_affected_candidates_nonexclusive": dict(blockers.most_common()),
        "nonadmission_outcomes": dict(rejections.most_common()),
        "decision_improvements": None, "decision_link": "UNKNOWN_NO_CANDIDATE_BOUND_DECISION_RECEIPTS",
    }


def learning_signal(year, week, pointer, machine, impact):
    """A consumer of the evidence freeze does not prove use of the learning packet."""
    if (any((x["iso_year"], x["iso_week"]) != (year, week) for x in (pointer, machine, impact))
            or machine["contract"] != "MASTER_MONDAY_MACHINE_PACKAGE_v1"
            or pointer["contract"] != "MASTER_MONDAY_DELIVERY_POINTER_v1"
            or impact["contract"] != "LEARNING_DECISION_IMPACT_v1"
            or pointer["machine_package_sha256"] != machine["package_sha256"]
            or package_hash({k: v for k, v in machine.items() if k != "package_sha256"}) != machine["package_sha256"]
            or machine["learning_decision_impact"] != impact
            or pointer["learning_decision_impact_status"] != impact["assessment_status"]
            or pointer["learning_changed_calibration_decision"] is not impact["changed_calibration_decision"]):
        return "UNKNOWN_BINDING"
    if (impact["assessment_status"] == "EVALUABLE_NO_INCREMENTAL_INPUT"
            and impact["learning_input_present"] is True
            and impact["changed_calibration_decision"] is False
            and impact["potential_incremental_inputs"] == []):
        return "REPORTED_NO_INCREMENTAL_INPUT"
    if impact["assessment_status"] == "NOT_EVALUABLE_NOVEL_INPUT_NOT_CONSUMED":
        return "NOVEL_NOT_CONSUMED"
    return "UNKNOWN"


def identity(task):
    return task["signature"], task["task_contract_sha256"]


def family(row):
    return row.get("source_type") or "AUTOMATION_HEALTH"


def compare(queue, state, verified, outcome, slots=3):
    """Rank solely on the start snapshot. Outcome is consulted after selecting."""
    ready = unique(queue, "signature")
    if any(t["state"] != "CODEX_READY" or task_contract_hash(t) != identity(t)[1]
           or t["signature"] not in state or identity(state[t["signature"]]) != identity(t)
           or state[t["signature"]]["state"] != "CODEX_READY" for t in queue):
        raise ValueError("Ready queue and execution contract disagree")
    seen = Counter(family(t) for t in state.values())
    successes = Counter(family(t) for t in state.values() if identity(t) in verified)
    deps = Counter()
    for t in state.values():
        if t["state"] in {"RESOLVED", "CLEARED_NO_CHANGE"}:
            continue
        for key in (set(t.get("depends_on_signatures", [])) & ready.keys()) - {t["signature"]}:
            deps[key] += 1

    def priority(t):
        value = int(t.get("requested_priority") == "EXPEDITED") + int(count(t.get("failure_streak", 0)) >= 2)
        proxy = (successes[family(t)] + 1) / (seen[family(t)] + 2)
        return deps[t["signature"]], value, proxy

    baseline, candidate = queue[:slots], sorted(queue, key=priority, reverse=True)[:slots]
    new = outcome - verified
    return {
        "queue_size": len(ready), "slots": len(baseline),
        "dependency_edges": sum(deps.values()) if any("depends_on_signatures" in t for t in state.values()) else None,
        "queue_order": [t["signature"] for t in baseline],
        "challenger": [t["signature"] for t in candidate],
        "all_ready_receipts": [t["signature"] for t in queue if identity(t) in new],
        "queue_hits": sum(identity(t) in new for t in baseline),
        "challenger_hits": sum(identity(t) in new for t in candidate),
    }


class Archive:
    def __init__(self, repo, revision):
        self.repo = repo
        if not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError("Use exact 40-character main revision")
        if self.git("rev-parse", "--is-shallow-repository").strip() != b"false":
            raise ValueError("UNKNOWN_SHALLOW_HISTORY")
        log = self.git("log", "--first-parent", "--pretty=%H %ct %s", revision)
        self.times, self.titles = {}, []
        for line in log.decode(errors="replace").split("\n"):
            if line:
                sha, stamp, title = line.split(" ", 2)
                self.times[sha] = datetime.fromtimestamp(int(stamp), UTC)
                self.titles.append(sha + " " + title)
        if list(self.times.values()) != sorted(self.times.values(), reverse=True):
            raise ValueError("UNKNOWN_NONMONOTONE_MAIN_CLOCK")

        self.order = {sha: i for i, sha in enumerate(self.times)}

    def visible(self, sha, rev):
        # Date alone cannot distinguish commits within a single second.
        return sha in self.order and self.order[sha] >= self.order[rev]

    def recheck(self, rev, queue):
        """Exploratory only. No PR descriptions, later receipts or outcome data."""
        prefixes = Counter(t["signature"][:8] for t in queue)
        refs = {}
        for task in queue:
            cid, sig = task.get("candidate_id"), task["signature"]
            if not cid or prefixes[sig[:8]] != 1 or not re.fullmatch("[a-f0-9]{20}", sig):
                continue
            tests = [p for p in task["allowed_change_scope"] if re.fullmatch(r"tests/[a-zA-Z0-9_/]+\.py", p)]
            if not tests:
                continue
            observed = utc(task["first_observed_at_utc"])
            for line in self.titles[self.order[rev]:]:
                sha, title = line[:40], line[41:]
                if self.times[sha] <= observed:
                    break
                if (sig[:8] not in title or not re.search(r"\b" + sig[:8] + r"\b", title)
                        or not re.search(r"\(#\d+\)$", title)):
                    continue
                patch = self.git("diff", "-U0", sha + "^1", sha, "--", *tests).decode(errors="replace")
                marker = r"(?<![a-zA-Z0-9_-])" + re.escape(cid) + r"(?![a-zA-Z0-9_-])"
                if any(re.search(marker, line) for line in patch.splitlines() if line.startswith("+")):
                    refs[sig] = sha
                    break
        return refs

    def git(self, *args):
        env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
        return subprocess.check_output(["git", *args], cwd=self.repo, env=env, stderr=subprocess.PIPE)

    def cut(self, end):
        if end > next(iter(self.times.values())):
            raise ValueError("Revision predates requested end")
        for rev, time in self.times.items():
            if time < end:
                return rev
        raise ValueError("No revision before cut")

    def get(self, rev, path):
        return json.loads(self.git("show", f"{rev}:{path}"))

    def document(self, rev, path):
        doc = self.get(rev, path)
        if utc(doc["generated_at_utc"]) > self.times[rev]:
            raise ValueError(f"Future document: {path}")
        return doc

    def receipts(self, rev, tasks):
        """Materialize only frozen public intake JSON in scratch for owner validators."""
        # Select the subtree directly. Traversing the whole Archive for each
        # weekly snapshot is unnecessary even with a path filter.
        raw = self.git("archive", "--format=tar", "--prefix=research/codex/",
                       rev + ":research/codex", "--", "completions", "convergence", "intake", "direct_merges")
        found, direct = {}, {}
        with tempfile.TemporaryDirectory() as tmp, tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            root = Path(tmp)
            for item in archive:
                if item.isfile() and re.fullmatch(r"research/codex/[A-Za-z0-9_/.-]+\.json", item.name):
                    if ".." in Path(item.name).parts:
                        raise ValueError("Unsafe path")
                    p = root / item.name
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(archive.extractfile(item).read())
            for t in tasks.values():
                if family(t) != "RESEARCH_INTAKE":
                    continue
                cid = t["candidate_id"]
                if (not re.fullmatch("[a-z0-9_-]+", cid)
                        or not re.fullmatch(r"research/codex/intake/\d{4}/\d\d/" + cid + r"\.json", t["candidate_path"])
                        or task_contract_hash(t) != identity(t)[1]):
                    continue
                if t.get("direct_merge_receipt_sha256"):
                    d = valid_direct_merge_receipt(root, t)
                    if (d and d.get("resolution_mode") == "DIRECT_NON_CODEX_REPAIR"
                            and d["receipt_sha256"] == t["direct_merge_receipt_sha256"]
                            and d["merge_commit_sha"] == t.get("merge_commit_sha")
                            and d["pr_number"] == t.get("pr_number")
                            and self.visible(d["merge_commit_sha"], rev)
                            and utc(d["merged_at_utc"]) <= utc(d["verified_at_utc"]) <= self.times[rev]):
                        direct[identity(t)] = d
                if t["state"] != "RESOLVED":
                    continue
                c = valid_completion(root, t)
                if (c and c["receipt_sha256"] == t["completion_receipt_sha256"]
                        and all(c[k] == t[k] for k in ("verified_at_utc", "merge_commit_sha", "pr_number", "post_fix_gate"))
                        and self.visible(c["merge_commit_sha"], rev)
                        and self.times[c["merge_commit_sha"]] <= utc(c["verified_at_utc"]) <= self.times[rev]):
                    found[identity(t)] = utc(c["verified_at_utc"])
        return found, direct

    def snapshot(self, rev):
        tasks = unique(self.document(rev, STATE)["tasks"], "signature")
        return tasks, *self.receipts(rev, tasks)

    def flow(self, rev, tasks, verified):
        starts = {}
        for line in self.git("show", f"{rev}:{LEDGER}").splitlines():
            event = json.loads(line)
            if event["state"] == "CODEX_READY":
                at = utc(event["recorded_at_utc"])
                if at <= self.times[rev]:
                    key = identity(event)
                    starts[key] = min(at, starts.get(key, at))
        rows, hours = [], []
        for t in tasks.values():
            key, sha = identity(t), t.get("merge_commit_sha")
            start = starts.get(key)
            merged = self.times.get(sha)
            final = verified.get(key)
            if start and final and start <= merged <= final:
                hours.append((final - start).total_seconds() / 3600)
            rows.append({"signature": key[0], "contract": key[1], "candidate": t.get("candidate_id"),
                         "state": t["state"], "pr": t.get("pr_number"),
                         "first_ready": start.isoformat() if start else None,
                         "merge_on_lineage": sha if self.visible(sha, rev) else None,
                         "verified_receipt": t.get("completion_receipt_sha256") if final else None})
        return {"tasks": len(rows), "states": dict(Counter(t["state"] for t in rows)),
                "ready_lineage": sum(bool(r["first_ready"]) for r in rows),
                "linked_merge_tasks": sum(bool(r["merge_on_lineage"]) for r in rows),
                "distinct_merge_commits": len({r["merge_on_lineage"] for r in rows if r["merge_on_lineage"]}),
                "validated_research_closures": len(verified),
                "ready_to_receipt_proxy_n": len(hours),
                "ready_to_receipt_proxy_median_hours": round(statistics.median(hours), 2) if hours else None,
                "native_pr_tests": None, "native_review": None, "consumer_verified": None,
                "ready_to_use_improvement_pct": None, "goal_reduction_pct": 20,
                "missing": "Native head-bound CI/review and S1_CONSUMER_COMPLETION_v1 with producer, object and reader",
                "lineage": rows}

    def learning(self, rev, first, end):
        weeks = {}
        while first < end:
            y, w, _ = first.isocalendar()
            base = f"research/api_agent/outputs/weekly/{y}/W{w:02}/MASTER_MONDAY_"
            try:
                docs = [self.get(rev, base + name + ".json") for name in
                        ("DELIVERY_POINTER", "MACHINE_PACKAGE", "LEARNING_DECISION_IMPACT")]
                value = learning_signal(y, w, *docs)
            except (subprocess.CalledProcessError, KeyError, TypeError, ValueError):
                value = "UNKNOWN"
            weeks[f"{y}-W{w:02}"] = value
            first += WEEK
        return {"weeks": weeks, "reported_no_increment": list(weeks.values()).count("REPORTED_NO_INCREMENTAL_INPUT"),
                "packet_consumption": None, "retirement_authorized": False}


def week_window(end):
    """Use seven calendar dates in the caller's zone, including short and long weeks."""
    if end.utcoffset() is None:
        raise ValueError("Require aware end")
    return (end - WEEK).astimezone(UTC), end.astimezone(UTC)


def weekly(repo, revision, end):
    """Use the caller's local week and a separate trailing 90-day UTC comparator."""
    start, end = week_window(end)
    a = Archive(repo, revision)
    rev, previous = a.cut(end), a.cut(start)
    window_start = end - timedelta(days=90)
    first = window_start.replace(hour=0, minute=0, second=0, microsecond=0)
    first += timedelta(days=(-first.weekday()) % 7)
    if first < window_start:
        first += WEEK
    snapshot = lru_cache(maxsize=3)(a.snapshot)
    current, verified, direct = snapshot(rev)
    _, prior, _ = snapshot(previous)
    flow = a.flow(rev, current, verified)
    flow["added_validated_closures_7d"] = len(verified.keys() - prior.keys())
    flow["lost_validated_closures_7d"] = len(prior.keys() - verified.keys())

    def experiments(sha):
        return funnel(a.document(sha, EXPERIMENTS), a.document(sha, ADMISSION))

    research, past = experiments(rev), experiments(previous)
    research["net_change_7d"] = {k: research[k] - past[k] for k in
                                 ("candidates", "qualified", "qualified_with_matured", "eligible_outcomes")}
    cuts, queue_counts, selected_counts = [], Counter(), Counter()
    cut = first
    while cut < end:
        row = {"cut": cut.isoformat(), "start_sha": a.cut(cut)}
        if cut + WEEK > end:
            row["unknown"] = "RIGHT_CENSORED"
        else:
            row["followup_sha"] = a.cut(cut + WEEK)
            try:
                source = a.document(row["start_sha"], READY)
                queue = source["tasks"]
                state, before, _ = snapshot(row["start_sha"])
                refs = a.recheck(row["start_sha"], queue)
                alternative = [t for t in queue if t["signature"] not in refs][:3]
                _, after, _ = snapshot(row["followup_sha"])
                result = compare(queue, state, before.keys(), after.keys())
                row.update(result)
                row["queue_generated_utc"] = source["generated_at_utc"]
                row["early_merge_recheck"] = refs
                row["exploratory_order"] = [t["signature"] for t in alternative]
                queue_counts.update(map(identity, queue))
                selected_counts.update(map(identity, queue[:3]))
                # Only retrospective annotation, after all rankings are fixed.
                row["later_linked_pre_cut_merges"] = {
                    t["signature"]: d["pr_number"] for t in queue
                    if (d := direct.get(identity(t))) and utc(d["merged_at_utc"]) < cut
                    and a.visible(d["merge_commit_sha"], row["start_sha"])}
            except (ValueError, KeyError, TypeError, subprocess.CalledProcessError):
                row["unknown"] = "UNBOUND_QUEUE_OR_RECEIPT_EVIDENCE"
        cuts.append(row)
        cut += WEEK
    complete = [r for r in cuts if "unknown" not in r]
    def stale_slots(key):
        return sum(len(set(r[key]) & r["later_linked_pre_cut_merges"].keys()) for r in complete)

    replay = {"weeks": cuts, "evaluable_weeks": len(complete),
              "ready_appearances": sum(queue_counts.values()), "distinct_ready_contracts": len(queue_counts),
              "distinct_selected_contracts": len(selected_counts),
              "selected_appearances": [{"signature": k[0], "contract": k[1], "slots": n}
                                       for k, n in selected_counts.most_common()],
              "posthoc_merged_ready_appearances": sum(len(r["later_linked_pre_cut_merges"]) for r in complete),
              "posthoc_merged_selected_appearances": stale_slots("queue_order"),
              "exploratory_recheck": {
                  "posthoc_merged_appearances": stale_slots("exploratory_order"),
                  "alternative_slots": sum(len(set(r["exploratory_order"]) - set(r["queue_order"])) for r in complete),
                  "receipt_hits": sum(len(set(r["exploratory_order"]) & set(r["all_ready_receipts"])) for r in complete),
                  "actionable_or_executed_gain": None,
              },
              "changed_sets": sum(set(r["queue_order"]) != set(r["challenger"]) for r in complete),
              "equal_slots_each": sum(r["slots"] for r in complete),
              "queue_hits": sum(r["queue_hits"] for r in complete),
              "challenger_hits": sum(r["challenger_hits"] for r in complete),
              "dependency_weeks": sum(r["dependency_edges"] is not None for r in complete),
              "metric": "New validated research closure in 7d, no receipt is UNKNOWN for actual use",
              "decision": "NO_AUTOMATIC_REPRIORITIZATION"}
    return {"start": start.isoformat(), "end_exclusive": end.isoformat(), "revision": rev,
            "prior_revision": previous, "history_tip": revision, "flow": flow, "research": research, "replay": replay,
            "learning": a.learning(rev, first, end), "authority": "READ_ONLY_GIT_CLOCK_PROXY"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--revision", required=True)
    from .historical_truth import ZONE
    parser.add_argument("--end", type=lambda value: utc(value).astimezone(ZONE), required=True,
                        help="Aware end instant, seven calendar days in Europe/Copenhagen")
    print(json.dumps(weekly(**vars(parser.parse_args())), indent=2))
