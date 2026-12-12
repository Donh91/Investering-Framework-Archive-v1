// /legacy/ rollback shell: every local asset it references must ship, and the
// rebased in-page links ("./legacy/#id") must not crash the nav script.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import {preserveLegacyShell} from '../premium-release.mjs';

const site=new URL('../',import.meta.url);
const read=name=>readFile(new URL(name,site),'utf8');

async function shippedFiles(){
 const build=await read('build-public.mjs');
 const m=build.match(/const PUBLIC_SITE_FILES=\[([^\]]+)\]/);
 assert.ok(m,'PUBLIC_SITE_FILES not found');
 return new Set([...m[1].matchAll(/"([^"]+)"/g)].map(x=>x[1]));
}

test('every local asset the legacy shell and its scripts load is in the public bundle',async()=>{
 const files=await shippedFiles();
 const legacy=preserveLegacyShell(await read('index.html'));
 const referenced=new Set();
 for(const [,ref] of legacy.matchAll(/(?:src|href)="\.\/([a-z0-9_.-]+\.(?:js|css|svg|png|json))"/gi))referenced.add(ref);
 // Assets that shipped scripts inject at runtime count as well.
 for(const name of [...files].filter(f=>f.endsWith('.js'))){
  const src=await read(name);
  for(const [,ref] of src.matchAll(/['"`]\.\/([a-z0-9_-]+\.(?:js|css))['"`]/gi))referenced.add(ref);
 }
 assert.ok(referenced.has('app.js')&&referenced.has('motion.js'),'legacy references not parsed');
 const missing=[...referenced].filter(ref=>!files.has(ref));
 assert.deepEqual(missing,[],'legacy shell references files that are not published: '+missing.join(', '));
});

test('legacy nav links rebased to ./legacy/#id do not throw and still resolve their sections',async()=>{
 const source=await read('motion.js');
 const sections={now:{id:'now'},path:{id:'path'}};
 const resolved=new Set();
 for(const s of Object.values(sections)){s.closest=()=>{resolved.add(s.id);return s};s.getBoundingClientRect=()=>({top:0,height:100});s.querySelector=()=>s;}
 const link=(hash)=>({hash,getAttribute:()=> './legacy/'+hash,classList:{toggle(){}},setAttribute(){},removeAttribute(){},addEventListener(){}});
 const links=[link('#now'),link('#path')];
 const strictSelector=q=>{ if(!/^(?:#[a-z]|\.[a-z_-]|[a-z\[])/i.test(q))throw new SyntaxError(`'${q}' is not a valid selector.`); return null; };
 const doc={documentElement:{classList:{add(){},toggle(){},remove(){}},style:{setProperty(){}}},body:{classList:{add(){},toggle(){},remove(){}}},
  querySelector:strictSelector,querySelectorAll:q=>q==='.journey-nav a'?links:[],getElementById:id=>sections[id]||null,addEventListener(){}};
 const context={document:doc,window:{innerHeight:800,scrollY:0,addEventListener(){},matchMedia:()=>({matches:false,addEventListener(){}})},
  CSS:{supports:()=>false},IntersectionObserver:class{observe(){}unobserve(){}disconnect(){}},MutationObserver:class{observe(){}disconnect(){}},requestAnimationFrame:()=>0,
  matchMedia:()=>({matches:false,addEventListener(){}}),getComputedStyle:()=>({}),console};
 context.window.document=doc;
 assert.doesNotThrow(()=>vm.runInNewContext(source,context,{filename:'motion.js'}));
 assert.deepEqual([...resolved].sort(),['now','path'],'rebased links must still resolve their sections');
});
