// Usage: node tests/tome_movement_prevented.mjs <build>/public [--expect-old-failure]
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const root=resolve(process.argv[2]);
const expectOldFailure=process.argv.includes('--expect-old-failure');
const moduleURL=file=>pathToFileURL(resolve(root,file));
const {default:createTome}=await import(moduleURL('tome.js'));
const {createKernel}=await import(moduleURL('kernel_runtime.mjs'));
const {EngineBridge}=await import(moduleURL('engine_bridge.mjs'));
const data=await readFile(resolve(root,'tome.data'));
const wasmBinary=await readFile(resolve(root,'tome.wasm'));
const messages=[];
const kernel=await createKernel(createTome,{
 wasmBinary,getPreloadedPackage:()=>data.buffer.slice(data.byteOffset,data.byteOffset+data.byteLength),
},{
 log:(...parts)=>messages.push(parts.join(' ')),
 prepare:mod=>{
  const path='/bundle/headless/worker.lua',anchor='    return create_scene(...)';
  const source=mod.FS.readFile(path,{encoding:'utf8'});
  assert.equal(source.split(anchor).length,2);
  mod.FS.writeFile(path,source.replace(anchor,`    local created=create_scene(...)
    local p=created.player
    p:setEffect(p.EFF_DAZED,1,{})
    return created`));
 },
});
try{
 const bridge=new EngineBridge(kernel.rpc);
 const before=await bridge.init(23);
 const actor=before.controlled_actor;
 assert.ok(actor.effects.some(effect=>effect.id==='EFF_DAZED'));
 const direction=[[0,-1],[0,1],[1,0],[-1,0]].find(([dx,dy])=>before.map[actor.y+dy]?.[actor.x+dx]==='.');
 assert.ok(direction,'requires an open adjacent tile');
 const [dx,dy]=direction;
 const result=await bridge.command({type:'move',dx,dy,revision:before.revision});
 if(expectOldFailure){
  assert.equal(result.status,500);
  assert.match(messages.join('\n'),/native action did not consume energy/);
  console.log(JSON.stringify({oldFailureReproduced:true,turn:before.turn,dx,dy}));
 }else{
  assert.equal(result.status,200);
  assert.deepEqual(result.body.last_action,{outcome:'movement_prevented',energy_spent:false});
  assert.equal(result.body.turn,before.turn);
  assert.equal(result.body.controlled_actor.x,actor.x);
  assert.equal(result.body.controlled_actor.y,actor.y);
  let afterWait=result.body;
  for(let i=0;i<3 && afterWait.controlled_actor.effects.some(effect=>effect.id==='EFF_DAZED');i++){
   const waited=await bridge.command({type:'wait',revision:afterWait.revision});
   assert.equal(waited.status,200);
   assert.ok(waited.body.turn>afterWait.turn);
   afterWait=waited.body;
  }
  assert.ok(!afterWait.controlled_actor.effects.some(effect=>effect.id==='EFF_DAZED'));
  const moved=await bridge.command({type:'move',dx,dy,revision:afterWait.revision});
  assert.equal(moved.status,200);
  assert.equal(moved.body.controlled_actor.x,actor.x+dx);
  assert.equal(moved.body.controlled_actor.y,actor.y+dy);
  console.log(JSON.stringify({stayedAtTurn:result.body.turn,waitedToTurn:afterWait.turn,movedAtTurn:moved.body.turn}));
 }
}finally{kernel.dispose();}
