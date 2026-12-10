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
  querySelectorAll(){return [];}
  replaceChildren(){this.markup="";this.options=[];this.value="";this.textContent="";}
  insertAdjacentHTML(){}
}
const elements=new Map();
const el=id=>{if(!elements.has(id))elements.set(id,new Element(id));return elements.get(id);};
const pickers=Array.from({length:3},()=>new Element());
const views=["3d","ground","analysis","compare","data"].map(key=>el(`orbit-view-${key}`));
const tabs=views.map(view=>({dataset:{orbitView:view.id.replace("orbit-view-","")}}));
let runs=Array.from({length:501},(_,i)=>({run_id:`run-${i}`,name:`Synthetic ${i}`}));
let calls=[],pending=new Map(),displayed=[];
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
  if(url==="/api/orbit/compare")return {kind:"orbit_compare",status:"running"};
  throw new Error(`Unexpected API ${url}`);
};
const errors=[];
const context={
  window:{addEventListener(){},OrbitPlots:{quantities:[],createCharts:(_,c)=>{displayed.push(c);return {update(){}};}} ,OrbitComparison:{render:(_,result)=>{displayed.push(result);}}},
  document:{getElementById:el,querySelectorAll:selector=>selector==="[data-orbit-run]"?pickers:selector==="[data-orbit-view]"?tabs:selector===".orbit-view"?views:[]},
  clearInterval,api,escapeHtml:String,toast:message=>errors.push(message),structuredClone,trackJob(){},S:{},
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
  runs=[];await ui.resultsChanged(["run-1"]);
  assert.ok(pickers.every(p=>p.disabled&&p.value===""));
  assert.ok(el("orbit-run-info").textContent.includes("回收站"));
  ui.workspace({data_root:"another-isolated-root"});
  assert.ok(pickers.every(p=>p.disabled&&p.options.length===0));
  assert.ok(errors.includes("No exact common UTC"));
  console.log("5 checks passed: paginated record selectors; synchronized page selection; latest-request wins; stale/failed comparisons; deletion/workspace lifecycle");
})().catch(error=>{console.error(error);process.exitCode=1;});
