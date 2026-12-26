"""Offline diagnostic for the existing C5 shadow validator; never merge authority.

A trusted caller must supply complete, authenticated GitHub reads, independently
bound author/app provenance, explicit existing reviewer eligibility and a
head-bound request. Missing transport evidence is not an explicit native null.
This is intentionally not called by either the brief or the executor.
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "governance"))
from s1_root_verdict_v1 import native_review_readiness, positive, sha


def time_value(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        return None
    try:
        return int(datetime.fromisoformat(value[:-1] + "+00:00").timestamp())
    except (ValueError, OverflowError, OSError):
        return None


def person(row, field):
    user = row.get(field)
    return user.get("id") if isinstance(user, dict) else None


def probe(repo_id, pr, head, *, head_at, request, reviews, commits,
          authors, author_apps, eligible, provenance_verified=False,
          complete=False, active_veto=None):
    """Report one bounded status; input alone can never authorize a native action."""
    def result(status, binding=None):
        answer = {"schema": "S1_NATIVE_REVIEW_PROBE_v1", "status": status,
                  "next_action": "NONE", "merge_authorized": False}
        if binding:
            answer["evidence_sha256"] = hashlib.sha256(
                json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
        return answer

    if not (positive(repo_id) and positive(pr) and sha(head)):
        return result("TARGET_UNBOUND")
    if provenance_verified is not True or complete is not True:
        return result("NATIVE_PROVENANCE_UNPROVEN")
    if active_veto is not False:
        return result("VETO_OR_VETO_UNKNOWN")
    if not all(isinstance(xs, list) and all(positive(i) for i in xs)
               for xs in (authors, author_apps, eligible)):
        return result("IDENTITY_CENSUS_UNPROVEN")
    if not eligible:
        return result("NO_ELIGIBLE_REVIEWER")
    if not (isinstance(commits, list) and commits and all(isinstance(c, dict) for c in commits)
            and all(sha(c.get("sha")) for c in commits)
            and len({c["sha"] for c in commits}) == len(commits)
            and commits[-1]["sha"] == head):
        return result("COMMIT_CENSUS_UNPROVEN")
    identities = [person(c, k) for c in commits for k in ("author", "committer")]
    if not all(positive(i) for i in identities):
        return result("COMMIT_CENSUS_UNPROVEN")
    author_ids = sorted(set(authors + identities))
    if not (isinstance(request, dict) and request.get("repo_id") == repo_id
            and request.get("pr") == pr and request.get("head") == head
            and positive(request.get("id")) and positive(request.get("actor_id"))
            and positive(request.get("reviewer_id"))):
        return result("REQUEST_NOT_BOUND_TO_HEAD")
    if not (isinstance(reviews, list) and all(isinstance(v, dict) for v in reviews)
            and all(positive(v.get("id")) and positive(person(v, "user"))
                    and isinstance(v.get("state"), str) for v in reviews)
            and len({v["id"] for v in reviews}) == len(reviews)):
        return result("REVIEW_CENSUS_UNPROVEN")
    # A complete native history retains resolved change requests. Clear one
    # only on a strictly later, exact-head approval from that same principal.
    vetoers = {person(v, "user") for v in reviews if v["state"] == "CHANGES_REQUESTED"}
    for reviewer_id in vetoers:
        states = [v for v in reviews
                  if person(v, "user") == reviewer_id and v["state"] != "COMMENTED"]
        timed = [(time_value(v.get("submitted_at")), v) for v in states]
        if not all(positive(t) for t, _ in timed):
            return result("REVIEW_CENSUS_UNPROVEN")
        last_time = max(t for t, _ in timed)
        last = [v for t, v in timed if t == last_time]
        if len(last) != 1:
            return result("REVIEW_ORDER_UNPROVEN")
        if last[0]["state"] != "APPROVED" or last[0].get("commit_id") != head:
            return result("VETO_OR_VETO_UNKNOWN")
    who = request["reviewer_id"]
    matching = [v for v in reviews if person(v, "user") == who]
    if not matching:
        return result("NO_REVIEW_AT_EXACT_HEAD")
    relevant = [v for v in matching if v["state"] != "COMMENTED"]
    if not relevant:
        return result("NO_REVIEW_AT_EXACT_HEAD")
    if any(not positive(time_value(v.get("submitted_at"))) for v in relevant):
        return result("REVIEW_CENSUS_UNPROVEN")
    latest_t = max(time_value(v["submitted_at"]) for v in relevant)
    latest = [v for v in relevant if time_value(v["submitted_at"]) == latest_t]
    if len(latest) != 1:
        return result("REVIEW_ORDER_UNPROVEN")
    review = latest[0]
    if review["state"] != "APPROVED" or review.get("commit_id") != head:
        return result("NO_REVIEW_AT_EXACT_HEAD")
    if "performed_via_github_app" not in review:
        return result("REVIEW_APP_ORIGIN_UNPROVEN")
    raw_app = review["performed_via_github_app"]
    if raw_app is not None and not (isinstance(raw_app, dict) and positive(raw_app.get("id"))):
        return result("REVIEW_APP_ORIGIN_UNPROVEN")
    proof = {"reader_verified": True, "complete": True, "active_veto": False,
             "request_id": request["id"], "head_at": time_value(head_at),
             "requested_at": time_value(request.get("created_at")),
             "author_ids": author_ids, "author_app_ids": sorted(set(author_apps)),
             "eligible_ids": sorted(set(eligible)),
             "review": {"repo_id": repo_id, "pr": pr, "head": head, "state": "APPROVED",
                        "review_id": review["id"], "principal_id": who,
                        "app_id": raw_app["id"] if raw_app is not None else None,
                        "submitted_at": latest_t}}
    if request["actor_id"] == who or not native_review_readiness(proof, repo_id, pr, head):
        return result("INDEPENDENCE_OR_ORDER_UNPROVEN")
    return result("SHADOW_CONTRACT_MATCH",
                  {"proof": proof, "request_actor_id": request["actor_id"]})


def main():
    """Local replay only. A JSON input file is not proof of native provenance."""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    evidence = json.loads(args.fixture.read_text(encoding="utf-8"))
    report = probe(**evidence)
    report["input_origin"] = "LOCAL_REPLAY_NOT_AUTHENTICATED_BY_THIS_TOOL"
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
