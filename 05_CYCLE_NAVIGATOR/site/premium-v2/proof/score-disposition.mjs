/**
 * Public presentation only. Owner disposition navigator-app #63/7748206330,
 * Archive #1578 / #2558. The delivery pointers and published freeze bytes match
 * the six Navigator records. W46 also has an original, zero-point archive
 * receipt. Its corrected chart belongs to the same unscored edition.
 * No admission decision for calibration and no change to the source records.
 */
const faults = [
  ['2026-W46', 33, 34, '1cee0508f21b7974f3200f60dc65ea51c81c536f7f9c155c89e58fec39ba7f0b'],
  ['2026-W47', 34, 35, 'bc6ca7623179ba588929c1c856db68dc7f981f0bcd65e749793dc178269de348'],
  ['2026-W48', 35, 36, 'c1ee5ead33c0b16cd6b0b1a60474b3710af74d90625ec7be9d56246a328b4fd0'],
  ['2026-W49', 36, 37, 'a1c312597797e88ab308c41c8d34cf8110196267bbd2e759b9c16b11eb90f3be'],
  ['2026-W50', 37, 38, '7a98628da6c60472dade05dce680714403cad0b41e818f0201e5a7b9a3d0b290'],
  ['2026-W51', 38, 39, '4da02ac161c1bbb966ef66c7f77a489c3e851d562a2961a511001db7acd72f1e'],
].map(([week, issue, machine, digest]) => ({week, issue, machine, digest}));
const originalW46 = '990d518786ad841d52c5fe41fe267b4c823c996b468383b3d0d356350ff6243b';
const matchesDigest = (f, digest) => f.digest === digest || (f.week === '2026-W46' && digest === originalW46);
const byWeek = week => faults.find(f => f.week === week);

export function unscoredLabel(reason, lang = 'da') {
  if (reason === 'SYSTEM_FAULT') return lang === 'en'
    ? 'System fault – fallback, not scored' : 'Systemfejl – fallback, ikke scoret';
  if (reason === 'IDENTITY_CONFLICT') return lang === 'en'
    ? 'Conflicting sources – no score' : 'Modstridende kilder – ingen score';
  return lang === 'en' ? 'Not yet scored' : 'Ikke scoret endnu';
}

// A partial match is enough to withhold a score. A conflict can never diagnose
// a different week. In particular public #39 and machine #39 are distinct.
export function scoreHold({forecast_week: week, public_issue_number: issue}, machine, digest) {
  const match = byWeek(week);
  if (machine !== undefined && (!Number.isInteger(machine) || machine <= 0)) return 'IDENTITY_CONFLICT';
  if (digest !== undefined && (typeof digest !== 'string' || !/^[a-f0-9]{64}$/i.test(digest))) return 'IDENTITY_CONFLICT';
  if (typeof digest === 'string') digest = digest.toLowerCase();
  if (!match && !faults.some(f => f.issue === issue || f.machine === machine || matchesDigest(f, digest))) return null;
  if (!match || match.issue !== issue || (machine !== undefined && machine !== match.machine) ||
      (digest !== undefined && !matchesDigest(match, digest))) return 'IDENTITY_CONFLICT';
  return 'SYSTEM_FAULT';
}

export function weekStart(week) {
  if (!/^20\d\d-W(?:0[1-9]|[1-4]\d|5[0-3])$/.test(week)) return NaN;
  const year = Number(week.slice(0, 4)), jan4 = Date.UTC(year, 0, 4);
  const start = jan4 + (7 * (Number(week.slice(-2)) - 1) - (new Date(jan4).getUTCDay() + 6) % 7) * 86400000;
  return new Date(start + 3 * 86400000).getUTCFullYear() === year ? start : NaN;
}

// Date.parse alone accepts a bare date, local time and normalized dates.
// Neither a start hour nor a snapshot clock may be inferred this way.
export function utcTime(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z$/.test(value)) return NaN;
  const ms = Date.parse(value);
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 19) === value.slice(0, 19) ? ms : NaN;
}
export function utcHour(value) {
  return typeof value === 'string' && /:00:00(?:\.0+)?Z$/.test(value) ? utcTime(value) : NaN;
}

export function scorecardHold(card) {
  const {forecast_week: week, public_issue_number: issue, lineage, price_range_precision: p} = card;
  const hold = scoreHold(card, lineage?.machine_issue_number, lineage?.public_proof?.freeze_sha256);
  if (hold === 'IDENTITY_CONFLICT') return hold;
  if (!Number.isFinite(weekStart(week))) return 'IDENTITY_CONFLICT';
  const path = week.replace('-', '/'), base = '05_CYCLE_NAVIGATOR/weekly/' + path + '/';
  // Migrated editions may omit a field. A different edition's explicit
  // source path or series key must never be treated as an omission.
  const differs = (source, expected) => source !== undefined && source !== expected;
  if (differs(card.outcome_week, week) || differs(lineage?.public_series_key, 'PUBLIC_CN' + issue + '__' + week) ||
      differs(lineage?.public_proof?.receipt, base + 'CYCLE_NAVIGATOR_SITE_PUBLIC_FREEZE_RECEIPT.json') ||
      differs(lineage?.public_series_binding, base + 'CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json') ||
      differs(card.public_series_binding, base + 'CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json') ||
      differs(p?.actuals, '03_DAILY_CAPTURE_LOGS/weekly/' + path + '.json')) return 'IDENTITY_CONFLICT';
  if (week >= '2026-W52') {
    const start = weekStart(week), from = utcHour(p?.scoring_valid_from_utc);
    if (!card.outcome_week || !p?.actuals || !card.public_series_binding ||
        !lineage?.machine_issue_number || !lineage?.public_proof?.freeze_sha256 ||
        p.score_window_policy !== 'FIRST_COMPLETE_UTC_HOUR_AT_OR_AFTER_FREEZE_v1' ||
        !(from >= start && from < start + 48 * 3600000) ||
        p.actuals_hourly_coverage !== 168) return 'IDENTITY_CONFLICT';
  }
  return hold;
}

// Keep the raw settlement key for chronology. The latest displayed result also
// needs the new week's own full, mature receipt. The strip has no such card for
// older rows, only the already checked public scoreboard and its provenance.
export function settledHold(row, snapshot, now = Date.now()) {
  const hold = scoreHold(row);
  const done = snapshot?.public_series?.latest_completed_score;
  const latest = row.public_issue_number === done?.public_issue_number;
  const card = latest && snapshot.public_scorecard;
  if (card && (card.forecast_week !== row.forecast_week || card.public_issue_number !== row.public_issue_number))
    return 'IDENTITY_CONFLICT';
  const reason = card ? scorecardHold(card) : hold;
  if (reason || row.forecast_week < '2026-W52') return reason;
  const end = weekStart(row.forecast_week) + 7 * 86400000;
  if (!(now >= end)) return 'NOT_YET_SCORED';
  if (latest) {
    const receipt = snapshot.latest_completed_forecast;
    const generated = utcTime(snapshot.generated_at), current = snapshot.public_series.current_public_projection;
    const lines = a => Array.isArray(a) && a.every(x => typeof x === 'string');
    if (!card || !(generated >= end && generated <= now) ||
        snapshot.public_series.contract !== 'CN_PUBLIC_SERIES_INDEX_v1' ||
        !Number.isInteger(snapshot.pointer?.issue_number) || projectionConflict(snapshot, current) ||
        snapshot.public_series.latest_site_freeze?.semantics !== 'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD' ||
        card.lineage?.machine_issue_number >= snapshot.pointer.issue_number ||
        !lines(receipt?.held_up) || !lines(receipt?.missed) ||
        receipt?.exact_ledger_issue !== row.public_issue_number || receipt.public_issue_number !== row.public_issue_number ||
        receipt.forecast_week !== row.forecast_week || done.forecast_week !== row.forecast_week ||
        card.contract !== 'CN_PUBLIC_WEEKLY_SCORECARD_v1' || receipt.contract !== 'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1' ||
        card.status !== done.status || receipt.status !== done.status || card.price_range_precision?.score !== done.price_range_score ||
        receipt.price_range_score !== done.price_range_score) return 'IDENTITY_CONFLICT';
  }
  return null;
}

// The shadow comparison was already validated against its own immutable
// issuance. Its common key with CN is the ISO week, not the Challenger digest.
export const comparisonHold = week => byWeek(week) ? 'SYSTEM_FAULT' : null;

// Compare the explicit public identities before either panel advances its
// clock. A machine issue only joins to another machine field, never to CN #.
function projectionConflict(snapshot, live = snapshot.public_live_precision) {
  const pointer = snapshot.pointer;
  const current = snapshot.public_series?.current_public_projection, site = snapshot.public_series?.latest_site_freeze;
  const agrees = row => row?.public_issue_number === live?.public_issue_number && row?.forecast_week === live?.forecast_week;
  if (!live || !agrees(current) || (site && !agrees(site))) return true;
  if (!pointer) return false;
  if (pointer.public_issue_number !== live.public_issue_number || typeof live.forecast_week !== 'string' ||
      pointer.iso_year !== Number(live.forecast_week.slice(0, 4)) || pointer.iso_week !== Number(live.forecast_week.slice(-2))) return true;
  return [current?.machine_issue_number, site?.machine_issue_number, snapshot.package?.issue_number]
    .some(machine => machine !== undefined && machine !== pointer.issue_number);
}

export function liveHold(snapshot) {
  const live = snapshot.public_live_precision, pointer = snapshot.pointer;
  if (projectionConflict(snapshot)) return 'IDENTITY_CONFLICT';
  const reason = scoreHold(live, pointer?.issue_number, live.freeze_sha256);
  if (live.forecast_week >= '2026-W52' && (!Number.isInteger(pointer?.issue_number) ||
      snapshot.public_series.latest_site_freeze?.semantics !== 'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD')) return 'IDENTITY_CONFLICT';
  if (reason !== 'SYSTEM_FAULT') return reason;
  const match = byWeek(live.forecast_week);
  return pointer?.status === 'DEGRADED' && pointer.issue_number === match.machine &&
    matchesDigest(match, live.freeze_sha256) ? reason : 'IDENTITY_CONFLICT';
}

// Derive gaps from the independently published slots, even during the first
// freeze before settlement. Never count them as scored weeks or invent a hash.
export function faultSlotsThrough(open, cards) {
  return faults.filter(f => f.week < open.forecast_week && f.issue < open.public_issue_number).reverse().map(f => {
    const card = cards.find(c => c.forecast_week === f.week && c.public_issue_number === f.issue);
    return {forecast_week: f.week, public_issue_number: f.issue, score_hold: 'SYSTEM_FAULT',
      freeze_sha256: f.digest, ...(f.week === '2026-W46' ? {archive_freeze_sha256: originalW46} : {}),
      ...(card ? {source: card.source} : {})};
  });
}
