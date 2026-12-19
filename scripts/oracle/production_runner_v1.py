"""Owner-gated R2/R3 caller for the existing producer CLI. No new source or job.

The local run context is a precondition, not authenticated custody. The
existing workflow must still be reviewed and released, and the resulting
bytes independently verified by the original custody/settlement owner.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from scripts.learning import strategic_compass_outcomes as outcomes
from scripts.oracle import custody_receipt_v1 as custody
from scripts.oracle import custody_readers_v1 as readers
from scripts.oracle import receipt_targets_v1 as targets
from scripts.oracle import settlement_producer_v1 as sp


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def run(args) -> int:
    """Called only from the original produce CLI; retain its run-bound manifest.

    Use the canonical imported producer module even when the CLI is __main__,
    so the acquisition clock and ProducerError have the adapters' identities.
    """
    bad = "ORACLE_PRODUCER_ARGUMENT_INVALID"
    expected = custody.COMPASS_OUTCOMES_RECEIPTS
    env = os.environ
    try:
        sp._require(env.get("CN_ORACLE_RECEIPT_FOLLOWUP") == "1",
                    "ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED")
        sp._require(env.get("GITHUB_ACTIONS") == "true"
                    and env.get("GITHUB_REPOSITORY") == expected.repository
                    and env.get("GITHUB_WORKFLOW") == expected.workflow_name
                    and env.get("GITHUB_WORKFLOW_REF") == expected.repository + "/" + expected.workflow_path + "@refs/heads/main"
                    and env.get("GITHUB_JOB") == expected.job_name
                    and env.get("GITHUB_REF") == "refs/heads/main"
                    and env.get("GITHUB_EVENT_NAME") in expected.allowed_events, bad)
        sp._require(type(args.run_id) is int and args.run_id > 0
                    and type(args.run_attempt) is int and args.run_attempt in expected.allowed_attempts
                    and env.get("GITHUB_RUN_ID") == str(args.run_id)
                    and env.get("GITHUB_RUN_ATTEMPT") == str(args.run_attempt), bad)
        workspace, temporary = env.get("GITHUB_WORKSPACE"), env.get("RUNNER_TEMP")
        sp._require(workspace and temporary and Path(workspace).is_absolute()
                    and Path(temporary).is_absolute(), bad)
        repo, temp = Path(args.repo_root).resolve(), Path(temporary).resolve()
        sp._require(repo == Path(workspace).resolve() and temp.is_dir(), bad)
        produced = Path(args.produced)
        filename = f"oracle-settlement-produced-{args.run_id}-{args.run_attempt}.json"
        sp._require(produced.is_absolute() and produced.parent.resolve() == temp
                    and produced.name == filename, bad)
        produced = temp / filename
        try:
            produced.lstat()
        except FileNotFoundError:
            pass
        else:
            raise sp.ProducerError("ORACLE_PRODUCER_WRITE_CONFLICT")
        cutoff = datetime.fromisoformat(args.now_utc.replace("Z", "+00:00"))
        sp._require(sp._aware(cutoff), bad)
        cutoff = cutoff.astimezone(timezone.utc)
        clock = sp.AcquisitionClock(cutoff, _utcnow)
        clock.sample()  # refuse a future cutoff before any source reads
        readers.LocalMainSnapshot(repo, env.get("GITHUB_SHA", ""), expected=expected)
        try:
            comments = outcomes._receipt_documents()  # original complete bounded census
        except Exception:
            # One code for a failed census; never ARGUMENT_INVALID or WRITE_FAILED, never its text.
            raise sp.ProducerError("ORACLE_PRODUCER_RECEIPT_CENSUS_FAILED") from None
        result = targets.produce_from_receipts(repo, comments, cutoff=cutoff, clock=clock)
        raw = sp.produced_manifest_bytes(result["created"], run_id=args.run_id,
                                         run_attempt=args.run_attempt)
        # Valid partial success still needs its exact created-target manifest.
        # Never replace stale output, even if it appeared during the read.
        with produced.open("xb") as stream:
            stream.write(raw)
        print(json.dumps(result, sort_keys=True))
        return 2 if result["errors"] else 0
    except (sp.ProducerError, custody.CustodyError) as exc:
        print(exc.code, file=sys.stderr)
    except FileExistsError:
        print("ORACLE_PRODUCER_WRITE_CONFLICT", file=sys.stderr)
    except OSError:
        print("ORACLE_PRODUCER_WRITE_FAILED", file=sys.stderr)
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
        print(bad, file=sys.stderr)
    except Exception:
        # No untrusted response, path, or credential in error output.
        print("ORACLE_PRODUCER_FAILED", file=sys.stderr)
    return 2
