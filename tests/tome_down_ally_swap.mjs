// Usage: node tests/tome_down_ally_swap.mjs <build>/public [--expect-old]
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const root=resolve(process.argv[2]), url=name=>pathToFileURL(resolve(root,name));
const {default:createTome}=await import(url('tome.js'));
const {createKernel}=await import(url('kernel_runtime.mjs'));
const {EngineBridge}=await import(url('engine_bridge.mjs'));
const bytes=await readFile(resolve(root,'tome.data'));
const kernel=await createKernel(createTome,{
 wasmBinary:await readFile(resolve(root,'tome.wasm')),
 getPreloadedPackage:()=>bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),
},{
 prepare:mod=>{
  const path='/bundle/headless/worker.lua', anchor='    return create_scene(...)';
  const source=mod.FS.readFile(path,{encoding:'utf8'});
  assert.equal(source.split(anchor).length,2);
  mod.FS.writeFile(path,source.replace(anchor,`    local s=create_scene(...)
    local leader,ally=s.allies[1],s.allies[2]
    local door=assert(game.zone.grid_list.DOOR_OPEN):clone()
    local ax,ay
    for _,d in ipairs({{1,0},{0,1},{-1,0},{0,-1}}) do
        local x,y=leader.x+d[1],leader.y+d[2]
        local occupant=s.map(x,y,s.Map.ACTOR)
        if (not occupant or occupant==ally) and ally:canMove(x,y,true) then ax,ay=x,y;break end
    end
    assert(ax,'missing passable cell beside the door')
    assert(ally:move(ax,ay,true))
    s.map(leader.x,leader.y,s.Map.TERRAIN,door)
    local x,y=leader.x,leader.y
    leader:takeHit(100000,s.enemies[1])
    game:onTickEndExecute()
    assert(require('rescue').is_down(leader))
    assert(not leader:move(ax,ay,true) and leader.x==x and leader.y==y,'unrelated forced movement should remain blocked')
    return s`));
 },
});
try{
 const bridge=new EngineBridge(kernel.rpc);
 let state=await bridge.init(23);
 const leader=state.party[0],ally=state.party[1];
 assert.ok(leader.down);
 async function command(action,expected=200){
  const response=await bridge.command({...action,revision:state.revision});
  assert.equal(response.status,expected,JSON.stringify(response.body).slice(0,700));
  if(expected===200)state=response.body;
  return response;
 }
 await command({type:'takeover',target:String(ally.id)});
 await command({type:'confirm_down',generation:state.generation,event_id:state.down_events[0].id});
 for(let i=0;i<4 && state.capabilities.continue_pending;i++)await command({type:'continue_pending'});
 assert.equal(state.capabilities.move,true);
 const previousTurn=state.turn, move={type:'move',dx:leader.x-ally.x,dy:leader.y-ally.y};
 if(process.argv.includes('--expect-old')){
  const outcome=await bridge.command({...move,revision:state.revision});
  assert.ok(outcome.status!==200 || outcome.body.party[0].x!==ally.x || outcome.body.party[0].y!==ally.y);
  console.log(JSON.stringify({oldSwapFailure:true,status:outcome.status,error:outcome.body.error}));
 }else{
  await command(move);
  assert.equal(state.control_actor_id,ally.id);
  assert.deepEqual([state.controlled_actor.x,state.controlled_actor.y],[leader.x,leader.y]);
  assert.deepEqual([state.party[0].x,state.party[0].y],[ally.x,ally.y]);
  assert.ok(state.party[0].down);
  assert.equal(state.party[0].hp,0);
  assert.ok(state.turn>previousTurn);
  console.log(JSON.stringify({fromTurn:previousTurn,toTurn:state.turn,swapped:true,leaderStillDown:true}));
 }
}finally{kernel.dispose();}
