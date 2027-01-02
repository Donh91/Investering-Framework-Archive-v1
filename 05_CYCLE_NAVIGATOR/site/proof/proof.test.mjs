/**
 * Public proof page (/proof/) · deterministic builder and renderer tests.
 * Every case builds a small throwaway repository on disk, so the readers run on real files:
 * normal history, short history, missing source, malformed source, and weeks that are not
 * yet complete. No network, no dist needed.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync, spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {access, mkdir, mkdtemp, readFile, readdir, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {buildProofData, readChallenger, readPublicScorecard, readPullbackReadback, readScoresTrail, isoMonday,
  FORBIDDEN_IN_DATA, PROOF_CONTRACT} from './proof-data.mjs';
import {renderProofHtml, NAVIGATOR_COPY, SMALL_N, daNumber, daDate, daDateTime, daPeriod, daWeek, sig4} from './proof-render.mjs';
import {buildProofPage} from './build-proof.mjs';
import {snapshotScoresRepo} from './snapshot-scores-repo.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const NOW = Date.parse('2026-12-02T07:00:00Z');
const DURING_W45 = Date.parse('2026-11-04T07:00:00Z');
const AFTER_W45 = Date.parse('2026-11-10T07:00:00Z');
const sha = text => createHash('sha256').update(text).digest('hex');
const quiet = {log() {}, warn() {}};

/* ----- fixture repository ----- */

const weekLabel = n => '2026-W' + String(n).padStart(2, '0');
function scorecard(issue, wk, overrides = {}) {
  return {contract: 'CN_PUBLIC_WEEKLY_SCORECARD_v1', authority: 'PUBLIC_FORECAST_ACCOUNTABILITY_ONLY_NO_PORTFOLIO_AUTHORITY',
    public_issue_number: issue, forecast_week: weekLabel(wk), outcome_week: weekLabel(wk), status: 'FINAL_DUAL_TRACK',
    combined_score: null, combined_score_status: 'NOT_DEFINED', market_structure_status: 'ANALYSIS_ONLY_NOT_SCORED',
    frozen_claim_precision: {score: 50, scored_parameter_count: 2, parameter_coverage_pct: 16.666667},
    price_range_precision: {score: 44 + issue, btc_score: 45 + issue, eth_score: 43 + issue, actuals_hourly_coverage: 168,
      formula: '70pct_containment_plus_30pct_jaccard', scoring_valid_from_utc: '2026-10-26T10:00:00Z',
      intraday_window_scores: {day_1_2: 34 + issue, day_3_4: 44 + issue, day_5_7: 54 + issue},
      rows: ['day_1_2', 'day_3_4', 'day_5_7'].flatMap(window => [
        {asset: 'BTC', window, forecast_low: 59000.5, forecast_high: 62000, actual_low: 58000, actual_high: 63000.25, score: 45.5},
        {asset: 'ETH', window, forecast_low: 1650.1, forecast_high: 1750, actual_low: 1600, actual_high: 1800.55, score: 46.25}])},
    ...overrides};
}
/**
 * weeks: [{issue, wk, card?:object|string(raw bytes), held?:string[], missed?:string[]}], the last is the open week
 * (it gets a lineage row and a package, and a scorecard only if `card` is given).
 * settled: {issue, wk, score?} is the index's latest_completed_score; score null leaves price_range_score out of the index.
 */
async function makeRepo({weeks, settled, series, pullback, omit = []}) {
  const root = await mkdtemp(join(tmpdir(), 'cn-proof-'));
  const put = async (rel, value) => {
    await mkdir(dirname(join(root, rel)), {recursive: true});
    await writeFile(join(root, rel), typeof value === 'string' ? value : JSON.stringify(value, null, 2) + '\n');
  };
  const open = weeks[weeks.length - 1];
  const closed = weeks.slice(0, -1);
  const last = settled || closed[closed.length - 1];
  const lineage = weeks.map(w => ({public_issue_number: w.issue, forecast_week: weekLabel(w.wk), machine_issue_number: w.issue + 1,
    machine_week_dir: '05_CYCLE_NAVIGATOR/weekly/2026/W' + String(w.wk).padStart(2, '0')}));
  if (!omit.includes('series')) await put('05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json', series !== undefined ? series : {
    contract: 'CN_PUBLIC_SERIES_INDEX_v1',
    current_public_projection: {public_issue_number: open.issue, forecast_week: weekLabel(open.wk)},
    latest_completed_score: last ? {public_issue_number: last.issue, forecast_week: weekLabel(last.wk), status: 'FINAL_DUAL_TRACK',
      ...(last.score === null ? {} : {price_range_score: last.score ?? 44 + last.issue})} : {public_issue_number: 0, forecast_week: '2026-W01'},
    recent_lineage: lineage});
  for (const w of weeks) {
    const dir = '05_CYCLE_NAVIGATOR/weekly/2026/W' + String(w.wk).padStart(2, '0');
    // The package of week N evaluates the issue before it (N-1): strengths and misses.
    const previous = weeks.find(x => x.issue === w.issue - 1);
    await put(dir + '/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json', {issue_number: w.issue + 1, previous_issue_number: w.issue,
      evaluation: {strengths: previous?.held ?? ['held A for ' + (w.issue - 1), 'held B', 'held C (third line is never shown)'],
        misses: previous?.missed ?? ['missed A for ' + (w.issue - 1), '', 'missed B']}});
    const file = '05_CYCLE_NAVIGATOR/public_scorecards/2026/W' + String(w.wk).padStart(2, '0') + '/CN' + w.issue + '_PUBLIC_SCORECARD.json';
    if (w === open ? w.card !== undefined : w.card !== null) await put(file, w.card !== undefined ? w.card : scorecard(w.issue, w.wk));
  }
  if (omit.includes('scorecards')) await rm(join(root, '05_CYCLE_NAVIGATOR/public_scorecards'), {recursive: true, force: true});
  if (pullback !== null) await put('04_MARKET_LEARNING/handlekompas/research/rolling_14d/daily/2026/12/02/2026-12-02_ROLLING14.json',
    pullback !== undefined ? pullback : rolling());
  return root;
}
const horizon = (n, matured, hits, pending = n - matured, unknown = 0) => ({new_warning_or_escalation_n: n, matured_n: matured, hit_n: hits,
  false_alarm_n: matured - hits, pending_n: pending, unknown_n: unknown, hit_rate_descriptive: matured ? hits / matured : null, warning_skill_or_edge: null});
function rolling({n = 4, horizons, generated = '2026-12-02T04:50:24Z', thresholds, shadow = {}} = {}) {
  return {contract: 'KOMPAS_ROLLING_14D_HISTORICAL_ACCOUNTABILITY_v1', scope: 'rolling14', research_only: true, automatic_model_reweighting: false,
    trade_permission: 'NONE', first_known_publication_verified: false, frozen_forecasts_unchanged: true,
    generated_at_utc: generated, copenhagen_date: '2026-12-02', window_start_utc: '2026-11-18T04:50:24Z', window_end_utc: '2026-12-02T04:50:24Z',
    all_issuances: {forecasts: n + 6},
    pullback_warning_timebox_shadow: {contract: 'PULLBACK_RADAR_TIMEBOX_SHADOW_v1', new_warning_or_escalation_events: n,
      first_known_publication_verified: false, prospective_holdout_completed: false, automatic_model_reweighting: false, trade_permission: 'NONE',
      repeated_elevated_count_is_not_warning_success: true, expired_alert_cannot_be_credited_from_later_drop: true,
      false_negative_recall_unknown_without_matched_no_alert_grid: true, economically_executable_edge: null, calibrated_probability: null,
      thresholds: thresholds || {'12h': {horizon_hours: 12, btc_close_decline_pct: -1.5}, '24h': {horizon_hours: 24, btc_close_decline_pct: -2.5},
        '72h': {horizon_hours: 72, btc_close_decline_pct: -4.0}},
      horizons: horizons || {'12h': horizon(n, 3, 2), '24h': horizon(n, 3, 1), '72h': horizon(n, 2, 2, 1, 1)},
      warning_state_counts: {NEW_WARNING: n, REPEAT_STATE_NOT_NEW_WARNING: 6}, ...shadow}};
}
const THREE = [{issue: 29, wk: 42}, {issue: 30, wk: 43}, {issue: 31, wk: 44}, {issue: 32, wk: 45}];
async function build(repo, extra = {}) {
  const root = await makeRepo(repo);
  try {
    const data = await buildProofData({repoRoot: root, now: NOW, challengerPath: join(here, 'fixtures/challenger-a-public.json'),
      trailPath: join(here, 'scores-repo-trail.json'), ...extra});
    return {data, html: renderProofHtml(data), root};
  } finally { if (!extra.keep) await rm(root, {recursive: true, force: true}); }
}
/** Text a reader sees: no tags, no attributes. `quotes:false` also drops the source's own sentences and the definition. */
/** The pullback card only, from its opening tag to the next card. */
const pullbackSection = html => html.slice(html.indexOf('id="pullback"'), html.indexOf('id="challenger"'));
function visible(html, {quotes = true} = {}) {
  let out = html.replace(/<head>[\s\S]*?<\/head>/, '');
  if (!quotes) out = out.replace(/<(\w+)[^>]*\sdata-(?:source-text|definition)\b[^>]*>[\s\S]*?<\/\1>/g, ' ');
  return out.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
}

/* ----- 1. completed weeks ----- */

test('normal history: every completed, scored week is shown newest first with the source’s held and missed lines', async () => {
  const {data, html} = await build({weeks: THREE}, {now: DURING_W45});
  const block = data.completed_weeks;
  assert.equal(block.state, 'OK');
  assert.equal(block.n, 3);
  assert.deepEqual(block.weeks.map(w => w.public_issue_number), [31, 30, 29]);
  assert.deepEqual(data.open_issue, {public_issue_number: 32, forecast_week: '2026-W45', week_ended: false});
  const w31 = block.weeks[0];
  assert.equal(w31.price_range_score, 75);
  assert.equal(w31.btc_score, 76);
  assert.deepEqual(w31.windows, [{id: 'day_1_2', score: 65}, {id: 'day_3_4', score: 75}, {id: 'day_5_7', score: 85}]);
  assert.equal(w31.rows.length, 6);
  assert.equal(w31.hourly_coverage, 168);
  assert.deepEqual(w31.frozen_claims, {score: 50, scored: 2, total: 12});
  // Published rule: the next issue's evaluation, first two non-empty lines of each list, verbatim.
  assert.deepEqual(w31.held_up, ['held A for 31', 'held B']);
  assert.deepEqual(w31.missed, ['missed A for 31', 'missed B']);
  assert.deepEqual(w31.evaluated_in, {public_issue_number: 32, forecast_week: '2026-W45'});
  assert.deepEqual(w31.period, {start: '2026-10-26', end: '2026-11-01'});
  assert.equal(w31.source.artifact, 'CN31_PUBLIC_SCORECARD.json');
  assert.match(w31.source.sha256, /^[a-f0-9]{64}$/);
  assert.equal(block.source.latest_week_ended, '2026-11-01');
  // Rendered: three week rows, the newest open, the open week named as excluded.
  assert.equal((html.match(/<details class="week"/g) || []).length, 3);
  assert.match(html, /<details class="week" id="cn-31" open/);
  assert.doesNotMatch(html, /id="cn-30" open/);
  assert.doesNotMatch(html, /<details class="week" id="cn-32"/);
  assert.match(visible(html), /CN #32 · uge 45, 2026 · Ikke scoret endnu\. Ugen er i gang/);
  assert.match(visible(html), /3 afsluttede uger med Price Range-præcision \(CN #29–#31\)/);
  assert.match(html, /held A for 31/);
  assert.doesNotMatch(html, /third line is never shown/);
});

test('short history: one completed week is shown and called a short history', async () => {
  const {data, html} = await build({weeks: [{issue: 31, wk: 44}, {issue: 32, wk: 45}]});
  assert.equal(data.completed_weeks.n, 1);
  assert.match(visible(html), /1 afsluttet uge med Price Range-præcision \(CN #31\)/);
  assert.match(visible(html), /Kort historik: 1 uge er for lidt til at se et mønster/);
  assert.equal((html.match(/<details class="week"/g) || []).length, 1);
});

test('no completed week yet: an honest empty state, no figures', async () => {
  const legacy = {contract: 'CN_PUBLIC_WEEKLY_SCORECARD_v1', public_issue_number: 31, forecast_week: '2026-W44', status: 'FINAL_PUBLISHED_LEGACY'};
  const {data, html} = await build({weeks: [{issue: 31, wk: 44, card: legacy}, {issue: 32, wk: 45}], series: {contract: 'CN_PUBLIC_SERIES_INDEX_v1',
    current_public_projection: {public_issue_number: 32, forecast_week: '2026-W45'},
    latest_completed_score: {public_issue_number: 31, forecast_week: '2026-W44'}, recent_lineage: []}});
  assert.equal(data.completed_weeks.state, 'EMPTY');
  assert.deepEqual(data.completed_weeks.excluded.no_price_range_score, [31]);
  assert.match(visible(html), /Ingen afsluttede uger med Price Range-score endnu/);
  assert.doesNotMatch(html, /data-figure="price-range"/);
});

test('a week that is not yet complete is excluded: the open week, a week still running, a non-final card, an unsettled week', async () => {
  // (a) The open issue already has a FINAL-looking scorecard on disk: still excluded.
  let r = await build({weeks: [{issue: 30, wk: 43}, {issue: 31, wk: 44}, {issue: 32, wk: 45, card: scorecard(32, 45)}]});
  assert.deepEqual(r.data.completed_weeks.weeks.map(w => w.public_issue_number), [31, 30]);
  assert.deepEqual(r.data.completed_weeks.excluded.not_complete, [32]);
  assert.doesNotMatch(r.html, /CN #32 · uge 45, 2026<\/span><span class="week-score"/);
  // (b) The series index claims W45 is settled while the ISO week is still running on the build clock. Only the
  // build-clock guard stands between CN32 and the page here: it is FINAL, settled by the index and before the open issue.
  assert.equal(isoMonday('2026-W45') + 7 * 86400000 > DURING_W45, true);
  const running = [{issue: 30, wk: 43}, {issue: 31, wk: 44}, {issue: 32, wk: 45}, {issue: 33, wk: 46}];
  r = await build({weeks: running, settled: {issue: 32, wk: 45, score: null}}, {now: DURING_W45});
  assert.equal(r.data.completed_weeks.state, 'OK');
  assert.deepEqual(r.data.completed_weeks.weeks.map(w => w.public_issue_number), [31, 30]);
  assert.deepEqual(r.data.completed_weeks.excluded.not_complete, [32]);
  // With the index's score present the newest shown week no longer matches it, so the block is hidden instead.
  r = await build({weeks: running, settled: {issue: 32, wk: 45}}, {now: DURING_W45});
  assert.deepEqual(r.data.completed_weeks, {state: 'UNAVAILABLE', reason: 'SERIES_SCORECARD_MISMATCH'});
  // Once W45 is over on the build clock, the same files show CN32.
  r = await build({weeks: running, settled: {issue: 32, wk: 45}}, {now: AFTER_W45});
  assert.deepEqual(r.data.completed_weeks.weeks.map(w => w.public_issue_number), [32, 31, 30]);
  // (c) A provisional (non-FINAL) scorecard is not a completed week.
  r = await build({weeks: [{issue: 30, wk: 43, card: scorecard(30, 43, {status: 'PROVISIONAL_LIVE'})}, {issue: 31, wk: 44}, {issue: 32, wk: 45}]});
  assert.deepEqual(r.data.completed_weeks.weeks.map(w => w.public_issue_number), [31]);
  assert.deepEqual(r.data.completed_weeks.excluded.not_complete, [30]);
  // (d) A scorecard newer than the series index's settled week is not shown until the index attests it.
  r = await build({weeks: [{issue: 29, wk: 42}, {issue: 30, wk: 43}, {issue: 31, wk: 44}, {issue: 32, wk: 45}], settled: {issue: 30, wk: 43}});
  assert.deepEqual(r.data.completed_weeks.weeks.map(w => w.public_issue_number), [30, 29]);
  assert.deepEqual(r.data.completed_weeks.excluded.not_complete, [31]);
});

test('the open issue is never shown, even when the index settles it and its week is over: each half of the guard holds', async () => {
  // Every case runs after W45 has ended and the index settles CN32/W45 (score left out, so the readers' own
  // exclusion is what the test sees). Only the open-issue guard can keep CN32 off the page.
  const settled = {issue: 32, wk: 45, score: null};
  const cases = [
    // The index names CN32/W45 as both the open projection and the latest settled week: issue and week both equal.
    [{issue: 30, wk: 43}, {issue: 31, wk: 44}, {issue: 32, wk: 45, card: scorecard(32, 45)}],
    // The open issue is later (CN33) but in the same week: only the week half excludes CN32.
    [{issue: 30, wk: 43}, {issue: 31, wk: 44}, {issue: 32, wk: 45}, {issue: 33, wk: 45}],
    // The open week is later (W46) but has the same issue number: only the issue half excludes CN32.
    [{issue: 30, wk: 43}, {issue: 31, wk: 44}, {issue: 32, wk: 45}, {issue: 32, wk: 46}],
  ];
  for (const weeks of cases) {
    const r = await build({weeks, settled}, {now: AFTER_W45});
    assert.equal(r.data.completed_weeks.state, 'OK', JSON.stringify(weeks));
    assert.deepEqual(r.data.completed_weeks.weeks.map(w => w.public_issue_number), [31, 30], JSON.stringify(weeks));
    assert.deepEqual(r.data.completed_weeks.excluded.not_complete, [32], JSON.stringify(weeks));
    assert.doesNotMatch(r.html, /<details class="week" id="cn-32"/);
  }
  // The realistic form of the first case: with the index's score present the block is hidden, never shown with CN32.
  const r = await build({weeks: cases[0], settled: {issue: 32, wk: 45}}, {now: AFTER_W45});
  assert.deepEqual(r.data.completed_weeks, {state: 'UNAVAILABLE', reason: 'SERIES_SCORECARD_MISMATCH'});
});

test('an open week that has ended but is not yet scored is said so, not called unfinished', async () => {
  let r = await build({weeks: THREE}, {now: DURING_W45});
  assert.equal(r.data.open_issue.week_ended, false);
  assert.match(r.html, /data-open-week="running"/);
  r = await build({weeks: THREE}, {now: AFTER_W45});
  assert.deepEqual(r.data.open_issue, {public_issue_number: 32, forecast_week: '2026-W45', week_ended: true});
  const text = visible(r.html);
  assert.match(text, /CN #32 · uge 45, 2026 · Ikke scoret endnu\. Ugen er afsluttet\./);
  assert.doesNotMatch(text, /den er ikke afsluttet/);
  assert.deepEqual(r.data.completed_weeks.weeks.map(w => w.public_issue_number), [31, 30, 29]);
});

test('window scores are shown for a week whose source has no per-row ranges', async () => {
  const {rows, ...noRows} = scorecard(30, 43).price_range_precision;
  assert.equal(rows.length, 6);
  const {data, html} = await build({weeks: [{issue: 30, wk: 43, card: scorecard(30, 43, {price_range_precision: noRows})}, {issue: 31, wk: 44}, {issue: 32, wk: 45}]});
  const w30 = data.completed_weeks.weeks.find(w => w.public_issue_number === 30);
  assert.deepEqual([w30.rows.length, w30.windows.map(w => w.score)], [0, [64, 74, 84]]);
  const detail = html.slice(html.indexOf('id="cn-30"'), html.indexOf('</details>', html.indexOf('id="cn-30"')));
  assert.doesNotMatch(detail, /rows-table/);
  const text = visible(detail);
  assert.match(text, /Scorede rækker Ingen rækker i kilden/);
  assert.match(text, /Pr\. vindue Dag 1–2 vinduets score 64 Dag 3–4 vinduets score 74 Dag 5–7 vinduets score 84/);
  // A week with rows keeps the row table and says how many rows.
  const w31 = html.slice(html.indexOf('id="cn-31"'), html.indexOf('</details>', html.indexOf('id="cn-31"')));
  assert.match(w31, /rows-table/);
  assert.match(visible(w31), /Scorede rækker 6 rækker \(BTC og ETH × 3 vinduer\)/);
});

test('legacy cards without a Price Range score are counted and left out, never shown as zero', async () => {
  const legacy = {contract: 'CN_PUBLIC_WEEKLY_SCORECARD_v1', public_issue_number: 29, forecast_week: '2026-W42', status: 'FINAL_PUBLISHED_LEGACY',
    published_precision: {overall_display: 93}};
  const {data, html} = await build({weeks: [{issue: 29, wk: 42, card: legacy}, {issue: 30, wk: 43}, {issue: 31, wk: 44}, {issue: 32, wk: 45}]});
  assert.deepEqual(data.completed_weeks.weeks.map(w => w.public_issue_number), [31, 30]);
  assert.deepEqual(data.completed_weeks.excluded.no_price_range_score, [29]);
  assert.match(visible(html), /1 ældre udgave \(CN #29\) har ingen Price Range-score i kilden og vises ikke/);
  assert.doesNotMatch(html, /\b93\b/);
});

test('missing source: no scorecards or no series index hides the block with an honest line', async () => {
  for (const omit of [['scorecards'], ['series']]) {
    const {data, html} = await build({weeks: THREE, omit});
    assert.equal(data.completed_weeks.state, 'UNAVAILABLE');
    assert.match(visible(html), /Ikke tilgængelig: afsluttede uger\./);
    assert.match(visible(html), /Mangler er ikke nul/);
    assert.doesNotMatch(html, /data-figure="price-range"|data-figure="weeks-n"|<details class="week"/);
    // The other blocks still stand on their own sources.
    assert.equal(data.pullback.state, 'OK');
    assert.equal(data.challenger_a.state, 'OK');
  }
});

test('malformed source: a broken scorecard is left out and counted; a broken index or a blended score hides the block', async () => {
  let r = await build({weeks: [{issue: 29, wk: 42, card: '{not json'}, {issue: 30, wk: 43}, {issue: 31, wk: 44}, {issue: 32, wk: 45}]});
  assert.deepEqual(r.data.completed_weeks.weeks.map(w => w.public_issue_number), [31, 30]);
  assert.equal(r.data.completed_weeks.excluded.unreadable, 1);
  assert.match(visible(r.html), /1 scorekort kunne ikke læses og er udeladt\. Mangler er ikke nul/);
  // Wrong identity (file says CN30, body says CN99), out-of-range score, malformed rows: all unreadable.
  // The two identity cases below are valid cards on their own, so only the file/body identity check rejects them.
  const wrongIssue = scorecard(99, 43, {price_range_precision: scorecard(30, 43).price_range_precision}), wrongWeek = scorecard(30, 42);
  for (const card of [wrongIssue, wrongWeek]) assert.equal(readPublicScorecard(card).state, 'OK');
  for (const card of [wrongIssue, wrongWeek, scorecard(99, 43), scorecard(30, 43, {price_range_precision: {score: 140}}),
    scorecard(30, 43, {price_range_precision: {score: 50, rows: [{asset: 'DOGE', window: 'day_1_2', score: 10}]}}),
    scorecard(30, 43, {contract: 'SOMETHING_ELSE'})]) {
    r = await build({weeks: [{issue: 30, wk: 43, card}, {issue: 31, wk: 44}, {issue: 32, wk: 45}]});
    assert.deepEqual(r.data.completed_weeks.weeks.map(w => w.public_issue_number), [31]);
    assert.equal(r.data.completed_weeks.excluded.unreadable, 1);
  }
  // A combined score is not defined by the source. A number there is a blend and is refused.
  assert.deepEqual(readPublicScorecard(scorecard(31, 44, {combined_score: 70})), {state: 'INVALID', why: 'combined_score'});
  for (const series of ['{broken', {contract: 'CN_PUBLIC_SERIES_INDEX_v1', current_public_projection: {public_issue_number: 'x'}}, []]) {
    r = await build({weeks: THREE, series});
    assert.equal(r.data.completed_weeks.state, 'UNAVAILABLE');
    assert.doesNotMatch(r.html, /data-figure="price-range"/);
  }
});

test('sources that disagree hide the block: series index against scorecard, and the public snapshot against both', async () => {
  let r = await build({weeks: THREE, settled: {issue: 31, wk: 44, score: 12.34}});
  assert.deepEqual(r.data.completed_weeks, {state: 'UNAVAILABLE', reason: 'SERIES_SCORECARD_MISMATCH'});
  const dir = await mkdtemp(join(tmpdir(), 'cn-proof-latest-'));
  const snapshot = (overrides = {}) => ({latest_completed_forecast: {contract: 'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1', public_issue_number: 31,
    forecast_week: '2026-W44', status: 'FINAL_DUAL_TRACK', price_range_score: 75, held_up: ['held A for 31', 'held B'], missed: ['missed A for 31', 'missed B'], ...overrides}});
  const path = join(dir, 'latest.json');
  await writeFile(path, JSON.stringify(snapshot()));
  r = await build({weeks: THREE}, {latestSnapshotPath: path});
  assert.equal(r.data.completed_weeks.state, 'OK');
  for (const change of [{price_range_score: 70}, {public_issue_number: 30}, {held_up: ['something else']}]) {
    await writeFile(path, JSON.stringify(snapshot(change)));
    r = await build({weeks: THREE}, {latestSnapshotPath: path});
    assert.deepEqual(r.data.completed_weeks, {state: 'UNAVAILABLE', reason: 'PUBLIC_SNAPSHOT_MISMATCH'});
  }
  await rm(dir, {recursive: true, force: true});
});

test('first weekly freeze before settlement keeps verified history and withholds only the omitted evaluation', async t => {
  // #32 is open. #31 has a package evaluating #30, but its own score is still pending.
  const root = await makeRepo({weeks: [THREE[0], THREE[1], {...THREE[2], card: null}, THREE[3]], settled: THREE[1]});
  t.after(() => rm(root, {recursive: true, force: true}));
  const index = join(root, '05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json');
  const series = JSON.parse(await readFile(index, 'utf8'));
  const latestSnapshotPath = join(root, 'latest.json');
  const latest = {schema: 'CN_PUBLIC_SNAPSHOT_V2',
    public_series: {contract: series.contract, current_public_projection: series.current_public_projection,
      latest_site_freeze: {...series.current_public_projection, semantics: 'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD'},
      latest_completed_score: series.latest_completed_score},
    latest_completed_forecast: {contract: 'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1', ...series.latest_completed_score,
      exact_ledger_issue: 30, held_up: [], missed: []}};
  const read = async (x = latest, now = DURING_W45) => {
    await writeFile(latestSnapshotPath, JSON.stringify(x));
    return buildProofData({repoRoot: root, now, latestSnapshotPath});
  };
  const data = await read();
  assert.equal(data.completed_weeks.state, 'OK');
  assert.deepEqual(data.completed_weeks.weeks.map(w => w.public_issue_number), [30, 29]);
  assert.equal(data.open_issue.public_issue_number, 32);
  const [last, older] = data.completed_weeks.weeks;
  assert.equal(last.price_range_score, 74);
  assert.deepEqual([last.held_up, last.missed, last.evaluated_in], [[], [], null]);
  assert.equal(older.held_up[0], 'held A for 29');
  assert.doesNotMatch(renderProofHtml(data), /held A for 30|missed A for 30|<details class="week" id="cn-3[12]"/);
  const reject = async (x, now) => assert.deepEqual((await read(x, now)).completed_weeks,
    {state: 'UNAVAILABLE', reason: 'PUBLIC_SNAPSHOT_MISMATCH'});
  const receipt = latest.latest_completed_forecast;
  for (const change of [{held_up: ['held A for 30', 'held B']}, {missed: ['other']}, {exact_ledger_issue: 31},
    {status: 'FINAL'}, {price_range_score: 0}, {price_range_score: 74.0000001}, {forecast_week: '2025-W43'}, {public_issue_number: 29}])
    await reject({...latest, latest_completed_forecast: {...receipt, ...change}});
  const pub = latest.public_series;
  for (const change of [{contract: 'wrong'}, {latest_site_freeze: null}, {current_public_projection: pub.latest_completed_score},
    {latest_completed_score: {...pub.latest_completed_score, price_range_score: 73}}])
    await reject({...latest, public_series: {...pub, ...change}});
  await reject({...latest, schema: 'wrong'});
  await reject(latest, isoMonday('2026-W45') - 1);
  await reject(latest, isoMonday('2026-W46'));
  for (const lineage of [[...series.recent_lineage, series.recent_lineage[2]], series.recent_lineage.slice(0, -1),
    series.recent_lineage.map(r => r.public_issue_number === 31 ? {...r, forecast_week: '2025-W44'} : r)]) {
    await writeFile(index, JSON.stringify({...series, recent_lineage: lineage}));
    await reject(latest);
  }
});

test('held and missed come only from the package that evaluates exactly that issue', async () => {
  // Break the lineage for the open week: its package no longer names issue 31 as the one it evaluates.
  const root = await makeRepo({weeks: THREE});
  await writeFile(join(root, '05_CYCLE_NAVIGATOR/weekly/2026/W45/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json'),
    JSON.stringify({issue_number: 33, previous_issue_number: 30, evaluation: {strengths: ['wrong week'], misses: ['wrong week']}}));
  const data = await buildProofData({repoRoot: root, now: NOW});
  await rm(root, {recursive: true, force: true});
  const w31 = data.completed_weeks.weeks[0];
  assert.deepEqual([w31.held_up, w31.missed, w31.evaluated_in], [[], [], null]);
  const html = renderProofHtml(data);
  assert.doesNotMatch(html, /wrong week/);
  assert.match(visible(html), new RegExp(NAVIGATOR_COPY.noDetail));
});

/* ----- 2. pullback ----- */

test('pullback: hits and false alarms as counts with n, the definition and the period; never a rate', async () => {
  const {data, html} = await build({weeks: THREE});
  const p = data.pullback;
  assert.equal(p.state, 'OK');
  assert.deepEqual(p.horizons[0], {id: '12h', events: 4, matured: 3, hits: 2, false_alarms: 1, pending: 1, unknown: 0});
  assert.deepEqual(p.horizons[2], {id: '72h', events: 4, matured: 2, hits: 2, false_alarms: 0, pending: 1, unknown: 1});
  assert.equal(p.new_warnings, 4);
  assert.equal(p.edge, 'NOT_PROVEN');
  assert.deepEqual(p.period, {start_utc: '2026-11-18T04:50:24Z', end_utc: '2026-12-02T04:50:24Z'});
  assert.deepEqual(p.definition.map(d => d.btc_close_decline_pct), [-1.5, -2.5, -4]);
  assert.equal(p.source.artifact, '2026-12-02_ROLLING14.json');
  assert.equal(JSON.stringify(p).includes('hit_rate'), false, 'the source rate is never read or published');
  const text = visible(html);
  assert.match(text, /12 timer\s+2 træf · 1 falske alarmer · n = 3 modne\s+af 4 hændelser · 1 afventer · 0 ukendt/);
  assert.match(text, /Lille n: højst 3 modne advarsler pr\. horisont\. Det er for få til at vise en rate/);
  assert.match(text, /Periode: rullende 14 dage, 18\. nov\. 2026 til 2\. dec\. 2026, 04:50 UTC/);
  assert.match(text, /12 timer 1,5 %, 24 timer 2,5 %, 72 timer 4 %/);
  assert.match(text, /Videnskabelig edge\s+Ikke bevist/);
  // No rate anywhere: 2 of 3 would be 67 or 0,67.
  assert.doesNotMatch(visible(pullbackSection(html), {quotes: false}), /\b6[67]\b|0[,.]6[67]/);
  assert.match(html, /<rect class="hit"/);
  assert.match(html, /<rect class="false-alarm"/);
});

test('pullback: zero matured warnings is said plainly; a large n still shows counts only', async () => {
  const zero = {'12h': horizon(0, 0, 0), '24h': horizon(0, 0, 0), '72h': horizon(0, 0, 0)};
  let r = await build({weeks: THREE, pullback: rolling({n: 0, horizons: zero})});
  assert.equal(r.data.pullback.all_zero, true);
  assert.match(visible(r.html), new RegExp(NAVIGATOR_COPY.pullbackEmpty));
  assert.doesNotMatch(r.html, /<rect class="hit"|<rect class="false-alarm"/);
  const many = {'12h': horizon(60, 60, 45), '24h': horizon(60, 60, 30), '72h': horizon(60, 60, 20)};
  r = await build({weeks: THREE, pullback: rolling({n: 60, horizons: many})});
  assert.equal(Math.max(...r.data.pullback.horizons.map(h => h.matured)) >= SMALL_N, true);
  assert.match(visible(r.html), /45 træf · 15 falske alarmer · n = 60 modne/);
  assert.match(visible(r.html), /Der vises kun antal/);
  assert.doesNotMatch(visible(pullbackSection(r.html), {quotes: false}), /\b75\b|0[,.]75/);
});

test('pullback: missing, stale or malformed research report hides the block', async () => {
  const bad = [
    [null, 'AWAITING_FIRST_QUALIFIED_RESEARCH_REPORT'],
    ['{nope', 'INVALID_REPORT_JSON'],
    [rolling({generated: '2026-11-29T04:00:00Z'}), 'STALE_OR_CONTRADICTORY_REPORT_CLOCK'],
    [rolling({horizons: {'12h': horizon(4, 3, 2), '24h': {...horizon(4, 3, 1), false_alarm_n: 0}, '72h': horizon(4, 2, 2, 1, 1)}}), 'INVALID_HORIZON_COUNTS'],
    [rolling({shadow: {calibrated_probability: 0.7}}), 'INVALID_SHADOW_AUTHORITY_OR_DENOMINATOR'],
  ];
  for (const [pullback, reason] of bad) {
    const {data, html} = await build({weeks: THREE, pullback});
    assert.deepEqual(data.pullback, {state: 'UNAVAILABLE', reason});
    assert.match(visible(html), /Ikke tilgængelig: pullback-træf\./);
    assert.doesNotMatch(html, /data-figure="pullback-|data-chart="pullback-hits"/);
    assert.equal(data.completed_weeks.state, 'OK');
  }
  // Navigator's invariants on the public readback itself.
  const ok = {contract: 'CN_PUBLIC_PULLBACK_RESEARCH_READBACK_v1', horizons: Object.fromEntries(['12h', '24h', '72h'].map(h =>
    [h, {events: 5, matured: 3, hits: 2, false_alarms: 1, pending: 1, unknown: 1}]))};
  assert.equal(readPullbackReadback(ok).state, 'OK');
  // A readback that does not state its edge status is read as not proven, never as proven.
  assert.equal(readPullbackReadback(ok).edge, 'NOT_PROVEN');
  assert.equal(readPullbackReadback({...ok, horizons: {...ok.horizons, '24h': {events: 5, matured: 3, hits: 3, false_alarms: 1, pending: 1, unknown: 1}}}).state, 'UNAVAILABLE');
  assert.equal(readPullbackReadback({...ok, contract: 'X'}).state, 'UNAVAILABLE');
  assert.equal(readPullbackReadback({contract: ok.contract, horizons: null, reason: 'STALE'}).reason, 'STALE');
});

test('pullback: only today’s Copenhagen report or one up to two days old is read', async () => {
  // The fixture report is dated 2 Dec. Four days later it is outside the lookback, so no report is found at all
  // (a longer lookback would find it and only then call it stale).
  const later = await build({weeks: THREE}, {now: Date.parse('2026-12-06T12:00:00Z')});
  assert.deepEqual(later.data.pullback, {state: 'UNAVAILABLE', reason: 'AWAITING_FIRST_QUALIFIED_RESEARCH_REPORT'});
});

test('pullback: a definition that does not read as the producer writes it is withheld, the counts stay', async () => {
  const {data, html} = await build({weeks: THREE, pullback: rolling({thresholds: {'12h': {horizon_hours: 12, btc_close_decline_pct: 1.5}}})});
  assert.equal(data.pullback.state, 'OK');
  assert.equal(data.pullback.definition, null);
  assert.match(visible(html), /Definition: ikke tilgængelig i kilden/);
  assert.match(visible(html), /2 træf · 1 falske alarmer · n = 3 modne/);
});

/* ----- 3. Challenger A ----- */

test('Challenger A: keep the frozen W48 issuance but omit every comparison figure', async () => {
  const {data, html} = await build({weeks: THREE});
  assert.equal(data.challenger_a.week, '2026-W48');
  assert.equal(data.challenger_a.comparison, null);
  assert.equal(data.challenger_a.source.artifact, 'CHALLENGER_A_FROZEN_ISSUANCE.json');
  const panel = html.slice(html.indexOf('id="challenger"'), html.indexOf('id="arkiv"'));
  assert.match(panel, /Systemfejl – fallback, ikke scoret/);
  assert.doesNotMatch(panel, /data-figure=|N = 14|0,06926|0,1567|0,0869/);
});

test('Challenger A: a later eligible same-row comparison still shows the recorded scores with N', async () => {
  const {data} = await build({weeks: THREE});
  // Synthetic positive control, six weeks later. Leave the actual W48 fixture unchanged.
  const raw = await readFile(join(here, 'fixtures/challenger-a-public.json'), 'utf8');
  const later = JSON.parse(raw.replaceAll('2026-W48', '2027-W01').replace(/\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ/g,
    s => new Date(Date.parse(s) + 42 * 86400000).toISOString().replace('.000Z', 'Z')));
  const c = readChallenger(later, NOW + 42 * 86400000);
  const html = renderProofHtml({...data, challenger_a: c});
  assert.equal(c.state, 'OK');
  assert.equal(c.visibility, 'SHADOW_ONLY');
  assert.equal(c.week, '2027-W01');
  assert.equal(c.comparison.n, 14);
  assert.equal(c.comparison.scores.CN, 0.06926330602676055);
  assert.equal(c.comparison.scores.A, 0.15665001129365771);
  assert.equal(c.comparison.scored_utc, '2027-01-11T01:56:29Z');
  assert.equal(JSON.stringify(c).includes('assets'), false, 'price bands are not copied into the proof data');
  const text = visible(html);
  assert.match(html, /data-pair="challenger" data-visibility="SHADOW_ONLY"/);
  assert.match(html, /data-shadow="SHADOW_ONLY"/);
  assert.match(text, /Officiel CN\s+0,06926\s+Intervalscore på samme rækker \(lavere er bedre\)\s+uge 1, 2027 · N = 14 · scoret 11\. jan\. 2027, 01:56 UTC/);
  assert.match(text, /Challenger A\s+○ SHADOW_ONLY\s+0,1567/);
  assert.match(text, /Simpel benchmark \(EQW_PRIOR\): 0,0869 · B1 mangler sammenlignelig score/);
  assert.match(text, new RegExp(NAVIGATOR_COPY.shadowText));
  assert.match(text, /Én moden uge med N = 14 rækker\..*intet bevis for edge/);
  assert.match(text, /Det styrer ikke den officielle prognose/);
});

test('Challenger A: missing, not issued, tampered or early files show no numbers', async () => {
  const good = JSON.parse(await readFile(join(here, 'fixtures/challenger-a-public.json'), 'utf8'));
  assert.equal(readChallenger(good, NOW).state, 'OK');
  assert.deepEqual(readChallenger(undefined, NOW), {state: 'MISSING', reason: 'MISSING_PUBLICATION', visibility: 'SHADOW_ONLY'});
  const notIssued = {contract: 'CN_CHALLENGER_A_PUBLIC_SHADOW_v1', publication_status: 'UNAVAILABLE', visibility: 'SHADOW_ONLY', reason: 'NO_FIRST_MATURITY_SCORE'};
  assert.deepEqual(readChallenger(notIssued, NOW), {state: 'MISSING', reason: 'NO_FIRST_MATURITY_SCORE', visibility: 'SHADOW_ONLY'});
  const cases = [
    [{...good, authority: {...good.authority, trading: true}}, 'CONTRACT_OR_AUTHORITY_MISMATCH'],
    [{...good, visibility: 'PUBLIC'}, 'CONTRACT_OR_AUTHORITY_MISMATCH'],
    [{...good, source: {...good.source, sha256: 'x'}}, 'MISSING_SOURCE_ATTESTATION'],
    [{...good, issuance: {...good.issuance, week: '2026-W47'}}, 'FORECAST_CONTRACT_MISMATCH'],
    [[1, 2], 'MISSING_PUBLICATION'],
  ];
  for (const [payload, reason] of cases) assert.deepEqual(readChallenger(payload, NOW), {state: 'INVALID', reason, visibility: 'SHADOW_ONLY'});
  // Before the week has matured nothing can be read: the clock is not causal yet.
  assert.equal(readChallenger(good, Date.parse('2026-11-23T09:00:00Z')).state, 'INVALID');
  // Inside the issuance week, after the file is public: the file itself is valid, but the week is not complete.
  const midWeek = Date.parse('2026-11-25T12:00:00Z');
  assert.deepEqual(readChallenger(good, midWeek), {state: 'INVALID', reason: 'WEEK_NOT_COMPLETE', visibility: 'SHADOW_ONLY'});
  const running = await build({weeks: THREE}, {now: midWeek});
  assert.doesNotMatch(running.html, /data-figure="cn-interval"|data-figure="a-interval"|0,06926|0,1567/);
  assert.match(visible(running.html), /Challenger-ugen er ikke afsluttet endnu\. Der vises ingen tal fra den\./);
  assert.doesNotMatch(visible(running.html), /blev afvist/);
  // A comparison that was scored before maturity is dropped; the frozen issuance stays, without numbers.
  const early = readChallenger({...good, comparison: {...good.comparison, first_in_main_utc: '2026-11-27T00:00:00Z'}}, NOW);
  assert.equal(early.state, 'OK');
  assert.equal(early.comparison, null);
  for (const path of [join(here, 'fixtures/does-not-exist.json'), null]) {
    const dir = await mkdtemp(join(tmpdir(), 'cn-proof-ch-'));
    const file = path || join(dir, 'bad.json');
    if (!path) await writeFile(file, JSON.stringify({...good, authority: {}}));
    const {data, html} = await build({weeks: THREE}, {challengerPath: file});
    await rm(dir, {recursive: true, force: true});
    assert.notEqual(data.challenger_a.state, 'OK');
    assert.doesNotMatch(html, /data-figure="cn-interval"|data-figure="a-interval"|0,06926|0,1567/);
    assert.match(html, /data-shadow="SHADOW_ONLY"/, 'the shadow label stays even without numbers');
    assert.match(visible(html), path ? new RegExp(NAVIGATOR_COPY.challengerMissing) : /Challenger-filen blev afvist \(CONTRACT_OR_AUTHORITY_MISMATCH\)/);
  }
});

/* ----- 4. scores repository ----- */

test('scores repository: the committed snapshot reads, is not live and stopped on 20 October 2026', async () => {
  const trail = JSON.parse(await readFile(join(here, 'scores-repo-trail.json'), 'utf8'));
  assert.equal(FORBIDDEN_IN_DATA.test(JSON.stringify(trail)), false);
  const read = readScoresTrail(trail, [], new Map());
  assert.equal(read.state, 'OK');
  assert.equal(read.live, false);
  assert.equal(read.commit_count, 6);
  assert.equal(read.first_commit_utc, '2026-10-11T18:28:38Z');
  assert.equal(read.last_commit_utc, '2026-10-20T12:10:44Z');
  assert.deepEqual(read.mirrored_issues, [23, 24, 25, 26, 27, 28, 29]);
  assert.equal(read.self_declared_independent_proof, 'BLOCKED');
  assert.match(read.self_declared_status, /NOT YET PROOF-SEALED/);
});

test('scores repository: alignment with the weeks shown, by sha256 of both files', async () => {
  const root = await makeRepo({weeks: THREE});
  const bytes = issue => readFile(join(root, '05_CYCLE_NAVIGATOR/public_scorecards/2026/W' + (issue + 13) + '/CN' + issue + '_PUBLIC_SCORECARD.json'));
  const commit = (n, date) => ({commit: String(n).repeat(40), committed_utc: date, subject: 'copy ' + n, files_changed: 1});
  const trail = {contract: 'CN_PUBLIC_SCORES_REPO_TRAIL_SNAPSHOT_v1', repository: 'CycleNavigator-scores', captured_at_utc: '2026-12-01T00:00:00Z',
    head_commit: '2'.repeat(40), commit_count: 2, commits: [commit(1, '2026-11-17T08:00:00Z'), commit(2, '2026-11-24T08:00:00Z')],
    scorecards: [
      {public_issue_number: 29, forecast_week: '2026-W42', sha256: sha(await bytes(29)), added_utc: '2026-11-17T08:00:00Z'},
      {public_issue_number: 30, forecast_week: '2026-W43', sha256: 'f'.repeat(64), added_utc: '2026-11-24T08:00:00Z'},
      {public_issue_number: 20, forecast_week: '2026-W33', sha256: 'e'.repeat(64), added_utc: null}]};
  const dir = await mkdtemp(join(tmpdir(), 'cn-proof-trail-'));
  await writeFile(join(dir, 'trail.json'), JSON.stringify(trail));
  const data = await buildProofData({repoRoot: root, now: NOW, trailPath: join(dir, 'trail.json')});
  await rm(root, {recursive: true, force: true});
  const s = data.scores_repository;
  assert.equal(s.state, 'OK');
  assert.deepEqual(s.alignment.map(a => [a.public_issue_number, a.in_archive, a.byte_identical]), [[31, false, null], [30, true, false], [29, true, true]]);
  assert.deepEqual([s.shown_n, s.mirrored_n, s.identical_n, s.mismatch_n], [3, 2, 1, 1]);
  assert.deepEqual(s.other_mirrored, {issues: [20], identical_n: 0});
  assert.equal(s.last_commit_utc, '2026-11-24T08:00:00Z');
  const text = visible(renderProofHtml(data));
  assert.match(text, /2 af 3 viste uger findes i arkivet\. 1 af 2 kopier er byte-identiske med kildens scorekort; 1 afviger\. 1 uge \(CN #31\) er ikke i arkivet/);
  assert.match(text, /Arkivet er ikke opdateret siden 24\. nov\. 2026/);
  assert.match(text, /Ikke live/);
  assert.match(text, /Afviger fra kilden/);
  // Missing or malformed snapshot: the block is unavailable and says so.
  for (const broken of [undefined, {...trail, contract: 'X'}, {...trail, commits: []}, {...trail, commit_count: 9},
    {...trail, captured_at_utc: '2026-11-01T00:00:00Z'}, {...trail, scorecards: [{public_issue_number: 29}]}]) {
    assert.equal(readScoresTrail(broken, [], new Map()).state, 'UNAVAILABLE');
  }
  await writeFile(join(dir, 'trail.json'), '{broken');
  const bad = await build({weeks: THREE}, {trailPath: join(dir, 'trail.json')});
  await rm(dir, {recursive: true, force: true});
  assert.equal(bad.data.scores_repository.state, 'UNAVAILABLE');
  assert.match(visible(bad.html), /Ikke tilgængelig: det offentlige scorearkiv\./);
  assert.doesNotMatch(bad.html, /data-figure="archive-/);
});

test('the snapshot script records commits, dates and scorecard hashes of a clone without writing to it', async () => {
  const clone = await mkdtemp(join(tmpdir(), 'cn-proof-clone-'));
  const git = (args, date) => execFileSync('git', ['-C', clone, '-c', 'user.name=T', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false', ...args],
    {env: {...process.env, GIT_AUTHOR_DATE: date || '', GIT_COMMITTER_DATE: date || ''}, encoding: 'utf8'});
  git(['init', '-q']);
  await writeFile(join(clone, 'README.md'), '# x\n\n**PUBLIC ARCHIVE — TEST STATUS**\n\n- **Independent proof: BLOCKED.** text\n');
  git(['add', '.']); git(['commit', '-q', '-m', 'first'], '2026-10-11T18:00:00+02:00');
  await mkdir(join(clone, 'scores/2026/W42/CN29'), {recursive: true});
  await writeFile(join(clone, 'scores/2026/W42/CN29/CANONICAL_PUBLIC_SCORECARD.json'), '{"a":1}\n');
  git(['add', '.']); git(['commit', '-q', '-m', 'add CN29'], '2026-10-20T05:10:44-07:00');
  const trail = await snapshotScoresRepo(clone, {capturedAt: new Date('2026-12-02T07:00:00Z')});
  const status = git(['status', '--porcelain']);
  await rm(clone, {recursive: true, force: true});
  assert.equal(status, '');
  assert.equal(trail.commit_count, 2);
  assert.deepEqual(trail.commits.map(c => [c.subject, c.committed_utc, c.files_changed]), [['add CN29', '2026-10-20T12:10:44Z', 1], ['first', '2026-10-11T16:00:00Z', 1]]);
  assert.equal(trail.last_commit_utc, '2026-10-20T12:10:44Z');
  assert.deepEqual(trail.scorecards.map(s => [s.public_issue_number, s.forecast_week, s.sha256, s.added_utc]),
    [[29, '2026-W42', sha('{"a":1}\n'), '2026-10-20T12:10:44Z']]);
  assert.equal(trail.self_declared_status, 'PUBLIC ARCHIVE — TEST STATUS');
  assert.equal(trail.self_declared_independent_proof, 'BLOCKED');
  assert.equal(readScoresTrail(trail, [], new Map()).state, 'OK');
});

/* ----- page-level rules ----- */

test('page rules: Danish, one h1, a last-updated line, every block names its source and date, no raw timestamps', async () => {
  const {data, html} = await build({weeks: THREE});
  assert.equal(data.contract, PROOF_CONTRACT);
  assert.equal(data.authority, false);
  assert.equal(data.generated_at_utc, '2026-12-02T07:00:00Z');
  assert.match(html, /^<!doctype html>\n<html lang="da">/);
  assert.equal((html.match(/<h1[ >]/g) || []).length, 1);
  assert.match(html, /<h1>Holdt prognosen\?<\/h1>/);
  const text = visible(html);
  assert.match(text, /Sidst opdateret 2\. dec\. 2026, 07:00 UTC · kun afsluttede uger/);
  // No raw ISO timestamp or ISO week id reaches the reader (they live in datetime attributes only).
  assert.doesNotMatch(text, /\d{4}-\d\d-\d\dT\d\d:\d\d/);
  assert.doesNotMatch(text, /20\d\d-W\d\d/);
  assert.match(html, /<time datetime="2026-12-02T07:00:00Z">2\. dec\. 2026, 07:00 UTC<\/time>/);
  // Headings go h1 > h2 > h3 > h4 without skipping a level.
  const levels = [...html.matchAll(/<h([1-4])[ >]/g)].map(m => Number(m[1]));
  levels.forEach((level, i) => assert.ok(i === 0 || level <= levels[i - 1] + 1, 'heading level skipped at ' + i));
  // Each block carries its source artifact and date; the summary table repeats them.
  assert.equal((html.match(/<p class="source-line">Kilde: /g) || []).length, 3 + 4, 'one per week shown and one per block');
  for (const needle of ['CN31_PUBLIC_SCORECARD.json', '2026-12-02_ROLLING14.json', 'CHALLENGER_A_FROZEN_ISSUANCE.json', 'scores-repo-trail.json'])
    assert.ok(text.includes(needle), needle);
  for (const block of ['completed_weeks', 'pullback', 'challenger_a', 'scores_repository']) assert.ok(data[block].source, block + ' has a source');
  assert.match(text, /Kilder og datoer/);
  // The only link that leaves the site is the public scores repository; everything else is relative.
  const hrefs = [...html.matchAll(/href="([^"]+)"/g)].map(m => m[1]);
  assert.deepEqual(hrefs.filter(h => /^https?:/.test(h)), ['https://github.com/Donh91/CycleNavigator-scores']);
  assert.ok(hrefs.includes('../') && hrefs.includes('../data/proof.json') && hrefs.includes('./proof.css'));
  assert.doesNotMatch(html, /<script/);
});

test('no percentage or probability: a per cent sign appears only inside the source’s own sentences and the threshold definition', async () => {
  const withPercent = [{issue: 30, wk: 43, held: ['Share rose to 55.1% in the source’s own sentence.'], missed: ['BTC-led 2.44% advance.']}, {issue: 31, wk: 44}, {issue: 32, wk: 45}];
  const {data, html} = await build({weeks: withPercent});
  assert.match(html, /55\.1%/, 'source text is shown verbatim');
  const own = visible(html, {quotes: false});
  assert.doesNotMatch(own, /%/);
  assert.doesNotMatch(own, /sandsynlighed for|chance for|vinderrate|win rate|alpha/i);
  assert.match(own, /ikke en sandsynlighed/);
  // The rule says what is not shown (a percentage as a probability or hit rate), not "no percentage at all",
  // because thresholds (1,5 %) and the source's own sentences do carry a per cent sign.
  assert.match(own, /Der vises ingen procent som sandsynlighed eller træfrate\./);
  assert.doesNotMatch(own, /ingen procent uden kalibreringskvittering/);
  assert.equal((html.match(/>Ukalibreret</g) || []).length, 3);
  // No cross-week aggregate is computed or stored: no mean, no total, no rate.
  assert.equal(/average|mean|gennemsnit|hit_rate|aggregate"|"rate"/i.test(JSON.stringify({...data, rules: null})), false);
  assert.doesNotMatch(own, /gennemsnit/i);
});

test('privacy: the data file carries no repository owner, internal path key, machine issue number or private-plane string', async () => {
  const {data, html} = await build({weeks: THREE});
  const json = JSON.stringify(data);
  assert.equal(FORBIDDEN_IN_DATA.test(json), false);
  assert.doesNotMatch(json, /Donh91|Investering-Framework-Archive-v1|week_dir|machine_issue|05_CYCLE_NAVIGATOR|04_MARKET_LEARNING|06_RESEARCH_LAB/);
  assert.doesNotMatch(html, /Investering-Framework-Archive-v1|week_dir|machine_issue|Meme-Alpha|navigator-app|Vault|05_CYCLE_NAVIGATOR/);
  // A source sentence that carried a forbidden string would take the whole page down, not leak.
  const root = await makeRepo({weeks: [{issue: 30, wk: 43, held: ['see Donh91/secrets']}, {issue: 31, wk: 44}, {issue: 32, wk: 45}]});
  await assert.rejects(buildProofData({repoRoot: root, now: NOW}), /PROOF_DATA_FORBIDDEN_STRING/);
  const out = await mkdtemp(join(tmpdir(), 'cn-proof-out-'));
  const summary = await buildProofPage({repoRoot: root, outputDir: out, now: new Date(NOW), log: quiet});
  const page = await readFile(join(out, 'proof/index.html'), 'utf8');
  await rm(root, {recursive: true, force: true}); await rm(out, {recursive: true, force: true});
  assert.equal(summary.status, 'UNAVAILABLE_PAGE_PUBLISHED');
  assert.doesNotMatch(page, /secrets/);
  assert.equal((page.match(/data-state="unavailable"/g) || []).length, 3);
});

test('privacy guard: case-insensitive, and it covers the Meme-Alpha-Lab name and wallet addresses', async () => {
  const wallet = '0x' + 'ab12'.repeat(10);
  for (const s of ['Donh91', 'donh91', 'DONH91', 'investering-framework-archive-v1', 'WEEK_DIR', 'Machine_Issue', 'Meme-Alpha-Lab', 'meme-alpha-lab',
    wallet, '0x' + 'AB12'.repeat(10)]) assert.equal(FORBIDDEN_IN_DATA.test('a ' + s + ' b'), true, s);
  assert.equal(FORBIDDEN_IN_DATA.test('0x' + 'ab12'.repeat(9)), false, '36 hex digits are not an address');
  // End to end: a source sentence carrying any of them takes the page down instead of publishing it.
  for (const s of ['see donh91 secrets', 'copied from meme-alpha-lab', 'paid to ' + wallet]) {
    const root = await makeRepo({weeks: [{issue: 30, wk: 43, held: [s]}, {issue: 31, wk: 44}, {issue: 32, wk: 45}]});
    await assert.rejects(buildProofData({repoRoot: root, now: NOW}), /PROOF_DATA_FORBIDDEN_STRING/, s);
    await rm(root, {recursive: true, force: true});
  }
});

test('source text is HTML-escaped: markup in a held line, a missed line or a commit subject is shown as text', async () => {
  const {data, html} = await build({weeks: [{issue: 30, wk: 43, held: ['<img src=x onerror=alert(1)>'], missed: ['a & b "q" <b>']}, {issue: 31, wk: 44}, {issue: 32, wk: 45}]});
  assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;'));
  assert.ok(html.includes('a &amp; b &quot;q&quot; &lt;b&gt;'));
  assert.doesNotMatch(html, /<img|<b>/);
  const tampered = {...data, scores_repository: {...data.scores_repository,
    commits: [{...data.scores_repository.commits[0], subject: '<script>alert(1)</script>'}, ...data.scores_repository.commits.slice(1)]}};
  const page = renderProofHtml(tampered);
  assert.ok(page.includes('&lt;script&gt;alert(1)&lt;/script&gt;'));
  assert.doesNotMatch(page, /<script/);
});

test('no heading or page label says rate or hit accuracy: the page shows counts', async () => {
  const {html} = await build({weeks: THREE});
  const labels = [...html.matchAll(/<(h[1-4]|title|small|p class="eyebrow"|th scope="row")[^>]*>([\s\S]*?)<\//g)].map(m => m[2].replace(/<[^>]+>/g, ''));
  assert.ok(labels.length > 20);
  for (const label of labels) assert.doesNotMatch(label, /træfrate|træfsikkerhed|\brate\b|hit rate/i, label);
  assert.match(html, /<h2 id="pullback-h">Pullback-advarsler pr\. horisont \(antal\)<\/h2>/);
  const tabs = await readFile(resolve(here, '../premium-v2/premium-tabs.mjs'), 'utf8');
  assert.match(tabs, /'Offentligt regnskab: afsluttede uger →'/);
  assert.doesNotMatch(tabs, /Træfsikkerhed/);
});

test('the same words as the private Navigator page for the same concepts', () => {
  // Verbatim from navigator-app src/i18n/proof.ts (Danish). A change here must be made in both places.
  const pinned = {title: 'Holdt prognosen?', priceRange: 'Price Range-præcision', scale: 'skala 0–100, ikke en sandsynlighed', held: 'Holdt', missed: 'Ramte ikke',
    noDetail: 'Kvitteringen har ingen detaljer her.', srcLang: 'Kildens egen tekst', rowsN: '{n} rækker (BTC og ETH × 3 vinduer)', coverageN: '{n} af 168 timer',
    combinedNone: 'Ikke defineret af kilden', structureNone: 'Kun analyse, ingen nøjagtighedsscore', frozenN: 'score {s} · {n} af {t} parametre scoret',
    // pullbackH deliberately differs from navigator-app ("Pullback-træfrate pr. horisont"): the block shows counts only,
    // so a heading that says "rate" claims what the block does not show (review F3, PR #2436). Navigator follows separately.
    pullbackH: 'Pullback-advarsler pr. horisont (antal)', pullbackLead: 'Modne advarsler fordelt på træf og falske alarmer. Søjlerne er antal, ikke en rate.',
    hits: 'Træf', falseAlarms: 'Falske alarmer', horizonLine: '{h} træf · {f} falske alarmer · n = {m} modne', horizonRest: 'af {e} hændelser · {p} afventer · {u} ukendt',
    pullbackEmpty: 'Ingen modne pullback-advarsler endnu: 0 træf og 0 falske alarmer i alle tre horisonter. Ingen træfrate vises.',
    edgeNotProven: 'Ikke bevist', challengerH: 'Officiel mod challenger', official: 'Officiel CN', challenger: 'Challenger A', shadow: 'SHADOW_ONLY',
    shadowText: 'Skygge: ingen handelssignaler, ingen officiel prognose, ingen forfremmelse.', intervalScore: 'Intervalscore på samme rækker (lavere er bedre)',
    benchmark: 'Simpel benchmark (EQW_PRIOR)', b1: 'B1 mangler sammenlignelig score', compN: '{w} · N = {n} · scoret {d}', issued: 'Udstedt {i} · først på main {k}',
    noComparison: 'Udstedelsen er frosset, men ingen moden sammenligning er udgivet endnu.',
    challengerMissing: 'Ingen godkendt, uforanderlig Challenger-udstedelse er publiceret. Der vises ingen konstruerede tal.',
    challengerInvalid: 'Challenger-filen blev afvist ({r}). Der vises ingen tal fra den.'};
  for (const [key, value] of Object.entries(pinned)) assert.equal(NAVIGATOR_COPY[key], value, key);
  assert.deepEqual({...NAVIGATOR_COPY.windows}, {day_1_2: 'Dag 1–2', day_3_4: 'Dag 3–4', day_5_7: 'Dag 5–7'});
  assert.deepEqual({...NAVIGATOR_COPY.horizon}, {'12h': '12 timer', '24h': '24 timer', '72h': '72 timer'});
});

test('formatting helpers', () => {
  assert.equal(daNumber(55.11), '55,11');
  assert.equal(daNumber(62), '62');
  assert.equal(daNumber(59406.25, 0), '59.406');
  assert.equal(daNumber(1845.07), '1.845,07');
  assert.equal(daNumber(null), '–');
  assert.equal(sig4(0.06926330602676055), '0,06926');
  assert.equal(sig4(0.15665001129365771), '0,1567');
  assert.equal(sig4(0.08690115639011638), '0,0869');
  assert.equal(daDate('2026-12-02T04:50:24Z'), '2. dec. 2026');
  assert.equal(daDate('2026-05-09'), '9. maj 2026');
  assert.equal(daDateTime('2026-11-30T01:56:29Z'), '30. nov. 2026, 01:56 UTC');
  assert.equal(daPeriod('2026-11-23', '2026-11-29'), '23.–29. nov. 2026');
  assert.equal(daPeriod('2026-11-30', '2026-12-06'), '30. nov.–6. dec. 2026');
  assert.equal(daPeriod('2026-12-28', '2027-01-03'), '28. dec. 2026–3. jan. 2027');
  assert.equal(daWeek('2026-W48'), 'uge 48, 2026');
  assert.equal(new Date(isoMonday('2026-W48')).toISOString(), '2026-11-23T00:00:00.000Z');
  assert.equal(new Date(isoMonday('2027-W01')).toISOString(), '2027-01-04T00:00:00.000Z');
});

/* ----- the hook in build-public.mjs: the proof page can never abort the canonical build ----- */

/** The hook lines exactly as build-public.mjs has them, between its begin and end markers. */
function proofHook(builder) {
  const begin = builder.indexOf('// CN proof page hook (begin)'), end = builder.indexOf('// CN proof page hook (end)');
  assert.ok(begin > 0 && end > begin, 'hook markers present');
  return builder.slice(begin, end);
}

/**
 * Runs the real hook lines in a throwaway site directory whose proof/build-proof.mjs is replaced by `builder`,
 * then a stand-in for the rest of the canonical build. Returns the exit status, the output and the files written.
 */
async function runHook(builderSource, {extra = {}, fallback = true, prepare = async () => {}} = {}) {
  const hook = proofHook(await readFile(resolve(here, '../build-public.mjs'), 'utf8'));
  const site = await mkdtemp(join(tmpdir(), 'cn-proof-hook-'));
  await mkdir(join(site, 'proof'), {recursive: true});
  await mkdir(join(site, 'dist/data'), {recursive: true});
  await writeFile(join(site, 'dist/data/proof.json'), '{"stale":true}');
  await writeFile(join(site, 'proof/build-proof.mjs'), builderSource);
  for (const [name, text] of Object.entries(extra)) await writeFile(join(site, 'proof', name), text);
  if (fallback) await writeFile(join(site, 'proof/unavailable.html'), await readFile(join(here, 'unavailable.html')));
  await writeFile(join(site, 'proof/proof.css'), await readFile(join(here, 'proof.css')));
  await prepare(join(site, 'dist'));
  // The same bindings build-public.mjs gives the hook (the wiring test checks that it imports them).
  await writeFile(join(site, 'build.mjs'), ['import {mkdir, rm, copyFile} from "node:fs/promises";', 'import {dirname, resolve} from "node:path";',
    'import {fileURLToPath} from "node:url";', 'const siteDir=dirname(fileURLToPath(import.meta.url)); const repoRoot=resolve(siteDir,"../.."); const outputDir=resolve(siteDir,"dist");',
    hook, 'console.log("CANONICAL_BUILD_CONTINUES");', ''].join('\n'));
  const run = spawnSync(process.execPath, [join(site, 'build.mjs')], {encoding: 'utf8', timeout: 30000});
  const read = async rel => { try { return await readFile(join(site, 'dist', rel), 'utf8'); } catch { return null; } };
  let files = null;
  try { files = (await readdir(join(site, 'dist/proof'))).sort(); } catch { files = null; }
  const out = {status: run.status, stdout: run.stdout, stderr: run.stderr, index: await read('proof/index.html'), css: await read('proof/proof.css'), data: await read('data/proof.json'), files};
  await rm(site, {recursive: true, force: true});
  return out;
}

test('build-public hook: a proof module that fails to load, link or run is named in a warning; the canonical build continues', async () => {
  const fallbackPage = await readFile(join(here, 'unavailable.html'), 'utf8');
  const css = await readFile(join(here, 'proof.css'), 'utf8');
  const faults = [
    // Node gives a module syntax error no file location when it is caught, so the warning names the module tree loaded.
    ['syntax error', 'export const broken = ;\n', {}, /SyntaxError: Unexpected token ';' \(loading or running proof\/build-proof\.mjs and its imports;/],
    ['renamed export in a dependency', "import {validateChallengerPublic} from './dep.mjs';\nexport async function buildProofPage() {}\n",
      {'dep.mjs': 'export function renamedValidator() {}\n'}, /SyntaxError: .*does not provide an export named 'validateChallengerPublic'/],
    ['throw at module load', "throw new Error('top-level failure');\n", {}, /Error: top-level failure at proof\/build-proof\.mjs:1/],
    ['throw at run time', "export async function buildProofPage() { throw new Error('run-time failure'); }\n", {}, /Error: run-time failure at proof\/build-proof\.mjs:1/],
    ['builder export missing', 'export const other = 1;\n', {}, /TypeError: .*buildProofPage is not a function/],
  ];
  for (const [name, source, extra, cause] of faults) {
    const r = await runHook(source, {extra});
    assert.equal(r.status, 0, name + ': ' + r.stderr);
    assert.match(r.stdout, /CANONICAL_BUILD_CONTINUES/, name);
    assert.match(r.stderr, /::warning::CN_PROOF_PAGE_BUILDER_FAILED: /, name);
    assert.match(r.stderr, cause, name + ': ' + r.stderr);
    assert.match(r.stderr, /publishing proof\/unavailable\.html/, name);
    assert.equal(r.index, fallbackPage, name + ': the static unavailable page is published, so the root link is not a 404');
    assert.equal(r.css, css, name);
    assert.equal(r.data, null, name + ': no stale or partial data file is left behind');
  }
  // A working builder: no warning, its own page, the fallback is not used.
  const ok = await runHook("import {mkdir, writeFile} from 'node:fs/promises';\nexport async function buildProofPage({outputDir}) { await mkdir(outputDir + '/proof', {recursive: true}); await writeFile(outputDir + '/proof/index.html', 'REAL'); return {status: 'PUBLISHED'}; }\n");
  assert.deepEqual([ok.status, ok.index, ok.stderr], [0, 'REAL', '']);
  // Even the fallback missing is a named warning, never a failed canonical build.
  const none = await runHook('export const broken = ;\n', {fallback: false});
  assert.equal(none.status, 0);
  assert.match(none.stdout, /CANONICAL_BUILD_CONTINUES/);
  assert.match(none.stderr, /::warning::CN_PROOF_PAGE_NOT_WRITTEN: Error: ENOENT/);
});

/**
 * A proof/build-proof.mjs for runHook that runs the REAL builder on a fixture repository, with options merged in
 * (`render` replaces the renderer). The real hook then decides what is published.
 */
const realBuilder = (root, options = '') => "import {buildProofPage as real} from " + JSON.stringify(pathToFileURL(join(here, 'build-proof.mjs')).href) + ";\n" +
  'export const buildProofPage = o => real({...o, repoRoot: ' + JSON.stringify(root) + ', now: new Date(' + NOW + '), log: {log() {}, warn() {}}' + options + '});\n';

test('build-public hook with the real builder: after any outcome dist holds the rendered page with its data, or the fallback without data', async () => {
  const fallbackPage = await readFile(join(here, 'unavailable.html'), 'utf8');
  const css = await readFile(join(here, 'proof.css'), 'utf8');
  const root = await makeRepo({weeks: THREE});
  // State (a): the rendered page, its stylesheet and its data file; no warning.
  const ok = await runHook(realBuilder(root));
  assert.equal(ok.status, 0);
  assert.equal(ok.stderr, '');
  assert.deepEqual(ok.files, ['index.html', 'proof.css']);
  assert.equal(ok.index, renderProofHtml(JSON.parse(ok.data)), 'the page is the rendering of the data file next to it');
  assert.equal(JSON.parse(ok.data).completed_weeks.n, 3);
  // UNAVAILABLE_PAGE_PUBLISHED is state (a) too: the builder's own all-unavailable rendering with its data file.
  const leaky = await makeRepo({weeks: [{issue: 30, wk: 43, held: ['see Donh91/secrets']}, {issue: 31, wk: 44}, {issue: 32, wk: 45}]});
  const guarded = await runHook(realBuilder(leaky));
  await rm(leaky, {recursive: true, force: true});
  assert.equal(guarded.stderr, '');
  assert.equal(JSON.parse(guarded.data).completed_weeks.reason, 'BUILDER_FAILED');
  assert.equal(guarded.index, renderProofHtml(JSON.parse(guarded.data)));
  assert.doesNotMatch(guarded.index + guarded.data, /secrets/);
  // State (b) for every failure inside the builder: the static page, its stylesheet, and no data file.
  const failures = [
    ['renderer throws', realBuilder(root, ", render: () => { throw new Error('render failure'); }"), async () => {}, /builder status NOT_WRITTEN: render failure/],
    ['write of index.html fails', realBuilder(root), dist => mkdir(join(dist, 'proof/index.html'), {recursive: true}), /builder status NOT_WRITTEN: EISDIR/],
    ['write of proof.json fails after the page was written', realBuilder(root), async dist => { await rm(join(dist, 'data/proof.json')); await mkdir(join(dist, 'data/proof.json')); }, /builder status NOT_WRITTEN: EISDIR/],
    ['unknown builder status', "import {mkdir, writeFile} from 'node:fs/promises';\nexport async function buildProofPage({outputDir}) { await mkdir(outputDir + '/proof', {recursive: true}); " +
      "await writeFile(outputDir + '/proof/index.html', 'PARTIAL'); await writeFile(outputDir + '/data/proof.json', '{}'); return {status: 'HALF_DONE', failure: 'x'}; }\n", async () => {}, /builder status HALF_DONE: x/],
    ['builder returns nothing', 'export async function buildProofPage() {}\n', async () => {}, /builder status undefined: undefined/],
  ];
  for (const [name, source, prepare, cause] of failures) {
    const r = await runHook(source, {prepare});
    assert.equal(r.status, 0, name + ': ' + r.stderr);
    assert.match(r.stdout, /CANONICAL_BUILD_CONTINUES/, name);
    assert.match(r.stderr, /::warning::CN_PROOF_PAGE_BUILDER_FAILED: Error: /, name);
    assert.match(r.stderr, cause, name + ': ' + r.stderr);
    assert.doesNotMatch(r.stderr, /CN_PROOF_PAGE_NOT_WRITTEN/, name + ': the fallback itself was written');
    assert.deepEqual(r.files, ['index.html', 'proof.css'], name);
    assert.equal(r.index, fallbackPage, name);
    assert.equal(r.css, css, name);
    assert.equal(r.data, null, name + ': no data file without its page');
  }
  await rm(root, {recursive: true, force: true});
});

test('build-public hook: the fallback removes the data file and the page files before it copies, so a failed copy never leaves data behind', async () => {
  // The builder wrote its data and a partial page, then failed; the fallback page cannot be copied (missing).
  // Removing first leaves nothing behind the link but a named warning; copying first would fail before the
  // removal and leave an orphaned data file and a partial page.
  const partial = "import {mkdir, writeFile} from 'node:fs/promises';\nexport async function buildProofPage({outputDir}) { await mkdir(outputDir + '/proof', {recursive: true}); " +
    "await writeFile(outputDir + '/data/proof.json', '{\"fresh\":true}'); await writeFile(outputDir + '/proof/index.html', 'PARTIAL'); return {status: 'NOT_WRITTEN', failure: 'disk'}; }\n";
  const r = await runHook(partial, {fallback: false});
  assert.equal(r.status, 0);
  assert.match(r.stdout, /CANONICAL_BUILD_CONTINUES/);
  assert.match(r.stderr, /::warning::CN_PROOF_PAGE_BUILDER_FAILED: Error: builder status NOT_WRITTEN: disk/);
  assert.match(r.stderr, /::warning::CN_PROOF_PAGE_NOT_WRITTEN: Error: ENOENT/);
  assert.equal(r.data, null, 'no orphaned data file');
  assert.equal(r.index, null, 'no partial page');
});

test('build step: the page is rendered in memory before any file is written; the data file is written last', async () => {
  const root = await makeRepo({weeks: THREE});
  const quietRun = async (out, options = {}) => buildProofPage({repoRoot: root, outputDir: out, now: new Date(NOW), log: quiet, ...options});
  const exists = async path => { try { await access(path); return true; } catch { return false; } };
  // A renderer failure writes nothing at all.
  let out = await mkdtemp(join(tmpdir(), 'cn-proof-out-'));
  let summary = await quietRun(out, {render: () => { throw new Error('render failure'); }});
  assert.deepEqual([summary.status, summary.failure], ['NOT_WRITTEN', 'render failure']);
  assert.deepEqual(await readdir(out), []);
  await rm(out, {recursive: true, force: true});
  // The page cannot be written: the data file is not written either.
  out = await mkdtemp(join(tmpdir(), 'cn-proof-out-'));
  await mkdir(join(out, 'proof/index.html'), {recursive: true});
  summary = await quietRun(out);
  assert.equal(summary.status, 'NOT_WRITTEN');
  assert.equal(await exists(join(out, 'data/proof.json')), false);
  await rm(out, {recursive: true, force: true});
  // The data file cannot be written: the page was written first, and the status says NOT_WRITTEN so the hook replaces it.
  out = await mkdtemp(join(tmpdir(), 'cn-proof-out-'));
  await mkdir(join(out, 'data/proof.json'), {recursive: true});
  summary = await quietRun(out);
  assert.equal(summary.status, 'NOT_WRITTEN');
  assert.equal(await exists(join(out, 'proof/index.html')), true);
  await rm(out, {recursive: true, force: true}); await rm(root, {recursive: true, force: true});
});

test('the static unavailable page: Danish, no figure, no date, no data link, no private string, same stylesheet', async () => {
  const page = await readFile(join(here, 'unavailable.html'), 'utf8');
  assert.match(page, /^<!doctype html>\n<html lang="da">/);
  assert.equal((page.match(/<h1[ >]/g) || []).length, 1);
  assert.match(page, new RegExp('<h1>' + NAVIGATOR_COPY.title.replace('?', '\\?') + '</h1>'));
  assert.match(page, /<link rel="stylesheet" href="\.\/proof\.css">/);
  assert.match(visible(page), /Ikke tilgængelig: hele siden\..*Mangler er ikke nul/);
  assert.doesNotMatch(page, /data-figure=|<script|<time|proof\.json|https?:|%|træfrate|træfsikkerhed/i);
  assert.equal(FORBIDDEN_IN_DATA.test(page), false);
  assert.doesNotMatch(visible(page), /\d/, 'no number of any kind');
  const hrefs = [...page.matchAll(/href="([^"]+)"/g)].map(m => m[1]);
  assert.deepEqual([...new Set(hrefs)].sort(), ['#indhold', '../', '../favicon.svg', './proof.css']);
  const levels = [...page.matchAll(/<h([1-4])[ >]/g)].map(m => Number(m[1]));
  levels.forEach((level, i) => assert.ok(i === 0 || level <= levels[i - 1] + 1, 'heading level skipped at ' + i));
});

/* ----- build step ----- */

test('build step: writes the page, its stylesheet and its data file; never throws, even on an empty repository', async () => {
  const root = await makeRepo({weeks: THREE});
  const out = await mkdtemp(join(tmpdir(), 'cn-proof-out-'));
  await mkdir(join(out, 'data/challenger-a'), {recursive: true});
  await writeFile(join(out, 'data/challenger-a/latest.json'), await readFile(join(here, 'fixtures/challenger-a-public.json')));
  const summary = await buildProofPage({repoRoot: root, outputDir: out, now: new Date(NOW), log: quiet});
  assert.deepEqual(summary, {contract: PROOF_CONTRACT, status: 'PUBLISHED', failure: null, completed_weeks: 3, pullback: 'OK', challenger_a: 'OK', scores_repository: 'OK'});
  const data = JSON.parse(await readFile(join(out, 'data/proof.json'), 'utf8'));
  const html = await readFile(join(out, 'proof/index.html'), 'utf8');
  assert.equal(html, renderProofHtml(data), 'the page is exactly the rendering of the published data file');
  assert.equal(await readFile(join(out, 'proof/proof.css'), 'utf8'), await readFile(join(here, 'proof.css'), 'utf8'));
  // Deterministic: the same inputs and clock give the same bytes.
  await buildProofPage({repoRoot: root, outputDir: out, now: new Date(NOW), log: quiet});
  assert.equal(await readFile(join(out, 'proof/index.html'), 'utf8'), html);
  await rm(root, {recursive: true, force: true});
  // Nothing to read at all: the page is still published, with every block honestly unavailable.
  const empty = await mkdtemp(join(tmpdir(), 'cn-proof-empty-'));
  const warnings = [];
  await rm(out, {recursive: true, force: true});
  const none = await buildProofPage({repoRoot: empty, outputDir: out, now: new Date(NOW), trailPath: join(empty, 'none.json'), log: {log() {}, warn: m => warnings.push(m)}});
  assert.deepEqual([none.status, none.completed_weeks, none.pullback, none.challenger_a, none.scores_repository], ['PUBLISHED', 'UNAVAILABLE', 'UNAVAILABLE', 'MISSING', 'UNAVAILABLE']);
  const page = await readFile(join(out, 'proof/index.html'), 'utf8');
  assert.equal((page.match(/data-state="unavailable"/g) || []).length, 3);
  assert.doesNotMatch(page, /data-figure=/);
  assert.match(visible(page), /Sidst opdateret 2\. dec\. 2026, 07:00 UTC/);
  // An output directory that cannot be written is reported, not thrown.
  await writeFile(join(empty, 'file'), 'x');
  const blocked = await buildProofPage({repoRoot: empty, outputDir: join(empty, 'file'), now: new Date(NOW), log: {log() {}, warn: m => warnings.push(m)}});
  assert.equal(blocked.status, 'NOT_WRITTEN');
  assert.match(warnings.join('\n'), /::warning::CN_PROOF_PAGE_NOT_WRITTEN/);
  await rm(out, {recursive: true, force: true}); await rm(empty, {recursive: true, force: true});
});

test('first freeze, raw settlement and display admission are independent across the six fault weeks', async t => {
  // Synthetic handoff. W51 has a package at first freeze, but no scorecard yet.
  const weeks = Array.from({length: 9}, (_, i) => ({issue: 31 + i, wk: 44 + i}));
  const root = await makeRepo({weeks: weeks.map(w => w.wk === 51 ? {...w, card: null} : w), settled: weeks[6]});
  t.after(() => rm(root, {recursive: true, force: true}));
  const file = name => join(root, '05_CYCLE_NAVIGATOR', name);
  const index = file('public_series/CN_PUBLIC_SERIES_INDEX.json');
  const series = JSON.parse(await readFile(index, 'utf8'));
  const latestSnapshotPath = join(root, 'latest.json');
  const read = async (change = {}) => {
    const done = series.latest_completed_score, prior = done.public_issue_number;
    await writeFile(index, JSON.stringify(series));
    await writeFile(latestSnapshotPath, JSON.stringify({schema: 'CN_PUBLIC_SNAPSHOT_V2',
      public_series: {...series, latest_site_freeze: {...series.current_public_projection, semantics: 'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD'}},
      latest_completed_forecast: {contract: 'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1', ...done, exact_ledger_issue: prior,
        held_up: prior === 37 ? [] : ['held A for 38', 'held B'], missed: prior === 37 ? [] : ['missed A for 38', 'missed B'], ...change}}));
    return buildProofData({repoRoot: root, now: Date.parse('2026-12-21T11:00:00Z'), latestSnapshotPath,
      trailPath: join(here, 'scores-repo-trail.json')});
  };
  for (const phase of ['first', 'settled']) {
    if (phase === 'settled') {
      const card = scorecard(38, 51);
      await mkdir(file('public_scorecards/2026/W51'), {recursive: true});
      await writeFile(file('public_scorecards/2026/W51/CN38_PUBLIC_SCORECARD.json'), JSON.stringify(card));
      Object.assign(series.latest_completed_score, {public_issue_number: 38, forecast_week: '2026-W51', price_range_score: card.price_range_precision.score});
    }
    const data = await read(), b = data.completed_weeks;
    assert.equal(b.state, 'OK');
    assert.deepEqual(b.weeks.map(w => w.public_issue_number), [32, 31]);
    assert.equal(b.n, 2);
    assert.deepEqual(b.fault_slots.map(w => w.public_issue_number), [38, 37, 36, 35, 34, 33]);
    assert.equal(b.fault_slots.filter(w => w.source).length, phase === 'first' ? 5 : 6);
    assert.equal(data.scores_repository.shown_n, 2);
    assert.deepEqual(data.open_issue, {public_issue_number: 39, forecast_week: '2026-W52', week_ended: false});
    const html = renderProofHtml(data);
    assert.match(visible(html), /CN #39 · uge 52, 2026 · Ikke scoret endnu/);
    assert.equal((html.match(/data-figure="price-range"/g) || []).length, 2);
    for (const slot of b.fault_slots) {
      const row = html.split('<tr id="cn-' + slot.public_issue_number + '"')[1].split('</tr>')[0];
      assert.match(row, /Systemfejl – fallback, ikke scoret/);
      assert.doesNotMatch(row, /class="bar|data-figure|%|<details/);
    }
    for (const change of [{price_range_score: 9}, {forecast_week: '2026-W44'}, {public_issue_number: 31}, {held_up: ['disagrees']}]) {
      assert.equal((await read(change)).completed_weeks.reason, 'PUBLIC_SNAPSHOT_MISMATCH');
    }
  }
});

test('a new final needs its matching full snapshot even when the file is absent or unreadable', async t => {
  const end = Date.parse('2026-12-28T00:00:00Z');
  const card = scorecard(39, 52, {
    public_series_binding: '05_CYCLE_NAVIGATOR/weekly/2026/W52/CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json',
    lineage: {machine_issue_number: 40, public_proof: {freeze_sha256: 'e'.repeat(64)}},
  });
  Object.assign(card.price_range_precision, {actuals: '03_DAILY_CAPTURE_LOGS/weekly/2026/W52.json',
    scoring_valid_from_utc: '2026-12-21T11:00:00Z', score_window_policy: 'FIRST_COMPLETE_UTC_HOUR_AT_OR_AFTER_FREEZE_v1'});
  const root = await makeRepo({weeks: [{issue: 32, wk: 45}, {issue: 39, wk: 52, card}, {issue: 40, wk: 53}]});
  t.after(() => rm(root, {recursive: true, force: true}));
  const series = JSON.parse(await readFile(join(root, '05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json'), 'utf8'));
  const good = {schema: 'CN_PUBLIC_SNAPSHOT_V2', generated_at: new Date(end).toISOString(),
    pointer: {issue_number: 41, public_issue_number: 40, iso_year: 2026, iso_week: 53}, public_scorecard: card,
    public_series: {...series, latest_site_freeze: {...series.current_public_projection, semantics: 'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD'}},
    latest_completed_forecast: {contract: 'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1', ...series.latest_completed_score, exact_ledger_issue: 39,
      held_up: ['held A for 39', 'held B'], missed: ['missed A for 39', 'missed B']}};
  const out = join(root, 'output'), file = join(out, 'data/latest.json');
  await mkdir(join(out, 'data'), {recursive: true});
  const check = async (label, raw, expected) => {
    if (raw !== undefined) await writeFile(file, raw);
    const summary = await buildProofPage({repoRoot: root, outputDir: out, now: new Date(end), log: quiet});
    const data = JSON.parse(await readFile(join(out, 'data/proof.json'), 'utf8'));
    const html = await readFile(join(out, 'proof/index.html'), 'utf8');
    assert.equal(summary.completed_weeks, expected ? 2 : 1, label);
    assert.deepEqual(data.completed_weeks.weeks.map(w => w.public_issue_number), expected ? [39, 32] : [32], label);
    assert.equal(data.scores_repository.shown_n, summary.completed_weeks, label);
    assert.equal(html.includes('<details class="week" id="cn-39"'), expected, label);
  };
  await check('missing', undefined, false);
  for (const raw of ['{', 'null', '0', '{}']) await check(raw, raw, false);
  await check('published', JSON.stringify(good), true);
  for (const change of [
    x => { x.public_scorecard.price_range_precision.scoring_valid_from_utc = '2026-12-21T12:00:00Z'; },
    x => { x.public_scorecard.price_range_precision.rows[0].score = 0; },
    x => { x.generated_at = new Date(end + 1).toISOString(); },
    x => { delete x.latest_completed_forecast.held_up; },
    x => { x.public_series.current_public_projection.public_issue_number = 41; },
  ]) {
    const copy = structuredClone(good);
    change(copy);
    await check(String(change), JSON.stringify(copy), false);
  }
});

test('the real public artifacts of this repository read without a mismatch', async () => {
  const repoRoot = resolve(here, '../../..');
  const data = await buildProofData({repoRoot, now: Date.now(), trailPath: join(here, 'scores-repo-trail.json')});
  const block = data.completed_weeks;
  assert.equal(block.state, 'OK', JSON.stringify(block).slice(0, 200));
  assert.equal(block.n, block.weeks.length);
  assert.deepEqual(block.weeks.filter(w => w.forecast_week <= '2026-W45').map(w => w.forecast_week),
    ['2026-W45', '2026-W44', '2026-W43', '2026-W42', '2026-W41', '2026-W40', '2026-W39', '2026-W38']);
  assert.deepEqual(block.weeks.filter(w => w.forecast_week >= '2026-W46' && w.forecast_week <= '2026-W51'), []);
  assert.equal(data.scores_repository.shown_n, block.n);
  const series = JSON.parse(await readFile(resolve(repoRoot, '05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json'), 'utf8'));
  const settled = series.latest_completed_score;
  // This read of checked-in artifacts deliberately has no generated latest.json.
  // From W52 the newest card must remain traceable but withheld on that path.
  assert.deepEqual(block.withheld.map(w => w.public_issue_number),
    settled.forecast_week >= '2026-W52' ? [settled.public_issue_number] : []);
  const raw = [...block.weeks, ...block.fault_slots.filter(w => w.source), ...block.withheld]
    .sort((a, b) => b.public_issue_number - a.public_issue_number);
  assert.ok(raw.length >= 13);
  assert.equal(raw[0].public_issue_number, settled.public_issue_number);
  const dir = join(repoRoot, '05_CYCLE_NAVIGATOR/public_scorecards');
  const bytes = await readFile(join(dir, settled.forecast_week.replace('-', '/'), raw[0].source.artifact));
  assert.equal(sha(bytes), raw[0].source.sha256);
  assert.equal(JSON.parse(bytes).price_range_precision.score, settled.price_range_score);
  const w46 = block.fault_slots.find(w => w.forecast_week === '2026-W46');
  assert.equal(w46.freeze_sha256, '1cee0508f21b7974f3200f60dc65ea51c81c536f7f9c155c89e58fec39ba7f0b');
  assert.equal(w46.archive_freeze_sha256, '990d518786ad841d52c5fe41fe267b4c823c996b468383b3d0d356350ff6243b');
  for (const w of block.fault_slots) {
    assert.equal(w.score_hold, 'SYSTEM_FAULT');
    assert.ok(!('price_range_score' in w) && !('rows' in w) && !('windows' in w));
    if (w.source) assert.equal(w.source.sha256, sha(await readFile(join(dir, w.forecast_week.replace('-', '/'), w.source.artifact))));
  }
  for (const w of block.weeks) {
    assert.ok(w.public_issue_number < data.open_issue.public_issue_number && w.forecast_week < data.open_issue.forecast_week);
    assert.ok(isoMonday(w.forecast_week) + 7 * 86400000 <= Date.now());
    assert.ok(w.price_range_score >= 0 && w.price_range_score <= 100);
  }
  assert.equal(FORBIDDEN_IN_DATA.test(JSON.stringify(data)), false);
  assert.equal(data.scores_repository.state, 'OK');
  // The mirror covers CN #25 to #29 of the weeks shown; all mirrored copies equal the source bytes.
  assert.equal(data.scores_repository.mismatch_n, 0);
  assert.equal(data.scores_repository.identical_n, data.scores_repository.mirrored_n);
  renderProofHtml(data);
});

test('wiring: the public bundle builds the page, the root links to it once, and these tests run with the site tests', async () => {
  const builder = await readFile(resolve(here, '../build-public.mjs'), 'utf8');
  assert.equal(builder.split('import("./proof/build-proof.mjs")').length - 1, 1, 'the proof builder is loaded in one place only');
  // Dynamic import inside try: a load or link failure of proof/*.mjs is caught instead of aborting the canonical build.
  assert.match(proofHook(builder), /^try\{const proofSummary=await \(await import\("\.\/proof\/build-proof\.mjs"\)\)\.buildProofPage\(\{repoRoot,outputDir\}\);$/m);
  assert.doesNotMatch(builder, /^import[^\n]*proof\//m, 'no static import of proof/*: it would fail before any try could catch it');
  assert.ok(builder.indexOf('buildProofPage(') > builder.indexOf('resolve(challengerDirectory,"latest.json")'), 'after the Challenger snapshot is written');
  assert.ok(builder.indexOf('buildProofPage(') > builder.indexOf('resolve(dataDir,"latest.json")'), 'after data/latest.json is written');
  const tabs = await readFile(resolve(here, '../premium-v2/premium-tabs.mjs'), 'utf8');
  assert.equal(tabs.split("link.href = '/Investering-Framework-Archive-v1/proof/';").length - 1, 1);
  assert.equal(tabs.split("link.id = 'cn-proof-page-link';").length - 1, 1);
  // The hook harness above gives the hook these bindings; build-public.mjs must have the same ones.
  assert.match(builder, /^import \{[^}]*\bmkdir\b[^}]*\brm\b[^}]*\bcopyFile\b[^}]*\} from "node:fs\/promises";$/m);
  assert.match(builder, /\bconst siteDir=dirname\(fileURLToPath\(import\.meta\.url\)\);.*\bconst outputDir=resolve\(siteDir,"dist"\)/);
  const pkg = JSON.parse(await readFile(resolve(here, '../premium-v2/package.json'), 'utf8'));
  assert.equal(pkg.scripts.pretest, 'node --test ../proof/proof.test.mjs');
  // The Pages deploy stages NEXT with stage-next.mjs, which runs `npm test`. It skips the pretest hook there, so
  // these optional-page tests (one reads live repository data) gate PRs but never the canonical deploy.
  const stage = await readFile(resolve(here, '../premium-v2/stage-next.mjs'), 'utf8');
  assert.match(stage, /^ run\('npm',\['test','--ignore-scripts'\]\);$/m);
  assert.doesNotMatch(stage, /run\('npm',\['test'\]\)/);
});
