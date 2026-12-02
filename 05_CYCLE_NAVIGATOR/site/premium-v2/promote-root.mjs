/** Owner-approved release of the already staged Graph B artifact to /.
 * One canonical site (owner decision 2026-12-02): the promoted root links to
 * no prior version, and the command below then retires /vnext/, /next/,
 * /legacy/ and the kompas-pro-test pages from the bundle (retire-versions.mjs).
 * The compiled assets in /next/assets/ stay immutable: the root loads them.
 */
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {snapshotCanonicalTree} from './stage-next.mjs';
import {retireParallelVersions} from './retire-versions.mjs';

const dist=resolve(dirname(fileURLToPath(import.meta.url)),'../dist');
const sha=b=>createHash('sha256').update(b).digest('hex');
// The staged preview entries link back to the official site. On the official
// site itself that link has no target: it is removed, never re-pointed at a
// retired version. Exact text from premium-root.mjs, on a line of its own.
const previewHomeLink='<a href="../" class="premium-entry-canonical" data-premium-nav="official">Officiel side ↗</a>\n';
function replaceOnce(input,from,to){
 const first=input.indexOf(from);
 if(first<0||input.indexOf(from,first+from.length)>=0)throw Error('ROOT_PROMOTION_SOURCE_MISMATCH:'+from);
 return input.replace(from,to);
}
// Preserve the original runtime's data authority. Preview-only legacy entries still
// rebase their two raw source links. The new editorial footer replaces those
// *visible* links with three exact public documentation links, while Graph B
// continues to fetch its genuine feeds through the official source adapter.
function rebaseSourceLinks(html){
 const latest='href="../data/latest.json"';
 const compass='href="../data/compass.json"';
 const latestCount=html.split(latest).length-1;
 const compassCount=html.split(compass).length-1;
 if(latestCount||compassCount){
  if(latestCount!==1||compassCount!==1||html.includes('data-premium-nav="scoreArchive"'))
   throw Error('ROOT_PROMOTION_SOURCE_MISMATCH:legacy-source-pair');
  return replaceOnce(replaceOnce(html,latest,'href="./data/latest.json"'),
   compass,'href="./data/compass.json"');
 }
 const footers=html.match(/<aside class="premium-meta"[^>]*>[\s\S]*?<\/aside>/g);
 if(!footers||footers.length!==1)throw Error('ROOT_PROMOTION_SOURCE_MISMATCH:public-footer');
 const anchors=footers[0].match(/<a\b[^>]*>/g)||[];
 const docs=[
  ['https://github.com/Donh91/Investering-Framework-Archive-v1/tree/main/05_CYCLE_NAVIGATOR','cnSource'],
  ['https://github.com/Donh91/Investering-Framework-Archive-v1/tree/main/04_MARKET_LEARNING/handlekompas','compassSource'],
  ['https://github.com/Donh91/CycleNavigator-scores','scoreArchive']
 ];
 if(anchors.length!==docs.length)throw Error('ROOT_PROMOTION_SOURCE_MISMATCH:public-link-count');
 for(const [url,id] of docs){
  const count=anchors.filter(a=>a.includes('href="'+url+'"')&&a.includes('data-premium-nav="'+id+'"')).length;
  if(count!==1)throw Error('ROOT_PROMOTION_SOURCE_MISMATCH:public-link:'+id);
 }
 return html;
}

// The official root is the only public version: no anchor may lead to a
// retired one. /next/assets/ is the root's own compiled JS and CSS.
function assertNoPriorVersionLink(html){
 if(html.includes('class="premium-entry-canonical"')||html.includes('data-premium-nav="official"')||
    /\s(?:href|src)="[^"]*(?:vnext|legacy|kompas-pro-test)\//.test(html)||
    /\shref="[^"]*\/next\/(?!assets\/)/.test(html))
  throw Error('ROOT_PROMOTION_LINKS_RETIRED_VERSION');
}
export function promoteHtml(input){
 if(!input.includes('id="variant-panel"')||!input.includes('id="official-product-pilot"')||
    !input.includes('id="proof-explorer"')||!input.includes('id="official-pilot-path"')||
    !input.includes('Weekly Outlook <span class="alt-token">B</span>'))
  throw Error('ROOT_PROMOTION_GRAPH_B_COMPONENT_MISSING');
 let html=input;
 for(const [from,to] of [
  ['<meta name="robots" content="noindex,nofollow">','<meta name="description" content="Cycle Navigator: oprindelige prognoseintervaller, faktiske kurser, Proof, officielt Kompas og PATH.">'],
  ['<title>Cycle Navigator · Premium v2.1 · NEXT</title>','<title>Cycle Navigator · Weekly Outlook B</title>'],
  ['<body class="premium-next">','<body class="premium-next premium-home">'],
  ['CYCLE NAVIGATOR / NEXT','CYCLE NAVIGATOR / OFFICIEL'],
  ['PREMIUM v2.1 · IKKE OFFICIEL FORSIDE','CYCLE NAVIGATOR · OFFICIEL'],
  ['Forhåndsvisning · Kildebaseret, uden demonstrationskurser.','Kildebaseret · Oprindelige intervaller og observerede kurser.'],
  [previewHomeLink,''],
  // Source-link validation/rebasing is handled below.
 ])html=replaceOnce(html,from,to);
 html=rebaseSourceLinks(html);
 assertNoPriorVersionLink(html);
 if(/noindex|PREMIUM v2\.1 · IKKE OFFICIEL|Math\.sin\s*\(/.test(html))
  throw Error('ROOT_PROMOTION_PREVIEW_OR_SYNTHETIC_SOURCE');
 if(!html.includes('/Investering-Framework-Archive-v1/next/assets/'))
  throw Error('ROOT_PROMOTION_VITE_ASSET_PATH_MISSING');
 return html;
}
/**
 * Preview-only, PURE unified release transformer.
 * Never changes / by itself and must not be called by the legacy auto-promoter.
 * Exact built /next/unified.html -> candidate root; actual upload requires
 * separate owner-approved governed release and public readback.
 */
export function promoteUnifiedHtml(input){
 if(typeof input!=='string'||input.length<2000)
  throw Error('UNIFIED_PROMOTION_SOURCE_MISSING');
 const required=[
  'variant-panel','chart','forecast','actual','proof-explorer','compass-pro',
  'premium-now-action','premium-risk-steps','pro-reentry-state',
  'cn-forward-source-status','official-path-view','premium-path-rail',
  'cn-live-forecast'
 ];
 for(const id of required){
  const n=input.split('id="'+id+'"').length-1;
  if(n!==1)throw Error('UNIFIED_PROMOTION_SINGLETON_MISSING:'+id+':'+n);
 }
 for(const legacy of ['official-product-pilot','official-pilot-action',
  'official-pilot-rotation','official-pilot-path','official-path-chart']){
  if(input.includes('id="'+legacy+'"'))throw Error('UNIFIED_PROMOTION_LEGACY_OWNER:'+legacy);
 }
 if(input.includes('/vnext/#compass')||
    input.includes('src="./compass/compass-path-ui.mjs"'))
  throw Error('UNIFIED_PROMOTION_COMPETING_COMPASS');
 let html=input;
 for(const [from,to] of [
  ['<meta name="robots" content="noindex,nofollow">',
   '<meta name="description" content="Cycle Navigator: Kompas PRO, ugens markedsudsyn, frosne kildeintervaller og dokumenteret efterkontrol.">'],
  ['<title>Cycle Navigator · Premium v2.1 · NEXT</title>',
   '<title>Cycle Navigator · Kompas PRO · Ugens markedsudsyn</title>'],
  ['<body class="premium-next">','<body class="premium-next premium-home">'],
  ['CYCLE NAVIGATOR / NEXT','CYCLE NAVIGATOR / OFFICIEL'],
  ['PREMIUM v2.1 · IKKE OFFICIEL FORSIDE','CYCLE NAVIGATOR · OFFICIEL'],
  ['Forhåndsvisning · Kildebaseret, uden demonstrationskurser.',
   'Kildebaseret · Oprindelige intervaller og observerede kurser.'],
  [previewHomeLink,''],
  // Source-link validation/rebasing is handled below.
 ])html=replaceOnce(html,from,to);
 html=rebaseSourceLinks(html);
 assertNoPriorVersionLink(html);
 if(/noindex|IKKE OFFICIEL FORSIDE|Math\.sin\s*\(/.test(html))
  throw Error('UNIFIED_PROMOTION_PREVIEW_OR_SYNTHETIC_SOURCE');
 if(!html.includes('/Investering-Framework-Archive-v1/next/assets/'))
  throw Error('UNIFIED_PROMOTION_COMPILED_ASSETS_MISSING');
 if(html.includes('src="../')||html.includes('href="../data/'))
  throw Error('UNIFIED_PROMOTION_RELATIVE_ASSET_ESCAPE');
 return html;
}

export async function promoteRoot(root=dist){
 const prior=await readFile(resolve(root,'index.html'),'utf8');
 if(!prior.includes('<base href="./vnext/">')||!prior.includes('PREMIUM LIVE'))
  throw Error('ROOT_PROMOTION_UNEXPECTED_OLD_ROOT');
 for(const required of ['vnext/index.html','legacy/index.html','data/latest.json',
  'data/compass.json','data/publication-lineage.json'])await readFile(resolve(root,required));
 const before=await snapshotCanonicalTree(root);
 // Promote the already verified SINGLE PRO + original B entry, not the
 // old /next/index.html pilot. Its Vite assets remain immutable in /next/.
 const next=await readFile(resolve(root,'next/unified.html'),'utf8');
 const promoted=promoteUnifiedHtml(next);
 await writeFile(resolve(root,'index.html'),promoted);
 const after=await snapshotCanonicalTree(root);
 for(const path of new Set([...Object.keys(before),...Object.keys(after)])){
  if(path!=='index.html'&&before[path]!==after[path])throw Error('ROOT_PROMOTION_UNRELATED_ASSET_CHANGED:'+path);
 }
 if(before['index.html']===after['index.html'])throw Error('ROOT_PROMOTION_NO_CHANGE');
 return {stage:'OWNER_APPROVED_ROOT',previous_root_sha256:before['index.html'],
  promoted_root_sha256:sha(promoted),next_sha256:sha(next),
  source_entry:'next/unified.html',single_compass:'compass-pro',approved_graph:'graph-b',
  unchanged_non_root_assets:Object.keys(before).length-1,prior_version:'RETIRED_NOT_LINKED',
  protected_data:['data/latest.json','data/compass.json','data/publication-lineage.json']};
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 // Promotion first, then retirement of every parallel version. A failure of
 // either exits non-zero before the root browser gate and the Pages upload.
 promoteRoot().then(async promoted=>({...promoted,retirement:await retireParallelVersions()}))
  .then(x=>console.log(JSON.stringify(x,null,2)))
  .catch(e=>{console.error(e);process.exitCode=1});
}
