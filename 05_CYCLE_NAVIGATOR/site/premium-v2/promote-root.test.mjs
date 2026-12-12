import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {buildPremiumRootHtml} from './premium-root.mjs';
import {buildUnifiedRootHtml} from './unified-root.mjs';
import {promoteHtml,promoteUnifiedHtml} from './promote-root.mjs';
import {mkdtemp,mkdir,writeFile,rm,readdir,symlink} from 'node:fs/promises';
import {join,dirname} from 'node:path';
import {tmpdir} from 'node:os';
import {CANONICAL_URL,RETIRED_PAGES,RETIRED_TREES,KEPT_ASSET_PREFIX,retiredStubHtml,
 retireParallelVersions,verifyRetiredArtifact,assertNoRetiredReference} from './retire-versions.mjs';


function withInvalidScoreHref(html,href){
 const anchor=/<a\b[^>]*data-premium-nav="scoreArchive"[^>]*>/;
 if(!anchor.test(html))throw Error('FIXTURE_SCORE_ANCHOR_MISSING');
 return html.replace(anchor,tag=>tag.replace(/href="[^"]+"/,'href="'+href+'"'));
}

const source=await readFile(new URL('./graph-b/source-graph-b.html',import.meta.url),'utf8');
const staged=buildPremiumRootHtml(source)
 .replace('<link rel="stylesheet" href="./premium-overhaul.css">',
  '<link rel="stylesheet" href="/Investering-Framework-Archive-v1/next/assets/index-test.css">');
// The pilot entry carries a "Kompas PRO" link to the retired /vnext/ page. It can
// only become an official root without that link (the unified entry never had it).
const proPilotLink=/<a href="\/Investering-Framework-Archive-v1\/vnext\/#compass" class="premium-entry-pro"[^>]*>Kompas PRO ↗<\/a>\n/;
assert.equal((staged.match(new RegExp(proPilotLink.source,'g'))||[]).length,1,'FIXTURE_PILOT_PRO_LINK');
const stagedPilot=staged.replace(proPilotLink,'');
test('official root preserves original B and removes preview metadata',()=>{
 assert.throws(()=>promoteHtml(staged),/ROOT_PROMOTION_LINKS_RETIRED_VERSION/);
 const html=promoteHtml(stagedPilot);
 assert.match(html,/premium-next premium-home/);
 assert.match(html,/Weekly Outlook <span class="alt-token">B<\/span>/);
 assert.doesNotMatch(html,/noindex|IKKE OFFICIEL FORSIDE|Forhåndsvisning/);
 // One canonical site: the preview's "official site" link is removed, never
 // re-pointed at a retired version. No anchor leads to /vnext/, /legacy/,
 // /next/ pages or the kompas-pro-test pages.
 assert.doesNotMatch(html,/premium-entry-canonical"|data-premium-nav="official"|Forrige version|Officiel side/);
 assert.doesNotMatch(html,/\s(?:href|src)="[^"]*(?:vnext|legacy|kompas-pro-test)\//);
 assert.doesNotMatch(html,/\shref="[^"]*\/next\/(?!assets\/)/);
 assert.match(html,/href="https:\/\/github\.com\/Donh91\/Investering-Framework-Archive-v1\/tree\/main\/05_CYCLE_NAVIGATOR"/);
 assert.match(html,/href="https:\/\/github\.com\/Donh91\/Investering-Framework-Archive-v1\/tree\/main\/04_MARKET_LEARNING\/handlekompas"/);
 assert.match(html,/href="https:\/\/github\.com\/Donh91\/CycleNavigator-scores"/);
 assert.doesNotMatch(html,/href="\.\/data\/(latest|compass)\.json"/);
 assert.match(html,/\/Investering-Framework-Archive-v1\/next\/assets\//);
 assert.equal((html.match(/id="feed-status"/g)||[]).length,1);
});
test('broken entry or unexpected source fails closed',()=>{
 assert.throws(()=>promoteHtml(stagedPilot.replace('id="variant-panel"','id="missing"')),/COMPONENT_MISSING/);
 assert.throws(()=>promoteHtml(withInvalidScoreHref(stagedPilot,'bad')),/SOURCE_MISMATCH/);
 assert.throws(()=>promoteHtml(stagedPilot.replace('Weekly Outlook <span class="alt-token">B<\/span>','Demo')),/COMPONENT_MISSING/);
});

const proSource=await readFile(new URL('../vnext-live/index.html',import.meta.url),'utf8');
const stagedUnified=buildUnifiedRootHtml(source,proSource)
 .replace('<link rel="stylesheet" href="./premium-overhaul.css">',
  '<link rel="stylesheet" href="/Investering-Framework-Archive-v1/next/assets/unified-test.css">');

test('pure governed unified cutover preserves one B / PRO and correct official links',()=>{
 const html=promoteUnifiedHtml(stagedUnified);
 assert.match(html,/premium-next premium-home/);
 assert.match(html,/id="compass-pro"/);
 assert.match(html,/id="variant-panel"/);
 assert.match(html,/id="official-path-view"/);
 assert.match(html,/id="proof-explorer"/);
 assert.match(html,/id="pro-reentry-state"/);
 assert.doesNotMatch(html,/noindex|IKKE OFFICIEL FORSIDE|official-product-pilot/);
 // One canonical site: the preview's "official site" link is removed, never
 // re-pointed at a retired version. No anchor leads to /vnext/, /legacy/,
 // /next/ pages or the kompas-pro-test pages.
 assert.doesNotMatch(html,/premium-entry-canonical"|data-premium-nav="official"|Forrige version|Officiel side/);
 assert.doesNotMatch(html,/\s(?:href|src)="[^"]*(?:vnext|legacy|kompas-pro-test)\//);
 assert.doesNotMatch(html,/\shref="[^"]*\/next\/(?!assets\/)/);
 assert.match(html,/href="https:\/\/github\.com\/Donh91\/Investering-Framework-Archive-v1\/tree\/main\/05_CYCLE_NAVIGATOR"/);
 assert.match(html,/href="https:\/\/github\.com\/Donh91\/Investering-Framework-Archive-v1\/tree\/main\/04_MARKET_LEARNING\/handlekompas"/);
 assert.match(html,/href="https:\/\/github\.com\/Donh91\/CycleNavigator-scores"/);
 assert.doesNotMatch(html,/href="\.\/data\/(latest|compass)\.json"/);
 assert.match(html,/\/Investering-Framework-Archive-v1\/next\/assets\//);
 assert.equal((html.match(/id="chart"/g)||[]).length,1);
 assert.equal((html.match(/id="compass-pro"/g)||[]).length,1);
 assert.equal((html.match(/id="feed-status"/g)||[]).length,1);
 assert.doesNotMatch(html,/\.\.\/data\//);
});

test('unified cutover aborts on missing/duplicate identity, legacy owner and bad links',()=>{
 assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace('id="compass-pro"','id="bad"')),
  /UNIFIED_PROMOTION_SINGLETON_MISSING:compass-pro/);
 assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace('id="chart"','id="bad"')),
  /UNIFIED_PROMOTION_SINGLETON_MISSING:chart/);
 assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace('</body>','<svg id="chart"></svg></body>')),
  /UNIFIED_PROMOTION_SINGLETON_MISSING:chart/);
 assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace('</body>','<div id="official-product-pilot"></div></body>')),
  /UNIFIED_PROMOTION_LEGACY_OWNER/);
 assert.throws(()=>promoteUnifiedHtml(withInvalidScoreHref(stagedUnified,'../wrong/latest.json')),
  /ROOT_PROMOTION_SOURCE_MISMATCH/);
 assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace('/Investering-Framework-Archive-v1/next/assets/','/bad-prefix/assets/')),
  /UNIFIED_PROMOTION_COMPILED_ASSETS_MISSING/);
});

test('promoted source evidence rejects missing and duplicated public documentation links',()=>{
 const sourceLink='href="https://github.com/Donh91/CycleNavigator-scores"';
 assert.throws(()=>promoteHtml(withInvalidScoreHref(stagedPilot,'https://example.invalid')),
  /ROOT_PROMOTION_SOURCE_MISMATCH/);
 assert.throws(()=>promoteUnifiedHtml(withInvalidScoreHref(stagedUnified,'../data/latest.json')),
  /ROOT_PROMOTION_SOURCE_MISMATCH/);
 const duplicate='<a href="https://github.com/Donh91/CycleNavigator-scores" data-premium-nav="scoreArchive">Duplicate</a>';
 assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace('</nav></details>',duplicate+'</nav></details>')),
  /ROOT_PROMOTION_SOURCE_MISMATCH/);
});

test('a promoted root that still links a retired version fails closed',()=>{
 const link='<a href="../" class="premium-entry-canonical" data-premium-nav="official">Officiel side ↗</a>\n';
 assert.equal(stagedUnified.split(link).length,2,'FIXTURE_PREVIEW_HOME_LINK_NOT_UNIQUE');
 // The link is missing or duplicated in the staged entry: nothing is guessed.
 assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace(link,'')),/ROOT_PROMOTION_SOURCE_MISMATCH/);
 assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace(link,link+link)),/ROOT_PROMOTION_SOURCE_MISMATCH/);
 for(const href of ['./vnext/','../legacy/','./legacy/index.html','./kompas-pro-test/alternativer/',
   '/Investering-Framework-Archive-v1/next/','/Investering-Framework-Archive-v1/next/unified.html'])
  assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace('</nav></details>',
   '<a href="'+href+'">old</a></nav></details>')),/ROOT_PROMOTION_(?:LINKS_RETIRED_VERSION|SOURCE_MISMATCH)/,href);
 assert.throws(()=>promoteUnifiedHtml(stagedUnified.replace('</body>','<a href="./vnext/">Preview</a></body>')),
  /ROOT_PROMOTION_LINKS_RETIRED_VERSION/);
});

// ---- One canonical site: retirement of every parallel version -------------
const officialRoot=promoteUnifiedHtml(stagedUnified);
const rootAsset=KEPT_ASSET_PREFIX+'unified-test.css';
async function withBundle(fn,{root=officialRoot}={}){
 const dir=await mkdtemp(join(tmpdir(),'cn-retire-'));
 const put=async(path,body)=>{await mkdir(dirname(join(dir,path)),{recursive:true});await writeFile(join(dir,path),body)};
 try{
  await put('index.html',root);
  await put(rootAsset,'body{color:#07172f}');
  await put(KEPT_ASSET_PREFIX+'unified-test.js','export const live=true');
  await put('data/latest.json','{"schema":"CN_PUBLIC_SNAPSHOT_V2"}');
  await put('history-scoreboard.json','{"records":[]}');
  await put('app.js','/* classic asset, root level */');
  await put('graph-history/index.html','<html><a href="../">home</a><script src="../data/x.js"></script></html>');
  for(const page of RETIRED_PAGES)await put(page,'<html><body>ORIGINAL '+page+'</body></html>');
  await put('vnext/app.mjs','export const preview=true');
  await put('vnext/premium.css','.preview{}');
  await put('kompas-pro-test/alternativer/full-week-fixture.mjs','export const fixture=true');
  await fn(dir,put);
 }finally{await rm(dir,{recursive:true,force:true})}
}
async function tree(dir,prefix=''){
 const out=[];
 for(const entry of await readdir(join(dir,prefix),{withFileTypes:true})){
  const path=prefix?prefix+'/'+entry.name:entry.name;
  if(entry.isDirectory())out.push(...await tree(dir,path));else out.push(path);
 }
 return out.sort();
}
const bytes=async(dir,path)=>(await readFile(join(dir,path))).toString('utf8');

test('redirect stub: static, noindex, canonical, instant refresh and a plain link to the root at every depth',()=>{
 assert.equal(CANONICAL_URL,'https://donh91.github.io/Investering-Framework-Archive-v1/');
 assert.deepEqual(RETIRED_TREES,['vnext','next','legacy','kompas-pro-test']);
 assert.equal(RETIRED_PAGES.length,8);
 for(const page of RETIRED_PAGES){
  const html=retiredStubHtml(page),home='../'.repeat(page.split('/').length-1);
  assert.equal(new URL(home,CANONICAL_URL+page).href,CANONICAL_URL,page);
  assert.equal(html.split('<meta http-equiv="refresh" content="0; url='+home+'">').length,2,page);
  assert.equal(html.split('<link rel="canonical" href="'+CANONICAL_URL+'">').length,2,page);
  assert.equal(html.split('<meta name="robots" content="noindex">').length,2,page);
  assert.equal(html.split('href="'+home+'"').length,3,page);
  assert.match(html,/<html lang="da">/);
  assert.match(html,/Denne version er udgået/);
  assert.match(html,/<p lang="en">This version has been retired\./);
  assert.equal((html.match(/<h1>/g)||[]).length,1);
  // No script, no external asset, no reference to any retired or data path.
  assert.doesNotMatch(html,/<script|<img|<iframe|src=|url\(|https?:\/\/(?!donh91\.github\.io\/Investering-Framework-Archive-v1\/")/);
  assert.doesNotMatch(html,/vnext|legacy|kompas-pro-test|\/next\/|Preview|Forhåndsvisning/);
  assert.ok(Buffer.byteLength(html)<2048,'stub stays tiny');
 }
 assert.throws(()=>retiredStubHtml('index.html'),/RETIREMENT_NOT_A_RETIRED_PAGE/);
 assert.throws(()=>retiredStubHtml('next/assets/app.js'),/RETIREMENT_NOT_A_RETIRED_PAGE/);
});

test('retirement leaves one public version: stubs at old pages, root assets and every other file byte-identical',async()=>{
 await withBundle(async dir=>{
  const before={};
  for(const path of await tree(dir))before[path]=await bytes(dir,path);
  const receipt=await retireParallelVersions(dir);
  const after=await tree(dir);
  assert.deepEqual(after,[...RETIRED_PAGES,'app.js','data/latest.json','graph-history/index.html',
   'history-scoreboard.json','index.html',KEPT_ASSET_PREFIX+'unified-test.css',KEPT_ASSET_PREFIX+'unified-test.js'].sort());
  for(const page of RETIRED_PAGES){
   assert.equal(await bytes(dir,page),retiredStubHtml(page),page);
   assert.doesNotMatch(await bytes(dir,page),/ORIGINAL/);
  }
  for(const path of after)if(!RETIRED_PAGES.includes(path))assert.equal(await bytes(dir,path),before[path],path);
  assert.deepEqual(receipt.removed_from_bundle,
   ['kompas-pro-test/alternativer/full-week-fixture.mjs','vnext/app.mjs','vnext/premium.css']);
  assert.equal(receipt.contract,'CN_ONE_CANONICAL_SITE_RETIREMENT_v1');
  assert.equal(receipt.kept_root_assets,2);
  assert.equal(receipt.unchanged_public_files,7);
  assert.deepEqual(Object.keys(receipt.redirect_stubs).sort(),[...RETIRED_PAGES].sort());
  assert.deepEqual(receipt.public_pages_checked,['graph-history/index.html','index.html']);
  // Idempotent and independently verifiable on the finished bundle.
  await verifyRetiredArtifact(dir);
  await retireParallelVersions(dir);
  assert.deepEqual(await tree(dir),after);
 });
});

test('retirement fails closed before the first write on an unexpected bundle',async()=>{
 const untouched=async(dir,before)=>{
  assert.deepEqual(await tree(dir),Object.keys(before).sort());
  for(const path of Object.keys(before))assert.equal(await bytes(dir,path),before[path],path);
 };
 const snapshot=async dir=>{const out={};for(const path of await tree(dir))out[path]=await bytes(dir,path);return out};
 // The root is not the promoted official site.
 await withBundle(async dir=>{
  const before=await snapshot(dir);
  await assert.rejects(retireParallelVersions(dir),/RETIREMENT_ROOT_NOT_THE_OFFICIAL_SITE/);
  await untouched(dir,before);
 },{root:'<html><head><base href="./vnext/"></head><body>PREMIUM LIVE</body></html>'});
 await withBundle(async dir=>{
  const before=await snapshot(dir);
  await assert.rejects(retireParallelVersions(dir),/RETIREMENT_ROOT_NOT_THE_OFFICIAL_SITE/);
  await untouched(dir,before);
 },{root:officialRoot.replace('<head>','<head><meta name="robots" content="noindex">')});
 // The root still links a retired version, or its compiled asset is missing.
 for(const [mutate,error] of [
  [x=>x.replace('</body>','<a href="./vnext/">Forrige version</a></body>'),/RETIREMENT_PUBLIC_PAGE_LINKS_RETIRED_VERSION:index\.html/],
  [x=>x.replace('</body>','<a href="legacy/index.html">Legacy</a></body>'),/RETIREMENT_PUBLIC_PAGE_LINKS_RETIRED_VERSION:index\.html/],
  [x=>x.replace('</body>','<iframe src="/Investering-Framework-Archive-v1/kompas-pro-test/graf.html"></iframe></body>'),/RETIREMENT_PUBLIC_PAGE_LINKS_RETIRED_VERSION:index\.html/],
  [x=>x.replace('</body>','<script src="/Investering-Framework-Archive-v1/next/assets/not-built.js"></script></body>'),/RETIREMENT_ROOT_ASSET_MISSING:index\.html/]
 ])await withBundle(async dir=>{
  const before=await snapshot(dir);
  await assert.rejects(retireParallelVersions(dir),error);
  await untouched(dir,before);
 },{root:mutate(officialRoot)});
 // Another page that stays public links a retired version.
 await withBundle(async(dir,put)=>{
  await put('graph-history/index.html','<html><a href="../vnext/#compass">Kompas PRO</a></html>');
  const before=await snapshot(dir);
  await assert.rejects(retireParallelVersions(dir),/RETIREMENT_PUBLIC_PAGE_LINKS_RETIRED_VERSION:graph-history\/index\.html/);
  await untouched(dir,before);
 });
 // A retired page is missing, or a new unlisted page appeared in a retired tree.
 await withBundle(async dir=>{
  await rm(join(dir,'legacy/index.html'));
  const before=await snapshot(dir);
  await assert.rejects(retireParallelVersions(dir),/RETIREMENT_PAGE_MISSING:legacy\/index\.html/);
  await untouched(dir,before);
 });
 await withBundle(async(dir,put)=>{
  await put('kompas-pro-test/new-candidate.html','<html>new</html>');
  const before=await snapshot(dir);
  await assert.rejects(retireParallelVersions(dir),/RETIREMENT_UNLISTED_PAGE:kompas-pro-test\/new-candidate\.html/);
  await untouched(dir,before);
 });
 await withBundle(async dir=>{
  await rm(join(dir,'legacy'),{recursive:true});
  await assert.rejects(retireParallelVersions(dir),/RETIREMENT_TREE_MISSING:legacy/);
 });
 // No compiled root asset directory: the root would be published without JS/CSS.
 await withBundle(async dir=>{
  await rm(join(dir,'next/assets'),{recursive:true});
  await assert.rejects(retireParallelVersions(dir),/RETIREMENT_ROOT_ASSET_MISSING|RETIREMENT_ROOT_ASSETS_MISSING/);
 });
});

test('a symbolic link in the bundle is never followed or published',async t=>{
 await withBundle(async dir=>{
  try{await symlink('/etc/passwd',join(dir,'vnext/unexpected-link'))}
  catch(e){if(['EPERM','EACCES','ENOTSUP'].includes(e.code)){t.skip('environment denies symlinks');return;}throw e}
  await assert.rejects(retireParallelVersions(dir),/RETIREMENT_UNSAFE_FILE:vnext\/unexpected-link/);
 });
});

test('the finished bundle is rejected when a retired page or file is still published',async()=>{
 await withBundle(async(dir,put)=>{
  await assert.rejects(verifyRetiredArtifact(dir),/RETIREMENT_PAGE_STILL_PUBLISHED:vnext\/index\.html/);
  await retireParallelVersions(dir);
  await put('legacy/index.html','<html>the old site again</html>');
  await assert.rejects(verifyRetiredArtifact(dir),/RETIREMENT_PAGE_STILL_PUBLISHED:legacy\/index\.html/);
  await put('legacy/index.html',retiredStubHtml('legacy/index.html'));
  await put('vnext/app.mjs','export const preview=true');
  await assert.rejects(verifyRetiredArtifact(dir),/RETIREMENT_FILE_STILL_PUBLISHED:vnext\/app\.mjs/);
  await rm(join(dir,'vnext/app.mjs'));
  await put('index.html',officialRoot.replace('</body>','<a href="./vnext/">Forrige version</a></body>'));
  await assert.rejects(verifyRetiredArtifact(dir),/RETIREMENT_PUBLIC_PAGE_LINKS_RETIRED_VERSION/);
  await put('index.html',officialRoot.replace('</body>',
   '<a href="#x" class="premium-entry-canonical" data-premium-nav="official">Arkiv</a></body>'));
  await assert.rejects(verifyRetiredArtifact(dir),/RETIREMENT_ROOT_KEEPS_PRIOR_VERSION_LINK/);
  await put('index.html',officialRoot);
  await verifyRetiredArtifact(dir);
 });
});

test('reference check: only an existing next/assets/ file may be reached inside a retired tree',()=>{
 const files=new Set(['next/assets/a.js','index.html']);
 const ok=html=>assertNoRetiredReference('index.html',html,files);
 ok('<a href="#compass-pro">x</a><a href="https://github.com/Donh91/CycleNavigator-scores">y</a>');
 ok('<script src="/Investering-Framework-Archive-v1/next/assets/a.js"></script><a href="./graph-history/">h</a>');
 ok('<a href="https://example.org/vnext/">other origin</a><img src="data:image/svg+xml;base64,AAAA">');
 assert.throws(()=>ok('<a href="./vnext/">x</a>'),/LINKS_RETIRED_VERSION/);
 assert.throws(()=>ok("<a href='next/unified.html'>x</a>"),/LINKS_RETIRED_VERSION/);
 assert.throws(()=>ok('<a href="/Investering-Framework-Archive-v1/next/">x</a>'),/LINKS_RETIRED_VERSION/);
 assert.throws(()=>ok('<a href="https://donh91.github.io/Investering-Framework-Archive-v1/legacy/#now">x</a>'),/LINKS_RETIRED_VERSION/);
 assert.throws(()=>ok('<base href="./vnext/">'),/LINKS_RETIRED_VERSION/);
 assert.throws(()=>ok('<link href="/Investering-Framework-Archive-v1/next/assets/missing.css">'),/RETIREMENT_ROOT_ASSET_MISSING/);
 // Resolved from the page's own location, not from the root.
 assert.throws(()=>assertNoRetiredReference('graph-history/index.html','<a href="../kompas-pro-test/">x</a>',files),/LINKS_RETIRED_VERSION/);
 assertNoRetiredReference('graph-history/index.html','<a href="../">home</a>',files);
});
