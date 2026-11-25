// Usage: node tests/tome_rescue_controls.mjs <build>/public [--pending|--expect-old-pending|--rooted|--expect-old-rooted|--stunned]
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const root=resolve(process.argv[2]), url=name=>pathToFileURL(resolve(root,name));
const oldPending=process.argv.includes('--expect-old-pending');
const pending=oldPending || process.argv.includes('--pending');
const oldRooted=process.argv.includes('--expect-old-rooted');
const rooted=oldRooted || process.argv.includes('--rooted');
const stunned=process.argv.includes('--stunned');
const {default:createTome}=await import(url('tome.js'));
const {createKernel}=await import(url('kernel_runtime.mjs'));
const {EngineBridge}=await import(url('engine_bridge.mjs'));
const data=await readFile(resolve(root,'tome.data'));
const kernel=await createKernel(createTome,{
 wasmBinary:await readFile(resolve(root,'tome.wasm')),
 getPreloadedPackage:()=>data.buffer.slice(data.byteOffset,data.byteOffset+data.byteLength),
},{
 prepare:pending || rooted || stunned ? mod=>{
  const path='/bundle/headless/worker.lua';
  const anchor=pending?"elseif req.params.type=='wait' then p:waitTurn()":'    return create_scene(...)';
  const source=mod.FS.readFile(path,{encoding:'utf8'});
  assert.equal(source.split(anchor).length,2);
  const fixture=pending?anchor+'; p:takeHit(100000,state.enemies[1])':
   `    local created=create_scene(...)
    created.allies[2].${rooted?'never_move':'stunned'}=1
    return created`;
  mod.FS.writeFile(path,source.replace(anchor,fixture));
 }:undefined,
});
try{
 const bridge=new EngineBridge((method,params,generation)=>kernel.rpc(method,method==='create'?{...params,fixture:pending?'formal':'rescue'}:params,generation));
 let state=await bridge.init(11);
 async function send(command){
  const result=await bridge.command({...command,revision:state.revision});
  assert.equal(result.status,200,JSON.stringify(result.body).slice(0,500));
  return state=result.body;
 }
 if(pending)await send({type:'wait'});
 const initial=state,leader=state.party[0],rescuer=state.party[1];
 assert.ok(leader.down);
 assert.equal(state.advance_status,'input');
 assert.equal(state.capabilities.takeover,!oldPending);
 if(oldPending){
  const accepted=await kernel.rpc('act',{type:'takeover',target:String(rescuer.id)},state.generation);
  assert.equal(accepted.boundary,'input');
  console.log(JSON.stringify({hiddenTakeoverReproduced:true,turn:initial.turn}));
 }else{
  await send({type:'takeover',target:String(rescuer.id)});
  assert.equal(state.control_actor_id,rescuer.id);
  assert.equal(state.turn,initial.turn);
  assert.equal(state.down_events[0].id,initial.down_events[0].id);
  await send({type:'confirm_down',generation:state.generation,event_id:state.down_events[0].id});
  for(let i=0;i<5 && state.capabilities.continue_pending;i++)await send({type:'continue_pending'});
  assert.equal(state.capabilities.continue_pending,false);
  if(pending){
   assert.equal(state.control_actor_id,rescuer.id);
   assert.equal(state.capabilities.move,true);
   console.log(JSON.stringify({takeoverTurn:initial.turn,settledTurn:state.turn,controlReady:true}));
  }else if(oldRooted || stunned){
   const before=state.turn;
   const response=await bridge.command({type:'rescue_start',target:String(leader.id),revision:state.revision});
   assert.equal(response.status,400);
   assert.equal(response.body.error,oldRooted?'incapacitated':'stunned');
   assert.equal(bridge.state().turn,before);
   if(stunned)assert.deepEqual(bridge.state().rescue_targets,[{id:leader.id,ready:false,reason:'stunned'}]);
   console.log(JSON.stringify({refusal:response.body.error,turn:before,rooted}));
  }else{
   if(rooted)assert.deepEqual(state.rescue_targets,[{id:leader.id,ready:true,reason:null}]);
   await send({type:'rescue_start',target:String(leader.id)});
   let steps=0;
   while(state.capabilities.rescue_step && steps<20){
    await send({type:'rescue_step',control_epoch:state.control_epoch});
    steps++;
   }
   assert.equal(state.party[0].down,false);
   assert.equal(state.party[0].hp,state.party[0].max_hp*.2);
   await send({type:'return_control'});
   assert.equal(state.control_actor_id,leader.id);
   console.log(JSON.stringify({takeoverTurn:initial.turn,steps,rescuedHP:state.party[0].hp,returned:true,rooted}));
  }
 }
}finally{kernel.dispose();}
