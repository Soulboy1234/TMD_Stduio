"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
class Element {
  constructor(id=""){this.id=id;this.value="";this.options=[];this.dataset={};this.listeners={};this.textContent="";}
  set innerHTML(markup){
    this.markup=markup;
    this.options=Array.from(markup.matchAll(/<option value="([^"]*)"/g),m=>({value:m[1]}));
    if(this.options.length)this.value=this.options[0].value;
  }
  addEventListener(type,listener){(this.listeners[type]??=[]).push(listener);}
  async fire(type){for(const listener of this.listeners[type]||[])await listener({target:this});}
  querySelectorAll(){return this.checkedInputs||[];}
  replaceChildren(){this.markup="";this.options=[];this.value="";this.textContent="";}
  insertAdjacentHTML(){}
}
const elements=new Map();
const el=id=>{if(!elements.has(id))elements.set(id,new Element(id));return elements.get(id);};
const pickers=Array.from({length:3},()=>new Element());
const views=["3d","ground","analysis","compare","data"].map(key=>el(`orbit-view-${key}`));
const tabs=views.map(view=>({dataset:{orbitView:view.id.replace("orbit-view-","")}}));
let runs=Array.from({length:501},(_,i)=>({run_id:`run-${i}`,name:`Synthetic ${i}`}));
let calls=[],pending=new Map(),displayed=[],jobNumber=0,submissions=[];
function trajectory(id){return {columns:{elapsed_s:[0,60],time_utc:["2025-01-01T00:00:00Z","2025-01-01T00:01:00Z"],altitude_m:[400000,399999]},manifest:{name:id,diagnostics:{},warnings:[]}};}
const api=async(url,payload)=>{
  calls.push(url);
  if(url.startsWith("/api/orbit/history")){
    const offset=Number(new URL(url,"http://localhost").searchParams.get("offset"));
    return {runs:runs.slice(offset,offset+500),next_name:"Run502"};
  }
  if(url.startsWith("/api/orbit/trajectory")){
    const id=new URL(url,"http://localhost").searchParams.get("run_id");
    if(pending.has(id))return pending.get(id).promise;
    return trajectory(id);
  }
  if(url==="/api/orbit/options")return {models:[],next_name:"Run502"};
  if(url==="/api/orbit/averages"){
    const job={id:`averages-${++jobNumber}`,kind:"orbit_averages",status:"running"};
    submissions.push({job,payload});return job;
  }
  if(url==="/api/orbit/compare")return {kind:"orbit_compare",status:"running"};
  throw new Error(`Unexpected API ${url}`);
};
const errors=[];
const context={
  window:{addEventListener(){},OrbitPlots:{quantities:[],createCharts:(_,c)=>{displayed.push(c);return {update(){}};}} ,OrbitComparison:{render:(_,result)=>{displayed.push(result);}}},
  document:{getElementById:el,querySelectorAll:selector=>selector==="[data-orbit-run]"?pickers:selector==="[data-orbit-view]"?tabs:selector===".orbit-view"?views:[]},
  clearInterval,api,escapeHtml:String,toast:message=>errors.push(message),structuredClone,trackJob(job){context.S.job=job;},S:{},
};
vm.runInNewContext(fs.readFileSync(path.resolve(__dirname,"../../src/thermodensity/web/static/orbit.js"),"utf8"),context);
(async()=>{
  const ui=context.window.OrbitUI;
  await ui.show("orbit");
  assert.ok(calls.includes("/api/orbit/history?limit=500&offset=500"));
  assert.ok(pickers.every(p=>p.options.length===502),"all pages can select records beyond the first history page");
  assert.equal(el("orbit-compare-b").value,"run-1","comparison defaults to distinct runs");
  tabs[2].onclick();
  pickers[2].value="run-500";await pickers[2].onchange();
  assert.ok(pickers.every(p=>p.value==="run-500"));
  assert.ok(el("orbit-run-info").textContent.includes("run-500"));
  // A slower old response cannot replace the latest requested record.
  let resolveOld;
  pending.set("run-0",{promise:new Promise(resolve=>resolveOld=resolve)});
  pickers[0].value="run-0";const old=pickers[0].onchange();
  pickers[1].value="run-1";await pickers[1].onchange();
  resolveOld(trajectory("run-0"));await old;
  assert.ok(pickers.every(p=>p.value==="run-1"));
  assert.ok(el("orbit-run-info").textContent.includes("run-1"));
  // Never render a completed comparison under a newer input selection.
  await el("orbit-compare").onclick();
  await el("orbit-compare-a").fire("change");
  const marker={kind:"old-comparison"};
  await ui.afterJob({kind:"orbit_compare",status:"completed",result:marker});
  assert.ok(!displayed.includes(marker));
  await el("orbit-compare").onclick();
  await ui.afterJob({kind:"orbit_compare",status:"failed",error:"No exact common UTC"});
  assert.equal(el("orbit-comparison").textContent,"No exact common UTC");
  // Busy jobs queue automatic mean loading; switching records must not lose the new request.
  context.window.OrbitPlots.quantities=[{key:"mean_altitude_m",average:true}];
  el("orbit-quantities").checkedInputs=[{value:"mean_altitude_m"}];
  context.S.job={id:"busy",status:"running"};
  pickers[0].value="run-0";await pickers[0].onchange();
  assert.equal(submissions.length,0);
  assert.ok(el("orbit-averages-status").textContent.includes("自动"));
  context.S.job={status:"completed"};await ui.resumeAnalysis();
  assert.equal(submissions.length,1);
  assert.equal(submissions[0].payload.recompute,false);
  pickers[1].value="run-1";await pickers[1].onchange();
  const means=id=>({run_id:id,complete_count:2,rows:[],warnings:[],method:"synthetic means"});
  const oldMeans={...submissions[0].job,status:"completed",result:means("run-0")};
  context.S.job=oldMeans;await ui.afterJob(oldMeans);await ui.resumeAnalysis();
  assert.equal(submissions.length,2,"old completion resumes analysis for the newly selected record");
  assert.equal(submissions[1].payload.run_id,"run-1");
  // Repeated stale notifications cannot clear the newer pending job or its status.
  const status=el("orbit-averages-status").textContent;
  await ui.afterJob({...oldMeans,status:"failed",error:"old failure"});
  assert.equal(el("orbit-averages-status").textContent,status);
  const current={...submissions[1].job,status:"completed",result:means("run-1")};
  context.S.job=current;await ui.afterJob(current);
  assert.ok(el("orbit-averages-status").textContent.includes("完整圈 2"));
  await el("orbit-averages-load").onclick();
  assert.equal(submissions.at(-1).payload.recompute,true);
  const stale=submissions.at(-1).job;
  ui.workspace({data_root:"isolated-workspace"});
  await ui.afterJob({...stale,status:"completed",result:means("run-1")});
  assert.equal(el("orbit-averages-status").textContent,"");
  context.S.job=null;
  el("orbit-quantities").checkedInputs=[];
  await ui.show("orbit");
  tabs[2].onclick();pickers[0].value="run-1";await pickers[0].onchange();
  runs=[];await ui.resultsChanged(["run-1"]);
  assert.ok(pickers.every(p=>p.disabled&&p.value===""));
  assert.ok(el("orbit-run-info").textContent.includes("回收站"));
  ui.workspace({data_root:"another-isolated-root"});
  assert.ok(pickers.every(p=>p.disabled&&p.options.length===0));
  assert.ok(errors.includes("No exact common UTC"));
  console.log("6 check groups passed: queued/cached/recomputed averages and stale task/workspace protection; paginated record selectors; synchronized page selection; latest-request wins; stale/failed comparisons; deletion/workspace lifecycle");
})().catch(error=>{console.error(error);process.exitCode=1;});
