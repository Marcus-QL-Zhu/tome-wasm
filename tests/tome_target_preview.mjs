// Usage: node tests/tome_target_preview.mjs <wasm build>/public
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {installEncounter} from '../tome_mvp/wasm/encounter_overlay.mjs';

const root = resolve(process.argv[2]);
const {createKernel} = await import(pathToFileURL(resolve(root, 'kernel_runtime.mjs')));
const {default: createTome} = await import(pathToFileURL(resolve(root, 'tome.js')));
const data = await readFile(resolve(root, 'tome.data'));
const wasmBinary = await readFile(resolve(root, 'tome.wasm'));
const encounter = {
 format: 'tome-encounter-v1', seed: 23, map: {kind:'rooms'},
 party: [{
  birth: {sex:'Male',race:'Human',subrace:'Cornac',class:'Mage',subclass:'Archmage'},
  name: '瞄准测试', level: 18, stats: {mag:50,wil:35},
  talents: [
   {id:'T_FLAME',rank:1,mastery:1.3},
   {id:'T_MANATHRUST',rank:3,mastery:1.3},
   {id:'T_FIREFLASH',rank:1,mastery:1.3},
  ],
 }],
 enemies: [{source:'orc',prototype:'orc warrior',class:'Bulwark',level:16,hp_multiplier:2}],
};
const options = {wasmBinary,getPreloadedPackage:()=>data.buffer.slice(data.byteOffset,data.byteOffset+data.byteLength)};
const create = async (fixture=encounter) => {
 const logs=[];
 const kernel=await createKernel(createTome,options,{prepare: mod=>installEncounter(mod,fixture),log: (...parts)=>logs.push(parts.join(' '))});
 const {rpc}=kernel;
 try{
  const {generation}=await rpc('create',{seed:23,fixture:'formal'});
  return {rpc, generation, logs, dispose:kernel.dispose};
 }catch(error){console.error(logs.slice(-10).join('\n'));kernel.dispose();throw error;}
};
const first=await create();
let second, archer;
try{
 const {rpc,generation,logs}=first;
 const before=await rpc('observe',{},generation);
 const hero=before.controlled_actor;
 const open=[[-1,0],[1,0],[0,-1],[0,1]].map(([dx,dy])=>({x:hero.x+dx,y:hero.y+dy})).find(p=>before.explored_map[p.y]?.[p.x]==='.');
 assert.ok(open,'fixture needs a visible open neighbor');
 const preview=async params=>{
  try{return await rpc('target_preview',params,generation);}
  catch(error){console.error(logs.slice(-8).join('\n'));throw error;}
 };
 const beam=await preview({talent:'T_MANATHRUST',...open});
 assert.ok(beam.cells.some(c=>c.x===open.x&&c.y===open.y&&c.path==='path'));
 const blast=await preview({talent:'T_FIREFLASH',...open});
 assert.ok(blast.cells.filter(c=>c.area).length>1);
 const walls=before.explored_map.flatMap((row,y)=>Array.from(row,(glyph,x)=>({glyph,x,y}))).filter(p=>p.glyph==='#');
 let blocked;
 for(const [x,y] of [[0,0],[before.map[0].length-1,0],[0,before.map.length-1],...walls.map(p=>[p.x,p.y])]){
  const response=await preview({talent:'T_MANATHRUST',x,y});
  if(response.cells.some(c=>c.path==='blocked')){blocked=response;break;}
 }
 assert.ok(blocked,'expected blocked path on this map');
 assert.deepEqual(await rpc('observe',{},generation),before);

 const action={type:'talent',talent:'T_FLAME'};
 const started=await rpc('act',action,generation);
 const pending=await rpc('observe',{},generation);
 assert.ok(pending.input_request?.kind==='target',JSON.stringify(started));
 assert.equal(pending.input_request.cursor_mode,'lock');
 assert.equal(pending.input_request.confirm_self,true);
 const input_id=pending.input_request.id;
 const bolt=await preview({input_id,...open});
 assert.ok(bolt.cells.some(c=>c.path==='path'));
 const scan=await preview({input_id,x:hero.x,y:hero.y,direction:5});
 assert.ok(Number.isInteger(scan.x) && Number.isInteger(scan.y));
 await assert.rejects(rpc('target_preview',{input_id,...open,direction:0},generation),/invalid_target_direction/);
 await assert.rejects(rpc('target_preview',{input_id:input_id+1,...open},generation),/stale_input/);
 assert.deepEqual(await rpc('observe',{},generation),pending);
 const accept={input_id,...open};
 const cast=await rpc('respond_input',accept,generation);
 const after=await rpc('observe',{},generation);

 // Run the same cast without any aiming queries and compare its native result.
 second=await create();
 await second.rpc('act',action,second.generation);
 assert.deepEqual(await second.rpc('respond_input',accept,second.generation),cast);
 assert.deepEqual(await second.rpc('observe',{},second.generation),after);

 archer=await create({...encounter,party:[{name:'射击测试',level:18,
  birth:{sex:'Female',race:'Human',subrace:'Cornac',class:'Warrior',subclass:'Archer'},
 }]});
 const archerBefore=await archer.rpc('observe',{},archer.generation);
 assert.equal(archerBefore.capabilities.ranged,true);
 const shooter=archerBefore.controlled_actor;
 const bow=await archer.rpc('target_preview',{talent:'T_SHOOT',x:shooter.x+1,y:shooter.y},archer.generation);
 assert.ok(bow.cells.length>0);
 assert.deepEqual(await archer.rpc('observe',{},archer.generation),archerBefore);
 await archer.rpc('act',{type:'attack',mode:'ranged',aim:true},archer.generation);
 const bowAim=await archer.rpc('observe',{},archer.generation);
 assert.equal(bowAim.input_request?.kind,'target');
 assert.equal(bowAim.turn,archerBefore.turn);
 await archer.rpc('respond_input',{input_id:bowAim.input_request.id,cancel:true},archer.generation);
 const bowCancelled=await archer.rpc('observe',{},archer.generation);
 assert.equal(bowCancelled.turn,archerBefore.turn);
 assert.equal(bowCancelled.ammo,archerBefore.ammo);
 console.log(JSON.stringify({beam:beam.cells.length,area:blast.cells.filter(c=>c.area).length,blocked:blocked.cells.length,bolt:bolt.cells.length,bow:bow.cells.length,targetingTurn:pending.turn,afterTurn:after.turn}));
}finally{
 first.dispose();
 second?.dispose();
 archer?.dispose();
}
