/**
 * Public proof page (/proof/) · static renderer. Pure: data in, one HTML document out.
 *
 * The page is rendered at build time, so it needs no script and no client fetch: a block
 * whose source did not read is written as an honest "Ikke tilgængelig" line, never as a
 * zero. Danish only, like the other sub-pages. Source sentences (held up, missed, commit
 * subjects) are the source's own English and are marked lang="en".
 *
 * Shared words are taken verbatim from the private Navigator's "Træfsikkerhed" page
 * (navigator-app src/i18n/proof.ts, Danish dictionary) so the two pages never disagree.
 */

import {comparisonHold, scoreHold, unscoredLabel} from '../premium-v2/proof/score-disposition.mjs';

/** Verbatim from Navigator's Danish dictionary. proof.test.mjs pins these strings. */
export const NAVIGATOR_COPY = Object.freeze({
  title: 'Holdt prognosen?',
  priceRange: 'Price Range-præcision',
  scale: 'skala 0–100, ikke en sandsynlighed',
  held: 'Holdt',
  missed: 'Ramte ikke',
  noDetail: 'Kvitteringen har ingen detaljer her.',
  srcLang: 'Kildens egen tekst',
  windowsH: 'Pr. vindue',
  windows: Object.freeze({day_1_2: 'Dag 1–2', day_3_4: 'Dag 3–4', day_5_7: 'Dag 5–7'}),
  rows: 'Scorede rækker',
  rowsN: '{n} rækker (BTC og ETH × 3 vinduer)',
  coverage: 'Faktiske timer',
  coverageN: '{n} af 168 timer',
  formula: 'Formel',
  validFrom: 'Scoret fra',
  combined: 'Samlet score',
  combinedNone: 'Ikke defineret af kilden',
  structure: 'Markedsstruktur',
  structureNone: 'Kun analyse, ingen nøjagtighedsscore',
  frozen: 'Frosne påstande',
  frozenN: 'score {s} · {n} af {t} parametre scoret',
  frozenNoTotal: 'score {s} · {n} parametre scoret',
  // Counts only, so the heading says counts. Navigator still says "Pullback-træfrate pr. horisont" (review F3, PR #2436).
  pullbackH: 'Pullback-advarsler pr. horisont (antal)',
  pullbackLead: 'Modne advarsler fordelt på træf og falske alarmer. Søjlerne er antal, ikke en rate.',
  hits: 'Træf',
  falseAlarms: 'Falske alarmer',
  horizon: Object.freeze({'12h': '12 timer', '24h': '24 timer', '72h': '72 timer'}),
  horizonLine: '{h} træf · {f} falske alarmer · n = {m} modne',
  horizonRest: 'af {e} hændelser · {p} afventer · {u} ukendt',
  pullbackEmpty: 'Ingen modne pullback-advarsler endnu: 0 træf og 0 falske alarmer i alle tre horisonter. Ingen træfrate vises.',
  edge: 'Videnskabelig edge',
  edgeNotProven: 'Ikke bevist',
  issuances: 'Udstedelser i alt',
  newWarnings: 'Nye advarsler',
  challengerH: 'Officiel mod challenger',
  challengerLead: 'Challenger A er en simpel volatilitetstest ved siden af Cycle Navigator, aldrig en erstatning for den officielle ugeprognose.',
  official: 'Officiel CN',
  challenger: 'Challenger A',
  shadow: 'SHADOW_ONLY',
  shadowText: 'Skygge: ingen handelssignaler, ingen officiel prognose, ingen forfremmelse.',
  intervalScore: 'Intervalscore på samme rækker (lavere er bedre)',
  benchmark: 'Simpel benchmark (EQW_PRIOR)',
  b1: 'B1 mangler sammenlignelig score',
  compN: '{w} · N = {n} · scoret {d}',
  issued: 'Udstedt {i} · først på main {k}',
  noComparison: 'Udstedelsen er frosset, men ingen moden sammenligning er udgivet endnu.',
  challengerMissing: 'Ingen godkendt, uforanderlig Challenger-udstedelse er publiceret. Der vises ingen konstruerede tal.',
  challengerInvalid: 'Challenger-filen blev afvist ({r}). Der vises ingen tal fra den.',
  unavailable: 'Kilden kunne ikke læses',
  rulesH: 'Sådan læses siden',
  rulePriceRange: 'Price Range-præcision er en formelscore fra 0 til 100, ikke en sandsynlighed. Der vises ingen procent som sandsynlighed eller træfrate.',
  ruleStructure: 'Markedsstruktur er analyse fra CN #27 og frem og har ingen nøjagtighedsscore.',
  ruleChallenger: 'Challenger A er altid mærket SHADOW_ONLY og kan ikke give en handling.',
});
const C = NAVIGATOR_COPY;
/** Below this many matured warnings the page says the sample is small. No rate is shown at any n. */
export const SMALL_N = 30;
const SCORES_REPO_URL = 'https://github.com/Donh91/CycleNavigator-scores';

const MONTHS = ['jan.', 'feb.', 'mar.', 'apr.', 'maj', 'jun.', 'jul.', 'aug.', 'sep.', 'okt.', 'nov.', 'dec.'];
const esc = v => String(v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fill = (text, values) => text.replace(/\{(\w+)\}/g, (_, k) => String(values[k]));

/** Danish number: comma decimals, dot thousands, no trailing zeros. */
export function daNumber(value, maxFraction = 2) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '–';
  const fixed = value.toFixed(maxFraction);
  let [whole, fraction = ''] = fixed.split('.');
  fraction = fraction.replace(/0+$/, '');
  const sign = whole.startsWith('-') ? '−' : '';
  whole = whole.replace('-', '').replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  return sign + whole + (fraction ? ',' + fraction : '');
}
/** Fixed two decimals, for table columns where digits must line up. */
const score2 = value => (typeof value === 'number' && Number.isFinite(value) ? value.toFixed(2).replace('.', ',') : '–');
/** CN's own challenger formatting: four significant digits. */
export const sig4 = value => (typeof value === 'number' && Number.isFinite(value) ? daNumber(Number(value.toPrecision(4)), 8) : '–');
/** Prices as the root page prints them: BTC in whole dollars, ETH with two decimals. */
const money = (value, asset) => {
  if (value === null) return '–';
  if (asset === 'BTC') return daNumber(Math.round(value), 0);
  const [whole, fraction] = value.toFixed(2).split('.');
  return daNumber(Number(whole), 0) + ',' + fraction;
};

export function daDate(isoText) {
  const d = new Date(isoText.length === 10 ? isoText + 'T00:00:00Z' : isoText);
  return d.getUTCDate() + '. ' + MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
}
export function daDateTime(isoText) {
  const d = new Date(isoText);
  const two = n => String(n).padStart(2, '0');
  return daDate(isoText) + ', ' + two(d.getUTCHours()) + ':' + two(d.getUTCMinutes()) + ' UTC';
}
/** "23.–29. nov. 2026", or "30. nov.–6. dec. 2026" across a month boundary. */
export function daPeriod(start, end) {
  const a = new Date(start.length === 10 ? start + 'T00:00:00Z' : start), b = new Date(end.length === 10 ? end + 'T00:00:00Z' : end);
  if (a.getUTCFullYear() === b.getUTCFullYear() && a.getUTCMonth() === b.getUTCMonth()) return a.getUTCDate() + '.–' + daDate(end);
  if (a.getUTCFullYear() === b.getUTCFullYear()) return a.getUTCDate() + '. ' + MONTHS[a.getUTCMonth()] + '–' + daDate(end);
  return daDate(start) + '–' + daDate(end);
}
const time = (isoText, text) => '<time datetime="' + esc(isoText) + '">' + esc(text) + '</time>';
/** "2026-W48" as Danish words. */
export const daWeek = label => 'uge ' + Number(label.slice(6)) + ', ' + label.slice(0, 4);
const issueRange = issues => (issues.length === 0 ? '' : issues.length === 1 ? 'CN #' + issues[0]
  : issues.every((n, i) => i === 0 || n === issues[i - 1] + 1) ? 'CN #' + issues[0] + '–#' + issues[issues.length - 1]
    : issues.map(n => 'CN #' + n).join(', '));
const statusWord = status => (/^FINAL(?:_|$)/.test(status) ? 'Endelig' : status);

const REASONS = {
  SERIES_INDEX_UNREADABLE: 'Den offentlige serieoversigt kunne ikke læses.',
  SERIES_INDEX_INVALID: 'Den offentlige serieoversigt følger ikke sin kontrakt.',
  SCORECARDS_MISSING: 'De offentlige scorekort blev ikke fundet.',
  SERIES_SCORECARD_MISMATCH: 'Serieoversigten og det nyeste scorekort er uenige om den seneste afsluttede uge.',
  PUBLIC_SNAPSHOT_MISMATCH: 'Scorekortene og sidens offentlige data er uenige om den seneste afsluttede uge.',
  DUPLICATE_PUBLIC_ISSUE: 'To scorekort har samme udgavenummer.',
  AWAITING_FIRST_QUALIFIED_RESEARCH_REPORT: 'Der er ingen kvalificeret forskningsrapport fra de seneste tre dage.',
  STALE_OR_CONTRADICTORY_REPORT_CLOCK: 'Den seneste forskningsrapport er for gammel til at blive vist som aktuel.',
  SNAPSHOT_MISSING: 'Øjebliksbilledet af arkivet mangler.',
  SNAPSHOT_INVALID: 'Øjebliksbilledet af arkivet følger ikke sin kontrakt.',
};
function unavailable(block, what) {
  const reason = REASONS[block.reason] || 'Kilden mangler eller følger ikke sin kontrakt.';
  return '<p class="unavailable" role="note" data-state="unavailable"><strong>Ikke tilgængelig: ' + esc(what) + '.</strong> ' +
    esc(C.unavailable) + '. ' + esc(reason) + ' Mangler er ikke nul. <code>' + esc(block.reason || 'UNAVAILABLE') + '</code></p>';
}
const uncalibrated = note => '<span class="chip chip-quiet" title="' + esc(note) + '">Ukalibreret</span>';
const sourceLine = parts => '<p class="source-line">Kilde: ' + parts.join(' · ') + '</p>';
/** The source's own English sentences, verbatim. */
function sourceList(items) {
  if (!items.length) return '<p class="muted">' + esc(C.noDetail) + '</p>';
  return '<ul class="source-text" lang="en" data-source-text>' + items.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>';
}

/* ----- 1. completed weeks ----- */

function weekOverview(weeks) {
  const body = weeks.map(w => w.score_hold
    ? '<tr id="cn-' + w.public_issue_number + '" data-issue="' + w.public_issue_number + '" data-state="unscored">' +
      '<th scope="row">CN #' + w.public_issue_number + '<span class="sub">' + esc(daWeek(w.forecast_week)) + '</span></th>' +
      '<td colspan="4" class="muted">' + esc(unscoredLabel(w.score_hold)) + '</td></tr>'
    : '<tr data-issue="' + w.public_issue_number + '">' +
    '<th scope="row"><a href="#cn-' + w.public_issue_number + '">CN #' + w.public_issue_number + '</a><span class="sub">' + esc(daWeek(w.forecast_week)) + '</span></th>' +
    '<td class="bar-cell"><span class="bar" aria-hidden="true"><span style="width:' + w.price_range_score.toFixed(2) + '%"></span></span></td>' +
    '<td class="num strong" data-figure="price-range">' + score2(w.price_range_score) + '</td>' +
    '<td class="num wide-only">' + score2(w.btc_score) + '</td><td class="num wide-only">' + score2(w.eth_score) + '</td></tr>').join('');
  return '<table class="weeks-table"><caption>' + esc(C.priceRange) + ' pr. afsluttet uge · ' + esc(C.scale) + '. Nyeste uge øverst.</caption>' +
    '<thead><tr><th scope="col">Udgave</th><th scope="col" class="bar-head"><span class="axis" aria-hidden="true"><span>0</span><span>50</span><span>100</span></span><span class="sr">Søjle</span></th>' +
    '<th scope="col" class="num">Score</th><th scope="col" class="num wide-only">BTC</th><th scope="col" class="num wide-only">ETH</th></tr></thead><tbody>' + body + '</tbody></table>';
}

/** Window scores when the source has no per-row ranges (older weeks): shown on their own, like Navigator does. */
function windowScores(w) {
  if (!w.windows.length) return '';
  return '<h4>' + esc(C.windowsH) + '</h4><dl class="facts" data-windows-only>' + w.windows.map(x => '<div><dt>' + esc(C.windows[x.id] || x.id) +
    '</dt><dd>vinduets score ' + daNumber(x.score) + '</dd></div>').join('') + '</dl>';
}

function weekRows(w) {
  if (!w.rows.length) return windowScores(w);
  const groups = [...new Set(w.rows.map(r => r.window))];
  const range = (low, high, asset) => (low === null ? '–' : money(low, asset) + '–<wbr>' + money(high, asset));
  const body = groups.map(id => {
    const windowScore = w.windows.find(x => x.id === id);
    return '<tbody><tr class="group"><th scope="rowgroup" colspan="4">' + esc(C.windows[id] || id) +
      (windowScore ? ' · vinduets score ' + daNumber(windowScore.score) : '') + '</th></tr>' +
      w.rows.filter(r => r.window === id).map(r => '<tr><th scope="row">' + esc(r.asset) + '</th><td class="num">' + range(r.forecast_low, r.forecast_high, r.asset) +
        '</td><td class="num">' + range(r.actual_low, r.actual_high, r.asset) + '</td><td class="num strong">' + score2(r.score) + '</td></tr>').join('') + '</tbody>';
  }).join('');
  return '<h4>' + esc(C.windowsH) + '</h4><table class="rows-table"><caption>Frosset prognoseinterval og faktisk interval (lav–høj) pr. vindue, CN #' + w.public_issue_number + '</caption>' +
    '<thead><tr><th scope="col">Aktiv</th><th scope="col" class="num">Prognose</th><th scope="col" class="num">Faktisk</th><th scope="col" class="num">Score</th></tr></thead>' + body + '</table>';
}

function weekDetail(w, open) {
  const facts = [
    [C.priceRange, daNumber(w.price_range_score) + ' · BTC ' + daNumber(w.btc_score) + ' · ETH ' + daNumber(w.eth_score)],
    [C.rows, w.rows.length ? fill(C.rowsN, {n: w.rows.length}) : 'Ingen rækker i kilden'],
    [C.coverage, w.hourly_coverage !== null ? fill(C.coverageN, {n: w.hourly_coverage}) : '–'],
    [C.validFrom, w.scoring_valid_from_utc ? time(w.scoring_valid_from_utc, daDateTime(w.scoring_valid_from_utc)) : '–', true],
    [C.formula, w.formula ? '<code>' + esc(w.formula) + '</code>' : '–', true],
    [C.combined, C.combinedNone],
    [C.structure, w.structure_status === 'ANALYSIS_ONLY_NOT_SCORED' ? C.structureNone : '–'],
  ];
  if (w.frozen_claims) facts.push([C.frozen, fill(w.frozen_claims.total !== null ? C.frozenN : C.frozenNoTotal,
    {s: daNumber(w.frozen_claims.score), n: w.frozen_claims.scored, t: w.frozen_claims.total ?? ''})]);
  const evaluated = w.evaluated_in ? ' · vurderet i CN #' + w.evaluated_in.public_issue_number : '';
  return '<details class="week" id="cn-' + w.public_issue_number + '"' + (open ? ' open' : '') + ' data-issue="' + w.public_issue_number + '" data-week="' + esc(w.forecast_week) + '">' +
    '<summary><span class="week-name">CN #' + w.public_issue_number + ' · ' + esc(daWeek(w.forecast_week)) + '</span>' +
    '<span class="week-score"><span class="sr">' + esc(C.priceRange) + ' </span>' + daNumber(w.price_range_score) + '</span></summary>' +
    '<div class="week-body"><p class="muted">' + esc(daPeriod(w.period.start, w.period.end)) + ' · ' + esc(statusWord(w.status)) + ' <code>' + esc(w.status) + '</code></p>' +
    '<div class="held-missed"><section aria-label="' + esc(C.held) + ', CN #' + w.public_issue_number + '" data-list="held"><h4>' + esc(C.held) + '</h4>' + sourceList(w.held_up) + '</section>' +
    '<section aria-label="' + esc(C.missed) + ', CN #' + w.public_issue_number + '" data-list="missed"><h4>' + esc(C.missed) + '</h4>' + sourceList(w.missed) + '</section></div>' +
    '<p class="muted small">' + esc(C.srcLang) + evaluated + '.</p>' +
    '<dl class="facts">' + facts.map(([k, v, raw]) => '<div><dt>' + esc(k) + '</dt><dd>' + (raw ? v : esc(v)) + '</dd></div>').join('') + '</dl>' +
    weekRows(w) +
    sourceLine([esc(w.source.artifact), 'ugen sluttede ' + time(w.source.week_ended, daDate(w.source.week_ended)),
      '<span class="hash">sha256 ' + esc(w.source.sha256.slice(0, 16)) + '…</span>']) + '</div></details>';
}

function completedWeeks(block, open) {
  const head = '<section class="card" id="uger" aria-labelledby="uger-h"><div class="card-head"><h2 id="uger-h">Afsluttede uger</h2>' +
    uncalibrated('En formelscore, ikke en kalibreret sandsynlighed') + '</div>';
  // If the weekly pipeline stalls, the open week can end before it is scored: say so instead of "not finished".
  const openHold = open && (open.score_hold || scoreHold(open));
  const openNote = !open ? '' : '<p class="muted" id="cn-' + open.public_issue_number + '" data-open-week="' +
    (openHold ? 'excluded' : open.week_ended ? 'ended-unscored' : 'running') + '">CN #' + open.public_issue_number + ' · ' +
    esc(daWeek(open.forecast_week)) + ' · ' + esc(unscoredLabel(openHold)) +
    (openHold ? '' : open.week_ended ? '. Ugen er afsluttet.' : '. Ugen er i gang.') + '</p>';
  const slots = [...(block.fault_slots || [])];
  for (const w of block.withheld || []) {
    if (!slots.some(s => s.public_issue_number === w.public_issue_number || s.forecast_week === w.forecast_week)) slots.push(w);
  }
  if (block.state === 'EMPTY') return head + '<p class="unavailable" role="note" data-state="empty"><strong>Ingen afsluttede uger med Price Range-score endnu.</strong> Der vises ingen tal, før en uge er afsluttet og scoret.</p>' +
    openNote + (slots.length ? weekOverview(slots) : '') + '</section>';
  if (block.state !== 'OK') return head + unavailable(block, 'afsluttede uger') + '</section>';
  const weeks = block.weeks.filter(w => !scoreHold(w)), issues = weeks.map(w => w.public_issue_number).sort((a, b) => a - b);
  for (const w of block.weeks) {
    if (!slots.some(s => s.public_issue_number === w.public_issue_number)) slots.push({...w, score_hold: scoreHold(w)});
  }
  slots.sort((a, b) => b.public_issue_number - a.public_issue_number);
  const notes = [];
  const legacy = block.excluded.no_price_range_score;
  if (legacy.length) notes.push(legacy.length + (legacy.length === 1 ? ' ældre udgave' : ' ældre udgaver') + ' (' + issueRange([...legacy].sort((a, b) => a - b)) + ') har ingen Price Range-score i kilden og vises ikke.');
  if (block.excluded.unreadable) notes.push(block.excluded.unreadable + (block.excluded.unreadable === 1 ? ' scorekort kunne ikke læses og er udeladt.' : ' scorekort kunne ikke læses og er udeladt.') + ' Mangler er ikke nul.');
  return head +
    '<p class="lead"><strong data-figure="weeks-n">' + weeks.length + (weeks.length === 1 ? ' afsluttet uge' : ' afsluttede uger') + '</strong> med ' + esc(C.priceRange) + ' (' + esc(issueRange(issues)) + '). ' +
    'Scoren er en formelscore, ' + esc(C.scale) + '. Der vises ingen samlet score på tværs af uger.</p>' +
    (weeks.length < 4 ? '<p class="muted">Kort historik: ' + weeks.length + (weeks.length === 1 ? ' uge' : ' uger') + ' er for lidt til at se et mønster.</p>' : '') +
    openNote + weekOverview(slots) +
    '<h3>Uge for uge: holdt og ramte ikke</h3><div class="weeks-list">' + weeks.map((w, i) => weekDetail(w, i === 0)).join('') + '</div>' +
    (notes.length ? '<ul class="notes">' + notes.map(n => '<li>' + esc(n) + '</li>').join('') + '</ul>' : '') +
    sourceLine(['offentlige scorekort (' + esc(block.source.artifact) + ')', 'seneste uge i kilden sluttede ' + time(block.source.latest_week_ended, daDate(block.source.latest_week_ended))]) +
    '</section>';
}

/* ----- 2. pullback ----- */

function pullbackBars(horizons) {
  const max = Math.max(0, ...horizons.map(h => h.matured));
  const W = 320, H = 14;
  return '<ul class="pb-list" data-chart="pullback-hits" data-max-matured="' + max + '">' + horizons.map(h => {
    const hw = max ? (h.hits / max) * W : 0, fw = max ? (h.false_alarms / max) * W : 0;
    return '<li data-horizon="' + h.id + '" data-hits="' + h.hits + '" data-false-alarms="' + h.false_alarms + '" data-matured="' + h.matured + '">' +
      '<p class="pb-name">' + esc(C.horizon[h.id]) + '</p>' +
      '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" aria-hidden="true" focusable="false"><rect class="track" x="0" y="' + (H / 2 - 0.5) + '" width="' + W + '" height="1"/>' +
      (hw > 0 ? '<rect class="hit" x="0" y="0" width="' + hw.toFixed(2) + '" height="' + H + '"/>' : '') +
      (fw > 0 ? '<rect class="false-alarm" x="' + (hw + 0.75).toFixed(2) + '" y="0.75" width="' + Math.max(0, fw - 1.5).toFixed(2) + '" height="' + (H - 1.5) + '" vector-effect="non-scaling-stroke"/>' : '') + '</svg>' +
      '<p class="pb-counts"><strong data-figure="pullback-' + h.id + '">' + esc(fill(C.horizonLine, {h: h.hits, f: h.false_alarms, m: h.matured})) + '</strong>' +
      '<span>' + esc(fill(C.horizonRest, {e: h.events, p: h.pending, u: h.unknown})) + '</span></p></li>';
  }).join('') + '</ul><p class="legend"><span><i class="key key-hit" aria-hidden="true"></i>' + esc(C.hits) + '</span><span><i class="key key-false" aria-hidden="true"></i>' + esc(C.falseAlarms) + '</span></p>';
}

function pullback(block) {
  const head = '<section class="card" id="pullback" aria-labelledby="pullback-h"><div class="card-head"><h2 id="pullback-h">' + esc(C.pullbackH) + '</h2>' +
    uncalibrated('Forskning: antal, ingen rate og ingen sandsynlighed') + '</div>';
  if (block.state !== 'OK') return head + unavailable(block, 'pullback-træf') + '</section>';
  const maxN = Math.max(0, ...block.horizons.map(h => h.matured));
  const sample = block.all_zero ? '<p class="statement" data-state="pullback-empty">' + esc(C.pullbackEmpty) + '</p>'
    : maxN < SMALL_N ? '<p class="statement" data-state="pullback-small-n">Lille n: højst ' + maxN + (maxN === 1 ? ' moden advarsel' : ' modne advarsler') + ' pr. horisont. Det er for få til at vise en rate, så der står kun antal.</p>'
      : '<p class="statement" data-state="pullback-counts">Der vises kun antal. Kilden udgiver ingen træfrate, før advarslerne er bevist offentliggjort på forhånd.</p>';
  const period = block.period ? '<p><strong>Periode:</strong> rullende 14 dage, ' + time(block.period.start_utc, daDate(block.period.start_utc)) + ' til ' +
    time(block.period.end_utc, daDateTime(block.period.end_utc)) + '.</p>' : '<p><strong>Periode:</strong> ikke tilgængelig i kilden.</p>';
  const definition = block.definition ? '<p data-definition><strong>Definition:</strong> En advarsel er en ny eller skærpet pullback-advarsel i det officielle Kompas; gentagelser af samme tilstand tæller ikke. ' +
    'Et træf er, at BTC’s timelukkekurs falder mindst så meget inden for horisonten: ' +
    block.definition.map(r => esc(C.horizon[r.id]) + ' ' + daNumber(Math.abs(r.btc_close_decline_pct), 1) + ' %').join(', ') +
    '. En moden advarsel uden det fald er en falsk alarm. Tærsklerne er forskningshypoteser, ikke officielle pullback-klasser.</p>'
    : '<p><strong>Definition:</strong> ikke tilgængelig i kilden.</p>';
  return head + '<p class="lead">' + esc(C.pullbackLead) + '</p>' + pullbackBars(block.horizons) + sample +
    '<div class="prose">' + period + definition + '</div>' +
    '<dl class="facts"><div><dt>' + esc(C.edge) + '</dt><dd>' + esc(block.edge === 'NOT_PROVEN' ? C.edgeNotProven : block.edge) + ' <code>' + esc(block.edge) + '</code></dd></div>' +
    '<div><dt>' + esc(C.issuances) + '</dt><dd>' + (block.issuances ?? '–') + '</dd></div><div><dt>' + esc(C.newWarnings) + '</dt><dd>' + (block.new_warnings ?? '–') + '</dd></div></dl>' +
    sourceLine([esc(block.source.artifact), 'dannet ' + time(block.source.generated_at_utc, daDateTime(block.source.generated_at_utc)),
      '<span class="hash">sha256 ' + esc(String(block.source.sha256).slice(0, 16)) + '…</span>']) + '</section>';
}

/* ----- 3. Challenger A ----- */

function challenger(block) {
  const head = '<section class="card" id="challenger" aria-labelledby="challenger-h" data-visibility="SHADOW_ONLY"><div class="card-head"><h2 id="challenger-h">' + esc(C.challengerH) + '</h2>' +
    uncalibrated('En intervalscore for én uge, ingen sandsynlighed') + '</div><p class="lead">' + esc(C.challengerLead) + '</p>';
  const shadowBadge = '<span class="chip chip-shadow" data-shadow="SHADOW_ONLY"><span aria-hidden="true">○</span> ' + esc(C.shadow) + '</span>';
  const hold = block.score_hold || comparisonHold(block.week) || comparisonHold(block.comparison?.week);
  const comparison = block.state === 'OK' && !hold ? block.comparison : null;
  // A file whose week has not ended is not rejected; it is simply not a completed week yet.
  const missing = hold ? unscoredLabel(hold) : block.state === 'OK' ? C.noComparison : block.reason === 'WEEK_NOT_COMPLETE' ? 'Challenger-ugen er ikke afsluttet endnu. Der vises ingen tal fra den.'
    : block.state === 'INVALID' ? fill(C.challengerInvalid, {r: block.reason}) : C.challengerMissing;
  const compLine = comparison ? '<p class="muted">' + esc(fill(C.compN, {w: daWeek(comparison.week), n: comparison.n, d: daDateTime(comparison.scored_utc)})) + '</p>' : '';
  const official = '<article class="pair-card" aria-labelledby="pair-official-h" data-pair="official"><div class="pair-head"><h3 id="pair-official-h">' + esc(C.official) + '</h3></div>' +
    (comparison ? '<p class="big" data-figure="cn-interval">' + sig4(comparison.scores.CN) + '</p><p>' + esc(C.intervalScore) + '</p>' + compLine +
      '<p class="muted">' + esc(C.benchmark) + ': ' + sig4(comparison.scores.EQW_PRIOR) + ' · ' + esc(C.b1) + '</p>'
      : '<p class="muted" data-state="challenger-' + block.state.toLowerCase() + '">' + esc(missing) + '</p>') + '</article>';
  const shadow = '<article class="pair-card pair-shadow" aria-labelledby="pair-challenger-h" data-pair="challenger" data-visibility="SHADOW_ONLY"><div class="pair-head"><h3 id="pair-challenger-h">' + esc(C.challenger) + '</h3>' + shadowBadge + '</div>' +
    (block.state === 'OK'
      ? (comparison ? '<p class="big" data-figure="a-interval">' + sig4(comparison.scores.A) + '</p><p>' + esc(C.intervalScore) + '</p>' + compLine : '<p class="muted">' + esc(missing) + '</p>') +
        '<p class="muted">' + esc(daWeek(block.week)) + ' · ' + esc(fill(C.issued, {i: daDateTime(block.issued_utc), k: daDateTime(block.first_public_utc)})) + '</p>'
      : '<p class="muted">' + esc(missing) + '</p>') +
    '<p class="small">' + esc(C.shadowText) + '</p></article>';
  const caveat = comparison ? '<p class="statement">Én moden uge med N = ' + comparison.n + ' rækker. Det er et forskningsspor ved siden af produktet og intet bevis for edge: en enkelt uge kan ikke vise, hvilken metode der er bedst.</p>' : '';
  const source = block.state === 'OK' ? sourceLine([esc(block.source.artifact) + ' (' + esc(daWeek(block.week)) + ')',
    (comparison ? 'scoret ' : 'offentliggjort ') + time(block.source.date_utc, daDateTime(block.source.date_utc))].concat(comparison ? ['<span class="hash">commit ' + esc(comparison.commit) + '</span>'] : [])) : '';
  return head + '<div class="pair">' + official + shadow + '</div>' + caveat +
    '<p class="muted">Challenger A er et skyggespor (forskning). Det styrer ikke den officielle prognose, Kompasset eller noget andet på siden.</p>' + source + '</section>';
}

/* ----- 4. scores repository ----- */

function scoresRepository(block) {
  const head = '<section class="card" id="arkiv" aria-labelledby="arkiv-h"><div class="card-head"><h2 id="arkiv-h">Offentligt scorearkiv</h2>' +
    '<span class="chip chip-warn" data-live="false">Ikke live</span></div>';
  if (block.state !== 'OK') return head + unavailable(block, 'det offentlige scorearkiv') + '</section>';
  const mirrored = block.mirrored_issues, missing = block.alignment.filter(a => !a.in_archive).map(a => a.public_issue_number).sort((a, b) => a - b);
  const last = time(block.last_commit_utc, daDate(block.last_commit_utc)), captured = time(block.captured_at_utc, daDate(block.captured_at_utc));
  const contents = [block.contents.scorecards + ' scorekort' + (mirrored.length ? ' (' + issueRange(mirrored) + ')' : '')];
  if (block.contents.forecast_freezes !== null) contents.push(block.contents.forecast_freezes + ' frosne prognoser');
  if (block.contents.source_receipts !== null) contents.push(block.contents.source_receipts + ' kildekvitteringer');
  if (block.contents.verification_scripts !== null) contents.push(block.contents.verification_scripts + ' verifikationsscripts');
  let lineup = '';
  if (block.shown_n) {
    lineup = '<h3>Sådan passer arkivet med ugerne ovenfor</h3><p data-figure="archive-alignment"><strong>' + block.mirrored_n + ' af ' + block.shown_n + ' viste uger</strong> findes i arkivet. ' +
      (block.mirrored_n ? (block.identical_n === block.mirrored_n && !block.mismatch_n ? (block.mirrored_n === 1 ? 'Kopien er' : 'Alle ' + block.mirrored_n + ' kopier er') + ' byte-identiske med kildens scorekort (samme sha256). '
        : block.identical_n + ' af ' + block.mirrored_n + ' kopier er byte-identiske med kildens scorekort; ' + block.mismatch_n + ' afviger. ') : '') +
      (missing.length ? missing.length + (missing.length === 1 ? ' uge' : ' uger') + ' (' + esc(issueRange(missing)) + ') er ikke i arkivet.' : '') + '</p>' +
      '<div class="table-scroll" tabindex="0" role="region" aria-label="Arkivets dækning af de viste uger"><table class="plain-table"><thead><tr><th scope="col">Udgave</th><th scope="col">I arkivet</th><th scope="col">Kopi mod kilde</th></tr></thead><tbody>' +
      block.alignment.map(a => '<tr data-issue="' + a.public_issue_number + '" data-in-archive="' + a.in_archive + '"><th scope="row">CN #' + a.public_issue_number + '<span class="sub">' + esc(daWeek(a.forecast_week)) + '</span></th>' +
        '<td>' + (a.in_archive ? '● Ja' + (a.added_utc ? ', tilføjet ' + time(a.added_utc, daDate(a.added_utc)) : '') : '○ Nej') + '</td>' +
        '<td>' + (a.byte_identical === true ? 'Byte-identisk' : a.byte_identical === false ? 'Afviger fra kilden' : '–') + '</td></tr>').join('') + '</tbody></table></div>';
  }
  const others = block.other_mirrored.issues.length ? '<p class="muted">Arkivet har også ' + esc(issueRange(block.other_mirrored.issues)) + ' i et ældre format uden Price Range-score; ' +
    block.other_mirrored.identical_n + ' af ' + block.other_mirrored.issues.length + ' er byte-identiske med kilden. De vises ikke blandt ugerne ovenfor.</p>' : '';
  const status = block.self_declared_status ? '<div class="span"><dt>Arkivets egen status</dt><dd><span lang="en" data-source-text>' + esc(block.self_declared_status) + '</span>' +
    (block.self_declared_independent_proof ? ' · <span lang="en" data-source-text>Independent proof: ' + esc(block.self_declared_independent_proof) + '</span>' : '') + '</dd></div>' : '';
  return head +
    '<p class="lead"><span class="repo-name">' + esc(block.repository) + '</span> er et separat offentligt arkiv med kopier af scorekortene og sin egen commit-historik. ' +
    'Det viser, hvad der lå offentligt hvornår. Det er ikke et uafhængigt bevis: kopierne er lagt ud af samme udgiver, og et commit-tidspunkt er ikke et uafhængigt tidsstempel.</p>' +
    '<p class="statement" data-state="archive-stopped">Arkivet er ikke opdateret siden ' + last + '. Uger efter den dato findes ikke i arkivet. Øjebliksbilledet her er taget ' + captured + ' og opdateres ikke automatisk.</p>' +
    '<dl class="facts"><div><dt>Seneste commit</dt><dd>' + time(block.last_commit_utc, daDateTime(block.last_commit_utc)) + ' <code>' + esc(block.head_commit) + '</code></dd></div>' +
    '<div><dt>Commits i alt</dt><dd data-figure="archive-commits">' + block.commit_count + ' (' + esc(daPeriod(block.first_commit_utc, block.last_commit_utc)) + ')</dd></div>' +
    '<div><dt>Indhold</dt><dd>' + esc(contents.join(', ')) + (block.tracked_file_count !== null ? ' · ' + block.tracked_file_count + ' filer i alt' : '') + '</dd></div>' + status + '</dl>' +
    lineup + others +
    '<h3>Commit-historik</h3><ol class="commit-list" aria-label="Arkivets commit-historik, nyeste først">' +
    block.commits.map(c => '<li><p class="commit-meta">' + time(c.committed_utc, daDateTime(c.committed_utc)) + ' · <code>' + esc(c.commit) + '</code> · ' +
      c.files_changed + (c.files_changed === 1 ? ' fil' : ' filer') + '</p><p lang="en" data-source-text>' + esc(c.subject) + '</p></li>').join('') +
    '</ol><p class="small">Beskrivelserne er arkivets egen tekst.</p>' +
    '<p><a class="out" href="' + SCORES_REPO_URL + '" target="_blank" rel="noopener noreferrer">Åbn arkivet på GitHub<span class="sr"> (åbner i nyt vindue)</span> ↗</a></p>' +
    sourceLine([esc(block.source.artifact) + ' (øjebliksbillede af arkivets git-historik)', 'taget ' + captured]) + '</section>';
}

/* ----- page ----- */

function sourcesTable(data) {
  const rows = [];
  const w = data.completed_weeks, p = data.pullback, c = data.challenger_a, s = data.scores_repository;
  rows.push(['Afsluttede uger', w.state === 'OK' ? 'Offentlige scorekort, ' + w.n + ' filer (' + w.source.artifact + ')' : 'Ikke tilgængelig',
    w.state === 'OK' ? 'Seneste uge i kilden sluttede ' + daDate(w.source.latest_week_ended) : '–']);
  rows.push([C.pullbackH, p.state === 'OK' ? p.source.artifact : 'Ikke tilgængelig', p.state === 'OK' ? 'Dannet ' + daDateTime(p.source.generated_at_utc) : '–']);
  rows.push([C.challengerH, c.state === 'OK' ? c.source.artifact + ' (' + daWeek(c.week) + ')' : 'Ikke tilgængelig', c.state === 'OK' ? daDateTime(c.source.date_utc) : '–']);
  rows.push(['Offentligt scorearkiv', s.state === 'OK' ? s.source.artifact : 'Ikke tilgængelig', s.state === 'OK' ? 'Taget ' + daDate(s.captured_at_utc) + ' · seneste commit ' + daDate(s.last_commit_utc) : '–']);
  return '<div class="table-scroll" tabindex="0" role="region" aria-label="Kilder og datoer"><table class="plain-table"><thead><tr><th scope="col">Blok</th><th scope="col">Kildeartefakt</th><th scope="col">Dato</th></tr></thead><tbody>' +
    rows.map(r => '<tr><th scope="row">' + esc(r[0]) + '</th><td>' + esc(r[1]) + '</td><td>' + esc(r[2]) + '</td></tr>').join('') + '</tbody></table></div>';
}

export function renderProofHtml(data) {
  const updated = time(data.generated_at_utc, daDateTime(data.generated_at_utc));
  return '<!doctype html>\n<html lang="da">\n<head>\n<meta charset="utf-8">\n' +
    '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n' +
    '<title>Cycle Navigator · Offentligt regnskab</title>\n' +
    '<meta name="description" content="Cycle Navigators offentlige regnskab: afsluttede uger, pullback-træf med antal, Challenger A som skyggespor og det offentlige scorearkiv.">\n' +
    '<link rel="icon" href="../favicon.svg" type="image/svg+xml">\n<link rel="stylesheet" href="./proof.css">\n</head>\n<body>\n' +
    '<a class="skip" href="#indhold">Spring til indhold</a>\n' +
    '<header class="top"><div class="shell topbar"><a class="brand" href="../"><span class="logo" aria-hidden="true">CN<span class="logo-dot">.</span></span><span><strong>CYCLE NAVIGATOR</strong><small>OFFENTLIGT REGNSKAB</small></span></a>' +
    '<a class="back" href="../">← Til forsiden</a></div></header>\n' +
    '<main id="indhold" class="shell">\n<header class="page-head"><p class="eyebrow">Cycle Navigator · Offentligt regnskab</p><h1>' + esc(C.title) + '</h1>' +
    '<p class="intro">Cycle Navigators eget regnskab: hvad de afsluttede prognoser ramte, og hvad de ikke ramte. Hvert tal står med sin uge og sin kilde. Der er ingen samlet score og ingen procent som sandsynlighed eller træfrate.</p>' +
    '<p class="updated" data-updated>Sidst opdateret ' + updated + ' · kun afsluttede uger</p>' +
    '<nav class="toc" aria-label="På denne side"><a href="#uger">Afsluttede uger</a><a href="#pullback">Pullback-træf</a><a href="#challenger">Challenger A</a><a href="#arkiv">Scorearkiv</a><a href="#laes">Kilder</a></nav></header>\n' +
    completedWeeks(data.completed_weeks, data.open_issue) + '\n' + pullback(data.pullback) + '\n' + challenger(data.challenger_a) + '\n' + scoresRepository(data.scores_repository) + '\n' +
    '<section class="card card-quiet" id="laes" aria-labelledby="laes-h"><h2 id="laes-h">' + esc(C.rulesH) + '</h2><ul class="rules">' +
    ['Tallene er Cycle Navigators egne. Siden beregner ingen score.', C.rulePriceRange,
      'Intet på siden er kalibreret som sandsynlighed. Et tal uden kalibreringskvittering står som antal (k af n) eller er udeladt.',
      C.ruleStructure, C.ruleChallenger,
      'Kun afsluttede uger vises. Mangler en kilde, står der “Ikke tilgængelig” i stedet for et tal.'].map(r => '<li>' + esc(r) + '</li>').join('') + '</ul>' +
    '<h3>Kilder og datoer</h3>' + sourcesTable(data) +
    '<p class="muted">Alle kilder er offentlige filer i Cycle Navigators offentlige kildearkiv. Data bag siden: <a href="../data/proof.json">proof.json</a>.</p></section>\n' +
    '</main>\n<footer class="foot"><div class="shell"><p>Cycle Navigator · offentligt regnskab · ingen investeringsrådgivning · sidst opdateret ' + updated + '</p><p><a href="../">Til forsiden</a></p></div></footer>\n</body>\n</html>\n';
}
