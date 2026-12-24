from __future__ import annotations
import argparse, csv, hashlib, json, re, sys
from datetime import date, datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.api_agent.api_gateway import validate_output

TARGET_MODES = {'PCT_MOVE', 'ABSOLUTE_VALUE', 'ABSOLUTE_RANGE'}


def load(p):
    try: return json.loads(p.read_text())
    except Exception: return None

def canon(v): return (json.dumps(v, sort_keys=True, separators=(',', ':')) + '\n').encode()

def latest(root, name='*.json', accept=None, order=None):
    """The newest document below root: by its own top-level clock, or by order(path) for a caller whose documents have a
    checked place in time that is not that clock."""
    rows = []
    if root.exists():
        for p in root.rglob(name):
            v = load(p)
            if not v: continue
            if accept is not None and not accept(p, v): continue
            raw = next((v.get(k) for k in ('captured_at_utc', 'completed_at_utc', 'created_at_utc', 'generated_at_utc', 'freeze_utc', 'retrieved_at_utc', 'timestamp_utc') if v.get(k)), None)
            # Repository output paths are timestamp-ordered (YYYY/MM/DD/HHMMSS). Use the
            # path as a deterministic fallback/tiebreaker so documents without a supported
            # top-level timestamp can never make an older pointer win by rglob traversal order.
            rows.append((order(p) if order else str(raw or ''), p.as_posix(), p, v))
    if not rows:
        return (None, None, None)
    _, _, path, value = sorted(rows, key=lambda x: (x[0], x[1]))[-1]
    return (str(next((value.get(k) for k in ('captured_at_utc', 'completed_at_utc', 'created_at_utc', 'generated_at_utc', 'freeze_utc', 'retrieved_at_utc', 'timestamp_utc') if value.get(k)), '') or ''), path, value)

def direct(path):
    v = load(path)
    return (str(v.get('generated_at_utc') or v.get('created_at_utc') or '') if v else None, path, v) if v else (None, None, None)


def trusted_daily_director(path: Path, value: dict | None) -> bool:
    if not isinstance(value, dict):
        return False
    try:
        validate_output(value)
    except (TypeError, ValueError):
        return False
    output_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    for receipt_path in (path.with_name('DAILY_DIRECTOR_RECEIPT.json'), path.with_name('receipt.json')):
        receipt = load(receipt_path)
        if not isinstance(receipt, dict):
            continue
        if receipt.get('contract') != 'API_AGENT_RECEIPT_v3':
            continue
        if receipt.get('task') != 'DAILY_DIRECTOR_SHADOW':
            continue
        if receipt.get('output_hash') != output_hash:
            continue
        return True
    return False


WEEKLY_POINTER_PLACE = re.compile(r'research/api_agent/outputs/weekly/([0-9]{4})/W([0-9]{2})/MASTER_MONDAY_DELIVERY_POINTER\.json')


def in_place(repo_root: Path, path: Path) -> str | None:
    """The path below the repository, or None when a link, an alias or '..' leads somewhere else."""
    try:
        rel = path.relative_to(repo_root).as_posix()
        return rel if path.resolve() == repo_root.resolve() / rel else None
    except (OSError, ValueError, RuntimeError):   # RuntimeError: a link to itself, before Python 3.13
        return None


def weekly_folder(repo_root: Path, path: Path):
    """(year, week) of the folder the producer writes this pointer in, when the calendar has that ISO week. The range
    of years is the producer's own. This is what makes a delivery the newest: the producer writes no clock in the pointer,
    and one added later is covered by no seal, so it must not decide."""
    place = WEEKLY_POINTER_PLACE.fullmatch(in_place(repo_root, path) or '')
    if place is None:
        return None
    year, week = int(place[1]), int(place[2])
    try:
        date.fromisocalendar(year, week, 1)
    except ValueError:
        return None
    return (year, week) if year >= 2000 else None


def trusted_weekly_pointer(repo_root: Path, path: Path, value) -> bool:
    """A Master Monday delivery pointer may become latest_weekly_output only if its
    package verifies the way the Operations Dashboard verifies it
    (verified_weekly_target): a MASTER_MONDAY_MACHINE_PACKAGE_v1 bound by byte sha256,
    or by its semantic package_sha256 when that seal recomputes. Before either binding
    counts, the pointer must lie in the folder of a week that exists (weekly_folder), its
    package must be the file beside it, and both must name that week and the same freeze
    (weekly_identity_binds)."""
    if not isinstance(value, dict) or value.get('contract') != 'MASTER_MONDAY_DELIVERY_POINTER_v1':
        return False
    rel = value.get('machine_package_path'); declared = value.get('machine_package_sha256')
    if not isinstance(rel, str) or not rel or not isinstance(declared, str) or not declared:
        return False
    folder = weekly_folder(repo_root, path); target = path.with_name('MASTER_MONDAY_MACHINE_PACKAGE.json')
    if folder is None or rel != in_place(repo_root, target):
        return False
    try:
        raw = target.read_bytes()
    except OSError:
        return False
    package = load(target)
    if not isinstance(package, dict) or package.get('contract') != 'MASTER_MONDAY_MACHINE_PACKAGE_v1':
        return False
    if not weekly_identity_binds(value, package, folder):
        return False
    if hashlib.sha256(raw).hexdigest() == declared:
        return True
    return package.get('package_sha256') == declared and master_monday_seal_recomputes(package)


WEEKLY_IDENTITY = ('iso_year', 'iso_week', 'freeze_sha256')


def weekly_identity(doc: dict):
    """(iso_year, iso_week, freeze_sha256) when all three are present and typed: whole numbers (never a bool or
    text) and a lowercase 64-hex freeze. None otherwise."""
    year, week, freeze = (doc.get(k) for k in WEEKLY_IDENTITY)
    if type(year) is not int or type(week) is not int:
        return None
    if not isinstance(freeze, str) or len(freeze) != 64 or any(c not in '0123456789abcdef' for c in freeze):
        return None
    return (year, week, freeze)


def weekly_identity_binds(pointer: dict, package: dict, folder) -> bool:
    """The pointer names the selected package's own week, year and freeze (#2500, NEXUS #212/7647019727): sealed bytes
    of one week cannot be admitted under a pointer for another. An older delivery whose pointer and package both carry
    none of the three fields stays trusted, as before. Any identity field on either side requires all three, typed and
    equal, on both, and the week must be the folder's."""
    if not any(k in pointer for k in WEEKLY_IDENTITY) and not any(k in package for k in WEEKLY_IDENTITY):
        return True
    named = weekly_identity(pointer)
    return named is not None and named == weekly_identity(package) and named[:2] == folder


def master_monday_seal_recomputes(package) -> bool:
    """Recompute the producer seal as scripts/orchestration/consumer_receipt.py stamps it:
    sha256 of the canonical package without package_sha256 only (consumer_receipt stays hashed).
    A declared digest that merely equals the package's own field is not verification."""
    sealed = package.get('package_sha256') if isinstance(package, dict) else None
    if not isinstance(sealed, str) or not sealed:
        return False
    body = {k: v for k, v in package.items() if k != 'package_sha256'}
    return hashlib.sha256(canon(body)).hexdigest() == sealed


def latest_trusted_daily_director(root: Path):
    rows = []
    if root.exists():
        for path in root.rglob('DAILY_DIRECTOR_OUTPUT.json'):
            value = load(path)
            if not trusted_daily_director(path, value):
                continue
            raw = next((value.get(k) for k in (
                'captured_at_utc', 'completed_at_utc', 'created_at_utc', 'generated_at_utc',
                'freeze_utc', 'retrieved_at_utc', 'timestamp_utc'
            ) if value.get(k)), None)
            rows.append((str(raw or ''), path.as_posix(), path, value))
    if not rows:
        return (None, None, None)
    _, _, path, value = sorted(rows, key=lambda x: (x[0], x[1]))[-1]
    raw = next((value.get(k) for k in (
        'captured_at_utc', 'completed_at_utc', 'created_at_utc', 'generated_at_utc',
        'freeze_utc', 'retrieved_at_utc', 'timestamp_utc'
    ) if value.get(k)), '')
    return (str(raw or ''), path, value)


def forecast_backlog(root: Path) -> dict:
    files = sorted(root.rglob('*.json')) if root.exists() else []
    by_id: dict[str, list[tuple[Path, dict]]] = {}
    malformed: list[str] = []
    for path in files:
        row = load(path)
        if not isinstance(row, dict) or row.get('contract') != 'FORECAST_CANDIDATE_v1' or not row.get('candidate_id'):
            malformed.append(str(path))
            continue
        by_id.setdefault(str(row['candidate_id']), []).append((path, row))

    actionable: list[str] = []
    legacy: list[str] = []
    non_pending: list[str] = []
    duplicate_file_count = 0

    for candidate_id, rows in sorted(by_id.items()):
        duplicate_file_count += max(0, len(rows) - 1)
        rows.sort(key=lambda item: (str(item[1].get('created_at_utc') or ''), str(item[0])))
        path, row = rows[0]
        candidate = row.get('candidate') if isinstance(row.get('candidate'), dict) else {}
        if candidate.get('target_mode') not in TARGET_MODES:
            legacy.append(str(path))
        elif row.get('ratification_status') != 'PENDING':
            non_pending.append(str(path))
        else:
            actionable.append(str(path))

    return {
        'file_count': len(files),
        'distinct_candidate_count': len(by_id),
        'actionable_paths': actionable,
        'quarantined_legacy_paths': legacy,
        'quarantined_non_pending_paths': non_pending,
        'duplicate_file_count': duplicate_file_count,
        'malformed_paths': malformed,
    }


INCIDENT_RESOLUTION_CONTRACT = 'SOURCE_QA_INCIDENT_RESOLUTION_v1'


def incident_resolution_state(root: Path) -> dict:
    """Derive open incidents from immutable incident files plus append-only resolution receipts."""
    incident_root = root / '09_SOURCE_QA/incidents'
    incident_files = sorted(p for p in incident_root.glob('*.md') if p.is_file()) if incident_root.exists() else []
    incident_paths = [p.relative_to(root).as_posix() for p in incident_files]
    incident_set = set(incident_paths)
    resolved: set[str] = set()
    invalid_receipts: list[str] = []
    receipt_paths: list[str] = []
    resolution_root = incident_root / 'resolutions'

    for receipt_path in sorted(resolution_root.glob('*.json')) if resolution_root.exists() else []:
        rel_receipt = receipt_path.relative_to(root).as_posix()
        receipt_paths.append(rel_receipt)
        receipt = load(receipt_path)
        if not isinstance(receipt, dict) or receipt.get('contract') != INCIDENT_RESOLUTION_CONTRACT:
            invalid_receipts.append(rel_receipt)
            continue
        incident_path = receipt.get('incident_path')
        owner = receipt.get('owner')
        run_id = receipt.get('successful_run_id')
        conclusion = str(receipt.get('successful_run_conclusion') or '').lower()
        resolved_at = receipt.get('resolved_at_utc')
        try:
            stamp = datetime.fromisoformat(str(resolved_at).replace('Z', '+00:00'))
            timestamp_ok = stamp.tzinfo is not None
        except (TypeError, ValueError):
            timestamp_ok = False
        valid = (
            isinstance(incident_path, str)
            and incident_path in incident_set
            and isinstance(owner, str)
            and bool(owner.strip())
            and isinstance(run_id, int)
            and not isinstance(run_id, bool)
            and run_id > 0
            and conclusion == 'success'
            and timestamp_ok
        )
        if not valid:
            invalid_receipts.append(rel_receipt)
            continue
        resolved.add(incident_path)

    open_incidents = [path for path in incident_paths if path not in resolved]
    return {
        'open_incidents': open_incidents,
        'incident_file_count': len(incident_paths),
        'resolved_incident_count': len(resolved),
        'resolution_receipt_count': len(receipt_paths),
        'invalid_resolution_receipts': invalid_receipts,
        'open_incidents_truncated': False,
    }


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--repo-root', type=Path, default=Path('.')); a = ap.parse_args(); r = a.repo_root; now = datetime.now(timezone.utc)
    cap = latest(r/'03_DAILY_CAPTURE_LOGS/captures'); director = latest_trusted_daily_director(r/'research/api_agent/outputs/daily'); weekly = latest(r/'research/api_agent/outputs/weekly', 'MASTER_MONDAY_DELIVERY_POINTER.json', accept=lambda p, v: trusted_weekly_pointer(r, p, v), order=lambda p: weekly_folder(r, p));health = latest(r/'research/architecture_health')
    accepted = latest(r/'research/data_ping_bridge/accepted'); experiment = direct(r/'research/experiment_lifecycle/LATEST_EXPERIMENT_REGISTRY.json'); dispatch = direct(r/'research/experiment_lifecycle/LATEST_EXPERIMENT_DISPATCH_MANIFEST.json'); receipt_sync = direct(r/'research/experiment_lifecycle/LATEST_EXPERIMENT_RECEIPT_SYNC.json'); remediation = direct(r/'research/remediation/LATEST_REMEDIATION_QUEUE.json'); codex = direct(r/'research/remediation/LATEST_CODEX_READY_TASKS.json')
    incident_state = incident_resolution_state(r)
    incidents = incident_state['open_incidents']
    backlog = forecast_backlog(r/'research/api_agent/forecast_candidates/PENDING')

    def ptr(row):
        _, p, v = row
        return None if p is None else {'path': str(p), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}

    pointers = {'latest_capture': ptr(cap), 'latest_director_output': ptr(director), 'latest_weekly_output': ptr(weekly), 'health': ptr(health), 'latest_accepted_data_ping': ptr(accepted), 'experiment_registry': ptr(experiment), 'experiment_dispatch': ptr(dispatch), 'experiment_receipt_sync': ptr(receipt_sync), 'remediation_queue': ptr(remediation), 'codex_ready_tasks': ptr(codex)}
    handoff = {
        'contract': 'LATEST_HANDOFF_v2',
        'generated_at_utc': now.isoformat().replace('+00:00', 'Z'),
        'pointers': pointers,
        'open_incidents': incidents,
        'incident_file_count': incident_state['incident_file_count'],
        'resolved_incident_count': incident_state['resolved_incident_count'],
        'incident_resolution_receipt_count': incident_state['resolution_receipt_count'],
        'invalid_incident_resolution_receipts': incident_state['invalid_resolution_receipts'],
        'open_incidents_truncated': incident_state['open_incidents_truncated'],
        'pending_forecast_candidates': backlog['actionable_paths'],
        'quarantined_legacy_forecast_candidates': backlog['quarantined_legacy_paths'],
        'quarantined_non_pending_forecast_candidates': backlog['quarantined_non_pending_paths'],
        'pending_forecast_candidate_file_count': backlog['file_count'],
        'pending_forecast_candidate_distinct_count': backlog['distinct_candidate_count'],
        'pending_forecast_candidate_count': len(backlog['actionable_paths']),
        'quarantined_legacy_forecast_candidate_count': len(backlog['quarantined_legacy_paths']),
        'quarantined_non_pending_forecast_candidate_count': len(backlog['quarantined_non_pending_paths']),
        'duplicate_forecast_candidate_file_count': backlog['duplicate_file_count'],
        'malformed_forecast_candidate_files': backlog['malformed_paths'],
        'experiment_candidate_count': (experiment[2] or {}).get('candidate_count', 0),
        'codex_ready_task_count': len((codex[2] or {}).get('tasks', [])),
        'authority': 'READ_ONLY_ROUTING_SURFACE',
    }
    handoff['handoff_sha256'] = hashlib.sha256(canon(handoff)).hexdigest(); (r/'LATEST_HANDOFF.json').write_bytes(canon(handoff))
    lines = [
        '# LATEST HANDOFF', '',
        f"Generated: {handoff['generated_at_utc']}",
        f"Hash: `{handoff['handoff_sha256']}`", '',
    ] + [f"- **{k}**: `{(v or {}).get('path', 'UNAVAILABLE')}`" for k, v in handoff['pointers'].items()] + [
        '',
        f"Open incidents: {len(incidents)} of {handoff['incident_file_count']} incident files",
        f"Resolved incidents with valid receipts: {handoff['resolved_incident_count']}",
        f"Invalid incident resolution receipts: {len(handoff['invalid_incident_resolution_receipts'])}",
        f"Pending forecast candidates: {handoff['pending_forecast_candidate_count']} distinct actionable",
        f"Pending candidate files scanned: {handoff['pending_forecast_candidate_file_count']}",
        f"Legacy candidates quarantined: {handoff['quarantined_legacy_forecast_candidate_count']}",
        f"Duplicate candidate files excluded: {handoff['duplicate_forecast_candidate_file_count']}",
        f"Experiment candidates: {handoff['experiment_candidate_count']}",
        f"Codex-ready tasks: {handoff['codex_ready_task_count']}",
    ]
    (r/'LATEST_HANDOFF.md').write_text('\n'.join(lines) + '\n')

    captures = []
    for p in (r/'03_DAILY_CAPTURE_LOGS/captures').rglob('*.json') if (r/'03_DAILY_CAPTURE_LOGS/captures').exists() else []:
        v = load(p)
        if v: captures.append(v)
    owners = {}
    for c in captures:
        for o in c.get('owners', []):
            key = o.get('owner_id'); owners.setdefault(key, [0, 0]); owners[key][1] += 1; owners[key][0] += int(o.get('status') == 'PASS')
    out = r/'03_DAILY_CAPTURE_LOGS/weekly/RELIABILITY_LEDGER.csv'; out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', newline='') as f:
        w = csv.writer(f); w.writerow(['generated_at_utc', 'owner_id', 'pass_count', 'observation_count', 'pass_rate'])
        for k, (p, n) in sorted(owners.items()): w.writerow([handoff['generated_at_utc'], k, p, n, round(p/n, 6) if n else 0])
    print(json.dumps({'status': 'PASS', 'handoff_sha256': handoff['handoff_sha256'], 'owners': len(owners), 'pending_forecast_candidates': handoff['pending_forecast_candidate_count'], 'legacy_quarantined': handoff['quarantined_legacy_forecast_candidate_count'], 'duplicate_files_excluded': handoff['duplicate_forecast_candidate_file_count'], 'experiment_candidates': handoff['experiment_candidate_count'], 'codex_ready_tasks': handoff['codex_ready_task_count']}, sort_keys=True))


if __name__ == '__main__':
    main()
