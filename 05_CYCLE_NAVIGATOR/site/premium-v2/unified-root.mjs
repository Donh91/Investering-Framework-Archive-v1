import {cycleMapMarkup} from './cycle-map.mjs';
/**
 * SITE #1578 · Source-composed SINGLE homepage. The original approved B SVG
 * stays owned by graph-b/source-graph-b.mjs. Reuse the existing current-source
 * Kompas PRO product markup and module; no second forecast or Compass model.
 * Build only: no browser fetch or execution, and no private data.
 */
import {buildPremiumRootHtml} from './premium-root.mjs';

function unique(source,token,label){
  const a=source.indexOf(token);
  if(a<0||source.indexOf(token,a+token.length)!==-1)
    throw Error('CN_UNIFIED_ROOT_SOURCE_MISMATCH:'+label);
  return a;
}
function excerpt(s,start,end,label){
  const a=unique(s,start,label+' start'),b=unique(s,end,label+' end');
  if(b<=a)throw Error('CN_UNIFIED_ROOT_SOURCE_ORDER:'+label);
  return s.slice(a,b).trim();
}
export function buildUnifiedRootHtml(graphSource,proSource){
  if(typeof proSource!=='string'||proSource.length<10000)
    throw Error('CN_UNIFIED_ROOT_PRO_SOURCE_UNAVAILABLE');
  if(!proSource.includes('id="premium-now-action"')||
     !proSource.includes('id="pro-guidance"')||
     !proSource.includes('id="premium-path-rail"'))
    throw Error('CN_UNIFIED_ROOT_PRO_CONTRACT_MISSING');
  let html=buildPremiumRootHtml(graphSource);
  const core=excerpt(proSource,
    '<section class="product-first" aria-label="Official Compass decision">',
    '<section class="section"><div class="section-heading"><h2 data-t="horizonsHeading">',
    'pro-core');
  const extra=excerpt(proSource,
    '<section class="section"><div class="section-heading"><h2 data-t="horizonsHeading">',
    '<section class="cn-forward"', 'pro-horizons-and-ranges')
    .replace('data-t="horizonsHeading"','id="pro-horizon-heading" data-t="horizonsHeading"')
    .replace('<span data-t="ownerOfficial"','<span id="pro-horizon-owner" data-t="ownerOfficial"')
    .replace('<div class="table-scroll"><table>','<div class="table-scroll"><table id="pro-horizon-table">');
  const forward=excerpt(proSource,
    '<section class="cn-forward"',
    '<section class="section"><div class="section-heading"><h2 data-t="tiersHeading"',
    'pro-long-range')
    .replace('<div class="cn-forward-horizons">',
      '<div id="cn-forward-path-rows" class="cn-horizon-status-rows" role="list" aria-labelledby="cn-forward-title"></div>'+
      '<div class="cn-forward-horizons">');
  // Preserve the existing optional Master Monday/source-trace PRO drawer, not
  // a second source, page, action or execution owner.
  const interpretation=excerpt(proSource,
    '<details class="product-more"><summary data-exp-t="interpretation">',
    '<details class="product-more"><summary data-exp-t="protection">',
    'pro-source-interpretation');
  const reentry='<section class="cn-pro-reentry" aria-labelledby="pro-reentry-heading">'+
    '<h3 id="pro-reentry-heading">Genkøb · officiel status</h3>'+
    '<strong id="pro-reentry-state">Afventer kilde</strong>'+
    '<p id="pro-reentry-note">En risikoadvarsel er ikke et genkøbssignal.</p></section>';
  // Target milestone is source-owned ALT_IGNITION, immediately before
  // micro acceleration in the existing 10-stage journey. No fake ETA.
  const path=excerpt(proSource,
    '<section id="view-path"', '<section id="view-results"', 'pro-path')
    .replace('<section id="view-path" class="view path-editorial" hidden role="tabpanel" aria-labelledby="tab-path">',
      '<section id="official-path-view" class="cn-path-source path-editorial" aria-label="PATH · kildebaseret markedsforløb">')
    // v2.4S: rotation lives on Kompas; one line points there (the PATH tier list stays in the DOM).
    .replace('<section class="section path-rotation-section"',
      '<p class="cn-path-rotation-link" id="cn-path-rotation-link"><a href="#compass-pro">Kapitalrotation pr. segment står på Kompas →</a></p>'+
      '<section class="section path-rotation-section"')
    .replace('<div class="path-hero">',
      '<section class="cn-cycle-truth" aria-label="Cyklus kildegrundlag">'+
      '<strong id="cn-cycle-health">Kontrollerer ugegrundlag</strong>'+
      '<p id="cn-cycle-meaning">Ingen markedsfase vurderes uden verificerede kilder.</p>'+
      '<small id="cn-cycle-reason">Afventer kildekontrol.</small></section>'+
      cycleMapMarkup+
      '<div class="path-hero">')
    // Reuse the ONE Altseason Watch card inside the existing ten-stage cycle,
    // while keeping prior source-owned milestone readback IDs for the root
    // runtime. Historical source/status widgets must never create a parallel
    // duplicate cycle ladder or a second visual Altseason timer.
    .replace('<section class="path-alt-milestone" aria-labelledby="path-alt-title">',
      '<section class="path-alt-milestone" aria-labelledby="path-alt-title">'+
      '<div class="cn-alt-milestone" hidden style="display:none" aria-hidden="true">'+
      '<span id="cn-alt-milestone-title">Altseason betingelse</span>'+
      '<span id="cn-alt-milestone-subtitle">Afventer kilde</span>'+
      '<span id="cn-alt-milestone-eta-label">Tid</span>'+
      '<span id="cn-alt-milestone-eta">Ingen verificeret ETA</span>'+
      '<span id="cn-alt-milestone-state">Ikke bekræftet</span>'+
      '</div>');

  // Extract the ONE source-owned Swing placeholder into the canonical first fold,
  // outside the optional PRO disclosure. Both routes reuse the same renderer.
  const swingOverview='<section id="swing-rotation-overview" class="swing-rotation-overview" aria-label="Swing Kompas" data-contract="CN_SWING_ROTATION_READBACK_V1"></section>';
  unique(core,swingOverview,'swing-overview-source');

  // The original PRO product's one official action is visible immediately.
  // Risk, trading lenses and longer official horizons stay within the same
  // semantic PRO component behind accessible disclosure, never cloned.
  const riskMarker='<div class="balance">';
  unique(core,riskMarker,'pro-risk-marker');
  const coreDisclosure=core.replace(riskMarker,
    '<details class="cn-pro-more"><summary>Risiko, beskyttelse og trader-visning</summary>'+riskMarker)
    .replace(/<\/section>\s*$/,extra+'\n'+forward+'\n'+reentry+'\n'+interpretation+'\n</details>\n</section>');
  if(!coreDisclosure.includes('id="pro-forward-rows"')||
     !coreDisclosure.includes('id="cn-forward-source-status"')||
     !coreDisclosure.includes('id="pro-reentry-state"')||
     !coreDisclosure.includes('id="monday-reading"')||
     !coreDisclosure.includes('id="source-trace-body"')||
     !coreDisclosure.includes('id="premium-risk-steps"'))
    throw Error('CN_UNIFIED_ROOT_PRO_FEATURES_MISSING');
  // Three purposeful first-fold readings: authoritative action, 12h observed
  // momentum (NOT a forecast) and official source-issued 1–3d posture.
  const compactCore=coreDisclosure.replace(
    '<strong id="premium-now-direction">—</strong></div></div>',
    '<strong id="premium-now-direction">—</strong></div>'+
    '<div class="product-cell cn-13d" aria-label="Official 1–3 day source reading">'+
    '<small id="cn-horizon-13-label">1–3 dage · kildevurdering</small>'+
    '<strong id="cn-horizon-13">—</strong>'+
    '<span class="product-action-meaning" id="cn-horizon-13-posture">—</span>'+
    '</div></div>');
  if(!compactCore.includes('id="cn-horizon-13"'))
    throw Error('CN_QUIET_PRO_FIRST_FOLD_INSERT_FAILED');

  // Three actual official prospective horizons and exact coarse 0–10
  // bull/bear evidence. These are independent windows, NOT an intraday path.
  const horizonCard=(id,label)=>'<article class="cn-horizon-card" data-cn-overview="'+id+'">'+
    '<small>'+label+'</small>'+
    '<small class="cn-overview-window" id="cn-overview-'+id+'-window">Afventer tidsanker</small>'+
    '<div class="cn-horizon-direction">'+
    '<span class="cn-horizon-arrow" id="cn-overview-'+id+'-arrow" aria-hidden="true">?</span>'+
    '<strong id="cn-overview-'+id+'-direction">Afventer data</strong></div>'+
    '<span class="cn-horizon-position" id="cn-overview-'+id+'-position">—</span>'+
    '<div class="cn-evidence"><div class="cn-evidence-rail" aria-hidden="true">'+
    '<span id="cn-overview-'+id+'-bar"></span></div>'+
    '<small id="cn-overview-'+id+'-balance">Evidensbalance afventer</small></div>'+
    '<button type="button" class="cn-horizon-more" aria-expanded="false" aria-controls="cn-overview-'+id+'-summary">Begrundelse</button>'+
    '<p id="cn-overview-'+id+'-summary">Afventer offentliggjort analyse.</p></article>';
  // v2.2b: the two further main horizons as compact rows (not horizon cards;
  // values are painted only from already-verified official readbacks).
  const horizonExtra=(id,label)=>'<article class="cn-horizon-row" data-cn-overview-extra="'+id+'" data-tone="missing">'+
    '<small id="cn-overview-'+id+'-label">'+label+'</small><div class="cn-horizon-direction">'+
    '<strong id="cn-overview-'+id+'-direction">Afventer data</strong></div>'+
    '<span class="cn-horizon-position" id="cn-overview-'+id+'-position">—</span></article>';
  const btcDays='<section class="cn-btc-days" id="cn-btc-days" aria-labelledby="cn-btc-days-heading" data-available="false">'+
    '<h3 id="cn-btc-days-heading">BTC · de næste tre dage</h3>'+
    '<div id="cn-btc-days-rows" class="cn-btc-days-rows" role="list"></div>'+
    '<small id="cn-btc-days-caption">Kontrollerer original prognose …</small></section>';
  // v2.8 Kompas live (design v7). Static Danish shell only; every number is painted from
  // data/kompas-live.json (server-side KOMPAS_LIVE_PATH_v1) by root-compass-pro.mjs. The
  // tilted line is Challenger B (forsøg), the frames Challenger A (forsøg): no Kompas probability.
  const liveForecast='<section class="cn-live-forecast" id="cn-live-forecast" aria-labelledby="cn-live-heading" data-state="LOADING" data-contract="KOMPAS_LIVE_PATH_v1">'+
    '<div class="cn-live-main">'+
    '<h3 id="cn-live-heading">Kompas live · de næste dage</h3>'+
    '<div class="cn-live-head"><div class="cn-live-seg" role="group" id="cn-live-assets" aria-label="Vælg aktiv">'+
    '<button type="button" data-cn-live-asset="BTC" aria-pressed="true">BTC</button>'+
    '<button type="button" data-cn-live-asset="ETH" aria-pressed="false">ETH</button></div>'+
    '<span class="cn-live-asof" id="cn-live-asof">Henter live-data …</span></div>'+
    '<p class="cn-live-price"><strong id="cn-live-price">—</strong><small id="cn-live-quote">USDT</small></p>'+
    '<div class="cn-live-chips" id="cn-live-chips"></div>'+
    '<div class="cn-live-dir" id="cn-live-dir" data-tone="none" aria-live="polite">'+
    '<span class="cn-live-arrow" id="cn-live-arrow" aria-hidden="true">→</span>'+
    '<div class="cn-live-dir-text"><strong id="cn-live-dir-title">Afventer live-data</strong>'+
    '<small id="cn-live-dir-sub"></small><small id="cn-live-dir-source"></small></div></div>'+
    '<div class="cn-live-seg cn-live-hz" role="group" id="cn-live-hz" aria-label="Horisont frem">'+
    '<button type="button" data-cn-live-hz="1" aria-pressed="false">1 dag</button>'+
    '<button type="button" data-cn-live-hz="3" aria-pressed="true">3 dage</button>'+
    '<button type="button" data-cn-live-hz="7" aria-pressed="false">7 dage</button></div>'+
    '<ul class="cn-live-legend" id="cn-live-legend" aria-label="Signaturforklaring"></ul>'+
    // v8 live week: the plot, its hour-by-hour slider and the readout. Painted from data/kompas-live.json and
    // data/kompas-live-week.json (remembered live forecasts); nothing is computed or scored in the browser.
    '<p class="cn-live-week-readout" id="cn-live-week-readout"><strong id="cn-live-week-readout-head"></strong>'+
    '<span id="cn-live-week-readout-body"></span></p>'+
    '<div class="cn-live-week-plot"><figure class="cn-live-chart" id="cn-live-chart"></figure>'+
    '<div class="cn-live-week-scrub" id="cn-live-week-scrub" role="slider" tabindex="0" aria-orientation="horizontal" '+
    'aria-label="Gennemse ugens live prognoser time for time" aria-valuemin="0" aria-valuemax="0" aria-valuenow="0" aria-valuetext=""></div></div>'+
    // Kompas weight strip: the Official Compass evidence points of data/kompas-live.json (kompas_views),
    // shown as counts with their own clocks. Never a probability, never computed; withdrawn at the deadline.
    '<section class="cn-live-weights" id="cn-live-weights" aria-labelledby="cn-live-weights-h" data-state="NONE" data-at="now" hidden>'+
    '<div class="cn-lw-head"><h4 id="cn-live-weights-h">Kompas-vægt</h4><small id="cn-live-weights-kind">evidenspoint, ikke sandsynligheder</small></div>'+
    '<div class="cn-lw-rows" id="cn-live-weights-rows" role="list"></div>'+
    '<p class="cn-lw-status" id="cn-live-weights-status"></p></section>'+
    '<p class="cn-live-week-note" id="cn-live-week-note"><span id="cn-live-week-memory"></span> '+
    '<a id="cn-live-week-frozen" href="#variant-panel">Se den frosne ugeprognose</a></p>'+
    '<p class="cn-live-unavailable" id="cn-live-unavailable" role="status" hidden>'+
    '<strong id="cn-live-unavailable-title"></strong><span id="cn-live-unavailable-text"></span></p></div>'+
    '<section class="cn-live-feed cn-live-side" aria-labelledby="cn-live-feed-heading">'+
    '<div class="cn-live-feed-head"><h4 id="cn-live-feed-heading">Kommentarspor</h4>'+
    '<span class="cn-live-pill" id="cn-live-feed-pill">AUTOMATISK</span></div>'+
    '<p id="cn-live-feed-sub">Skrevet af kode ud fra offentlige data. Afstanden er målt mod ugens frosne prognose.</p>'+
    '<ol id="cn-live-feed" aria-label="Kommentarspor"></ol></section>'+
    '<p class="cn-live-foot" id="cn-live-foot">Statistisk forsøgsvisning, ikke en officiel prognose. '+
    'Kompas’ bull/bear er evidenspoint, ikke sandsynligheder. Visningen er ikke en købs- eller salgsanbefaling.</p>'+
    '</section>';
  const horizonStrip='<section class="cn-overview" aria-labelledby="cn-overview-heading">'+
    '<div class="cn-overview-heading"><h3 id="cn-overview-heading">Kompasforløb</h3>'+
    '<small id="cn-overview-subtitle">Tre selvstændige prognosehorisonter</small></div>'+
    '<p class="cn-overview-asof" id="cn-overview-asof" role="status">Kontrollerer udstedelsestidspunkt …</p>'+
    '<div class="cn-overview-cards">'+
    horizonExtra('h12','Aktuelt momentum')+
    horizonCard('d13','1–3 dage')+horizonCard('d57','5–7 dage')+
    horizonCard('w23','2–3 uger')+horizonExtra('c38','4–8 uger · altcoins')+'</div>'+
    '<p class="cn-overview-foot" id="cn-overview-foot">Pilene angiver kildevurderet retning i hver periode, ikke kursrækkefølge. Bull/Bear er evidenspoint, ikke sandsynlighed.</p>'+
    '</section>';
  const rotationPeek='<section class="cn-rotation-peek" aria-labelledby="cn-rotation-heading">'+
    '<div class="cn-rotation-head"><h3 id="cn-rotation-heading">Positionering og rotation</h3>'+
    '<a href="#official-path-view" id="cn-rotation-full">Se markedsforløbet</a></div>'+
    '<p id="cn-rotation-summary">Afventer kildeverificeret klassevurdering.</p>'+
    '<div id="cn-rotation-classes" class="cn-rotation-classes" role="list"></div>'+
    '<small id="cn-rotation-disclaimer">HOLD gælder eksisterende positioner og er ikke en ny købshandling.</small>'+
    '</section>';
  const positions='<details class="cn-position-guide">'+
    '<summary id="cn-positions-title">Hvad betyder Afvent, Hold, Overvåg, Køb og Sælg?</summary>'+
    '<p id="cn-positions-disclaimer">Begrebsforklaring, ikke aktive signaler eller en obligatorisk rækkefølge. WAIT betyder aldrig, at en position allerede er købt.</p>'+
    '<dl id="cn-position-terms"></dl></details>';

  // Source-only reading companion. One visible period at a time; underlying
  // official action, Graph B and protected original source are never copied.
  const reader='<section class="cn-reader" aria-labelledby="cn-reader-title">'+
    '<div class="cn-reader-head"><div><span class="small-kicker" id="cn-reader-overline">KILDEBASERET FORTOLKNING</span>'+
    '<h3 id="cn-reader-title">Hvad viser Kompas fremad?</h3></div>'+
    '<small id="cn-reader-headnote">Analyse fra offentliggjort Kompas · ikke en ny prognose</small></div>'+
    '<div class="cn-reader-periods" role="group" aria-label="Vælg tidshorisont">'+
    '<button type="button" data-cn-reader-horizon="NEXT_1_3D" aria-pressed="true">1–3 dage</button>'+
    '<button type="button" data-cn-reader-horizon="NEXT_5_7D" aria-pressed="false">5–7 dage</button>'+
    '<button type="button" data-cn-reader-horizon="NEXT_2_3W" aria-pressed="false">2–3 uger</button>'+
    '<button type="button" data-cn-reader-horizon="CYCLE_ALTCOINS_3_8W" aria-pressed="false">4–8 uger</button></div>'+
    '<div class="cn-reader-outlook">'+
    '<div class="cn-reader-signal"><strong id="cn-reader-direction">Afventer nye data</strong>'+
    '<span id="cn-reader-posture">Ingen aktuel handling</span></div>'+
    '<p id="cn-reader-analysis">Den aktuelle kildeanalyse indlæses.</p>'+
    '<p id="cn-reader-why" class="cn-reader-why">Venter på kildevurdering.</p>'+
    '<p id="cn-reader-watch" class="cn-reader-watch"></p>'+
    '<small id="cn-reader-language"></small></div>'+
    '<div class="cn-reader-lenses"><div class="cn-reader-lens-buttons" role="group" aria-label="Vælg investeringsperspektiv">'+
    '<button type="button" data-cn-reader-lens="swing" aria-pressed="true">Swing</button>'+
    '<button type="button" data-cn-reader-lens="hodl" aria-pressed="false">HODL</button></div>'+
    '<p id="cn-reader-lens-note">Afvent verificeret signal før nye beslutninger.</p></div>'+
    '<p class="cn-reader-receipt" id="cn-reader-source">Kontrollerer offentlig kilde …</p>'+
    '<details class="cn-reader-glossary"><summary id="cn-reader-glossary-title">Forstå status · 5 korte forklaringer</summary>'+
    '<table aria-label="Kort forklaring af Kompas-status"><tbody>'+
    '<tr><th id="cn-reader-term-1" scope="row">AFVENT</th><td id="cn-reader-definition-1">Nyt køb/salg er ikke bekræftet. Prisen kan stadig bevæge sig.</td></tr>'+
    '<tr><th id="cn-reader-term-2" scope="row">BLANDET</th><td id="cn-reader-definition-2">Tegn peger begge veje; ikke en 50/50-sandsynlighed.</td></tr>'+
    '<tr><th id="cn-reader-term-3" scope="row">HOLD</th><td id="cn-reader-definition-3">Afvent ændring i den officielle vurdering; ikke et nyt køb.</td></tr>'+
    '<tr><th id="cn-reader-term-4" scope="row">INGEN FORDEL</th><td id="cn-reader-definition-4">Ingen dokumenteret prognosefordel.</td></tr>'+
    '<tr><th id="cn-reader-term-5" scope="row">MANGLER DATA</th><td id="cn-reader-definition-5">Ingen gyldig aktuel vurdering; tidligere signal gælder ikke.</td></tr>'+
    '</tbody></table></details></section>';

  // Compact, secondary source-status matrix. No forecast issuance, no new
  // public action surface, and no changes to the owner-approved Graph B.
  const horizonStatus='<section class="cn-horizon-status" aria-labelledby="cn-horizon-status-heading">'+
    '<div class="cn-horizon-status-heading"><h4 id="cn-horizon-status-heading">Kompas PRO · 14 tidshorisonter</h4>'+
    '<p id="cn-horizon-status-caption">Kun dokumenterede kilder. Udstedte retningsvurderinger er ikke kursmål.</p></div>'+
    '<div id="cn-horizon-status-rows" class="cn-horizon-status-rows" role="list"></div>'+
    '<p id="cn-horizon-status-note">Mangler en original kilde, vises ingen beregnet pris eller handling.</p></section>';

  const pro='<section id="compass-pro" class="cn-pro-surface" aria-labelledby="pro-heading">'+
    '<div class="cn-pro-intro"><span class="small-kicker">MARKEDSBLIK</span>'+
    '<h2 id="pro-heading">Kompas PRO</h2>'+
    '<p>Aktuel markedsretning, risiko og hvad der kan ændre udsynet. '+
    'Manglende eller gamle data vises tydeligt.</p></div>'+
    '<section class="cn-source-summary" aria-labelledby="cn-source-headline" data-tone="missing">'+
    '<strong id="cn-source-headline">Kompas · afventer kilde</strong>'+
    '<p id="cn-source-context">Kontrollerer seneste prisgrundlag.</p>'+
    '<small id="cn-source-explanation">Kursgraf og Kompas er forskellige kilder.</small>'+
    '<p id="cn-important-status" class="cn-important-status" data-tone="missing" hidden>'+
    '<strong id="cn-important-status-lead">Vigtig status: </strong><span id="cn-important-status-text"></span></p></section>'+
    compactCore.replace(swingOverview,'').replace('<details class="cn-pro-more">',
      '<p id="pro-next-gate" class="cn-pro-next-gate" role="status"></p>'+
      horizonStrip+
      // Evidence gate (owner 2026-11-16): pullback research is suspended with 0 closed
      // episodes, so the ordinal is shown as one muted research line; the rail and the
      // explanation stay one tap away. Flip data-evidence only after the research gate passes.
      '<section class="cn-risk-quick" data-evidence="research" aria-label="Pullback classification">'+
      '<div class="cn-risk-quick-head"><div><small id="cn-risk-quick-label">RISIKO FOR YDERLIGERE FALD</small>'+
      '<strong id="cn-risk-quick-state">— / 5 · afventer nye data</strong></div>'+
      '<span id="cn-risk-quick-note">Forskning · ikke bevist edge</span></div>'+
      '<p id="cn-risk-truth-banner" class="cn-risk-truth-banner" role="status">Kildestatus afventer data.</p>'+
      '<details class="cn-risk-more"><summary id="cn-risk-more-title">Læs risikovurderingen</summary>'+
      '<div id="cn-risk-quick-steps" class="risk-class-rail" aria-hidden="true"></div>'+
      '<p id="cn-risk-quick-brief" class="cn-risk-quick-brief">Afventer risikovurdering.</p>'+
      '<div class="cn-risk-quick-guidance">'+
      '<p><small id="cn-risk-quick-meaning-label">HVAD BETYDER DET?</small><span id="cn-risk-quick-meaning">Afventer opdateret risikovurdering</span></p>'+
      '<p><small id="cn-risk-quick-action-label">SÅDAN FORHOLDER DU DIG</small><span id="cn-risk-quick-action">Afvent opdateret Kompas før nye beslutninger</span></p>'+
      '<div class="cn-risk-quick-foot"><span id="cn-risk-quick-quality">Evidenskvalitet: ukendt</span><span id="cn-risk-quick-onset">Starttidspunkt: ikke dokumenteret</span></div>'+
      '</div></details></section>'+liveForecast+swingOverview+rotationPeek+btcDays+
      // ONE place for explanation, longer horizons and sources (presentation only;
      // every inner disclosure, id and order is unchanged and still collapsed).
      '<details class="cn-explain"><summary id="cn-explain-title">Alle 14 horisonter, forklaring og kilder</summary><div class="cn-explain-body">'+
      '<details class="cn-source-technical"><summary id="cn-source-technical-label">Udgivelse og kildegrundlag</summary>'+
      '<p id="pro-source-status" class="cn-pro-source" role="status">Kontrollerer officiel kilde og gyldighed…</p></details>'+
      '<p id="cn-short-meaning" class="cn-short-meaning">12 timer viser målt momentum. En selvstændig 24-timersprognose er ikke udstedt.</p>'+
      positions+
      '<details class="cn-reader-expand"><summary id="cn-reader-expand-title">Flere horisonter, Swing/HODL og dokumentation</summary>'+
      reader+'</details>'+horizonStatus+'<details class="cn-pro-more">').replace(/<\/details>\n<\/section>$/,'</details></div></details>\n</section>')+'</section>';
  if(!pro.includes('</details></div></details>\n</section></section>'))throw Error('CN_EXPLAIN_ACCORDION_CLOSE_FAILED');

  const oldDecision='<section class="official-product-pilot premium-decision-summary"';
  const graph='<section id="variant-panel"';
  const a=unique(html,oldDecision,'old-decision');
  const b=unique(html,graph,'original-graph');
  if(b<=a)throw Error('CN_UNIFIED_ROOT_DECISION_ORDER');
  html=html.slice(0,a)+pro+'\n'+html.slice(b);
  const details='<section class="official-product-pilot premium-compass-detail"';
  const meta='<aside class="premium-meta"';
  const c=unique(html,details,'legacy-details');
  const d=unique(html,meta,'source-meta');
  if(d<=c)throw Error('CN_UNIFIED_ROOT_LEGACY_ORDER');
  // Decision -> chart -> cycle / altseason -> proof. Do not bury the user's
  // actionable source-bound market timeline underneath the audit appendix.
  const proofAt=unique(html,'<section id="proof-explorer"','source-proof');
  if(proofAt>=c)throw Error('CN_QUIET_PROOF_ORDER_SOURCE_MISMATCH');
  const originalProof=html.slice(proofAt,c);
  html=html.slice(0,proofAt)+path+'\n'+originalProof+html.slice(d);
  html=html.replace('<a href="#official-product-pilot" data-premium-nav="compass">Kompas</a>',
    '<a href="#compass-pro" data-premium-nav="compass">Kompas PRO</a>');
  // No second PRO route or second graph entry in the official navigation.
  const proLink=/<a href="\/Investering-Framework-Archive-v1\/vnext\/#compass" class="premium-entry-pro"[^>]*>Kompas PRO ↗<\/a>\n/;
  if(!proLink.test(html))throw Error('CN_UNIFIED_ROOT_DUPLICATE_PRO_LINK_SOURCE_MISMATCH');
  html=html.replace(proLink,'');
  html=html.replace('href="#official-pilot-path" data-premium-nav="path"',
    'href="#official-path-view" data-premium-nav="path"');
  // The single product navigation belongs before the single PRO first fold,
  // rather than being discovered only after scrolling past the weekly chart.
  const navStart='<nav class="premium-entry-navigation"';
  const navClose='</nav>';
  const n=unique(html,navStart,'single-navigation');
  const nEnd=html.indexOf(navClose,n);
  if(nEnd<0)throw Error('CN_UNIFIED_ROOT_NAV_UNCLOSED');
  const nav=html.slice(n,nEnd+navClose.length);
  html=html.slice(0,n)+html.slice(nEnd+navClose.length);
  const target=unique(html,'<section id="compass-pro"','pro-nav-target');
  html=html.slice(0,target)+nav+'\n'+html.slice(target);
  const oldScript='<script type="module" src="./compass/compass-path-ui.mjs"></script>';
  unique(html,oldScript,'legacy-compass-script');
  html=html.replace(oldScript,
    '<script type="module" src="./root-compass-pro.mjs"></script>'+
    '<script type="module" src="./premium-tabs.mjs"></script>');
  if(!html.includes('</head>'))throw Error('CN_TAB_NAV_MISSING_HEAD');
  html=html.replace('</head>','<link rel="stylesheet" href="./premium-tabs.css"></head>');
  const swingIdCount=(html.match(/id="swing-rotation-overview"/g)||[]).length;
  if(swingIdCount!==1)
    throw Error('CN_UNIFIED_ROOT_SWING_SINGLETON_COUNT:'+swingIdCount);

  if(html.indexOf('id="swing-rotation-overview"')>
     html.indexOf('<details class="cn-pro-more">'))
    throw Error('CN_UNIFIED_ROOT_SWING_BURIED_IN_DISCLOSURE');
  // The source ports remain available as nonpromoted historical rollback.
  for(const x of [
    'id="variant-panel"','id="chart"','id="forecast"','id="actual"',
    'id="compass-pro"','id="premium-now-action"','id="pro-guidance"',
    'id="premium-risk-steps"','id="pro-forward-rows"',
    'id="official-path-view"','id="premium-path-rail"',
    'id="proof-explorer"','id="cn-live-forecast"'
  ])unique(html,x,'singleton '+x);
  // DOM order = visual order for the live card (WCAG 1.3.2 / 2.4.3). It is rendered directly after
  // the first fold (decision, risk, horizons, next gate) and before swing, rotation, BTC days and the
  // accordion, so it must sit after every block shown above it and before every block shown below it.
  const liveAt=html.indexOf('id="cn-live-forecast"');
  for(const above of ['id="premium-now-action"','id="pro-next-gate"','id="cn-overview-heading"','id="cn-risk-quick-brief"'])
    if(html.indexOf(above)>liveAt)throw Error('CN_UNIFIED_ROOT_LIVE_FORECAST_ORDER:'+above);
  for(const below of ['id="swing-rotation-overview"','id="cn-rotation-heading"','id="cn-btc-days"','<details class="cn-explain">','<details class="cn-pro-more">'])
    if(html.indexOf(below)<liveAt)throw Error('CN_UNIFIED_ROOT_LIVE_FORECAST_ORDER:'+below);
  for(const x of [
    'id="official-product-pilot"','id="official-pilot-action"',
    'id="official-pilot-horizons"','id="official-pilot-rotation"',
    'id="official-pilot-path"','id="official-path-chart"'
  ])if(html.includes(x))throw Error('CN_UNIFIED_ROOT_LEGACY_DUPLICATE:'+x);
  // The original B root shipped anchor CSS for the now-retired legacy pilot.
  // Rewrite only the anchor list in the unified HTML, never the approved B
  // SVG, renderer or source gate. No orphan anchor names on the official route.
  const oldAnchors='#variant-panel,#official-product-pilot,#official-pilot-path,#proof-explorer{scroll-margin-top:16px}';
  const newAnchors='#variant-panel,#compass-pro,#official-path-view,#proof-explorer{scroll-margin-top:16px}';
  if(!html.includes(oldAnchors))throw Error('CN_UNIFIED_ROOT_SCROLL_ANCHOR_SOURCE_MISMATCH');
  html=html.replace(oldAnchors,newAnchors);
  if(html.includes('src="./compass/compass-path-ui.mjs"')||
     html.includes('href="/Investering-Framework-Archive-v1/vnext/#compass"'))
    throw Error('CN_UNIFIED_ROOT_COMPETING_COMPASS');
  return html;
}
