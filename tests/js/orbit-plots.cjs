"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {ViewElement}=require("./view-fixtures.cjs");
const context = {window:{}};
vm.runInNewContext(fs.readFileSync(path.resolve(__dirname,"../../src/thermodensity/web/static/view-gestures.js"),"utf8"),context);
vm.runInNewContext(fs.readFileSync(path.resolve(__dirname,"../../src/thermodensity/web/static/orbit-plots.js"),"utf8"),context);
const plots = context.window.OrbitPlots;
const data = {
  longitude_deg:[170,179,-179,-170], latitude_deg:[0,1,2,3],
  elapsed_s:[0,1,99,100],
  time_utc:["2025-01-01T00:00:00Z","2025-01-01T00:00:01Z","2025-01-01T00:01:39Z","2025-01-01T00:01:40Z"],
  altitude_m:[400000,400001,400003,400004], density_kg_m3:[1e-12,null,0,1e-11],
};
const map = plots.groundMarkup(data);
assert.ok(map.includes('href="/static/earth-natural-color-2048.jpg"'));
assert.ok(map.includes("180°") && map.includes("120°W") && map.includes("90°N"));
assert.ok(map.includes("L768.000,202.000 M52.000,200.000"), "dateline splits the track");
assert.equal(plots.nearestIndex(data.elapsed_s,2),1);
assert.equal(plots.nearestIndex(data.elapsed_s,90),2);
assert.equal(plots.nearestIndex(data.elapsed_s,50),1);
assert.equal(plots.chartX(data.elapsed_s,1),81.02);
const altitude = plots.quantities.find(q=>q.key==="altitude_m");
const density = plots.quantities.find(q=>q.key==="density_kg_m3");
const curve = plots.chartMarkup(data,altitude);
assert.ok(curve.includes("81.020"), "actual UTC spacing, not equally spaced sample indices");
assert.ok(curve.includes("椭球高 (m)") && curve.includes("00:01:40"));
const axisChart=plots.chartMarkup({...data,semimajor_axis_m:[6778137,6778136,6778135,6778133]},plots.quantities[0]);
assert.match(axisChart,/6778137/);
assert.match(axisChart,/6778133/);
const rho = plots.chartMarkup(data,density);
assert.ok(rho.includes("log10") && rho.includes("M74.000,182.000 M776.000,36.000"));
assert.ok(!rho.includes("NaN") && !rho.includes("Infinity"));
assert.ok(plots.chartMarkup(data,plots.quantities.find(q=>q.key==="drag_work_j_kg")).includes("未计算"));
const constant = plots.chartMarkup({...data,altitude_m:[4,4,4,4]},altitude);
assert.ok(constant.includes("74.000,105.000") && !constant.includes("NaN"));
assert.deepEqual(Array.from(plots.groups,g=>g[0]),["point","orbit","day","drivers","context"]);
assert.equal(plots.quantities.length,68);
assert.equal(new Set(plots.quantities.map(q=>q.key)).size,68);
assert.deepEqual(Array.from(plots.groups[1][2],q=>q.field),Array.from(plots.groups[2][2],q=>q.field));
assert.deepEqual(Array.from(plots.quantities.filter(q=>q.checked),q=>q.key),["altitude_m","density_kg_m3","drag_acceleration_m_s2"]);
assert.ok(plots.quantities.filter(q=>q.average&&q.loss).every(q=>q.unit===(q.daily?"m/day":"m/orbit")));
const sigma=plots.quantities.find(q=>q.key==="density_std_kg_m3");
assert.equal(sigma.unit,"kg/m³");
assert.ok(plots.chartMarkup(data,sigma).includes("未计算"));
const spread=plots.chartMarkup({...data,density_std_kg_m3:[0,1e-13,2e-13,3e-13]},sigma);
assert.ok(spread.includes("M74.000,182.000") && spread.includes("3.000e-13"));
assert.ok(plots.quantities.filter(q=>q.checked).length>1);

class SVG extends ViewElement {
  constructor(key) {
    super();
    this.clientWidth=800;this.clientHeight=230;this.dataset={orbitChart:key};
    this.readout={};this.parentElement={querySelector:()=>this.readout};
    this.cursor={setAttribute:(name,value)=>{this.lastCursor=value;}};this.value={};
  }
  querySelector(selector) {return selector==="[data-chart-cursor]"?this.cursor:this.value;}
}
const container = {
  set innerHTML(markup) {
    this.markup=markup;
    this.charts=Array.from(markup.matchAll(/data-orbit-chart="([^"]+)"(.*?)<\/svg>/gs),match=>{
      const chart=new SVG(match[1]);
      if(!match[2].includes("data-chart-cursor"))chart.cursor=null;
      return chart;
    });
  },
  querySelectorAll(){return this.charts;},
};
let picked = null;
const unavailable=plots.createCharts(container,data,[sigma.key],index=>picked=index);
const emptyChart=container.charts[0];
assert.ok(container.markup.includes("未计算"));
assert.equal(emptyChart.badge,undefined,"no lock on missing plots");
emptyChart.fire("click",{clientX:76});
assert.equal(picked,null,"missing curves do not select a UTC");
assert.ok(!emptyChart.fire("wheel",{deltaY:-400}).defaultPrevented);
assert.equal(Object.keys(unavailable.snapshot()).length,0);
unavailable.dispose();
const view = plots.createCharts(container,data,["density_kg_m3","altitude_m"],index=>picked=index);
assert.equal(container.charts.length,2);
view.update(1);
assert.ok(container.markup.includes("orbit-chart-heading"));
assert.ok(container.charts.every(chart=>chart.readout.textContent===chart.value.textContent),"visible and downloadable readouts agree");
assert.ok(container.charts.every(chart=>chart.lastCursor==="M81.02,30V185"));
const analysis=container.charts.find(c=>c.dataset.orbitChart==="altitude_m");
const untouched=container.charts.find(c=>c.dataset.orbitChart==="density_kg_m3");
analysis.fire("click",{clientX:74+702*.9});
assert.equal(picked,2);

assert.equal(analysis.viewBox,"0 0 800 230");
analysis.fire("wheel",{clientX:700,clientY:100,deltaY:-Math.log(2)/.002});
assert.equal(analysis.viewBox,"350 50 400 115");
assert.equal(untouched.viewBox,"0 0 800 230","each physical quantity has an independent viewport");
analysis.fire("click",{clientX:200,clientY:120});
assert.equal(picked,2,"zoomed x=200 selects UTC at data x=450 instead of screen x=200");
analysis.fire("pointerdown",{clientX:320,clientY:120});
analysis.fire("pointermove",{clientX:360,clientY:140});
analysis.fire("pointerup",{clientX:360,clientY:140});
assert.equal(analysis.viewBox,"330 40 400 115");
analysis.fire("click",{clientX:90,clientY:120});
assert.equal(picked,2,"drag does not select UTC");
view.update(1);
assert.equal(Number(analysis.readout.textContent),400001,"the current physical value stays available after zoom and pan");
const saved=view.snapshot();
assert.equal(saved.altitude_m.x,330,"cursor updates preserve manual pan");
view.dispose();
assert.ok(analysis.badge.removed);
const redrawn=plots.createCharts(container,data,["altitude_m"],index=>picked=index,null,null,saved);
assert.equal(container.charts[0].viewBox,"330 40 400 115","redrawing quantities retains the matching viewport");
redrawn.dispose();
assert.match(curve,/vector-effect="non-scaling-stroke"/);
assert.match(map,/data-ground-path [^>]*vector-effect="non-scaling-stroke"/);
assert.match(map,/data-map-cursor [^>]*vector-effect="non-scaling-stroke"/);
console.log("Orbit analysis viewport passed: first click UTC, independent zoom/pan, transformed pick, redraw and disposal");
plots.createCharts(container,data,[],()=>{});
assert.equal(container.charts.length,0);
assert.ok(container.markup.includes("勾选"));
const ae=plots.quantities.find(q=>q.context==="AE");
const observed={parameter:"AE",source:"offline-fixture",product_id:"minute-ae",cadence_seconds:60,valid_count:3,original_count:4,points:[
  {elapsed_s:0,value:1,break_before:true,quality:"valid"},
  {elapsed_s:10,value:100,break_before:false,quality:"valid"},
  {elapsed_s:70,value:null,break_before:true,quality:"missing"},
  {elapsed_s:100,value:2,break_before:true,quality:"valid"},
]};
const observedMarkup=plots.chartMarkup(data,ae,observed);
assert.ok(observedMarkup.includes("L144.200,36.000"),"environment uses its own UTC, not the orbit's sample indices");
assert.ok(observedMarkup.includes("M776.000"),"missing observations break the curve");
assert.ok(observedMarkup.includes("<circle"),"isolated observations are visible");
assert.ok(plots.chartMarkup(data,ae).includes("暂无有效本地观测"));
const environment=plots.createCharts(container,data,[ae.key],()=>{}, {series:[observed,{...observed,source:"second-source"}]});
assert.equal(container.charts.length,1,"same physical quantity shares one row, with distinct source curves");
assert.ok(container.markup.includes("offline-fixture/minute-ae")&&container.markup.includes("second-source/minute-ae"));
environment.update(1);
assert.ok(container.charts.every(svg=>svg.value.textContent==="此 UTC 无原始观测"),"no implicit hold or interpolation onto an orbit sample");
environment.update(0);
assert.ok(container.charts.every(svg=>svg.value.textContent.includes("1.0000")));
const multiday={...data,elapsed_s:[0,86400,172800,432000],time_utc:["2024-05-08T00:00:00Z","2024-05-09T00:00:00Z","2024-05-10T00:00:00Z","2024-05-13T00:00:00Z"]};
const dates=plots.chartMarkup(multiday,altitude);
assert.ok(dates.includes("2024-05-08")&&dates.includes("2024-05-10")&&dates.includes("2024-05-13")&&dates.includes("UTC"));
const driver=plots.quantities.find(q=>q.driver==="ap_history");
const withDrivers={...data,drivers_json:data.elapsed_s.map((_,i)=>JSON.stringify({ap_history:{value:[i+1,i+10],quality:["synthetic"]}}))};
const actual=plots.createCharts(container,withDrivers,[driver.key],()=>{});
assert.equal(container.charts.length,1);
assert.ok(container.markup.includes("ap_history[0]")&&container.markup.includes("ap_history[1]"));
actual.update(1);
assert.ok(container.charts[0].value.textContent.includes("2.0000")&&container.charts[0].value.textContent.includes("11.000"));
assert.ok(observedMarkup.includes("<title>")&&observedMarkup.includes("minute-ae"));
console.log("9 checks passed: offline map/ticks/dateline; nearest UTC; independent axes/gaps; constants/missing; multiselect; shared cursor/click; observations/products/provenance/no interpolation; multiday date ticks");

// Synthetic GFZ daily Ap at UTC midnight, then a snapshot without point provenance.
const midnight={
  elapsed_s:[0,15,30],
  time_utc:["2025-01-01T23:59:45Z","2025-01-02T00:00:00Z","2025-01-02T00:00:15Z"],
  drivers_json:[32,80,80].map((value,i)=>JSON.stringify({Ap:{value,quality_scope:"point",
    quality:["valid",i?"provisional":"definitive"]}})),
};
const daily=plots.createCharts(container,midnight,["driver_Ap"],()=>{});
for(const i of [0,1,2,0]){
  daily.update(i);
  const chart=container.charts[0];
  assert.match(chart.readout.textContent,i?/80.*provisional/:/32.*definitive/);
  assert.doesNotMatch(chart.readout.textContent,i?/definitive|整窗/:/provisional|整窗/);
  assert.equal(chart.readout.textContent,chart.value.textContent);
}
daily.dispose();
for(const scope of ["window",undefined]){
  const drivers_json=midnight.elapsed_s.map(()=>JSON.stringify({Ap:{
    value:32,quality_scope:scope,quality:["definitive","provisional"]}}));
  const legacy=plots.createCharts(container,{...midnight,drivers_json},["driver_Ap"],()=>{});
  legacy.update(0);
  assert.match(container.charts[0].value.textContent,scope?/整窗.*provisional/:/范围未记录.*provisional/);
  legacy.dispose();
}
console.log("Driver quality passed: synthetic daily Ap, UTC midnight, whole window and legacy records");

const vectors=midnight.elapsed_s.map(()=>JSON.stringify({ap_history:{
  value:[80,32],quality_scope:"point",quality:["definitive","provisional"],
  component_quality:[["provisional"],["definitive"]]
}}));
const history=plots.createCharts(container,{...midnight,drivers_json:vectors},[driver.key],()=>{});
history.update(0);
const [current,previous]=container.charts[0].value.textContent.split("；");
assert.match(current,/80.*provisional/);
assert.doesNotMatch(current,/definitive/);
assert.match(previous,/32.*definitive/);
assert.doesNotMatch(previous,/provisional/);
history.dispose();

const polar=plots.groundMarkup({longitude_deg:[0,5,170,175],latitude_deg:[70,88,87,70]});
assert.ok(polar.includes("L420.000,28.000 M750.000,30.000"),"a polar jump below 180 degrees must break");
const meanData={rows:[
  {orbit:1,complete:false,start_s:0,end_s:10,elapsed_s:5,mean_altitude_m:999999},
  {orbit:2,complete:true,start_s:10,end_s:50,elapsed_s:30,mean_altitude_m:400000},
  {orbit:3,complete:true,start_s:50,end_s:100,elapsed_s:75,mean_altitude_m:399900},
]};
const means=plots.createCharts(container,data,["mean_altitude_m"],()=>{},null,meanData);
assert.equal(container.charts.length,1);
assert.ok(container.markup.includes("逐圈平均高度")&&container.markup.includes("第 2 圈"));
assert.ok(!container.markup.includes("999999"),"partial revolutions are excluded from the trend");
means.update(0);assert.ok(container.charts[0].value.textContent.includes("无可用完整圈"));
means.update(2);assert.ok(container.charts[0].value.textContent.includes("399900"));
console.log("2 checks passed: polar projection split; complete-revolution means, isolated markers and interval cursor");

const drops=plots.createCharts(container,data,["mean_altitude_drop_m"],()=>{},null,{rows:meanData.rows.map((r,i)=>({...r,mean_altitude_drop_m:i===2?100:null}))});
assert.ok(container.markup.includes("逐圈平均高度损失"));
assert.equal((container.markup.match(/<circle/g)||[]).length,1,"first full orbit has no fabricated zero drop");
drops.update(2);assert.ok(container.charts[0].value.textContent.includes("100.000"));
assert.ok(!plots.quantities.some(q=>q.key==="mean_altitude_change_m"));
console.log("1 check passed: individual altitude drop, new label/key, missing first comparison");

const periods={
  rows:meanData.rows.map((r,i)=>({...r,mean_semimajor_drop_m:i===2?11:null,
    mean_drag_semimajor_drop_m:i===2?3:null,mean_drag_reference_height_drop_m:i===2?3:null})),
  daily:{rows:[{day:1,complete:true,start_s:0,end_s:99,elapsed_s:49.5,mean_semimajor_axis_m:6700001},
               {day:2,complete:true,start_s:99,end_s:100,elapsed_s:99.5,mean_semimajor_axis_m:6699997,mean_semimajor_drop_m:4}]}
};
const both=plots.createCharts(container,data,["daily_mean_semimajor_drop_m","mean_drag_semimajor_drop_m",
  "mean_semimajor_drop_m","mean_drag_reference_height_drop_m","daily_mean_semimajor_axis_m"],()=>{},null,periods);
assert.equal(container.charts.length,5);
assert.match(container.markup,/逐圈仅阻力平均半长轴损失 \(m\/orbit\)/);
assert.match(container.markup,/逐圈仅阻力平均高度损失（参考高度）/);
assert.match(container.markup,/逐日平均半长轴损失 \(m\/day\)/);
assert.equal((container.markup.match(/<circle/g)||[]).length,6);
both.update(2); // A boundary belongs to the new day.
assert.deepEqual(container.charts.map(c=>Number.parseFloat(c.value.textContent)),[11,3,3,6699997,4]);
both.update(3);
assert.match(container.charts.at(-1).value.textContent,/完整 UTC 日损失/);
both.dispose();
const noDays=plots.createCharts(container,data,["daily_mean_altitude_drop_m"],()=>{},null,meanData);
assert.match(container.markup,/两个相邻的完整 UTC 日/);
noDays.dispose();
const tmd=plots.createCharts(container,{...data,drivers_json:data.elapsed_s.map((_,i)=>JSON.stringify({
  symh:{value:[i,2,3,4,5,6,7],quality_scope:"point",quality:["time_linear"]}}))},["driver_symh"],()=>{});
assert.match(container.markup,/TMD SYM-H · 实际驱动/);
assert.match(container.markup,/symh\[6\] · 33–57 h/);
tmd.update(1);
assert.match(container.charts[0].value.textContent,/time_linear/);
tmd.dispose();
console.log("Orbit and day losses, UTC boundaries, signed readings, and TMD driver histories passed");

const longitude=plots.quantities.find(q=>q.key==="longitude_deg");
const latitude=plots.quantities.find(q=>q.key==="latitude_deg");
assert.ok(longitude.wrap && latitude.unit==="°");
const geographic=plots.createCharts(container,data,[longitude.key,latitude.key],()=>{});
assert.equal(container.charts.length,2);
geographic.update(2);
assert.ok(container.charts[0].value.textContent.includes("-179"));
assert.ok(container.markup.includes("卫星经度") && container.markup.includes("卫星纬度"));
const lonMarkup=plots.chartMarkup(data,longitude);
assert.ok(lonMarkup.includes(" M768.980"),"longitude wraps are broken instead of drawing a 358 degree diagonal");
const overlaid=plots.chartMarkup(data,{...altitude,comparison:true},[
  {source:"A",product_id:"m",points:data.elapsed_s.map((elapsed_s,i)=>({elapsed_s,value:data.altitude_m[i]}))},
  {source:"B",product_id:"m",points:data.elapsed_s.map(elapsed_s=>({elapsed_s,value:400010}))},
]);
assert.ok(overlaid.includes("#237fae") && overlaid.includes("#c06e30"));
assert.equal((overlaid.match(/<circle/g)||[]).length,8);
assert.ok(!overlaid.includes("NaN"));
console.log("2 checks passed: satellite longitude/latitude and wrap-safe shared cursor; comparison overlays and sample markers");


// The first frame and short results must show a line rather than a single invisible vertex.
assert.equal(JSON.stringify(plots.displayWindow(300,0,"recent")),"[0,100]");
assert.equal(JSON.stringify(plots.displayWindow(300,98,"recent")),"[0,100]");
assert.equal(JSON.stringify(plots.displayWindow(300,100,"recent")),"[1,101]");
assert.equal(JSON.stringify(plots.displayWindow(300,299,"recent")),"[200,300]");
assert.equal(JSON.stringify(plots.displayWindow(20,0,"recent")),"[0,20]");
assert.equal(JSON.stringify(plots.displayWindow(300,0,"all")),"[0,300]");
assert.equal(JSON.stringify(plots.displayWindow(300,0,"satellite")),"[0,0]");
const longTrack={longitude_deg:Array.from({length:300},(_,i)=>i-150),latitude_deg:Array(300).fill(0),elapsed_s:Array.from({length:300},(_,i)=>i)};
const paths=[{setAttribute(_,value){this.path=value;}},{setAttribute(_,value){this.path=value;}}];
const sampleDots={innerHTML:""};
const trail={setAttribute(_,value){this.path=value;}};
const marker={style:{},setAttribute(name,value){this[name]=value;}};
let builds=0;
const groundSvg=Object.assign(new ViewElement(),{querySelector(selector){return selector==="image"?{addEventListener(){}}:selector==="[data-ground-samples]"?sampleDots:selector==="[data-ground-trail]"?trail:marker;},querySelectorAll(){return paths;}});
Object.defineProperty(groundSvg,"innerHTML",{set(markup){this.markup=markup;builds++;}});
const ground=plots.createGround(groundSvg,longTrack,null);
const firstWindow={start_index:0,stop_index:100,columns:Object.fromEntries(Object.entries(longTrack).map(([k,v])=>[k,v.slice(0,100)]))};
ground.update(0,"recent",firstWindow);
assert.equal((paths[0].path.match(/[ML]/g)||[]).length,100);
assert.ok(paths[0].path.includes("M110.000,204.000 L112.000,204.000"));
assert.equal(trail.path,plots.groundPath(longTrack,0,1),"no future segments in the highlighted trail");
ground.update(6,"recent",firstWindow);
assert.equal(trail.path,plots.groundPath(longTrack,0,7),"the trail moves even while the first 100 points stay in view");
assert.equal(plots.trailWindow(data,99).join(","),"0,3");
assert.equal(plots.trailWindow(data,98).join(","),"0,0","no invented endpoint between samples");
assert.equal((sampleDots.innerHTML.match(/<circle/g)||[]).length,100,"sparse disconnected samples remain visible as dots");
ground.update(299,"recent",{start_index:200,stop_index:300,columns:Object.fromEntries(Object.entries(longTrack).map(([k,v])=>[k,v.slice(200,300)]))});assert.ok(paths[0].path.startsWith("M510.000"));
assert.equal(marker.cx,708);
ground.update(299,"all",{start_index:0,stop_index:300,columns:longTrack});
assert.equal(trail.path,plots.groundPath(longTrack,289,300));
assert.equal((paths[0].path.match(/[ML]/g)||[]).length,300);
assert.equal((sampleDots.innerHTML.match(/M/g)||[]).length,300,"all original points are marked");
assert.ok(!sampleDots.innerHTML.includes("<circle"),"the full view uses a single batched path");
groundSvg.fire("click");groundSvg.fire("wheel",{deltaY:-Math.log(2)/.002});assert.equal(marker.r,2.25,"wheel zoom keeps the satellite marker readable");
ground.update(0,"recent",firstWindow);
assert.match(sampleDots.innerHTML,/<circle [^>]*vector-effect="non-scaling-stroke"/,"window changes keep dots at a stable radius");
assert.match(observedMarkup,/<circle [^>]*vector-effect="non-scaling-stroke"/,"plot samples retain their size when zoomed");
assert.equal(paths[0].path,paths[1].path);assert.equal(builds,1,"switching windows never rebuilds the map image");
assert.ok(plots.groundPath(data,0,4,10).includes("M52.000,200.000"),"recent windows preserve sparse/dateline breaks");
console.log("2 check groups passed: 100-point windows at start/middle/end, short/all/satellite; map paths and marker with cached background");
