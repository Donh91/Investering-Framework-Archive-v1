/**
 * One canonical public site. Owner decision 2026-12-02: "/" is the official
 * Cycle Navigator and every parallel version is retired.
 *
 * Called once by the promote-root.mjs command, directly after promoteRoot()
 * and before the root browser gate and the existing Pages upload. The earlier
 * build steps still produce and test the prior shells (/legacy/, /vnext/,
 * /next/ and the kompas-pro-test pages) on every run, so reverting this
 * retirement publishes working pages again. They are simply no longer part of
 * the uploaded bundle.
 *
 * Inside site/dist only:
 *  - every HTML document of a retired version becomes one small static
 *    redirect stub to "/" (meta refresh, canonical link, plain link, noindex),
 *    so an old link never returns 404;
 *  - every other file of a retired version is removed, except next/assets/:
 *    the official root loads its compiled JS and CSS from that directory, so
 *    it stays byte-identical at the same URL;
 *  - no file outside the retired trees changes by one byte.
 * No source file, data feed, forecast, score or workflow is touched.
 * It fails closed, before the first write, when the bundle has another shape.
 */
import {lstat,readFile,readdir,rm,rmdir,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {dirname,relative,resolve,sep} from 'node:path';
import {fileURLToPath} from 'node:url';

const dist=resolve(dirname(fileURLToPath(import.meta.url)),'../dist');
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');

export const CANONICAL_URL='https://donh91.github.io/Investering-Framework-Archive-v1/';
export const RETIRED_TREES=['vnext','next','legacy','kompas-pro-test'];
/** Compiled assets of the official root (Vite base /…/next/). Never retired. */
export const KEPT_ASSET_PREFIX='next/assets/';
/** Every browsable HTML document of a retired version. Each gets the stub. */
export const RETIRED_PAGES=[
 'vnext/index.html',
 'next/index.html',
 'next/unified.html',
 'next/graph-b/source-graph-b.html',
 'legacy/index.html',
 'kompas-pro-test/index.html',
 'kompas-pro-test/graf.html',
 'kompas-pro-test/alternativer/index.html'
];

export const inRetiredTree=path=>RETIRED_TREES.some(tree=>path===tree||path.startsWith(tree+'/'));
const keptAsset=path=>path.startsWith(KEPT_ASSET_PREFIX);

/**
 * The redirect stub for one retired page. Static, no script, no external
 * asset. The target is relative, so the stub works under any host prefix.
 * An instant (0 second) refresh is the accessible form of a client redirect;
 * the visible text and links serve readers whose client does not follow it.
 */
export function retiredStubHtml(path){
 if(!RETIRED_PAGES.includes(path))throw Error('RETIREMENT_NOT_A_RETIRED_PAGE:'+path);
 const home='../'.repeat(path.split('/').length-1);
 return [
  '<!doctype html>',
  '<html lang="da">',
  '<head>',
  '<meta charset="utf-8">',
  '<meta name="viewport" content="width=device-width,initial-scale=1">',
  '<meta name="robots" content="noindex">',
  '<meta http-equiv="refresh" content="0; url='+home+'">',
  '<link rel="canonical" href="'+CANONICAL_URL+'">',
  '<title>Cycle Navigator · Denne version er udgået</title>',
  '<style>',
  ':root{font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text",system-ui,"Segoe UI",sans-serif;color:#07172f;background:#f6f7f8}',
  '*{box-sizing:border-box}',
  'body{margin:0;padding:clamp(18px,5vw,65px)}',
  'main{max-width:560px;margin:6vh auto;background:#fff;border:1px solid #e0e8f0;border-radius:18px;padding:clamp(20px,4vw,38px)}',
  'h1{font-size:clamp(26px,6vw,36px);line-height:1.15;letter-spacing:-.03em;margin:0 0 12px}',
  'p{color:#596b80;line-height:1.6;margin:0 0 16px;overflow-wrap:anywhere}',
  'a{color:#2f6fda}',
  '.go{display:inline-flex;align-items:center;min-height:48px;padding:12px 18px;border-radius:10px;background:#07172f;color:#fff;font-weight:700;text-decoration:none}',
  'a:focus-visible{outline:3px solid #2f6fda;outline-offset:3px}',
  '</style>',
  '</head>',
  '<body>',
  '<main>',
  '<h1>Cycle Navigator</h1>',
  '<p>Denne version er udgået. Den officielle Cycle Navigator ligger nu ét sted, og du sendes videre automatisk.</p>',
  '<p><a class="go" href="'+home+'">Åbn Cycle Navigator</a></p>',
  '<p lang="en">This version has been retired. <a href="'+home+'">Open the official Cycle Navigator</a>.</p>',
  '</main>',
  '</body>',
  '</html>',
  ''
 ].join('\n');
}

/** Every regular file below root as a sorted relative POSIX path. Never follows a link. */
async function listFiles(root){
 const base=resolve(root),files=[];
 async function visit(folder){
  for(const entry of await readdir(folder,{withFileTypes:true})){
   const file=resolve(folder,entry.name);
   const path=relative(base,file).split(sep).join('/');
   if(path==='..'||path.startsWith('../'))throw Error('RETIREMENT_PATH_ESCAPE');
   if(entry.isDirectory()){await visit(file);continue}
   if(!entry.isFile())throw Error('RETIREMENT_UNSAFE_FILE:'+path);
   files.push(path);
  }
 }
 await visit(base);
 return files.sort();
}

/**
 * A page that stays public must not point at a retired version. The only
 * allowed reference into a retired tree is an existing next/assets/ file.
 */
export function assertNoRetiredReference(page,html,files){
 const site=new URL(CANONICAL_URL),pageUrl=new URL(page,CANONICAL_URL);
 for(const match of html.matchAll(/\s(?:href|src|action|poster)=(?:"([^"]*)"|'([^']*)')/gi)){
  const value=(match[1]??match[2]).trim();
  if(!value||value.startsWith('#')||/^(?:data|blob|mailto|tel|javascript):/i.test(value))continue;
  let target;
  try{target=new URL(value,pageUrl)}catch{throw Error('RETIREMENT_UNREADABLE_REFERENCE:'+page)}
  if(target.origin!==site.origin||!target.pathname.startsWith(site.pathname))continue;
  let path;
  try{path=decodeURIComponent(target.pathname.slice(site.pathname.length))}
  catch{throw Error('RETIREMENT_UNREADABLE_REFERENCE:'+page)}
  // "vnext/" and "vnext/index.html" are both references into a retired tree.
  if(!inRetiredTree(path.replace(/\/+$/,'')))continue;
  if(!keptAsset(path))throw Error('RETIREMENT_PUBLIC_PAGE_LINKS_RETIRED_VERSION:'+page+':'+value);
  if(!files.has(path))throw Error('RETIREMENT_ROOT_ASSET_MISSING:'+page+':'+value);
 }
}

async function removeEmptyDirectories(folder){
 for(const entry of await readdir(folder,{withFileTypes:true}))
  if(entry.isDirectory())await removeEmptyDirectories(resolve(folder,entry.name));
 if(!(await readdir(folder)).length)await rmdir(folder);
}

/**
 * Read-only proof that root is the retired bundle: the official root, exact
 * stubs at every retired page, next/assets/ present, nothing else in a
 * retired tree, and no remaining public page that links to a retired version.
 */
export async function verifyRetiredArtifact(root=dist){
 const base=resolve(root),files=await listFiles(base),names=new Set(files);
 const home=await readFile(resolve(base,'index.html'),'utf8');
 if(!home.includes('premium-next premium-home')||/noindex/i.test(home))
  throw Error('RETIREMENT_ROOT_NOT_THE_OFFICIAL_SITE');
 if(home.includes('class="premium-entry-canonical"')||home.includes('data-premium-nav="official"'))
  throw Error('RETIREMENT_ROOT_KEEPS_PRIOR_VERSION_LINK');
 const stubs={};
 for(const page of RETIRED_PAGES){
  if(!names.has(page))throw Error('RETIREMENT_STUB_MISSING:'+page);
  const bytes=await readFile(resolve(base,page));
  if(!bytes.equals(Buffer.from(retiredStubHtml(page))))throw Error('RETIREMENT_PAGE_STILL_PUBLISHED:'+page);
  stubs[page]=sha(bytes);
 }
 const kept=files.filter(keptAsset);
 if(!kept.length)throw Error('RETIREMENT_ROOT_ASSETS_MISSING');
 for(const path of files)
  if(inRetiredTree(path)&&!RETIRED_PAGES.includes(path)&&!keptAsset(path))
   throw Error('RETIREMENT_FILE_STILL_PUBLISHED:'+path);
 const publicPages=files.filter(path=>path.endsWith('.html')&&!inRetiredTree(path));
 for(const page of publicPages)
  assertNoRetiredReference(page,await readFile(resolve(base,page),'utf8'),names);
 return {stubs,kept_root_assets:kept.length,public_pages_checked:publicPages};
}

export async function retireParallelVersions(root=dist){
 const base=resolve(root);
 for(const tree of RETIRED_TREES){
  let info=null;
  try{info=await lstat(resolve(base,tree))}catch{}
  if(!info?.isDirectory())throw Error('RETIREMENT_TREE_MISSING:'+tree);
 }
 const before=await listFiles(base),names=new Set(before);
 // Preconditions, all checked before the first write.
 const home=await readFile(resolve(base,'index.html'),'utf8');
 if(!home.includes('premium-next premium-home')||/noindex/i.test(home))
  throw Error('RETIREMENT_ROOT_NOT_THE_OFFICIAL_SITE');
 for(const page of RETIRED_PAGES)
  if(!names.has(page))throw Error('RETIREMENT_PAGE_MISSING:'+page);
 // A new browsable document inside a retired tree is neither published nor
 // deleted silently: list it in RETIRED_PAGES in a reviewed change.
 for(const path of before)
  if(inRetiredTree(path)&&/\.html?$/i.test(path)&&!RETIRED_PAGES.includes(path))
   throw Error('RETIREMENT_UNLISTED_PAGE:'+path);
 const publicPages=before.filter(path=>path.endsWith('.html')&&!inRetiredTree(path));
 for(const page of publicPages)
  assertNoRetiredReference(page,await readFile(resolve(base,page),'utf8'),names);
 const preserved=before.filter(path=>!inRetiredTree(path)||keptAsset(path));
 if(!preserved.some(keptAsset))throw Error('RETIREMENT_ROOT_ASSETS_MISSING');
 const hashes={};
 for(const path of preserved)hashes[path]=sha(await readFile(resolve(base,path)));

 const removed=[];
 for(const path of before){
  if(!inRetiredTree(path)||keptAsset(path))continue;
  if(RETIRED_PAGES.includes(path)){await writeFile(resolve(base,path),retiredStubHtml(path),'utf8');continue}
  await rm(resolve(base,path));
  removed.push(path);
 }
 for(const tree of RETIRED_TREES)await removeEmptyDirectories(resolve(base,tree));

 const after=await listFiles(base);
 const expected=[...preserved,...RETIRED_PAGES].sort();
 if(after.length!==expected.length||after.some((path,i)=>path!==expected[i]))
  throw Error('RETIREMENT_BUNDLE_FILE_SET_MISMATCH');
 for(const path of preserved)
  if(sha(await readFile(resolve(base,path)))!==hashes[path])
   throw Error('RETIREMENT_UNRELATED_ASSET_CHANGED:'+path);
 const verified=await verifyRetiredArtifact(base);
 return {contract:'CN_ONE_CANONICAL_SITE_RETIREMENT_v1',canonical_site:'/',
  retired_versions:RETIRED_TREES.map(tree=>'/'+tree+'/'),
  redirect_stubs:verified.stubs,removed_from_bundle:removed,
  kept_root_assets:verified.kept_root_assets,
  unchanged_public_files:preserved.length,
  public_pages_checked:verified.public_pages_checked,
  rollback:'REVERT_THIS_CHANGE: the prior shells are still built and tested before this step'};
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 // Read-only by design: retirement itself runs only through promote-root.mjs.
 verifyRetiredArtifact().then(x=>console.log(JSON.stringify(x,null,2)))
  .catch(e=>{console.error(e.message);process.exitCode=1});
}
