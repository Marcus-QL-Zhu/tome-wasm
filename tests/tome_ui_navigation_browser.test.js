"use strict";
const {test}=require("node:test"), assert=require("node:assert/strict"), fs=require("node:fs"), {chromium}=require("playwright");
test("map clicks separate movement, visible enemy, grid aiming and unknown cells",async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.TOME_TEST_BROWSER});
 try {
  const page=await browser.newPage({viewport:{width:1280,height:800}}), calls=[];
  const state={revision:1,control_epoch:1,online:true,status:"active",capabilities:{navigate_start:true,navigate_step:false,move:true,talent:true,pause:true},navigation:{status:"idle"},map:["@.e ","...."],explored_map:["@.e ","...."],visible_map:["1110","1111"],party:[{id:1,x:0,y:0}],control_actor_id:1,enemies:[{id:2,x:2,y:0}],talents:[{id:"grid",target:"grid",available:true}],events:[]};
  await page.route("**/*",route=>{const url=route.request().url();
   if(url.endsWith("/api/state"))return route.fulfill({json:state});
   if(url.endsWith("/api/command")){const body=route.request().postDataJSON();calls.push(body);return route.fulfill({json:{...state,revision:2,navigation:{status:"stopped",x:body.x,y:body.y,stop_reason:"arrived"}}});}
   if(url.endsWith("/app.js"))return route.fulfill({contentType:"text/javascript",body:fs.readFileSync("tome_mvp/web/app.js")});
   if(url.endsWith("/style.css"))return route.fulfill({contentType:"text/css",body:fs.readFileSync("tome_mvp/web/style.css")});
   if(url.includes("/assets/"))return route.fulfill({status:404});
   return route.fulfill({contentType:"text/html",body:fs.readFileSync("tome_mvp/web/index.html")});
  });
  await page.goto("http://tome.test/"); await page.waitForFunction(()=>state!==null && camera!==null);
  async function click(x,y){await page.evaluate(([x,y])=>{const c=document.getElementById("battle_map"),r=c.getBoundingClientRect();c.dispatchEvent(new MouseEvent("click",{clientX:r.left+(x-camera.left+.5)*camera.size,clientY:r.top+(y-camera.top+.5)*camera.size,bubbles:true}));},[x,y]);}
  await click(1,0);await page.waitForFunction(()=>state?.revision===2);assert.equal(calls[0].type,"move");assert.deepEqual([calls[0].dx,calls[0].dy],[1,0]);
  await click(2,0);assert.equal(await page.evaluate(()=>selectedEnemy),2);assert.equal(calls.length,1);
  await click(3,0);assert.equal(calls.length,1);
  const grid=page.getByRole("button",{name:"grid",exact:true});
  await grid.click();assert.equal(calls.length,1);
  await page.getByRole("button",{name:"点此取消释放"}).click();
  await grid.click();await click(1,1);
  await page.waitForFunction(()=>targeting===null);
  assert.deepEqual(calls[1],{type:"talent",talent:"grid",x:1,y:1,revision:2});
  await page.evaluate(()=>{
   display({...state,capabilities:{input_response:true},input_request:{
    id:7,kind:"choice",options:[{id:1,label:"First"},{id:2,label:"Second"}],
   }});
  });
  await page.keyboard.press("ArrowDown");await page.keyboard.press("ArrowDown");
  assert.equal(await page.locator(":focus").textContent(),"Second");
  assert.equal(calls.length,2);
  await page.keyboard.press("Enter");
  await page.waitForFunction(()=>document.getElementById("native_input").hidden);
  assert.deepEqual(calls[2],{type:"input_response",input_id:7,choice:2,revision:2});
  await page.evaluate(()=>display({...state,party:[{id:1,x:1,y:0}]}));
  const bump=page.waitForResponse(response=>response.url().endsWith("/api/command"));
  await click(2,0);
  await bump;
  assert.deepEqual(calls[3],{type:"move",dx:1,dy:0,revision:2});
  await page.waitForFunction(()=>state.revision===2);
  const takeover=page.waitForResponse(response=>response.url().endsWith("/api/command"));
  await page.evaluate(()=>display({...state,generation:1,leader_id:1,control_actor_id:1,
   capabilities:{takeover:true,confirm_down:true},down_events:[{id:7,actor_id:1}],
   party:[{id:1,x:0,y:0,hp:0,down:true},{id:3,x:3,y:0,hp:20},{id:2,x:1,y:0,hp:20}],
  }));
  await takeover;
  assert.deepEqual(calls[4],{type:"takeover",target:"2",revision:2});
  await page.evaluate(()=>{
   display({...state,generation:1,control_actor_id:2,capabilities:{confirm_down:true},
    advance_status:"input",down_events:[{id:7,actor_id:1}]});
   display({...state,capabilities:{continue_pending:true},advance_status:"pending",down_events:[]});
  });
  const settlement=page.waitForResponse(response=>response.url().endsWith("/api/command"));
  await page.locator("#down_panel").getByRole("button",{name:"继续结算"}).click();
  await settlement;
  assert.deepEqual(calls[5],{type:"continue_pending",revision:2});
  await page.locator("#down_panel").waitFor({state:"hidden"});
  await page.evaluate(()=>display({...state,leader_id:1,control_actor_id:2,
   capabilities:{rescue_start:true,return_control:true},down_events:[],
   party:[{id:1,x:0,y:0,hp:0,down:true},{id:2,x:1,y:0,hp:20}],
  }));
  const rescue=page.waitForResponse(response=>response.url().endsWith("/api/command"));
  await page.getByRole("button",{name:"救援队友"}).click();
  await rescue;
  assert.deepEqual(calls[6],{type:"rescue_start",target:"1",revision:2});
  await page.evaluate(()=>display({...state,capabilities:{move:true},
   explored_map:["@#e ","...."],party:[{id:1,x:0,y:0,hp:20},{id:3,x:1,y:0,hp:0,down:true}],
  }));
  const doorSwap=page.waitForResponse(response=>response.url().endsWith("/api/command"));
  await click(1,0);
  await doorSwap;
  assert.deepEqual(calls[7],{type:"move",dx:1,dy:0,revision:2});
  await page.evaluate(()=>display({...state,leader_id:3,capabilities:{rescue_start:true},
   party:[{id:1,x:0,y:0,hp:20},{id:3,x:1,y:0,hp:0,down:true}],
   rescue_targets:[{id:3,ready:false,reason:"stunned"}],
  }));
  await page.getByRole("button",{name:"救援队友"}).click();
  await page.locator("#rescue_feedback").getByText("当前角色受到震慑，解除后才能救援。").waitFor();
  assert.equal(calls.length,8);
  await page.evaluate(()=>display({...state,capabilities:{wait:true},party:[{id:1,x:0,y:0,hp:20}]}));
  const wait=page.waitForResponse(response=>response.url().endsWith("/api/command"));
  await click(0,0);
  await wait;
  assert.deepEqual(calls[8],{type:"wait",revision:2});
  await page.evaluate(()=>display({...state,capabilities:{wait:true,input_response:true},input_request:{
   id:9,kind:"target",confirm_self:true,
  }}));
  await click(0,0);
  await page.locator("#target_self_confirmation").waitFor({state:"visible"});
  assert.equal(calls.length,9);
 } finally {await browser.close();}
});

test("battle log pages older messages without issuing battle commands",async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.TOME_TEST_BROWSER});
 try {
  const page=await browser.newPage(), total=537, requests=[];
  await page.addInitScript(()=>{
   window.tomeTransport={request:async(url,options)=>fetch(url,{method:"POST",...options})};
  });
  const state={revision:1,generation:1,online:true,status:"active",battle_log:true,capabilities:{},map:["@"],party:[{id:1,x:0,y:0}],control_actor_id:1,enemies:[],events:["Recent"]};
  await page.route("**/*",route=>{
   const pathname=new URL(route.request().url()).pathname;
   if(pathname==="/api/state")return route.fulfill({json:state});
   if(pathname==="/api/battle_log"){
    const {before=total+1}=route.request().postDataJSON();
    requests.push(before);
    const last=before-1,first=Math.max(1,last-99);
    return route.fulfill({json:{generation:1,first,last,total,events:Array.from({length:last-first+1},(_,i)=>"Message "+(first+i))}});
   }
   if(pathname==="/api/command")throw Error("Reading logs must not send a battle command");
   if(pathname==="/app.js")return route.fulfill({contentType:"text/javascript",body:fs.readFileSync("tome_mvp/web/app.js")});
   if(pathname==="/style.css")return route.fulfill({contentType:"text/css",body:fs.readFileSync("tome_mvp/web/style.css")});
   if(pathname.startsWith("/assets/"))return route.fulfill({status:404});
   return route.fulfill({contentType:"text/html",body:fs.readFileSync("tome_mvp/web/index.html")});
  });
  await page.goto("http://tome.test/");
  await page.getByRole("button",{name:"查看整局"}).click();
  await page.getByText("438–537 / 537 条").waitFor();
  for(const first of [338,238,138,38,1]){
   await page.getByRole("button",{name:"更早"}).click();
   await page.locator("#battle_log_entries li").first().getByText("Message "+first,{exact:true}).waitFor();
  }
  assert.equal(await page.getByRole("button",{name:"更早"}).isDisabled(),true);
  await page.getByRole("button",{name:"更新一页"}).click();
  await page.getByText("38–137 / 537 条").waitFor();
  await page.getByRole("button",{name:"最新",exact:true}).click();
  await page.getByText("438–537 / 537 条").waitFor();
  await page.keyboard.press("Escape");
  await page.locator("#battle_log_dialog").waitFor({state:"hidden"});
  assert.deepEqual(requests,[538,438,338,238,138,38,138,538]);
 } finally {await browser.close();}
});
