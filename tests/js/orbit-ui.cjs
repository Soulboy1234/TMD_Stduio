"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
let focused = null;
class Element {
  constructor(id=""){this.id=id;this.value="";this.options=[];this.dataset={};this.listeners={};this.textContent="";this.files=[];}
  get innerHTML(){return this.markup || "";}
  set innerHTML(markup){
    if(this.id==="orbit-model-options"){
      for(const [,id,attrs,body] of markup.matchAll(/<select id="([^"]+)"([^>]*)>(.*?)<\/select>/gs)){
        const node=el(id);
        node.listeners={};node.innerHTML=body;
        node.value=body.match(/value="([^"]+)" selected/)?.[1] || node.value;
        node.dataset.orbitModelOption=attrs.match(/data-orbit-model-option="([^"]+)"/)?.[1];
        node.dataset.driverInterpolation=attrs.match(/data-driver-interpolation="([^"]+)"/)?.[1];
      }
    }
    this.markup=markup;
    this.options=Array.from(markup.matchAll(/<option value="([^"]*)"/g),m=>({value:m[1]}));
    if(this.options.length)this.value=this.options[0].value;
  }
  setAttribute(key,value){this[key]=value;}
  removeAttribute(key){delete this[key];}
  addEventListener(type,listener){(this.listeners[type]??=[]).push(listener);}
  focus(){focused=this;}
  async fire(type,options={}){
    const event={target:this,defaultPrevented:false,preventDefault(){this.defaultPrevented=true;},...options};
    for(const listener of this.listeners[type]||[])await listener(event);
    return event;
  }
  querySelectorAll(){return this.checkedInputs||[];}
  replaceChildren(...nodes){this.markup="";this.options=[];this.value="";this.textContent=nodes.map(n=>n.textContent).join(" ");}
  click(){}
  insertAdjacentHTML(){}
}
const elements=new Map();
const el=id=>{if(!elements.has(id))elements.set(id,new Element(id));return elements.get(id);};
el("orbit-compare-mode").value="evolution";
el("orbit-reference-count").value="two";
const modes=["evolution","reference"].map(mode=>Object.assign(new Element(),{dataset:{orbitCompareMode:mode}}));
const pickers=Array.from({length:3},()=>new Element());
const views=["3d","ground","analysis","compare","data"].map(key=>el(`orbit-view-${key}`));
const tabs=views.map(view=>Object.assign(new Element(),{dataset:{orbitView:view.id.replace("orbit-view-","")}}));
function assertSelected(index) {
  assert.equal(new Set(tabs.map(tab=>tab.id)).size,tabs.length);
  tabs.forEach((tab,i)=>{
    assert.ok(tab.id);
    assert.equal(tab.role,"tab");
    assert.equal(tab.tabIndex,i===index?0:-1);
    assert.equal(tab["aria-selected"],String(i===index));
    assert.equal(tab["aria-controls"],views[i].id);
    assert.equal(views[i].role,"tabpanel");
    assert.equal(views[i]["aria-labelledby"],tab.id);
    assert.equal(views[i].hidden,i!==index);
  });
}
let runs=Array.from({length:501},(_,i)=>({run_id:`run-${i}`,name:`Synthetic ${i}`}));
for (const i of [2,3]) {
  Object.assign(runs[i], {name:"同名合成记录", status:"completed", model_name:"恒定密度",
    epoch:`2025-01-01T0${i}:00:00Z`, actual_end:"2025-01-01T04:00:00Z"});
}
let downloads=[],comparisonError=null;
const environmentImports=[],modelInputs=[];
let calls=[],pending=new Map(),displayed=[],jobNumber=0,submissions=[],comparisons=[],auxiliaries=[],cancelled=[];
function trajectory(id){return {columns:{elapsed_s:[0,60],time_utc:["2025-01-01T00:00:00Z","2025-01-01T00:01:00Z"],altitude_m:[400000,399999]},manifest:{name:id,diagnostics:{},warnings:[]}};}
const api=async(url,payload)=>{
  calls.push(url);
  if(url.startsWith("/api/orbit/history")){
    const offset=Number(new URL(url,"http://localhost").searchParams.get("offset"));
    return {runs:runs.slice(offset,offset+500),next_name:"Run502"};
  }
  if(url.startsWith("/api/orbit/trajectory")){
    const params=new URL(url,"http://localhost").searchParams,id=params.get("run_id");
    if(pending.has(id))return pending.get(id).promise;
    if(id==="run-500"){
      const page=trajectory(id);
      page.total=3;
      if(!params.has("offset")){
        page.columns.density_std_kg_m3=[1e-13,2e-13];
        page.next_offset=2;
      }else{
        assert.equal(params.get("offset"),"2");
        if(pending.has("next-page"))return pending.get("next-page").promise;
        page.columns={elapsed_s:[120],time_utc:["2025-01-01T00:02:00Z"],altitude_m:[399998],density_std_kg_m3:[3e-13]};
        page.next_offset=null;
      }
      return page;
    }
    return trajectory(id);
  }
  if(url==="/api/orbit/options")return {models:[
    {id:"tmd_resnet",name:"ResNet",enabled:true,altitude_range_km:[300,460],supported_driver_modes:["manual","database"],orbit_model_options:{mc_samples:"30",mc_seed:"0",current_gap:"linear"},model_options:{mc_samples:["10","30","60"],mc_seed:["0","42"],current_gap:["linear","error"]}},
    {id:"jb2008",name:"JB2008",enabled:true,supported_driver_modes:["manual","database","automatic"]},
  ],next_name:"Run502"};

  if(url==="/api/orbit/averages"){
    const job={id:`averages-${++jobNumber}`,kind:"orbit_averages",status:"running"};
    submissions.push({job,payload});return job;
  }
  if(url==="/api/orbit/compare"){
    if(comparisonError)throw new Error(comparisonError);
    const job={id:`compare-${++jobNumber}`,kind:"orbit_compare",status:"running"};
    comparisons.push({job,payload});return job;
  }
  if(url==="/api/job/cancel"){cancelled.push(payload.id);return {};}
  if(url==="/api/orbit/normalize")return structuredClone(payload);
  if(url.startsWith("/api/orbit/request"))return {name:"Synthetic source",forces:{drag:true}};
  if(url==="/api/orbit/run"){
    const job={id:`aux-${++jobNumber}`,kind:"orbit_run",status:"running"};
    auxiliaries.push({job,payload});return job;
  }
  throw new Error(`Unexpected API ${url}`);
};
const errors=[];
let chartsDisposed=0;
let now=0;
const timers=new Set();
function advance(ms){
  const end=now+ms;
  while(timers.size){
    assert.equal(timers.size,1,"only one playback timer");
    const [timer]=timers;
    if(timer.next>end)break;
    now=timer.next;
    timer.next+=timer.interval;
    timer.callback();
  }
  now=end;
}
const context={
  window:{ManualDrivers:{create(){return {
    update(models){if(models.length)environmentImports.push(models[0]);},
    previous(){},reset(){},hasFile(){return false;},
  };}},addEventListener(){},OrbitPlots:{quantities:[],createCharts:(_,c)=>{displayed.push(c);return {update(){},snapshot(){return {};},dispose(){chartsDisposed++;}};}} ,OrbitComparison:{render:(_,result,options)=>{displayed.push({result,options});return {snapshot:()=>({index:1})};}}},
  document:{createElement:()=>new Element(),getElementById:el,querySelectorAll:selector=>selector==="[data-orbit-model-option]"?modelInputs:selector==="[data-orbit-compare-mode]"?modes:selector==="[data-orbit-run]"?pickers:selector==="[data-orbit-view]"?tabs:selector===".orbit-view"?views:[]},
  Blob:class{constructor(parts){this.parts=parts;}},URL:{createObjectURL(blob){downloads.push(JSON.parse(blob.parts[0]));return "blob:fixture";},revokeObjectURL(){}},setTimeout:fn=>fn(),
  performance:{now:()=>now},
  setInterval(callback,interval){const timer={callback,interval,next:now+interval};timers.add(timer);return timer;},
  clearInterval:timer=>timers.delete(timer),
  btoa:text=>Buffer.from(text,"binary").toString("base64"),api,escapeHtml:String,toast:message=>errors.push(message),structuredClone,trackJob(job){context.S.job=job;},S:{},
};
context.S.bootstrap={modes:{automatic:"Automatic",database:"Database",manual:"手动驱动文件"},models:[{
  id:"jb2008",default_mode:"automatic",modes:["automatic","database","manual"],options:{},option_help:{},
},{
  options:{mc_samples:["10","30","60"],mc_seed:["0","42"],current_gap:["linear","error"]},
  modes:["database","manual"],default_mode:"database",
  id:"tmd_resnet", default_database_interpolation:"linear", driver_interpolations:["step","minute_linear","linear"],
  option_help:{
    driver_interpolation:{modes:["database"],values:{step:"保持",minute_linear:"仅分钟",linear:"全部"}},
    mc_samples:{default:"30"},mc_seed:{default:"0"},current_gap:{modes:["database"],default:"linear"},
  },
}]};
const loadScript=file=>vm.runInNewContext(fs.readFileSync(path.resolve(__dirname,"../../src/thermodensity/web/static",file),"utf8"),context);
const createCharts=context.window.OrbitPlots.createCharts;
loadScript("orbit-plots.js");
context.window.OrbitPlots.createCharts=createCharts;
loadScript("orbit-results.js");
loadScript("model-options.js");
loadScript("orbit.js");
(async()=>{
  const ui=context.window.OrbitUI;
  async function finish(job,status="completed",result={},error=""){
    const final={...job,status,result,error};context.S.job=final;ui.jobProgress(final);await ui.afterJob(final);
  }
  const defaults={time:"2028-02-29T00:00:00Z",series_end:"2028-02-29T23:00:00Z"};
  ui.workspace({data_root:"initial",defaults});
  await ui.show("orbit");
  assertSelected(0);
  assert.equal(el("orbit-empty").hidden,false);
  assert.equal(el("orbit-player").hidden,true);
  const disclosures=["run","sample","diagnostics"].map(id=>el(`orbit-${id}-details`));
  assert.ok(disclosures.every(panel=>panel.hidden));
  assert.equal(el("orbit-export").disabled,true);
  const beforeNavigation=calls.length;
  let index=0;
  for(const [key,target] of [["ArrowLeft",4],["ArrowRight",0],["End",4],["Home",0],["ArrowRight",1]]) {
    assert.equal((await tabs[index].fire("keydown",{key})).defaultPrevented,true);
    assertSelected(target);
    assert.equal(focused,tabs[target]);
    assert.equal(el("orbit-empty").hidden,target===4);
    index=target;
  }
  assert.equal((await tabs[index].fire("keydown",{key:"Tab"})).defaultPrevented,false);
  assert.equal((await tabs[index].fire("keydown",{key:"ArrowLeft",altKey:true})).defaultPrevented,false);
  assertSelected(index);
  assert.equal(calls.length,beforeNavigation,"empty view switches do not fetch runs or create jobs");
  assert.equal(el("orbit-epoch").value,defaults.time);
  assert.equal(el("orbit-end").value,defaults.series_end);
  assert.equal(el("orbit-valid-start").value,defaults.time);
  assert.equal(el("orbit-valid-end").value,defaults.series_end);
  assert.equal(el("orbit-issued").value,"");
  const originalDensity=el("orbit-density").value;
  for(const [key,label] of [["density","恒密度"],["stop","停止椭球高"],["step","输出间隔"]]){
    const field=el("orbit-"+key),original=field.value;
    field.value="";
    const before=calls.length;
    await el("orbit-validate").onclick();
    assert.equal(calls.length,before,"blank inputs must not reach the service");
    assert.ok(el("orbit-error").textContent.includes(label));
    field.value=original;
  }
  el("orbit-density").value="0";
  await el("orbit-form").fire("change");
  assert.equal(JSON.parse(el("orbit-config").value).environment.density_kg_m3,0);
  el("orbit-density").value=originalDensity;
  for(const name of ["sync","q-provisional","q-unknown","q-interpolated","q-predicted"])el("orbit-"+name).checked=true;
  el("orbit-density-mode").value="model";
  await el("orbit-density-mode").fire("change");
  assert.equal(el("orbit-stop").value,300);
  assert.equal(el("orbit-driver-input").value,"database");
  assert.deepEqual(el("orbit-driver-input").options.map(o=>o.value),["database","manual"]);
  assert.match(el("orbit-model-options").markup,/value="30" selected/);
  const draft=()=>JSON.parse(el("orbit-config").value);
  assert.equal(draft().environment.scenario,"historical");
  const sampling=el("orbit-tmd-driver-interpolation");
  assert.equal(el("orbit-tmd-driver-interpolation-field").hidden,false);
  assert.equal(sampling.value,"linear");
  assert.equal(draft().environment.tmd_driver_interpolation,"linear");
  assert.equal(draft().output_step_s,60);
  const frozen=draft();
  frozen.environment.tmd_driver_interpolation="minute_linear";
  Object.assign(frozen.environment,{snapshot:[{name:"synthetic"}],snapshot_provider:"fixture"});
  el("orbit-config").value=JSON.stringify(frozen);
  await el("orbit-apply-json").onclick();
  el("orbit-step").value="1";
  await el("orbit-form").fire("change");
  assert.equal(draft().output_step_s,1);
  assert.equal(sampling.value,"minute_linear");
  assert.deepEqual(draft().environment.snapshot,frozen.environment.snapshot);
  sampling.value="step";
  await el("orbit-form").fire("change",{target:sampling});
  assert.equal(draft().environment.tmd_driver_interpolation,"step");
  assert.equal(new Map(draft().environment.model_options).get("current_gap"),"linear");
  assert.ok(!draft().environment.snapshot&&!draft().environment.snapshot_provider);
  assert.doesNotMatch(el("orbit-scenario-status").textContent,/已有冻结/);
  el("orbit-step").value="60";
  await el("orbit-form").fire("change");
  // A legacy input must keep its declared issue time until explicitly converted.
  const legacy=draft(),issued="2028-02-28T18:00:00Z";
  delete legacy.environment.tmd_driver_interpolation;
  legacy.environment.model_options=legacy.environment.model_options.filter(([key])=>key!=="current_gap");
  modelInputs.push(el("orbit-current_gap"));
  Object.assign(legacy.environment,{scenario:"forecast",issued_at:issued,valid_start:issued,
    snapshot:[{name:"synthetic"}],snapshot_provider:"fixture"});
  el("orbit-config").value=JSON.stringify(legacy);
  await el("orbit-apply-json").onclick();
  await el("orbit-form").fire("change");
  assert.equal(sampling.value,"step","a legacy frozen run keeps the previous sampling rule");
  assert.equal(draft().environment.scenario,"forecast");
  assert.equal(draft().environment.issued_at,issued);
  assert.equal(draft().environment.valid_start,issued);
  assert.match(el("orbit-scenario-status").textContent,/签发.*可得/);
  assert.equal(el("orbit-use-historical").hidden,false);
  await el("orbit-use-historical").onclick();
  assert.equal(el("orbit-use-historical").hidden,true);
  assert.equal(draft().environment.scenario,"historical");
  assert.equal(draft().environment.issued_at,null);
  assert.equal(draft().environment.valid_start,defaults.time);
  assert.deepEqual(draft().environment.snapshot,legacy.environment.snapshot);
  sampling.value="linear";
  await el("orbit-form").fire("change",{target:sampling});
  assert.equal(draft().environment.tmd_driver_interpolation,"linear");
  assert.ok(!draft().environment.snapshot&&!draft().environment.snapshot_provider);
  const allLinear=draft();
  Object.assign(allLinear.environment,{snapshot:[{name:"synthetic"}],snapshot_provider:"fixture"});
  el("orbit-config").value=JSON.stringify(allLinear);
  await el("orbit-apply-json").onclick();
  assert.equal(sampling.value,"linear");
  modelInputs[0].value="error";
  await el("orbit-form").fire("change",{target:modelInputs[0]});
  assert.equal(draft().environment.tmd_driver_interpolation,"linear","strict gaps allow time interpolation");
  assert.ok(!draft().environment.snapshot&&!draft().environment.snapshot_provider);
  for(const mode of ["step","minute_linear","linear"]){
    sampling.value=mode;
    await el("orbit-form").fire("change",{target:sampling});
    assert.equal(draft().environment.tmd_driver_interpolation,mode);
    assert.equal(new Map(draft().environment.model_options).get("current_gap"),"error");
  }
  modelInputs.length=0;
  el("orbit-driver-input").value="manual";
  await el("orbit-driver-input").fire("change");
  assert.equal(el("orbit-tmd-driver-interpolation-field").hidden,true);
  assert.equal(draft().environment.tmd_driver_interpolation,undefined);
  assert.equal(environmentImports.at(-1).model,"tmd_resnet");
  assert.equal(environmentImports.at(-1).interpolation,undefined);
  assert.equal(environmentImports.at(-1).options.current_gap,undefined);
  assert.equal(draft().environment.synchronize,true);
  assert.ok(Object.values(draft().environment.quality).every(Boolean));
  el("orbit-scenario").value="forecast";
  await el("orbit-scenario").fire("change");
  el("orbit-issued").value=issued;
  await el("orbit-form").fire("change");
  assert.equal(draft().environment.scenario,"forecast");
  assert.equal(draft().environment.issued_at,issued);
  assert.equal(el("orbit-use-historical").hidden,true);
  assert.match(el("orbit-scenario-status").textContent,/用户声明/);
  el("orbit-model").value="jb2008";
  await el("orbit-model").fire("change");
  assert.equal(el("orbit-tmd-driver-interpolation-field").hidden,true);
  assert.equal(el("orbit-driver-input").value,"automatic");
  assert.equal(draft().environment.driver_mode,"automatic");
  assert.equal(draft().environment.tmd_driver_interpolation,undefined);
  el("orbit-density-mode").value="constant";
  await el("orbit-density-mode").fire("change");
  assert.ok(calls.includes("/api/orbit/history?limit=500&offset=500"));
  assert.ok(pickers.every(p=>p.options.length===502),"all pages can select records beyond the first history page");
  assert.match(pickers[0].markup,/同名合成记录[^<]*02:00:00[^<]*run-2</);
  assert.match(pickers[0].markup,/同名合成记录[^<]*03:00:00[^<]*run-3</);
  assert.equal(el("orbit-compare-b").value,"run-1","comparison defaults to distinct runs");
  tabs[2].onclick();
  assertSelected(2);
  pickers[2].value="run-500";await pickers[2].onchange();
  assert.equal(el("orbit-empty").hidden,true);
  assert.equal(el("orbit-player").hidden,false);
  assert.equal(el("orbit-export").disabled,false);
  assert.ok(pickers.every(p=>p.value==="run-500"));
  assert.ok(el("orbit-run-info").textContent.includes("run-500"));
  assert.ok(calls.some(url=>url.includes("run_id=run-500&budget=auto")));
  assert.deepEqual(displayed.at(-1).elapsed_s,[0,60,120]);
  assert.equal(el("orbit-cursor").max,2);
  const play=el("orbit-play"),speed=el("orbit-speed"),cursor=el("orbit-cursor");
  speed.value="samples";
  play.onclick();advance(200);
  assert.equal(Number(cursor.value),1,"60-second output should move within 200 ms by default");
  assert.match(el("orbit-sample-time").textContent,/00:01:00/);
  play.onclick();advance(1000);
  assert.equal(Number(cursor.value),1,"pause holds the current point");
  play.onclick();advance(200);
  assert.equal(Number(cursor.value),2);
  assert.equal(play.textContent,"播放");
  assert.equal(timers.size,0);
  play.onclick();
  assert.equal(Number(cursor.value),0,"replay starts at the first point");
  advance(200);
  cursor.value="0";cursor.oninput();advance(200);
  assert.equal(Number(cursor.value),1,"seeking during playback replaces the previous clock");
  el("orbit-revolution").value="0";el("orbit-revolution").onchange();
  assert.equal(Number(cursor.value),0);
  speed.value="10";speed.onchange();advance(3000);
  assert.equal(Number(cursor.value),0);
  assert.equal(el("orbit-play-wait").textContent,"距下一点 3 秒");
  assert.equal(el("orbit-play-wait").hidden,false);
  speed.value="100";speed.onchange();advance(300);
  assert.equal(Number(cursor.value),1,"a speed change applies only to subsequent elapsed time");
  assert.equal(el("orbit-play-wait").hidden,true);
  cursor.value="2";cursor.oninput();
  assert.equal(timers.size,0,"seeking to the end stops playback");
  speed.value="samples";speed.onchange();
  el("orbit-cursor").value="2";el("orbit-cursor").oninput();
  assert.match(el("orbit-sample-time").textContent,/00:02:00/);
  el("orbit-sample-details").open=true;
  el("orbit-sample-details").ontoggle();
  assert.match(el("orbit-sample").textContent,/ResNet 密度标准差.*3e-13 kg\/m³/);
  assert.match(el("orbit-sample").textContent,/椭球高.*399998 m/);
  assert.match(el("orbit-sample").textContent,/不可用/);
  el("orbit-cursor").value="1";el("orbit-cursor").oninput();
  assert.match(el("orbit-sample").textContent,/2e-13 kg\/m³/);
  assert.equal(chartsDisposed,0,"the UTC cursor keeps existing chart views");
  play.onclick();
  await finish({id:"saved",kind:"orbit_run"},"completed",{run_id:"run-500"});
  assert.equal(timers.size,0,"replacing a record stops playback");
  assert.equal(chartsDisposed,1,"opening a trajectory disposes old chart gestures");
  assert.deepEqual(displayed.at(-1).density_std_kg_m3,[1e-13,2e-13,3e-13]);
  // Do not publish partial results or apply the last page after a record switch.
  let resolveNext;
  pending.set("next-page",{promise:new Promise(resolve=>resolveNext=resolve)});
  const previous=displayed.length;
  pickers[0].value="run-500";const loading=pickers[0].onchange();
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(calls.at(-1),/offset=2$/);
  assert.equal(displayed.length,previous);
  pickers[1].value="run-1";await pickers[1].onchange();
  resolveNext(trajectory("run-500"));await loading;
  pending.delete("next-page");
  assert.equal(displayed.length,previous+1);
  assert.ok(pickers.every(p=>p.value==="run-1"));
  // A slower old response cannot replace the latest requested record.
  let resolveOld;
  pending.set("run-0",{promise:new Promise(resolve=>resolveOld=resolve)});
  pickers[0].value="run-0";const old=pickers[0].onchange();
  pickers[1].value="run-1";await pickers[1].onchange();
  resolveOld(trajectory("run-0"));await old;
  assert.ok(pickers.every(p=>p.value==="run-1"));
  assert.ok(el("orbit-run-info").textContent.includes("run-1"));
  tabs[3].onclick();
  assertSelected(3);
  assert.equal(el("orbit-copy").hidden,true);assert.equal(el("orbit-export").hidden,true);
  assert.equal(el("orbit-player").hidden,true);assert.ok(disclosures.every(panel=>panel.hidden));
  assert.equal(el("orbit-compare").disabled,false);
  el("orbit-compare-b").value=el("orbit-compare-a").value;await el("orbit-compare-b").fire("change");
  assert.equal(el("orbit-compare").disabled,true,"evolution requires two distinct saved records");
  el("orbit-compare-b").value="run-1";await el("orbit-compare-b").fire("change");
  await el("orbit-compare").onclick();
  assert.equal(el("orbit-compare").disabled,true);
  await el("orbit-compare").onclick();assert.equal(comparisons.length,1,"double submission is suppressed");
  await el("orbit-compare-a").fire("change");
  const marker={kind:"old-comparison"};
  await finish(comparisons[0].job,"completed",marker);
  assert.ok(!displayed.some(item=>item.result===marker));
  await el("orbit-compare").onclick();
  await finish(comparisons.at(-1).job,"failed",{},"No exact common UTC");
  assert.equal(el("orbit-compare-status").textContent,"No exact common UTC");
  assert.equal(el("orbit-compare").textContent,"重试比较");
  comparisonError="synthetic HTTP failure";await el("orbit-compare").onclick();
  assert.equal(el("orbit-compare-status").textContent,comparisonError);assert.equal(el("orbit-compare").disabled,false);comparisonError=null;
  await el("orbit-compare").onclick();
  const active=comparisons.at(-1).job;
  ui.jobProgress({...active,total:10,completed:3,message:"Comparing synthetic fixtures"});
  assert.equal(el("orbit-compare-progress").value,3);
  await el("orbit-compare-cancel").onclick();assert.equal(cancelled.at(-1),active.id);
  await finish(active,"cancelled");assert.equal(el("orbit-compare").textContent,"重试比较");
  await el("orbit-compare").onclick();
  const good={runs:[{run_id:"run-0",name:"Synthetic 0"},{run_id:"run-1",name:"Synthetic 1"}],shared_samples:2};
  await finish(comparisons.at(-1).job,"completed",good);
  assert.equal(el("orbit-comparison-download").disabled,false);
  el("orbit-compare-swap").onclick();
  assert.equal(el("orbit-compare-a").value,"run-1");assert.equal(el("orbit-compare-b").value,"run-0");
  assert.equal(el("orbit-comparison-stale").hidden,false);assert.equal(el("orbit-comparison-download").disabled,true);
  assert.throws(()=>ui.downloadComparison(),/失效/);
  const before=displayed.length;
  await ui.afterJob({...active,status:"completed",result:marker});assert.equal(displayed.length,before,"unrelated late task cannot replace a newer result");
  // Reference evaluation requires file/source and offers a real single-record UI.
  modes[1].onclick();
  assert.equal(el("orbit-reference-inputs").hidden,false);assert.equal(el("orbit-compare").disabled,true);
  assert.equal(el("orbit-compare-b-label").textContent,"B · 评估轨道");
  assert.ok(el("orbit-compare-status").textContent.includes("上传"));
  el("orbit-reference-count").value="one";await el("orbit-reference-count").fire("change");
  assert.equal(el("orbit-compare-b-card").hidden,true);
  el("orbit-reference-file").files=[{size:5,arrayBuffer:async()=>new Uint8Array([65,66]).buffer}];
  el("orbit-reference-source").value="synthetic offline fixture";el("orbit-reference-kind").value="synthetic";
  await el("orbit-reference-source").fire("input");
  assert.equal(el("orbit-compare").textContent,"开始评估");assert.equal(el("orbit-compare").disabled,false);
  await el("orbit-compare").onclick();
  assert.equal(comparisons.at(-1).payload.a,comparisons.at(-1).payload.b);
  assert.equal(comparisons.at(-1).payload.reference.kind,"synthetic");
  const singleResult={...good,runs:[{run_id:"run-1",name:"Synthetic 1"},{run_id:"run-1",name:"Synthetic 1"}],reference:{kind:"synthetic"}};
  await finish(comparisons.at(-1).job,"completed",singleResult);
  assert.equal(displayed.at(-1).options.single,true);
  ui.downloadComparison();assert.equal(downloads.at(-1).assessment_scope,"single");assert.equal(downloads.at(-1).shared_samples,2);
  runs=runs.filter(r=>r.run_id!=="run-0");await ui.resultsChanged(["run-0"]);
  assert.equal(el("orbit-comparison-download").disabled,false,"hidden B is not a dependency of single assessment");
  runs.push({run_id:"run-0",name:"Synthetic 0"});await ui.resultList();
  // An input change during async file reading must abort submission.
  let readDone;
  el("orbit-reference-file").files=[{size:5,arrayBuffer:()=>new Promise(resolve=>readDone=resolve)}];
  const reading=el("orbit-compare").onclick(),count=comparisons.length;
  await el("orbit-reference-source").fire("input");readDone(new Uint8Array([65]).buffer);await reading;
  assert.equal(comparisons.length,count);
  // No-drag creation uses the explicit source, not the currently opened single trajectory.
  modes[0].onclick();el("orbit-no-drag-source").value="run-500";
  await el("orbit-no-drag").onclick();
  assert.equal(auxiliaries.at(-1).payload.parent_run_id,"run-500");assert.equal(auxiliaries.at(-1).payload.forces.drag,false);
  runs.push({run_id:"no-drag",name:"Synthetic no drag"});
  await finish(auxiliaries.at(-1).job,"completed",{run_id:"no-drag"});
  assert.equal(pickers[0].value,"run-1","auxiliary completion does not replace the single result");
  el("orbit-no-drag-use-b").onclick();
  assert.equal(el("orbit-compare-a").value,"run-500");assert.equal(el("orbit-compare-b").value,"no-drag");
  tabs[2].onclick();assert.equal(el("orbit-player").hidden,false);
  await el("orbit-compare").onclick();
  const pair={runs:[{run_id:"run-500",name:"Synthetic 500"},{run_id:"no-drag",name:"Synthetic no drag"}],shared_samples:2};
  await finish(comparisons.at(-1).job,"completed",pair);
  runs=runs.filter(r=>r.run_id!=="run-1");await ui.resultsChanged(["run-1"]);
  assert.equal(el("orbit-comparison-download").disabled,false,"deleting unrelated open single result preserves comparison");
  await el("orbit-compare").onclick();const deletedTask=comparisons.at(-1).job;
  runs=runs.filter(r=>r.run_id!=="run-500");await ui.resultsChanged(["run-500"]);
  const displayedBeforeDelete=displayed.length;await finish(deletedTask,"completed",pair);
  assert.equal(displayed.length,displayedBeforeDelete);assert.equal(el("orbit-comparison-download").disabled,true);
  runs.push({run_id:"run-1",name:"Synthetic 1"},{run_id:"run-500",name:"Synthetic 500"});await ui.resultList();
  // Saved metadata belongs to the selected run, never to the draft or latest job log.
  const synthetic=trajectory("run-1"),summary=el("orbit-run-info"),details=el("orbit-run-content");
  Object.assign(synthetic.manifest,{
    name:"合成示例",storage_name:"Synthetic_run_filename",model:"tmd_resnet",model_name:"TMD_ResNetModel",
    status:"completed",scenario:"historical",termination_reason:"end_time",
    epoch:synthetic.columns.time_utc[0],actual_end:"2025-01-01T00:01:00.000001+00:00",
    diagnostics:{model_calls:4321,accepted_steps:20,orbit_statistics:[{end_s:60,complete:false}]},
    warnings:["bx：双侧观测线性补缺，当前分钟123个。影响模拟 UTC 00:01:00.000001",
      "bx：已从1分钟样本剔除100个异常点；历史窗口最低原始有效比例0.0%","bx 驱动：插值","其他说明 <合成>"],
  });
  synthetic.total=7201;
  synthetic.display_sampling="显示抽稀：保留端点";
  pending.set("run-1",{promise:Promise.resolve(synthetic)});
  const reload=async()=>{pickers[2].value="run-1";await pickers[2].onchange();};
  await reload();
  assert.ok(disclosures.every(panel=>!panel.hidden&&!panel.open));
  for(const label of ["已完成","历史回算","合成示例","UTC","00:01:00.000001","插值补齐","剔除","不含补缺误差","抽稀"])assert.ok(summary.textContent.includes(label),label);
  assert.doesNotMatch(summary.textContent,/Synthetic_run_filename|end_time|123个|completed|historical/);
  for(const note of [...synthetic.manifest.warnings,synthetic.manifest.storage_name,synthetic.display_sampling,"7201"])assert.ok(details.textContent.includes(note),note);
  assert.equal(el("orbit-diagnostics").textContent,"");
  disclosures[2].open=true;disclosures[2].ontoggle();
  await ui.afterJob({kind:"orbit_export",status:"completed",result:{run_id:"run-1",download_url:"/synthetic.zip"},log:["another job"]});
  assert.deepEqual(JSON.parse(el("orbit-diagnostics").textContent),synthetic.manifest.diagnostics);
  synthetic.manifest.warnings=["Ap 驱动：临时"];
  await reload();
  assert.match(summary.textContent,/驱动标记为临时/);
  assert.match(details.textContent,/Ap 驱动：临时/);
  synthetic.manifest.warnings=[];
  await reload();
  assert.doesNotMatch(summary.textContent+details.textContent,/临时/);
  synthetic.manifest.warnings=["ap_history 驱动：插值、预报","EOP 包含预报值"];
  await reload();
  assert.match(summary.textContent,/插值、预报/);
  assert.doesNotMatch(summary.textContent,/签发/);
  synthetic.manifest.scenario="forecast";
  await reload();
  assert.match(summary.textContent,/预报情景.*签发.*可得/);
  assert.equal(el("orbit-export").disabled,false);
  synthetic.manifest.scenario="historical";
  await reload();
  assert.doesNotMatch(summary.textContent,/签发/);
  assert.doesNotMatch(summary.textContent,/补缺|补齐/);
  assert.equal(el("orbit-diagnostics").textContent,"");
  synthetic.manifest.warnings=["Manual 值须已按模型时标准备，不补缺或外推","输出间隔每圈少于 30 点，轨迹连线和分析曲线可能混叠"];
  Object.assign(synthetic.manifest,{model_name:"未计算密度",partial:true});
  for(const [state,reason,label] of [
    ["stopped","lower_altitude; last safe state",/高度下限/],
    ["stopped","model_upper_altitude; local crossing estimate",/高度上限/],
    ["cancelled","user_cancelled; partial accepted trajectory",/已取消/],
    ["failed","Synthetic error <fixture>",/失败.*Synthetic error/],
  ]){
    Object.assign(synthetic.manifest,{status:state,termination_reason:reason});
    await reload();
    assert.match(summary.textContent,/部分结果/);
    assert.match(summary.textContent,label);
    assert.match(summary.textContent,/未计算密度/);
    assert.match(summary.textContent,/混叠/);
    assert.doesNotMatch(summary.textContent,/补缺|已完成/);
    assert.ok(details.textContent.includes(reason));
  }
  pending.delete("run-1");
  const assumptions="合成二体预览，关闭 J2 和阻力";
  el("orbit-range").value="satellite";
  el("orbit-ground-range").value="all";
  await finish({kind:"orbit_preview"},"completed",{columns:trajectory("preview").columns,assumptions});
  assert.equal(el("orbit-range").value,"recent");
  assert.equal(el("orbit-ground-range").value,"recent");
  assert.equal(summary.textContent,assumptions);
  assert.ok(disclosures[0].hidden&&!disclosures[1].hidden&&disclosures[2].hidden);
  assert.equal(details.textContent,"");
  assert.equal(el("orbit-diagnostics").textContent,"");
  assert.equal(el("orbit-revolution").options.length,1);
  ui.downloadData();
  assert.equal(downloads.at(-1).assumptions,assumptions);
  await finish({kind:"orbit_preview"},"completed",{columns:synthetic.columns,assumptions,status:"cancelled"});
  assert.match(summary.textContent,/已取消.*部分预览/);
  ui.downloadData();
  assert.equal(downloads.at(-1).assumptions,assumptions);
  assert.equal(downloads.at(-1).status,"cancelled");
  // Busy jobs queue automatic mean loading; switching records must not lose the new request.
  context.window.OrbitPlots.quantities=[{key:"mean_altitude_m",average:true}];
  el("orbit-quantities").checkedInputs=[{value:"mean_altitude_m"}];
  context.S.job={id:"busy",status:"running"};
  el("orbit-range").value=el("orbit-ground-range").value="all";
  pickers[0].value="run-0";await pickers[0].onchange();
  assert.equal(el("orbit-range").value,"recent");
  assert.equal(el("orbit-ground-range").value,"recent");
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
  assertSelected(2);
  assert.equal(el("orbit-empty").hidden,false);
  assert.equal(el("orbit-player").hidden,true);
  await ui.afterJob({...stale,status:"completed",result:means("run-1")});
  assert.equal(el("orbit-averages-status").textContent,"");
  context.S.job=null;
  el("orbit-quantities").checkedInputs=[];
  await ui.show("orbit");
  tabs[2].onclick();pickers[0].value="run-1";await pickers[0].onchange();
  assert.match(el("orbit-analysis-time").textContent,/2025-01-01T00:00:00Z/);
  runs=[];await ui.resultsChanged(["run-1"]);
  assert.equal(el("orbit-analysis-time").textContent,"","deleted records leave no stale UTC labels");
  assert.equal(el("orbit-empty").hidden,false);
  assert.equal(el("orbit-player").hidden,true);
  assert.equal(el("orbit-export").disabled,true);
  assert.ok(pickers.every(p=>p.disabled&&p.value===""));
  assert.ok(el("orbit-run-info").textContent.includes("回收站"));
  runs=[{run_id:"run-0",name:"Synthetic 0"},{run_id:"run-1",name:"Synthetic 1"}];await ui.resultList();context.S.job=null;
  await el("orbit-compare").onclick();const oldComparison=comparisons.at(-1).job;
  ui.workspace({data_root:"another-isolated-root"});
  const latestDisplayCount=displayed.length;await finish(oldComparison,"completed",good);
  assert.equal(displayed.length,latestDisplayCount,"workspace generation rejects completed comparison");
  await ui.show("orbit");context.S.job=null;await el("orbit-no-drag").onclick();const oldAuxiliary=auxiliaries.at(-1).job;
  ui.workspace({data_root:"final-isolated-root"});const openCalls=calls.length;
  await finish(oldAuxiliary,"completed",{run_id:"no-drag"});assert.equal(calls.length,openCalls,"old auxiliary cannot open records in a new workspace");
  assert.ok(pickers.every(p=>p.disabled&&p.options.length===0));
  assert.equal(el("orbit-comparison-download").disabled,true);
  // Uneven display samples from a synthetic, decimated trajectory.
  const elapsed_s=[0,60,960,1020];
  const time_utc=elapsed_s.map(t=>new Date(Date.UTC(2025,0,1,0,0,t)).toISOString());
  await finish({id:"sparse",kind:"orbit_preview"},"completed",{columns:{elapsed_s,time_utc}});
  play.onclick();advance(400);
  assert.equal(Number(cursor.value),2);
  assert.match(el("orbit-sample-time").textContent,/00:16:00/);
  speed.value="100";speed.onchange();
  cursor.value="1";cursor.oninput();
  advance(4500);play.onclick();advance(10000);play.onclick();advance(4400);
  assert.equal(Number(cursor.value),1,"pause preserves the remaining simulated time");
  advance(100);
  assert.equal(Number(cursor.value),2,"the exact next UTC across a 900-second gap");
  tabs[3].onclick();
  assert.equal(timers.size,0,"comparison owns an independent cursor");
  tabs[2].onclick();
  await finish({id:"single",kind:"orbit_preview"},"completed",{columns:{elapsed_s:[0],time_utc:time_utc.slice(0,1)}});
  assert.equal(play.disabled,true);
  const reads=[], redraws=[];
  const windows=context.window.OrbitPlots.createTrackWindows({
    columns:{elapsed_s},total:1081,
    loadRecent:index=>new Promise(resolve=>reads.push({index,resolve})),
  },()=>redraws.push("visible"));
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  windows.read("recent",1);
  assert.equal(windows.prepareRecent(2),false);
  reads[0].resolve({start_index:0,stop_index:100});await flush();
  assert.equal(redraws.length,1,"preparing the next point must not suppress the current window");
  assert.equal(windows.prepareRecent(2),false);
  assert.equal(windows.prepareRecent(2),false);
  assert.deepEqual(reads.map(r=>r.index),[1,2],"slow reads are not duplicated");
  reads[1].resolve({start_index:861,stop_index:961});await flush();
  assert.equal(redraws.length,1,"a prefetched window does not change the visible UTC");
  assert.equal(windows.prepareRecent(2),true);
  assert.equal(windows.read("recent",2).raw.start_index,861);
  windows.dispose();
  console.log("Playback passed: saved samples, sparse UTCs, pause, replay, seek, speed, replacement and single-point results");
  console.log("20 check groups passed: legacy forecast preservation and explicit historical conversion; external forecast inputs and saved availability warnings; keyboard navigation and tab semantics; empty views and control availability; comparison modes/readiness/retry/cancellation; stale export/task protection; single reference and file-read races; explicit auxiliary source and opt-in selection; comparison chrome; queued/cached/recomputed averages and stale task/workspace protection; paginated record selectors; synchronized page selection; paged ResNet display and interrupted loads; latest-request wins; stale/failed comparisons; deletion/workspace lifecycle; run summary and diagnostics; partial results and sampling; preview reset and export");
})().catch(error=>{console.error(error);process.exitCode=1;});
