/** Final public build step, called only after existing lineage receipt. */
import {readFile,writeFile,mkdir,rename,rm,unlink} from 'node:fs/promises';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {buildKompasProPublic} from './kompas-pro-public-v1.mjs';
const here=dirname(fileURLToPath(import.meta.url)),names=['latest.json','compass.json','publication-lineage.json'];
const digest=x=>createHash('sha256').update(x).digest('hex');
export async function verifyKompasPublicBinding(dataDir){
 const [a,b,c,raw]=await Promise.all([...names,'kompas-pro.v1.json'].map(n=>readFile(resolve(dataDir,n))));
 const p=JSON.parse(raw);
 if(p.contract!=='CN_KOMPAS_PRO_PUBLIC_v1'||p.version!==1||p.source_shas?.latest_json!==digest(a)||p.source_shas?.compass_json!==digest(b)||p.source_shas?.publication_lineage_json!==digest(c))throw Error('KOMPAS_PRO_FINAL_BYTE_BINDING_MISMATCH');
 // Matching source hashes do not authenticate derived values. Rebuild at the
 // recorded build clock, not the later staging clock. Runtime checks expiry.
 const builtAt=typeof p.generated_at==='string'?Date.parse(p.generated_at):NaN;
 if(!Number.isFinite(builtAt)||new Date(builtAt).toISOString()!==p.generated_at)throw Error('KOMPAS_PRO_FINAL_BUILD_CLOCK_INVALID');
 const expected=buildKompasProPublic(a,b,c,{nowMs:builtAt});
 if(!raw.equals(Buffer.from(JSON.stringify(expected,null,2)+'\n')))throw Error('KOMPAS_PRO_FINAL_PROJECTION_MISMATCH');
 return p;
}
async function existing(file){
 try{return await readFile(file)}
 catch(e){if(e.code==='ENOENT')return null;throw e}
}
const unchanged=(actual,expected)=>actual===null?expected===null:expected!==null&&actual.equals(expected);

export async function finalizeKompasPublic(dataDir,{nowMs=Date.now()}={}){
 // One cooperative finalizer per local bundle. Never take over another stage.
 const stage=resolve(dataDir,'.kompas-pro.v1.stage');
 try{await mkdir(stage)}
 catch(e){if(e.code==='EEXIST')throw Error('KOMPAS_PRO_PUBLICATION_BUSY');throw e}
 const installed=[];
 try{
  const target=resolve(dataDir,'kompas-pro.v1.json'),schema=resolve(dataDir,'kompas-pro.v1.schema.json');
  const previous=await existing(target),previousSchema=await existing(schema);
  const inputs=()=>Promise.all(names.map(n=>readFile(resolve(dataDir,n))));
  const pinned=await inputs();
  const p=buildKompasProPublic(...pinned,{nowMs});
  const body=Buffer.from(JSON.stringify(p,null,2)+'\n');
  const schemaBytes=await readFile(resolve(here,'kompas-pro.v1.schema.json'));
  const checkInputs=async()=>{
   if(!(await inputs()).every((b,i)=>b.equals(pinned[i])))throw Error('KOMPAS_PRO_SOURCE_CHANGED');
  };
  async function install(file,prior,bytes){
   const temp=resolve(stage,'candidate');
   await writeFile(temp,bytes);
   await checkInputs();
   if(!unchanged(await existing(file),prior))throw Error('KOMPAS_PRO_TARGET_CHANGED');
   await rename(temp,file);
   installed.push({file,prior,bytes});
  }
  if(!unchanged(previousSchema,schemaBytes))await install(schema,previousSchema,schemaBytes);
  await install(target,previous,body);
  const verified=await verifyKompasPublicBinding(dataDir);
  await checkInputs();
  if(!body.equals(Buffer.from(JSON.stringify(verified,null,2)+'\n')))throw Error('KOMPAS_PRO_TARGET_CHANGED');
  if(!unchanged(await existing(target),body)||!unchanged(await existing(schema),schemaBytes)){
   throw Error('KOMPAS_PRO_TARGET_CHANGED');
  }
  return p;
 }catch(error){
  // Roll back only bytes we installed. A later external write belongs to its owner.
  for(const {file,prior,bytes} of installed.reverse()){
   const temp=resolve(stage,'previous');
   if(prior!==null)await writeFile(temp,prior);
   if(!unchanged(await existing(file),bytes))continue;
   if(prior===null)await unlink(file);
   else await rename(temp,file);
  }
  throw error;
 }finally{await rm(stage,{recursive:true,force:true})}
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const dataDir=process.argv[2];if(!dataDir)throw Error('DATA_DIR_REQUIRED');
 const p=await finalizeKompasPublic(resolve(dataDir));console.log('KOMPAS_PRO_PUBLIC_FINAL '+p.state);
}
