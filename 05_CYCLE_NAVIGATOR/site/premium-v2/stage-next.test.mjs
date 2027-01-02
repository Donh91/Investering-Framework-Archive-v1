import test from 'node:test';
import assert from 'node:assert/strict';
import fs,{mkdtemp,mkdir,readFile,writeFile,rm} from 'node:fs/promises';
import {syncBuiltinESMExports} from 'node:module';
import {finalizeKompasPublic,verifyKompasPublicBinding} from './finalize-kompas-public.mjs';
import {buildKompasProPublic} from './kompas-pro-public-v1.mjs';
import {fixture,bytes,nowMs} from './kompas-pro-public-fixture.mjs';
import {join,dirname} from 'node:path';
import {tmpdir} from 'node:os';
import {snapshotProtected,assertUnchanged,snapshotCanonicalTree,assertCanonicalTreeUnchanged,protectedPaths,stageNext} from './stage-next.mjs';

async function withProtected(fn){
 const dir=await mkdtemp(join(tmpdir(),'cn-next-preserve-'));
 try{
  for(const path of protectedPaths){
   await mkdir(dirname(join(dir,path)),{recursive:true});
   await writeFile(join(dir,path),'original:'+path);
  }
  await fn(dir);
 }finally{await rm(dir,{recursive:true,force:true})}
}
test('isolated staging records exact canonical root, legacy, vnext and all public source hashes',async()=>{
 await withProtected(async dir=>{
  const before=await snapshotProtected(dir);
  assert.equal(Object.keys(before).length,6);
  assert.ok(Object.values(before).every(x=>/^[a-f0-9]{64}$/.test(x)));
  assertUnchanged(before,await snapshotProtected(dir));
 });
});
test('changing even a single official data source is not a legal NEXT-only staging build',async()=>{
 await withProtected(async dir=>{
  const original=await snapshotProtected(dir);
  await writeFile(join(dir,'data/compass.json'),'tampered');
  const modified=await snapshotProtected(dir);
  assert.throws(()=>assertUnchanged(original,modified),/CANONICAL_PAGES_ARTIFACT_CHANGED:data\/compass.json/);
 });
});
test('missing public lineage or legacy shell fails closed before staging',async()=>{
 await withProtected(async dir=>{
  await rm(join(dir,'data/publication-lineage.json'));
  await assert.rejects(snapshotProtected(dir),/CANONICAL_PAGES_ARTIFACT_MISSING:data\/publication-lineage.json/);
 });
});
test('missing reviewed package lock blocks npm staging before any subprocess starts',async()=>{
 let calls=0;
 await assert.rejects(stageNext({run:()=>{calls++},lockfile:'/definitely-missing-reviewed-next-package-lock.json'}),/NEXT_STAGE_REVIEWED_PACKAGE_LOCK_REQUIRED/);
 assert.equal(calls,0);
});

test('NEXT-only addition preserves all public asset hashes and manifest names',async()=>{
 await withProtected(async dir=>{
  await mkdir(join(dir,'assets'),{recursive:true});
  await writeFile(join(dir,'assets/root-script.js'),'export const live = true');
  const before=await snapshotCanonicalTree(dir);
  await mkdir(join(dir,'next/assets'),{recursive:true});
  await writeFile(join(dir,'next/index.html'),'<main>NEW PREMIUM</main>');
  await writeFile(join(dir,'next/assets/app.js'),'export const premium = true');
  const after=await snapshotCanonicalTree(dir);
  assertCanonicalTreeUnchanged(before,after);
  assert.equal(Object.keys(after).length,protectedPaths.length+1);
  assert.ok(!Object.keys(after).some(name=>name.startsWith('next/')));
 });
});
test('a missing or changed unlisted canonical CSS/JS asset blocks staging',async()=>{
 await withProtected(async dir=>{
  await mkdir(join(dir,'assets'),{recursive:true});
  await writeFile(join(dir,'assets/original.css'),'body{color:#07172f}');
  const baseline=await snapshotCanonicalTree(dir);
  await writeFile(join(dir,'assets/original.css'),'body{color:red}');
  const changedCss=await snapshotCanonicalTree(dir);
  assert.throws(()=>assertCanonicalTreeUnchanged(baseline,changedCss),
   /CANONICAL_PAGES_BUNDLE_CHANGED:assets\/original.css/);
  await rm(join(dir,'assets/original.css'));
  const missingCss=await snapshotCanonicalTree(dir);
  assert.throws(()=>assertCanonicalTreeUnchanged(baseline,missingCss),
   /CANONICAL_PAGES_BUNDLE_CHANGED:assets\/original.css/);
 });
});
test('a new non-NEXT root artifact cannot silently enter the public site',async()=>{
 await withProtected(async dir=>{
  const baseline=await snapshotCanonicalTree(dir);
  await writeFile(join(dir,'unauthorized.js'),'console.log("added")');
  const added=await snapshotCanonicalTree(dir);
  assert.throws(()=>assertCanonicalTreeUnchanged(baseline,added),
   /CANONICAL_PAGES_BUNDLE_CHANGED:unauthorized.js/);
 });
});
test('malicious symbolic links fail the complete public bundle snapshot',async t=>{
 const {symlink}=await import('node:fs/promises');
 await withProtected(async dir=>{
  try{await symlink('/etc/passwd',join(dir,'unexpected-link'))}
  catch(e){if(['EPERM','EACCES','ENOTSUP'].includes(e.code)){t.skip('environment denies symlinks');return;}throw e}
  await assert.rejects(snapshotCanonicalTree(dir),/PAGES_BUNDLE_UNSAFE_FILE:unexpected-link/);
 });
});

// The final binding is checked before and after the existing staging step.
const project=(f,when)=>buildKompasProPublic(bytes(f.latest),bytes(f.compass),bytes(f.lineage),{nowMs:when});

async function withPublication(t, exercise) {
 const dir=await mkdtemp(join(tmpdir(),'cn-publication-race-'));
 const path=name=>join(dir,name);
 const target=path('kompas-pro.v1.json');
 const f=fixture();
 try{
  for(const [name,key] of [['latest.json','latest'],['compass.json','compass'],['publication-lineage.json','lineage']]){
   await writeFile(path(name),bytes(f[key]));
  }
  await finalizeKompasPublic(dir,{nowMs:nowMs-1000});
  const previous=await readFile(target),files=await fs.readdir(dir);
  // Synchronous module binding update lets a real filesystem mutation run
  // at one precise boundary, without sleeps or test-only production flags.
  function after(method,match,change){
   const original=fs[method];
   let fired=false;
   t.mock.method(fs,method,async (...args)=>{
    const value=await original(...args);
    if(!fired&&match(...args)){fired=true;await change();}
    return value;
   });
   syncBuiltinESMExports();
   return ()=>assert.ok(fired,'the intended publication boundary was not reached');
  }
  await exercise({dir,path,target,previous,after});
  assert.deepEqual(await fs.readdir(dir),files);
 }finally{
  t.mock.restoreAll();
  syncBuiltinESMExports();
  await rm(dir,{recursive:true,force:true});
 }
}

for(const name of ['latest.json','compass.json','publication-lineage.json']){
 test('replacing '+name+' after capture leaves the preceding publication intact',async t=>{
  await withPublication(t,async ({dir,path,target,previous,after})=>{
   const done=after('readFile',file=>file===path(name),()=>fs.appendFile(path(name),' '));
   await assert.rejects(finalizeKompasPublic(dir,{nowMs}),/KOMPAS_PRO_SOURCE_CHANGED/);
   done();
   assert.deepEqual(await readFile(target),previous);
  });
 });
}

test('a concurrent successor is never overwritten by the older build',async t=>{
 await withPublication(t,async ({dir,path,target,after})=>{
  const successor=Buffer.from(JSON.stringify(project(fixture(),nowMs+1000),null,2)+'\n');
  const done=after('readFile',file=>file===path('latest.json'),()=>writeFile(target,successor));
  await assert.rejects(finalizeKompasPublic(dir,{nowMs}),/KOMPAS_PRO_TARGET_CHANGED/);
  done();
  assert.deepEqual(await readFile(target),successor);
  await verifyKompasPublicBinding(dir);
 });
});

test('the final verification still refuses a source move during rename and restores the predecessor',async t=>{
 await withPublication(t,async ({dir,path,target,previous,after})=>{
  const done=after('rename',(_,to)=>to===target,()=>fs.appendFile(path('latest.json'),' '));
  await assert.rejects(finalizeKompasPublic(dir,{nowMs}),/KOMPAS_PRO_FINAL_BYTE_BINDING_MISMATCH/);
  done();
  assert.deepEqual(await readFile(target),previous);
 });
});

test('a second finalizer cannot share or remove the first publication stage',async t=>{
 await withPublication(t,async ({dir,path,after})=>{
  const done=after('readFile',file=>file===path('latest.json'),async ()=>{
   await assert.rejects(finalizeKompasPublic(dir,{nowMs:nowMs+1000}),/KOMPAS_PRO_PUBLICATION_BUSY/);
  });
  const result=await finalizeKompasPublic(dir,{nowMs});
  done();
  assert.deepEqual(await verifyKompasPublicBinding(dir),result);
 });
});

test('a coherent successor after rename cannot verify the result of the losing invocation',async t=>{
 await withPublication(t,async ({dir,path,target,after})=>{
  const next=fixture();
  next.latest.generated_at='2026-11-24T09:51:00Z';
  const successor=project(next,nowMs+1000);
  const done=after('rename',(_,to)=>to===target,async ()=>{
   await writeFile(path('latest.json'),bytes(next.latest));
   await writeFile(target,JSON.stringify(successor,null,2)+'\n');
  });
  await assert.rejects(finalizeKompasPublic(dir,{nowMs}),/KOMPAS_PRO_SOURCE_CHANGED/);
  done();
  assert.deepEqual(await verifyKompasPublicBinding(dir),successor);
 });
});
