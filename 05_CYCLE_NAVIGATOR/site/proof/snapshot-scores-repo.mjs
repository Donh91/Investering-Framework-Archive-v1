/**
 * Record the public CycleNavigator-scores repository history as a small, static snapshot.
 *
 * The Pages job checks out only this repository, so the proof page cannot read the scores
 * repository at build time. This script is run by hand against a local read-only clone and
 * its output (scores-repo-trail.json) is committed. The page always shows the capture date
 * and never presents the snapshot as live.
 *
 *   node snapshot-scores-repo.mjs <path-to-clone> [--captured-at 2026-12-02T07:00:00Z] [--out file]
 *
 * Read-only: only `git log`, `git ls-files` and file reads. Nothing is fetched or written
 * in the clone. The output carries no repository owner name.
 */
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {readFile, writeFile} from 'node:fs/promises';
import {dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

export const TRAIL_CONTRACT = 'CN_PUBLIC_SCORES_REPO_TRAIL_SNAPSHOT_v1';
export const SCORES_REPOSITORY = 'CycleNavigator-scores';
const SCORECARD = /^scores\/(20\d{2})\/(W(?:0[1-9]|[1-4]\d|5[0-3]))\/CN(\d{1,4})\/CANONICAL_PUBLIC_SCORECARD\.json$/;

const git = (clone, args) => execFileSync('git', ['-C', clone, ...args], {encoding: 'utf8', maxBuffer: 32 * 1024 * 1024});
const utc = value => new Date(value).toISOString().replace('.000Z', 'Z');

export async function snapshotScoresRepo(clone, {capturedAt = new Date()} = {}) {
  const head = git(clone, ['rev-parse', 'HEAD']).trim();
  // One record per commit, newest first: hash, committer date, subject, then the changed paths.
  const raw = git(clone, ['log', '--format=%x1e%H%x1f%cI%x1f%s', '--name-status', '--no-renames']);
  const added = new Map();
  const commits = raw.split('\x1e').filter(Boolean).map(block => {
    const [header, ...lines] = block.split('\n');
    const [commit, date, subject] = header.split('\x1f');
    const changes = lines.map(line => line.split('\t')).filter(parts => parts.length === 2 && parts[1]);
    for (const [status, path] of changes) if (status === 'A') added.set(path, {commit, date});
    return {commit, committed_utc: utc(date), subject, files_changed: changes.length};
  });
  const files = git(clone, ['ls-files']).split('\n').filter(Boolean).sort();
  const scorecards = [];
  for (const path of files) {
    const match = SCORECARD.exec(path);
    if (!match) continue;
    const bytes = await readFile(resolve(clone, path));
    const first = added.get(path);
    scorecards.push({
      public_issue_number: Number(match[3]),
      forecast_week: match[1] + '-' + match[2],
      file: path,
      sha256: createHash('sha256').update(bytes).digest('hex'),
      added_commit: first ? first.commit : null,
      added_utc: first ? utc(first.date) : null,
    });
  }
  scorecards.sort((a, b) => a.public_issue_number - b.public_issue_number);
  const readme = await readFile(resolve(clone, 'README.md'), 'utf8').catch(() => '');
  const banner = /^\*\*([^*\n]{8,160})\*\*\s*$/m.exec(readme);
  const proof = /\*\*Independent proof:\s*([A-Z_]{3,40})\.?\*\*/.exec(readme);
  const times = commits.map(c => c.committed_utc).sort();
  return {
    contract: TRAIL_CONTRACT,
    repository: SCORES_REPOSITORY,
    captured_at_utc: utc(capturedAt),
    head_commit: head,
    commit_count: commits.length,
    first_commit_utc: times[0] ?? null,
    last_commit_utc: times[times.length - 1] ?? null,
    tracked_file_count: files.length,
    contents: {
      scorecards: scorecards.length,
      forecast_freezes: files.filter(f => /^forecasts\/.*_FREEZE\.json$/.test(f)).length,
      source_receipts: files.filter(f => f.startsWith('v2/source-receipts/')).length,
      verification_scripts: files.filter(f => /^verify\/(?!test_).*\.py$/.test(f)).length,
    },
    self_declared_status: banner ? banner[1].trim() : null,
    self_declared_independent_proof: proof ? proof[1] : null,
    commits,
    scorecards,
  };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const clone = args.find(a => !a.startsWith('--') && args[args.indexOf(a) - 1] !== '--captured-at' && args[args.indexOf(a) - 1] !== '--out');
  const option = name => (args.includes(name) ? args[args.indexOf(name) + 1] : undefined);
  if (!clone) {
    console.error('usage: node snapshot-scores-repo.mjs <path-to-clone> [--captured-at ISO] [--out file]');
    process.exit(2);
  }
  const capturedAt = option('--captured-at') ? new Date(option('--captured-at')) : new Date();
  const out = option('--out') || resolve(dirname(fileURLToPath(import.meta.url)), 'scores-repo-trail.json');
  const trail = await snapshotScoresRepo(resolve(clone), {capturedAt});
  await writeFile(out, JSON.stringify(trail, null, 2) + '\n');
  console.log(JSON.stringify({contract: trail.contract, commits: trail.commit_count, scorecards: trail.scorecards.length,
    last_commit_utc: trail.last_commit_utc, out}));
}
