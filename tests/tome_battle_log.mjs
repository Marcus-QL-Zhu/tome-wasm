// Usage: node tests/tome_battle_log.mjs <snapshot-enabled build>/public
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const root=resolve(process.argv[2]);
const {default:createTome}=await import(pathToFileURL(resolve(root,'tome.js')));
const {createKernel}=await import(pathToFileURL(resolve(root,'kernel_runtime.mjs')));
const data=await readFile(resolve(root,'tome.data'));
const wasmBinary=await readFile(resolve(root,'tome.wasm'));
const options={wasmBinary,getPreloadedPackage:()=>data.buffer.slice(data.byteOffset,data.byteOffset+data.byteLength)};
const logs=[];
const open=()=>createKernel(createTome,options,{
 log:(...parts)=>logs.push(parts.join(' ')),
 prepare:mod=>{
  const path='/bundle/headless/worker.lua',anchor='    return create_scene(...)';
  const text=mod.FS.readFile(path,{encoding:'utf8'});
  assert.equal(text.split(anchor).length,2);
  mod.FS.writeFile(path,text.replace(anchor,`    local created=create_scene(...)
    for i=1,537 do created.game.log("Battle log probe %d",i) end
    local last=select(2,created.game.logNewest())
    created.game.log("discarded by native log rollback")
    created.game.logRollback(last)
    return created`));
 },
});
async function allPages(rpc,generation){
 const newest=await rpc('battle_log',{},generation);
 assert.equal(newest.last,newest.total);
 assert.equal(newest.events.length,100);
 assert.equal(newest.events.at(-1),'Battle log probe 537');
 const reversed=[newest];
 while(reversed.at(-1).first>1){
  const next=await rpc('battle_log',{before:reversed.at(-1).first},generation);
  assert.equal(next.last+1,reversed.at(-1).first);
  assert.equal(next.generation,generation);
  reversed.push(next);
 }
 return reversed.reverse().flatMap(page=>page.events);
}
const first=await open();
let restored;
try{
 const {rpc}=first;
 const {generation}=await rpc('create',{fixture:'formal',seed:23});
 const before=await rpc('observe',{},generation);
 assert.equal(before.events.length,20);
 const all=await allPages(rpc,generation);
 assert.deepEqual(all.slice(-537),Array.from({length:537},(_,i)=>'Battle log probe '+(i+1)));
 await assert.rejects(rpc('battle_log',{before:0},generation),/invalid_log_cursor/);
 assert.deepEqual(await rpc('observe',{},generation),before);
 const save=await rpc('snapshot_export',{},generation);
 restored=await open();
 await restored.rpc('snapshot_import',{format:save.format,blob:save.blob});
 assert.deepEqual(await allPages(restored.rpc,generation),all);
 assert.deepEqual(await restored.rpc('observe',{},generation),before);
 console.log(JSON.stringify({total:all.length,visibleRecent:before.events.length,restored:true,turn:before.turn}));
}catch(error){
 console.error(logs.slice(-8).join('\n'));
 throw error;
}finally{
 first.dispose();
 restored?.dispose();
}
