/**
 * Public proof page (/proof/) · data readers.
 *
 * Fail-closed readbacks of PUBLIC Cycle Navigator accountability artifacts. Nothing here
 * scores, blends or re-forecasts: every figure is copied from a public artifact and keeps
 * that artifact's name and date. Counts are never turned into a rate or a percentage.
 *
 * The definitions of held up / missed, hit / false alarm, the denominators and the
 * SHADOW_ONLY rules are the same as the private Navigator's "Træfsikkerhed" page
 * (navigator-app src/data/proof.ts): the scorecard, completed-receipt and pullback readers
 * below are line-for-line ports of readScorecard, readCompleted and readPullback, and the
 * Challenger file is validated by CN's own validateChallengerPublic (which Navigator ported).
 *
 * Sources (all inside this public repository, plus one committed snapshot):
 *   1. 05_CYCLE_NAVIGATOR/public_scorecards/YYYY/Www/CNnn_PUBLIC_SCORECARD.json
 *      05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json
 *      05_CYCLE_NAVIGATOR/weekly/YYYY/Www/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json (evaluation only)
 *   2. 04_MARKET_LEARNING/handlekompas/research/rolling_14d/daily/.../YYYY-MM-DD_ROLLING14.json
 *      projected by ../build-pullback-research.mjs (the public pullback readback)
 *   3. dist/data/challenger-a/latest.json (written by build-public.mjs from Task 2 artifacts)
 *   4. ./scores-repo-trail.json (static snapshot of the public CycleNavigator-scores history)
 */
import {createHash} from 'node:crypto';
import {readFile, readdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {isDeepStrictEqual} from 'node:util';
import {projectPullbackReport} from '../build-pullback-research.mjs';
import {validateChallengerPublic} from '../premium-v2/challenger-a-panel.mjs';
import {comparisonHold, faultSlotsThrough, scorecardHold, scoreHold, settledHold} from '../premium-v2/proof/score-disposition.mjs';

export const PROOF_CONTRACT = 'CN_PUBLIC_PROOF_PAGE_v1';
export const SCORECARD_CONTRACT = 'CN_PUBLIC_WEEKLY_SCORECARD_v1';
export const COMPLETED_CONTRACT = 'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1';
export const SERIES_CONTRACT = 'CN_PUBLIC_SERIES_INDEX_v1';
export const PULLBACK_CONTRACT = 'CN_PUBLIC_PULLBACK_RESEARCH_READBACK_v1';
export const CHALLENGER_CONTRACT = 'CN_CHALLENGER_A_PUBLIC_SHADOW_v1';
export const TRAIL_CONTRACT = 'CN_PUBLIC_SCORES_REPO_TRAIL_SNAPSHOT_v1';
export const PULLBACK_HORIZONS = ['12h', '24h', '72h'];
/** Strings the Pages workflow refuses in public data files. The proof data file obeys the same rule. */
export const FORBIDDEN_IN_DATA = /Donh91|Investering-Framework-Archive-v1|week_dir|machine_issue|Meme-Alpha-Lab|0x[a-f0-9]{40}/i;

const SCORECARD_ROOT = '05_CYCLE_NAVIGATOR/public_scorecards';
const SERIES_INDEX = '05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json';
const WEEKLY_ROOT = '05_CYCLE_NAVIGATOR/weekly/';
const PULLBACK_BASE = '04_MARKET_LEARNING/handlekompas/research/rolling_14d/daily';
const WINDOWS = ['day_1_2', 'day_3_4', 'day_5_7'];
const DAY = 86400000;

const WEEK = /^20\d{2}-W(?:0[1-9]|[1-4]\d|5[0-3])$/;
const SHA40 = /^[a-f0-9]{40}$/;
const SHA64 = /^[a-f0-9]{64}$/;
const ISO_S = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$/;
const FINAL = /^FINAL(?:_|$)/;

const obj = v => v !== null && typeof v === 'object' && !Array.isArray(v);
const fin = v => typeof v === 'number' && Number.isFinite(v);
const int = v => Number.isInteger(v);
const count = v => int(v) && v >= 0;
const str = v => typeof v === 'string' && v.length > 0;
const week = v => typeof v === 'string' && WEEK.test(v);
const iso = v => typeof v === 'string' && ISO_S.test(v) && Number.isFinite(Date.parse(v));
/** A public price-range precision score is a 0..100 formula value, never a calibrated probability. */
const score100 = v => fin(v) && v >= 0 && v <= 100;
const price = v => fin(v) && v > 0;
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const unavailable = reason => ({state: 'UNAVAILABLE', reason});

/** UTC start of an ISO week (Monday 00:00). Same arithmetic as CN's Challenger validator. */
export function isoMonday(label) {
  const [year, wk] = label.split('-W').map(Number);
  const jan4 = Date.UTC(year, 0, 4);
  return jan4 - (((new Date(jan4).getUTCDay() + 6) % 7) * DAY) + (wk - 1) * 7 * DAY;
}
const day = ms => new Date(ms).toISOString().slice(0, 10);
const weekPeriod = label => ({start: day(isoMonday(label)), end: day(isoMonday(label) + 6 * DAY)});

/* ----- one weekly scorecard (port of Navigator readScorecard, plus the frozen and observed range per row) ----- */

/**
 * @returns {{state:'OK',value:object}|{state:'NO_PRICE_RANGE_SCORE'|'NOT_FINAL',issue:number}|{state:'INVALID',why:string}}
 */
export function readPublicScorecard(x) {
  if (!obj(x) || x.contract !== SCORECARD_CONTRACT) return {state: 'INVALID', why: 'contract'};
  if (!int(x.public_issue_number) || x.public_issue_number < 1 || !week(x.forecast_week) || !str(x.status))
    return {state: 'INVALID', why: 'fields'};
  // A combined score is not defined by CN. A number here would be a blend we must not show.
  if (x.combined_score !== null && x.combined_score !== undefined) return {state: 'INVALID', why: 'combined_score'};
  if (!FINAL.test(x.status)) return {state: 'NOT_FINAL', issue: x.public_issue_number};
  const p = x.price_range_precision;
  if (!obj(p) || p.score === null || p.score === undefined) return {state: 'NO_PRICE_RANGE_SCORE', issue: x.public_issue_number};
  if (!score100(p.score)) return {state: 'INVALID', why: 'score'};
  const iw = obj(p.intraday_window_scores) ? p.intraday_window_scores : {};
  const windows = WINDOWS.filter(w => score100(iw[w])).map(w => ({id: w, score: iw[w]}));
  const rows = [];
  if (Array.isArray(p.rows)) for (const r of p.rows) {
    if (!obj(r) || (r.asset !== 'BTC' && r.asset !== 'ETH') || !str(r.window) || !score100(r.score)) return {state: 'INVALID', why: 'rows'};
    const forecast = price(r.forecast_low) && price(r.forecast_high) && r.forecast_low <= r.forecast_high;
    const actual = price(r.actual_low) && price(r.actual_high) && r.actual_low <= r.actual_high;
    rows.push({asset: r.asset, window: r.window, score: r.score,
      forecast_low: forecast ? r.forecast_low : null, forecast_high: forecast ? r.forecast_high : null,
      actual_low: actual ? r.actual_low : null, actual_high: actual ? r.actual_high : null});
  }
  const fc = x.frozen_claim_precision;
  let frozenClaims = null;
  if (obj(fc) && score100(fc.score) && count(fc.scored_parameter_count)) {
    const cov = fin(fc.parameter_coverage_pct) && fc.parameter_coverage_pct > 0 ? fc.parameter_coverage_pct : null;
    // The denominator is the frozen claim set: scored / (coverage / 100), only when it is a whole number.
    const total = cov ? Math.round(fc.scored_parameter_count / (cov / 100)) : null;
    const exact = total !== null && Math.abs(total * cov / 100 - fc.scored_parameter_count) < 0.01;
    frozenClaims = {score: fc.score, scored: fc.scored_parameter_count, total: exact ? total : null};
  }
  return {state: 'OK', value: {
    public_issue_number: x.public_issue_number, forecast_week: x.forecast_week,
    outcome_week: week(x.outcome_week) ? x.outcome_week : null, status: x.status,
    price_range_score: p.score, btc_score: score100(p.btc_score) ? p.btc_score : null, eth_score: score100(p.eth_score) ? p.eth_score : null,
    windows, rows,
    /** Hours of actuals behind the score; the full week is 168. */
    hourly_coverage: count(p.actuals_hourly_coverage) ? p.actuals_hourly_coverage : null,
    formula: str(p.formula) ? p.formula : null,
    scoring_valid_from_utc: iso(p.scoring_valid_from_utc) ? p.scoring_valid_from_utc : null,
    combined_status: str(x.combined_score_status) ? x.combined_score_status : null,
    structure_status: str(x.market_structure_status) ? x.market_structure_status : null,
    frozen_claims: frozenClaims,
  }};
}

/** Port of Navigator readCompleted: the receipt build-public.mjs publishes in data/latest.json. */
export function readCompletedReceipt(latest) {
  const x = obj(latest) ? latest.latest_completed_forecast : undefined;
  if (x === undefined || x === null) return {state: 'MISSING'};
  const strings = v => (Array.isArray(v) && v.every(s => typeof s === 'string') ? v : null);
  const held = obj(x) ? strings(x.held_up) : null, miss = obj(x) ? strings(x.missed) : null;
  if (!obj(x) || x.contract !== COMPLETED_CONTRACT || !int(x.public_issue_number) || x.public_issue_number < 1 ||
    !week(x.forecast_week) || !str(x.status) || !score100(x.price_range_score) || !held || !miss) return {state: 'INVALID'};
  return {state: 'OK', value: {public_issue_number: x.public_issue_number, forecast_week: x.forecast_week, status: x.status,
    price_range_score: x.price_range_score, held_up: held, missed: miss}};
}

/* ----- 1. completed, scored weeks ----- */

async function listScorecards(repoRoot) {
  const root = resolve(repoRoot, SCORECARD_ROOT);
  const found = [];
  for (const year of (await readdir(root)).filter(n => /^20\d{2}$/.test(n)).sort()) {
    for (const wk of (await readdir(resolve(root, year))).filter(n => /^W\d{2}$/.test(n)).sort()) {
      for (const name of (await readdir(resolve(root, year, wk))).sort()) {
        const match = /^CN(\d{1,4})_PUBLIC_SCORECARD\.json$/.exec(name);
        if (match) found.push({week: year + '-' + wk, issue: Number(match[1]), name, path: resolve(root, year, wk, name)});
      }
    }
  }
  return found;
}

/**
 * The source's own "held up" and "missed" lines for a completed public issue.
 * Same rule as build-public.mjs deriveLatestCompletedForecast: the evaluation written by the
 * NEXT public issue's package, first two lines of each list, verbatim. The join is the public
 * series lineage (never an issue number alone); a package that does not evaluate exactly this
 * issue gives no detail rather than someone else's text.
 */
async function sourceEvaluation(repoRoot, lineage, issue, forecastWeek) {
  const own = lineage.find(r => obj(r) && r.public_issue_number === issue && r.forecast_week === forecastWeek);
  const next = lineage.find(r => obj(r) && r.public_issue_number === issue + 1);
  const dir = next && typeof next.machine_week_dir === 'string' ? next.machine_week_dir : '';
  if (!own || !next || !int(own.machine_issue_number) || !int(next.machine_issue_number) || !week(next.forecast_week) ||
    !dir.startsWith(WEEKLY_ROOT) || dir.includes('..')) return null;
  let pkg;
  try { pkg = JSON.parse(await readFile(resolve(repoRoot, dir, 'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json'), 'utf8')); } catch { return null; }
  if (!obj(pkg) || Number(pkg.issue_number) !== next.machine_issue_number || Number(pkg.previous_issue_number) !== own.machine_issue_number ||
    !obj(pkg.evaluation)) return null;
  const lines = v => (Array.isArray(v) ? v.filter(s => typeof s === 'string' && s.trim()).slice(0, 2) : []);
  return {held_up: lines(pkg.evaluation.strengths), missed: lines(pkg.evaluation.misses),
    evaluated_in: {public_issue_number: next.public_issue_number, forecast_week: next.forecast_week}};
}

// During weekly publication the new freeze can precede settlement of the intervening
// issue. build-public's deriveLatestCompletedForecast then deliberately has no evaluation
// for the last final card. Only accept that omission for this exact three-week sequence.
function awaitingSettlement(snapshot, series, newest, now) {
  const pub = snapshot.public_series, done = pub?.latest_completed_score, current = series.current_public_projection;
  const sameIssue = (a, b) => a?.public_issue_number === b.public_issue_number && a.forecast_week === b.forecast_week;
  if (snapshot.schema !== 'CN_PUBLIC_SNAPSHOT_V2' || pub?.contract !== SERIES_CONTRACT ||
    snapshot.latest_completed_forecast.exact_ledger_issue !== newest.public_issue_number ||
    snapshot.latest_completed_forecast.price_range_score !== newest.price_range_score ||
    !sameIssue(pub.current_public_projection, current) || !sameIssue(pub.latest_site_freeze, current) ||
    pub.latest_site_freeze.semantics !== 'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD' ||
    !sameIssue(done, newest) || done.status !== newest.status || done.price_range_score !== newest.price_range_score ||
    !sameIssue(series.latest_completed_score, newest) || series.latest_completed_score.status !== newest.status ||
    series.latest_completed_score.price_range_score !== newest.price_range_score || !newest.evaluated_in) return false;
  const start = isoMonday(newest.forecast_week);
  if (now < start + 14 * DAY || now >= start + 21 * DAY) return false;
  return [newest, newest.evaluated_in, current].every((issue, i) => {
    const monday = isoMonday(issue.forecast_week);
    const rows = series.recent_lineage.filter(r => r?.public_issue_number === issue.public_issue_number || r?.forecast_week === issue.forecast_week);
    return issue.public_issue_number === newest.public_issue_number + i && monday === start + i * 7 * DAY &&
      new Date(monday + 3 * DAY).getUTCFullYear() === Number(issue.forecast_week.slice(0, 4)) &&
      rows.length === 1 && sameIssue(rows[0], issue);
  });
}

export async function readCompletedWeeks({repoRoot, now, latestSnapshot}) {
  let series;
  try { series = JSON.parse(await readFile(resolve(repoRoot, SERIES_INDEX), 'utf8')); } catch { return {block: unavailable('SERIES_INDEX_UNREADABLE'), open: null, hashes: new Map()}; }
  const current = obj(series) ? series.current_public_projection : null;
  const settled = obj(series) ? series.latest_completed_score : null;
  if (!obj(series) || series.contract !== SERIES_CONTRACT || !obj(current) || !int(current.public_issue_number) || !week(current.forecast_week) ||
    !obj(settled) || !int(settled.public_issue_number) || !week(settled.forecast_week))
    return {block: unavailable('SERIES_INDEX_INVALID'), open: null, hashes: new Map()};
  // week_ended: the open week is over on the build clock but not yet scored (a stalled pipeline). It is still excluded.
  const open = {public_issue_number: current.public_issue_number, forecast_week: current.forecast_week,
    week_ended: isoMonday(current.forecast_week) + 7 * DAY <= now};
  const openHold = scoreHold(current, current.machine_issue_number);
  if (openHold) open.score_hold = openHold;
  const lineage = Array.isArray(series.recent_lineage) ? series.recent_lineage : [];
  let files;
  try { files = await listScorecards(repoRoot); } catch { return {block: unavailable('SCORECARDS_MISSING'), open, hashes: new Map()}; }
  const weeks = [], hashes = new Map(), cards = new Map();
  const excluded = {no_price_range_score: [], not_complete: [], unreadable: 0};
  for (const file of files) {
    let bytes, json;
    try { bytes = await readFile(file.path); json = JSON.parse(bytes.toString('utf8')); } catch { excluded.unreadable += 1; continue; }
    const read = readPublicScorecard(json);
    const identity = obj(json) && json.public_issue_number === file.issue && json.forecast_week === file.week;
    if (read.state === 'INVALID' || !identity) { excluded.unreadable += 1; continue; }
    hashes.set(file.issue, {forecast_week: file.week, sha256: sha256(bytes)});
    // Completed means: attested as settled by the public series index, before the open issue,
    // and the whole ISO week has ended on the build clock. The open week never qualifies.
    const complete = read.state !== 'NOT_FINAL' && file.issue <= settled.public_issue_number && file.week <= settled.forecast_week &&
      file.issue < open.public_issue_number && file.week < open.forecast_week && isoMonday(file.week) + 7 * DAY <= now;
    if (!complete) { excluded.not_complete.push(file.issue); continue; }
    if (read.state === 'NO_PRICE_RANGE_SCORE') { excluded.no_price_range_score.push(file.issue); continue; }
    cards.set(file.issue, json);
    const evaluation = await sourceEvaluation(repoRoot, lineage, file.issue, file.week);
    weeks.push({...read.value, period: weekPeriod(file.week),
      held_up: evaluation ? evaluation.held_up : [], missed: evaluation ? evaluation.missed : [],
      evaluated_in: evaluation ? evaluation.evaluated_in : null,
      source: {artifact: file.name, sha256: sha256(bytes), week_ended: weekPeriod(file.week).end}});
  }
  if (new Set(weeks.map(w => w.public_issue_number)).size !== weeks.length) return {block: unavailable('DUPLICATE_PUBLIC_ISSUE'), open, hashes};
  weeks.sort((a, b) => b.public_issue_number - a.public_issue_number);
  // The newest scored week must be the one the series index names, with the same status and score.
  const newest = weeks[0];
  if (score100(settled.price_range_score)) {
    if (!newest || newest.public_issue_number !== settled.public_issue_number || newest.forecast_week !== settled.forecast_week ||
      newest.status !== settled.status || Math.abs(newest.price_range_score - settled.price_range_score) > 1e-6)
      return {block: unavailable('SERIES_SCORECARD_MISMATCH'), open, hashes};
  }
  // The public snapshot (data/latest.json) carries the same receipt. If it reads, it must agree.
  const receipt = readCompletedReceipt(latestSnapshot);
  if (receipt.state === 'OK') {
    const r = receipt.value, same = (a, b) => a.length === b.length && a.every((s, i) => s === b[i]);
    if (!newest || r.public_issue_number !== newest.public_issue_number || r.forecast_week !== newest.forecast_week || r.status !== newest.status ||
      Math.abs(r.price_range_score - newest.price_range_score) > 1e-6)
      return {block: unavailable('PUBLIC_SNAPSHOT_MISMATCH'), open, hashes};
    if (!same(r.held_up, newest.held_up) || !same(r.missed, newest.missed)) {
      if (r.held_up.length || r.missed.length || !awaitingSettlement(latestSnapshot, series, newest, now))
        return {block: unavailable('PUBLIC_SNAPSHOT_MISMATCH'), open, hashes};
      weeks[0] = {...newest, held_up: [], missed: [], evaluated_in: null};
    }
  }
  // Only after reconciling the newest raw receipt, including the narrow first-freeze
  // exception, select inputs for every displayed score and the archive denominator.
  // Keep the numeric Navigator contract intact: a gap is never a zero or a null score.
  const scored = [], faults = [], withheld = [];
  for (const w of weeks) {
    const card = cards.get(w.public_issue_number);
    // The builder copies the entire raw card into latest.json. Require that
    // same parsed object for a new final, even if the snapshot failed to load.
    const latest = w.public_issue_number === newest.public_issue_number;
    const pointer = latestSnapshot?.public_series?.latest_completed_score;
    const projection = latestSnapshot?.public_series?.current_public_projection;
    const unattested = latest && w.forecast_week >= '2026-W52' &&
      (receipt.state !== 'OK' || latestSnapshot?.schema !== 'CN_PUBLIC_SNAPSHOT_V2' ||
       projection?.public_issue_number !== open.public_issue_number || projection.forecast_week !== open.forecast_week ||
       pointer?.public_issue_number !== w.public_issue_number || pointer.forecast_week !== w.forecast_week ||
       pointer.price_range_score !== w.price_range_score || pointer.status !== w.status ||
       !isDeepStrictEqual(card, latestSnapshot.public_scorecard));
    const hold = unattested ? 'IDENTITY_CONFLICT' : scorecardHold(card) || (latest && settledHold(w, latestSnapshot, now));
    if (!hold) scored.push(w);
    else if (hold === 'SYSTEM_FAULT' && scoreHold(w) === hold) faults.push(w);
    else withheld.push({forecast_week: w.forecast_week, public_issue_number: w.public_issue_number,
      source: w.source, score_hold: 'IDENTITY_CONFLICT'});
  }
  const fault_slots = faultSlotsThrough(open, faults);
  if (!scored.length) return {block: {state: 'EMPTY', n: 0, weeks: [], fault_slots, withheld, excluded}, open, hashes};
  return {block: {state: 'OK', n: scored.length, weeks: scored, fault_slots, withheld, excluded,
    source: {artifact: 'CNnn_PUBLIC_SCORECARD.json', latest_week_ended: newest.period.end}}, open, hashes};
}

/* ----- 2. pullback: hits and false alarms per horizon (port of Navigator readPullback) ----- */

function copenhagenDay(timestamp) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {timeZone: 'Europe/Copenhagen', year: 'numeric', month: '2-digit', day: '2-digit'})
    .formatToParts(timestamp).filter(p => p.type !== 'literal').map(p => [p.type, p.value]));
  return parts.year + '-' + parts.month + '-' + parts.day;
}

/**
 * Counts must add up the way CN builds them: matured = hits + false alarms and
 * matured + pending + unknown = events. A horizon that does not add up rejects the source.
 * `hit_rate_descriptive` is never read: CN publishes no rate without prospective PIT proof.
 */
export function readPullbackReadback(p) {
  if (p === undefined || p === null) return unavailable('MISSING');
  if (!obj(p) || p.contract !== PULLBACK_CONTRACT) return unavailable('CONTRACT');
  if (!obj(p.horizons)) return unavailable(str(p.reason) ? p.reason : 'HORIZONS_MISSING');
  const horizons = [];
  for (const id of PULLBACK_HORIZONS) {
    const v = p.horizons[id];
    if (!obj(v) || !['events', 'matured', 'hits', 'false_alarms', 'pending', 'unknown'].every(k => count(v[k]))) return unavailable('HORIZON_' + id);
    const h = {id, events: v.events, matured: v.matured, hits: v.hits, false_alarms: v.false_alarms, pending: v.pending, unknown: v.unknown};
    if (h.matured !== h.hits + h.false_alarms || h.matured + h.pending + h.unknown !== h.events) return unavailable('HORIZON_' + id);
    horizons.push(h);
  }
  return {state: 'OK', status: str(p.status) ? p.status : null,
    issuances: count(p.all_issuances) ? p.all_issuances : null,
    new_warnings: count(p.new_warning_events) ? p.new_warning_events : null,
    edge: str(p.scientific_edge_status) ? p.scientific_edge_status : 'NOT_PROVEN', horizons};
}

export async function readPullback({repoRoot, now}) {
  // Same source selection as build-pullback-research.mjs: today's Copenhagen report, else up to two days back.
  let bytes = null, date = null;
  for (let daysAgo = 0; daysAgo <= 2 && !bytes; daysAgo++) {
    const d = copenhagenDay(new Date(now - daysAgo * DAY));
    const [y, m, dd] = d.split('-');
    try { bytes = await readFile(resolve(repoRoot, PULLBACK_BASE, y, m, dd, d + '_ROLLING14.json')); date = d; }
    catch (error) { if (error.code !== 'ENOENT') return unavailable('REPORT_UNREADABLE'); }
  }
  if (!bytes) return unavailable('AWAITING_FIRST_QUALIFIED_RESEARCH_REPORT');
  const projected = projectPullbackReport(bytes, {now: new Date(now), expectedDay: date});
  const read = readPullbackReadback(projected);
  if (read.state !== 'OK') return read;
  // Definition and period come from the same verified report bytes. If they do not read
  // exactly as the producer writes them, the counts stay and the definition is withheld.
  let definition = null, period = null;
  try {
    const report = JSON.parse(Buffer.from(bytes).toString('utf8'));
    const t = report.pullback_warning_timebox_shadow.thresholds;
    const rules = PULLBACK_HORIZONS.map(id => ({id, horizon_hours: t[id].horizon_hours, btc_close_decline_pct: t[id].btc_close_decline_pct}));
    if (rules.every(r => int(r.horizon_hours) && r.horizon_hours === Number(r.id.replace('h', '')) && fin(r.btc_close_decline_pct) &&
      r.btc_close_decline_pct < 0 && r.btc_close_decline_pct > -100)) definition = rules;
    if (iso(report.window_start_utc) && iso(report.window_end_utc) && Date.parse(report.window_start_utc) < Date.parse(report.window_end_utc))
      period = {start_utc: report.window_start_utc, end_utc: report.window_end_utc};
  } catch { definition = null; }
  return {...read, all_zero: read.horizons.every(h => h.matured === 0), definition, period,
    source: {artifact: date + '_ROLLING14.json', sha256: projected.source_sha256, generated_at_utc: projected.source_report_generated_at_utc}};
}

/* ----- 3. Challenger A: public SHADOW benchmark ----- */

export function readChallenger(payload, now) {
  if (payload === undefined || payload === null) return {state: 'MISSING', reason: 'MISSING_PUBLICATION', visibility: 'SHADOW_ONLY'};
  if (!obj(payload)) return {state: 'INVALID', reason: 'MISSING_PUBLICATION', visibility: 'SHADOW_ONLY'};
  // An honest "not issued yet": CN publishes the contract with publication_status UNAVAILABLE.
  if (payload.contract === CHALLENGER_CONTRACT && payload.publication_status !== 'ISSUED_FROZEN' && payload.visibility === 'SHADOW_ONLY')
    return {state: 'MISSING', reason: str(payload.reason) ? payload.reason : 'UNAVAILABLE', visibility: 'SHADOW_ONLY'};
  const v = validateChallengerPublic(payload, now);
  if (!v.ok) return {state: 'INVALID', reason: v.reason, visibility: 'SHADOW_ONLY'};
  // Completed weeks only: the issuance week must have ended on the build clock.
  if (isoMonday(v.week) + 7 * DAY > now) return {state: 'INVALID', reason: 'WEEK_NOT_COMPLETE', visibility: 'SHADOW_ONLY'};
  const hold = comparisonHold(v.week);
  const c = hold ? null : v.comparison;
  return {state: 'OK', visibility: 'SHADOW_ONLY', week: v.week, period: weekPeriod(v.week), issued_utc: v.issue_utc, first_public_utc: v.known_utc,
    ...(hold ? {score_hold: hold} : {}),
    /** Mean interval score on identical rows. Lower is better. CN's own words. */
    comparison: c ? {week: c.week, n: c.n, scored_utc: c.first_in_main_utc, commit: String(c.first_in_main_commit).slice(0, 12),
      scores: {CN: c.scores.CN, A: c.scores.A, EQW_PRIOR: c.scores.EQW_PRIOR}, b1_status: c.b1_status} : null,
    source: {artifact: c ? 'CHALLENGER_A_FIRST_MATURE_SCORE.json' : 'CHALLENGER_A_FROZEN_ISSUANCE.json', date_utc: c ? c.first_in_main_utc : v.known_utc}};
}

/* ----- 4. the public scores repository, from the committed snapshot ----- */

export function readScoresTrail(trail, weeks, hashes) {
  if (trail === undefined || trail === null) return unavailable('SNAPSHOT_MISSING');
  if (!obj(trail) || trail.contract !== TRAIL_CONTRACT || trail.repository !== 'CycleNavigator-scores' || !iso(trail.captured_at_utc) ||
    !SHA40.test(String(trail.head_commit)) || !Array.isArray(trail.commits) || !trail.commits.length || !Array.isArray(trail.scorecards))
    return unavailable('SNAPSHOT_INVALID');
  const commits = [];
  for (const c of trail.commits) {
    if (!obj(c) || !SHA40.test(String(c.commit)) || !iso(c.committed_utc) || !str(c.subject) || c.subject.length > 200 || !count(c.files_changed))
      return unavailable('SNAPSHOT_INVALID');
    commits.push({commit: c.commit.slice(0, 7), committed_utc: c.committed_utc, subject: c.subject, files_changed: c.files_changed});
  }
  commits.sort((a, b) => Date.parse(b.committed_utc) - Date.parse(a.committed_utc));
  if (trail.commit_count !== commits.length || Date.parse(commits[0].committed_utc) > Date.parse(trail.captured_at_utc))
    return unavailable('SNAPSHOT_INVALID');
  const mirrored = new Map();
  for (const s of trail.scorecards) {
    if (!obj(s) || !int(s.public_issue_number) || !week(s.forecast_week) || !SHA64.test(String(s.sha256)) || (s.added_utc !== null && !iso(s.added_utc)))
      return unavailable('SNAPSHOT_INVALID');
    mirrored.set(s.public_issue_number, s);
  }
  const contents = obj(trail.contents) ? trail.contents : {};
  // How the archive lines up with the weeks shown above: mirrored or not, and whether the
  // mirrored bytes equal this repository's public scorecard (sha256 of both files).
  const alignment = weeks.map(w => {
    const copy = mirrored.get(w.public_issue_number);
    const original = hashes.get(w.public_issue_number);
    if (!copy || copy.forecast_week !== w.forecast_week) return {public_issue_number: w.public_issue_number, forecast_week: w.forecast_week, in_archive: false, added_utc: null, byte_identical: null};
    return {public_issue_number: w.public_issue_number, forecast_week: w.forecast_week, in_archive: true, added_utc: copy.added_utc,
      byte_identical: original ? original.sha256 === copy.sha256 : null};
  });
  const shown = new Set(weeks.map(w => w.public_issue_number));
  const others = [...mirrored.keys()].filter(n => !shown.has(n)).sort((a, b) => a - b);
  const others_identical = others.filter(n => hashes.get(n) && hashes.get(n).sha256 === mirrored.get(n).sha256).length;
  return {state: 'OK', live: false, repository: trail.repository, captured_at_utc: trail.captured_at_utc, head_commit: trail.head_commit.slice(0, 7),
    commit_count: commits.length, first_commit_utc: commits[commits.length - 1].committed_utc, last_commit_utc: commits[0].committed_utc,
    tracked_file_count: count(trail.tracked_file_count) ? trail.tracked_file_count : null,
    contents: {scorecards: mirrored.size, forecast_freezes: count(contents.forecast_freezes) ? contents.forecast_freezes : null,
      source_receipts: count(contents.source_receipts) ? contents.source_receipts : null,
      verification_scripts: count(contents.verification_scripts) ? contents.verification_scripts : null},
    self_declared_status: str(trail.self_declared_status) && trail.self_declared_status.length <= 160 ? trail.self_declared_status : null,
    self_declared_independent_proof: str(trail.self_declared_independent_proof) ? trail.self_declared_independent_proof : null,
    commits, alignment, mirrored_issues: [...mirrored.keys()].sort((x, y) => x - y),
    shown_n: alignment.length, mirrored_n: alignment.filter(a => a.in_archive).length,
    identical_n: alignment.filter(a => a.byte_identical === true).length,
    mismatch_n: alignment.filter(a => a.byte_identical === false).length,
    other_mirrored: {issues: others, identical_n: others_identical},
    source: {artifact: 'scores-repo-trail.json', date_utc: trail.captured_at_utc}};
}

/* ----- the whole page ----- */

async function readJsonOrNull(path) {
  if (!path) return undefined;
  try { return JSON.parse(await readFile(path, 'utf8')); }
  catch (error) { return error && error.code === 'ENOENT' ? undefined : null; }
}

/**
 * @param {{repoRoot:string, now?:number|Date, latestSnapshotPath?:string, challengerPath?:string, trailPath?:string}} input
 * Each block fails closed on its own: a missing or malformed source gives {state:'UNAVAILABLE'|'MISSING'|'INVALID'}
 * and never a zero or an older number.
 */
export async function buildProofData({repoRoot, now = Date.now(), latestSnapshotPath, challengerPath, trailPath}) {
  const clock = now instanceof Date ? now.getTime() : now;
  if (!Number.isFinite(clock)) throw new Error('PROOF_CLOCK_INVALID');
  const guard = async (run, fallback) => { try { return await run(); } catch { return fallback; } };
  const latestSnapshot = await readJsonOrNull(latestSnapshotPath);
  const completed = await guard(() => readCompletedWeeks({repoRoot, now: clock, latestSnapshot}),
    {block: unavailable('READER_FAILED'), open: null, hashes: new Map()});
  const pullback = await guard(() => readPullback({repoRoot, now: clock}), unavailable('READER_FAILED'));
  const challengerPayload = await readJsonOrNull(challengerPath);
  const challenger = await guard(() => (challengerPayload === null ? {state: 'INVALID', reason: 'UNREADABLE_JSON', visibility: 'SHADOW_ONLY'}
    : readChallenger(challengerPayload, clock)), {state: 'INVALID', reason: 'READER_FAILED', visibility: 'SHADOW_ONLY'});
  const trail = await readJsonOrNull(trailPath);
  const scoresRepo = await guard(() => (trail === null ? unavailable('SNAPSHOT_INVALID')
    : readScoresTrail(trail, completed.block.state === 'OK' ? completed.block.weeks : [], completed.hashes)), unavailable('READER_FAILED'));
  const data = {
    contract: PROOF_CONTRACT, generated_at_utc: new Date(clock).toISOString().replace(/\.\d{3}Z$/, 'Z'), authority: false, language: 'da',
    rules: {completed_weeks_only: true, no_percentage_without_calibration_receipt: true, no_cross_week_aggregate: true, public_artifacts_only: true},
    open_issue: completed.open,
    completed_weeks: completed.block, pullback, challenger_a: challenger, scores_repository: scoresRepo,
  };
  if (FORBIDDEN_IN_DATA.test(JSON.stringify(data))) throw new Error('PROOF_DATA_FORBIDDEN_STRING');
  return data;
}

/** The page when the builder itself fails: every block is honestly unavailable. */
export function unavailableProofData(now = Date.now(), reason = 'BUILDER_FAILED') {
  const clock = now instanceof Date ? now.getTime() : now;
  return {contract: PROOF_CONTRACT, generated_at_utc: new Date(clock).toISOString().replace(/\.\d{3}Z$/, 'Z'), authority: false, language: 'da',
    rules: {completed_weeks_only: true, no_percentage_without_calibration_receipt: true, no_cross_week_aggregate: true, public_artifacts_only: true},
    open_issue: null, completed_weeks: unavailable(reason), pullback: unavailable(reason),
    challenger_a: {state: 'MISSING', reason, visibility: 'SHADOW_ONLY'}, scores_repository: unavailable(reason)};
}
