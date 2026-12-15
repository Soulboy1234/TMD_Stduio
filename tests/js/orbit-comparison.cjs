"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
(async()=>{
const {ViewElement}=require("./view-fixtures.cjs");
let now=0,timer=null;
const context = {
  window:{},performance:{now:()=>now},
  setInterval(callback,interval){assert.equal(timer,null);timer={callback,interval};return timer;},
  clearInterval(handle){assert.equal(handle,timer);timer=null;},
};
function tick(ms=timer.interval){now+=ms;timer.callback();}
for(const file of ["view-gestures.js","orbit-plots.js","orbit-results.js","orbit-comparison.js"]){
  vm.runInNewContext(fs.readFileSync(path.resolve(__dirname,"../../src/thermodensity/web/static",file),"utf8"),context);
}
class Node extends ViewElement {
  constructor(){super();this.listeners={};this.value="";this.nodes=new Map();}
  setAttribute(key,value){this[key]=value;}
  querySelector(selector){if(!this.nodes.has(selector))this.nodes.set(selector,new Node());return this.nodes.get(selector);}
  remove(){this.removed=true;}
}
class Chart extends Node {
  constructor(key){
    super();this.key=key;this.dataset={comparisonChart:key};this.clientWidth=800;this.clientHeight=230;
    this.cursor=new Node();this.valueNode=new Node();this.parentElement=new Node();
  }
  querySelector(selector){return selector==="[data-chart-cursor]"?this.cursor:this.valueNode;}
}
const target={
  set innerHTML(markup){this.markup=markup;this.charts=Array.from(markup.matchAll(/data-comparison-chart="([^"]+)"/g),m=>new Chart(m[1]));},
  querySelectorAll(){return this.charts;},
};
const container={
  set innerHTML(markup){
    this.markup=markup;this.nodes=new Map();
    for(const key of ["cursor","time","prev","next","play","speed","wait","defaults","ground","map-note","space","separation"])this.nodes.set(`[data-comparison-${key}]`,new Node());
    for(const prefix of ["ground","space"])for(const key of ["in","out","reset","readout","range","window","retry","status","focus","delta"])this.nodes.set(`[data-${prefix}-${key}]`,new Node());
    for(const [attr] of markup.matchAll(/data-comparison-peak="\d+"/g))this.nodes.set(`[${attr}]`,new Node());
    this.nodes.set("[data-comparison-charts]",target);
    this.inputs=Array.from(markup.matchAll(/<input type="checkbox" data-comparison-quantity value="([^"]+)" (checked)?/g),m=>Object.assign(new Node(),{value:m[1],checked:!!m[2]}));
    this.toggles=Array.from(markup.matchAll(/data-ground-toggle value="([^"]+)"/g),m=>Object.assign(new Node(),{value:m[1],checked:true}));
    this.spaceToggles=Array.from(markup.matchAll(/data-space-toggle value="([^"]+)"/g),m=>Object.assign(new Node(),{value:m[1],checked:true}));
  },
  querySelectorAll(selector){return selector==="[data-ground-toggle]"?this.toggles:selector==="[data-space-toggle]"?this.spaceToggles:this.inputs;},
  querySelector(selector){return this.nodes.get(selector);},
};
const c={elapsed_s:[0,60],time_utc:["2025-01-01T00:00:00+00:00","2025-01-01T00:01:00+00:00"]};
const result={
  columns:c,runs:[{name:"<script>unsafe</script>",model:"synthetic-a",model_name:"Test A",status:"completed"},{name:"run2",model:"synthetic-b",model_name:"Test B",status:"completed"}],
  source_samples:[2,2],shared_samples:2,start_utc:c.time_utc[0],end_utc:c.time_utc[1],
  confounding_controls:[],different_controls:["environment"],density_only_controls:true,
  warnings:["synthetic test"],metrics:{},metric_method:"full shared samples",alignment:"exact UTC",display_sampling:"display only",breaks:{},
  quantities:[...context.window.OrbitPlots.quantities.filter(q=>!q.driver&&!q.context&&!q.average).map(q=>({...q,group:"轨道物理量"})),
    {key:"eccentricity",label:"偏心率",unit:"1",group:"轨道物理量"},
    {key:"raan_deg",label:"升交点赤经",unit:"°",wrap:true,group:"轨道物理量"}],
  ground_tracks:{a:{longitude_deg:[179,-179],latitude_deg:[1,2]},b:{longitude_deg:[178,-178],latitude_deg:[1,2]}},
  averages:{a:{rows:[{orbit:2,start_s:0,end_s:60,elapsed_s:30,time_utc:"2025-01-01T00:00:30Z",mean_altitude_m:400000}]},b:{rows:[]}},
};
for(const panel of context.window.OrbitComparison.panels(result)){
  for(const [key] of panel.curves)c[key]=[1,2];
  if(panel.curves.length===1)result.metrics[panel.key]={valid_samples:2,bias:1.5,rmse:Math.sqrt(2.5),maximum_absolute:2,final:2};
}
const disabled="两条记录均关闭阻力，密度背景未参与轨道传播。";
context.window.OrbitComparison.render(container,{...result,density_only_controls:false,density_effect_limit:disabled,warnings:[disabled]});
assert.ok(container.markup.includes(disabled)&&!container.markup.includes("可比较所选密度背景"));
assert.ok(!container.markup.includes("所选记录的密度背景相同"));
let controller=context.window.OrbitComparison.render(container,result);
assert.equal(controller.snapshot().spaceRange,"recent");
assert.equal(controller.snapshot().groundRange,"recent");
container.querySelector('[data-comparison-peak="0"]').fire("click");
assert.equal(controller.snapshot().index,1,"jump to the retained maximum separation");
controller.update(0);
assert.ok(container.markup.includes("可比较所选密度背景"));
assert.equal(target.charts.length,3,"show only the principal evolution curves by default");
const evolutionCount=context.window.OrbitComparison.panels(result).length;
assert.equal(container.inputs.length,evolutionCount,"all catalog overlays, differences and circle means remain selectable");
assert.ok(container.inputs.some(input=>input.value==="drag_work_j_kg")&&container.inputs.some(input=>input.value==="difference_raan_deg"));
assert.ok(container.inputs.some(input=>input.value==="mean_altitude_drop_m"));
assert.ok(!container.inputs.some(input=>/driver_|environment_/.test(input.value)),"space environment drivers are excluded");
assert.ok(container.markup.includes("&lt;script&gt;unsafe&lt;/script&gt;")&&!container.markup.includes("<script>"));
assert.ok(container.markup.includes("均值 / 偏差")&&container.markup.includes("RMSE"));
assert.ok(container.markup.includes("沿轨密度")&&container.markup.includes("非环境控制条件一致"));
assert.ok(target.markup.includes("Test A · &lt;script&gt;unsafe&lt;/script&gt;"),"legend uses the saved model and escaped run name");
for(const kind of ["space","ground"]) {
  assert.ok(container.markup.includes(`data-${kind}-toggle value="b" checked>Test B · run2`));
}
assert.match(container.querySelector("[data-ground-readout]").textContent,/Test A: 经度 .*Test B: 经度/);
assert.match(target.charts[0].valueNode.textContent,/Test A: .*Test B: /);
assert.match(target.charts.find(chart=>chart.key==="difference_altitude_m").valueNode.textContent,/Test A − Test B: /);
assert.match(target.markup,/Test A ↔ Test B/);
const curvesFor=(runs,key)=>context.window.OrbitComparison.panels({...result,runs}).find(p=>p.key===key).curves;
assert.equal(curvesFor(result.runs,"density_ratio")[0][1],"Test A / Test B");
assert.equal(curvesFor([...result.runs].reverse(),"difference_altitude_m")[0][1],"Test B − Test A");
const same=[{name:"run",model:"legacy"},{name:"run",model:"legacy"}];
assert.equal(curvesFor(same,"mean_altitude_m")[0][1],"legacy (A) · run");
assert.equal(curvesFor(same,"difference_altitude_m")[0][1],"legacy (A) − legacy (B)");
target.charts[0].fire("click",{clientX:776});
assert.ok(container.querySelector("[data-comparison-time]").textContent.includes(c.time_utc[1]));
assert.ok(target.charts.every(chart=>chart.cursor.d==="M776,30V185"));
assert.equal(container.querySelector("[data-comparison-cursor]").value,1);
const zoomed=target.charts[0];
zoomed.fire("wheel",{clientX:700,clientY:100,deltaY:-Math.log(2)/.002});
assert.equal(zoomed.viewBox,"350 50 400 115");
assert.equal(target.charts[1].viewBox,"0 0 800 230");
controller.update(0);
zoomed.fire("click",{clientX:220,clientY:120});
assert.equal(controller.snapshot().index,1,"comparison chart uses the inverse viewport to select UTC");
assert.equal(zoomed.parentElement.querySelector(".orbit-chart-value").textContent,zoomed.valueNode.textContent,"zoom keeps the comparison readout outside the crop");
container.inputs.forEach(input=>input.checked=true);container.inputs[0].fire("change");
assert.ok(zoomed.badge.removed,"changing quantities releases detached charts");
assert.equal(target.charts.find(chart=>chart.key===zoomed.key).viewBox,"350 50 400 115");
assert.equal(target.charts.length,evolutionCount);
assert.ok(target.markup.includes("400000 m")&&target.markup.includes("2025-01-01T00:00:30Z"),"revolution samples retain their own midpoint UTC and intervals");
assert.ok(target.charts.every(chart=>chart.cursor.d==="M776,30V185"),"quantity changes preserve UTC cursor");
container.querySelector("[data-comparison-prev]").fire("click");
assert.equal(controller.snapshot().index,0);
container.querySelector("[data-comparison-cursor]").value=1;container.querySelector("[data-comparison-cursor]").fire("input");
assert.equal(controller.snapshot().index,1);
container.inputs.forEach(input=>input.checked=false);container.inputs[0].fire("change");
assert.equal(target.charts.length,0);assert.ok(target.markup.includes("请勾选"));
container.querySelector("[data-comparison-defaults]").fire("click");
assert.equal(target.charts.length,3);assert.equal(controller.snapshot().index,1);
const fullSelector=container.querySelector("[data-ground-range]");
fullSelector.value="all";fullSelector.fire("change");
assert.equal(controller.snapshot().spaceRange,"recent","the two selectors are independent");
c.a_longitude_deg=[179,-179];c.a_latitude_deg=[1,2];
controller=context.window.OrbitComparison.render(container,result,{view:controller.snapshot()});
assert.equal(controller.snapshot().groundRange,"all","rename preserves an explicit full window");
assert.equal(controller.snapshot().index,1,"rename redraw preserves cursor and quantity selection");
let map=container.querySelector("[data-comparison-ground]");
assert.ok(map.querySelector('[data-ground-colored="a"]').d.includes("M768.000,202.000 M52.000,200.000"),"map breaks across the date line independently of curve extrema");
assert.ok(map.innerHTML.indexOf('data-ground-outline="b"')<map.innerHTML.indexOf('data-ground-colored="a"'),"B's white outline must not erase the solid A line in dash gaps");
assert.ok(map.innerHTML.indexOf('data-ground-dots="b"')<map.innerHTML.indexOf('data-ground-colored="a"'),"dense dots do not hide line styles");
assert.ok(map.innerHTML.indexOf('data-ground-cursor="a"')>map.innerHTML.indexOf('data-ground-dots="b"'),"all cursors are above all paths");
assert.notEqual(map.querySelector('[data-ground-cursor="a"]').r,map.querySelector('[data-ground-cursor="b"]').r,"coincident cursors remain distinguishable");
const ring=map.querySelector('[data-ground-cursor="b"]'),dot=map.querySelector('[data-ground-center="b"]');
assert.match(map.innerHTML,/data-ground-cursor="b"[^>]*stroke-width="1\.25"/);
assert.match(map.innerHTML,/data-ground-center="b"[^>]*fill="#c06e30"/);
for(const key of ["a","b"]){
  assert.ok(map.innerHTML.includes(`data-ground-halo="${key}" fill="white"`));
  assert.ok(map.innerHTML.indexOf(`data-ground-halo="${key}"`)<map.innerHTML.indexOf('data-ground-cursor="a"'));
}
const halo=map.querySelector('[data-ground-halo="b"]');
assert.equal(halo.r,dot.r+1.5);
assert.deepEqual([halo.cx,halo.cy],[ring.cx,ring.cy]);
assert.equal(dot.r,map.querySelector('[data-ground-cursor="a"]').r*4/5);
assert.equal(dot.r,ring.r*4/9);
assert.deepEqual([dot.cx,dot.cy],[ring.cx,ring.cy]);
const originalRadius=dot.r;
c.a_longitude_deg=[1,2];c.a_latitude_deg=[1,2];
assert.ok(map.innerHTML.includes('data-ground-line="b"')&&map.innerHTML.includes('stroke-dasharray="7 3"'));
container.querySelector("[data-ground-in]").fire("click");
assert.equal(controller.snapshot().groundZoom,2);
assert.equal(dot.r,originalRadius/2,"a zoomed center stays the same size on screen");
assert.ok(map.viewBox.endsWith("410 225"),"zoom preserves the viewport center");
const toggle=container.toggles.find(input=>input.value==="b");toggle.checked=false;toggle.fire("change");
assert.equal(map.querySelector('[data-ground-line="b"]').style.display,"none");
assert.equal(map.querySelector('[data-ground-outline="b"]').style.display,"none");
assert.equal(map.querySelector('[data-ground-dots="b"]').style.display,"none");
assert.equal(map.querySelector('[data-ground-cursor="b"]').style.visibility,"hidden");
assert.equal(dot.style.visibility,"hidden");
assert.equal(halo.style.visibility,"hidden");
controller=context.window.OrbitComparison.render(container,result,{view:controller.snapshot()});
assert.equal(controller.snapshot().groundZoom,2);assert.deepEqual(Array.from(controller.snapshot().hiddenTracks),["b"]);
map=container.querySelector("[data-comparison-ground]");
controller.update(0);
map.fire("click");assert.equal(controller.snapshot().index,0,"unlock keeps UTC unchanged");
map.fire("click",{clientX:418,clientY:175});
assert.equal(controller.snapshot().index,1,"map picks the nearest display sample and updates charts");
const beforeDrag=map.viewBox;
map.fire("pointerdown",{clientX:418,clientY:175});
map.fire("pointermove",{clientX:390,clientY:168});
map.fire("pointerup",{clientX:390,clientY:168});
map.fire("click",{clientX:390,clientY:168});
assert.equal(controller.snapshot().index,1,"moving a comparison map does not select a new UTC");
assert.notEqual(map.viewBox,beforeDrag);
const panned=map.viewBox;
controller.update(0);
assert.equal(map.viewBox,panned,"updating UTC preserves the manual comparison viewport");
container.querySelector("[data-ground-reset]").fire("click");
map.fire("pointerdown",{clientX:750,clientY:412});map.fire("pointerup",{clientX:750,clientY:412});
map.fire("click",{clientX:750,clientY:412});
assert.equal(controller.snapshot().index,0,"axis labels outside the ground map are not samples");
assert.ok(!container.markup.includes("放大后跟随 A 游标"));
map.querySelector("image").fire("error");
assert.ok(container.querySelector("[data-comparison-map-note]").textContent.includes("保留经纬网"));
result.reference={kind:"synthetic",source:"<reference>",verification:"user supplied",sha256:"a".repeat(64),samples:2};
for(const panel of context.window.OrbitComparison.panels(result))for(const [key] of panel.curves){
  c[key]=[0,null];
  if(key.includes("_reference_"))result.metrics[key]={valid_samples:1,bias:0,rmse:0,maximum_absolute:0,final:null};
}
result.confounding_controls=["spacecraft"];
controller=context.window.OrbitComparison.render(container,result);
assert.equal(controller.snapshot().groundRange,"recent");
assert.equal(controller.snapshot().spaceRange,"recent");
assert.equal(target.charts.length,2,"reference mode prioritizes residuals");
assert.ok(!container.markup.includes("data-comparison-peak"),"a zero maximum must not suggest a separation");
assert.match(target.markup,/Test B − 参考/);
assert.equal(container.inputs.length,evolutionCount+4);
assert.ok(container.markup.includes("合成验证样本（非观测）")&&container.markup.includes("&lt;reference&gt;"));
assert.ok(container.markup.includes("控制条件存在差异")&&container.markup.includes("不可用"));
assert.ok(!container.markup.includes("NaN")&&!container.markup.includes("Infinity"));
assert.ok(container.markup.includes("WGS84 地固坐标")&&container.markup.includes("未提供速度"));
target.charts[0].fire("click",{clientX:776});
assert.ok(target.charts[0].valueNode.textContent.includes("不可用"));
controller=context.window.OrbitComparison.render(container,result,{single:true});
assert.equal(controller.snapshot().groundRange,"recent");
assert.equal(controller.snapshot().spaceRange,"recent");
assert.equal(target.charts.length,2);assert.equal(container.inputs.length,result.quantities.length+7);
map=container.querySelector("[data-comparison-ground]");
assert.ok(map.innerHTML.includes('data-ground-line="reference"')&&!map.innerHTML.includes('data-ground-line="b"'),"single assessment maps A and reference only");
assert.match(map.innerHTML,/data-ground-center="reference"[^>]*fill="#7962b1"/);
container.querySelector("[data-comparison-play]").fire("click");
tick();
assert.equal(controller.snapshot().index,1);
assert.equal(map.querySelector('[data-ground-center="reference"]').style.visibility,"hidden","a missing reference position has no marker");
assert.equal(timer,null);
assert.ok(!target.markup.includes("Test B")&&!container.markup.includes("B − 参考")&&!container.markup.includes("RTN 分量"),"single assessment does not duplicate B or show zero A-B differences");
const overlay=container.inputs.find(input=>input.value==="altitude_m");overlay.checked=true;overlay.fire("change");
assert.ok(target.markup.includes('stroke="#7962b1"'),"reference keeps purple in single assessment");
let spaceUpdates=[],active=[],disposed=0;
context.window.OrbitComparison3D={create:()=>({update:(...args)=>spaceUpdates.push(args),setActive:value=>active.push(value),dispose:()=>disposed++,snapshot:()=>({spaceZoom:2}),zoom(){}})};
const long=structuredClone(result);long.reference=null;long.shared_samples=250;
long.columns.elapsed_s=Array.from({length:25},(_,i)=>i*10);
long.columns.time_utc=long.columns.elapsed_s.map(t=>new Date(Date.UTC(2025,0,1,0,0,t)).toISOString());
for(const key of Object.keys(long.columns))if(!["time_utc","elapsed_s"].includes(key))long.columns[key]=long.columns.elapsed_s.map(i=>key.endsWith("longitude_deg")?i/10:1);
long.columns.difference_longitude_deg=Array(25).fill(1e-8);long.columns.difference_latitude_deg=Array(25).fill(-2e-8);
long.track_max_gap_s={a:2,b:2};
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const loadRecent=async index=>{
  const at=long.columns.elapsed_s[index],stop=Math.min(250,Math.max(100,at+1)),start=Math.max(0,stop-100);
  const times=Array.from({length:stop-start},(_,i)=>start+i);
  return {start_index:start,stop_index:stop,total:250,cursor_index:at-start,columns:{elapsed_s:times,a_longitude_deg:times.map(t=>t/10),a_latitude_deg:times.map(()=>1),b_longitude_deg:times.map(t=>t/10),b_latitude_deg:times.map(()=>1)}};
};
let pages=[],recentCalls=[];
const loadPage=async offset=>{
  pages.push(offset);
  const times=Array.from({length:Math.min(120,250-offset)},(_,i)=>offset+i);
  return {offset,total:250,columns:{elapsed_s:times,a_longitude_deg:times.map(t=>t/10),a_latitude_deg:times.map(()=>1),b_longitude_deg:times.map(t=>t/10),b_latitude_deg:times.map(()=>1)}};
};
controller=context.window.OrbitComparison.render(container,long,{active:true,loadPage,loadRecent:i=>{recentCalls.push(i);return loadRecent(i);}});
const groundRange=container.querySelector("[data-ground-range]"),spaceRange=container.querySelector("[data-space-range]");
await flush();
assert.equal(groundRange.value,"recent");assert.equal(spaceRange.value,"recent");
assert.deepEqual(recentCalls,[0],"both defaults share one request");
assert.deepEqual(pages,[],"no upfront fetch of full tracks");
assert.equal(spaceUpdates.at(-1)[3].columns.elapsed_s.length,100);
map=container.querySelector("[data-comparison-ground]");
assert.equal((map.querySelector('[data-ground-dots="a"]').d.match(/M/g)||[]).length,100,"at the beginning, forward-fill exactly 100 displayed map points");
const play=container.querySelector("[data-comparison-play]"),speed=container.querySelector("[data-comparison-speed]");
const wait=container.querySelector("[data-comparison-wait]"),slider=container.querySelector("[data-comparison-cursor]");
assert.equal(speed.value,"samples");play.fire("click");
assert.equal(timer.interval,200);assert.equal(play.textContent,"暂停");
tick();assert.equal(controller.snapshot().index,0,"hold both projections while the next window is pending");
await flush();tick();
assert.equal(controller.snapshot().index,1);assert.equal(spaceUpdates.at(-1)[0],1);
assert.equal(spaceUpdates.at(-1)[3].cursor_index,10);
assert.equal(map.querySelector('[data-ground-center="b"]').cx,map.querySelector('[data-ground-cursor="b"]').cx);
assert.match(container.querySelector("[data-ground-readout]").textContent,/1\.00000000/);
assert.ok(container.querySelector("[data-comparison-time]").textContent.includes(long.columns.time_utc[1]));
play.fire("click");assert.equal(timer,null);assert.equal(play.textContent,"播放");
await flush();speed.value="1";speed.fire("change");play.fire("click");tick(5000);
assert.equal(wait.textContent,"距下一点 5 秒");
speed.value="10";speed.fire("change");tick(500);
assert.equal(controller.snapshot().index,2,"changing speed keeps elapsed simulation time");
slider.value="15";slider.fire("input");await flush();tick(100);
assert.equal(controller.snapshot().index,15,"seeking resets elapsed simulation time");
assert.equal(wait.textContent,"距下一点 1 秒");
controller.setActive(false);assert.equal(timer,null);assert.equal(wait.hidden,true);
controller.setActive(true);
controller.update(15);await flush();assert.ok(container.querySelector("[data-ground-window]").textContent.includes("52–151"));
controller.update(24);await flush();assert.ok(container.querySelector("[data-ground-window]").textContent.includes("142–241"));
spaceRange.value="all";spaceRange.fire("change");await flush();
assert.equal(controller.snapshot().groundRange,"recent");assert.equal(controller.snapshot().spaceRange,"all");
assert.equal(spaceUpdates.at(-1)[3].columns.elapsed_s.length,250);
groundRange.value="all";groundRange.fire("change");
assert.deepEqual(pages,[0,120,240],"both full tracks share paged geometry");
assert.equal(map.querySelector('[data-ground-dots="a"]').d.match(/M/g).length,250);
assert.equal(controller.snapshot().index,24);
groundRange.value="recent";groundRange.fire("change");
spaceRange.value="recent";spaceRange.fire("change");
assert.equal(controller.snapshot().spaceRange,"recent");assert.equal(spaceUpdates.at(-1)[1],"recent");
assert.ok(container.querySelector("[data-comparison-separation]").textContent.includes("1.00000e-8"),"small angular separation is visible even when paths overlap");
assert.ok(container.querySelector("[data-ground-readout]").textContent.includes("24.00000000"),"geographic coordinates retain eight decimal places");
container.querySelector("[data-ground-focus]").fire("click");
assert.equal(controller.snapshot().groundZoom,64,"fit near-coincident positions at the map zoom limit");
assert.equal(controller.snapshot().index,24);
assert.ok(container.querySelector("[data-ground-delta]").textContent.includes("1.00000e-8"));
assert.equal(spaceUpdates.at(-1)[3].start_index,141,"returning to recent after loading all finds the exact original UTC");
controller=context.window.OrbitComparison.render(container,long,{view:controller.snapshot(),active:false,loadRecent});
assert.equal(controller.snapshot().groundRange,"recent");assert.equal(controller.snapshot().spaceRange,"recent");
controller.setActive(true);
assert.equal(container.querySelector("[data-comparison-speed]").value,"10");
container.querySelector("[data-comparison-play]").fire("click");
assert.equal(controller.snapshot().index,0,"replay returns to the first shared UTC");
controller.setActive(false);assert.equal(timer,null);
controller.setActive(true);container.querySelector("[data-comparison-play]").fire("click");
controller.dispose();assert.equal(timer,null,"discarded comparisons stop playback");
assert.ok(target.charts.every(chart=>chart.badge.removed),"closing a comparison releases every chart");
assert.deepEqual(active.slice(-4),[false,true,false,true]);assert.equal(disposed,1);
const one={...long,shared_samples:1,columns:{...long.columns,elapsed_s:[0],time_utc:[long.start_utc]}};
controller=context.window.OrbitComparison.render(container,one);
assert.equal(container.querySelector("[data-comparison-play]").disabled,true);
controller.dispose();
let loaded=[],resolvers=new Map(),changes=0;
const loader=context.window.OrbitPlots.createRecentWindowLoader(i=>new Promise(resolve=>{loaded.push(i);resolvers.set(i,resolve);}),()=>changes++);
loader.request(0);loader.request(1);loader.request(2);
assert.deepEqual(loaded,[0],"rapid cursor changes share one pending request");
resolvers.get(0)({display_index:0});await flush();
assert.deepEqual(loaded,[0,2],"only the newest queued cursor is requested");assert.equal(changes,0,"stale response never redraws an older UTC");
resolvers.get(2)({display_index:2});await flush();assert.equal(changes,1);assert.equal(loader.get(2).display_index,2);
loader.request(3);loader.dispose();resolvers.get(3)({display_index:3});await flush();assert.equal(changes,1,"disposed views ignore late raw windows");
const failed=context.window.OrbitPlots.createRecentWindowLoader(async()=>{throw new Error("expired fixture");},()=>changes++);
failed.request(0);await flush();assert.equal(failed.error(0),"expired fixture");assert.equal(failed.get(0),undefined);failed.dispose();
const windows=context.window.OrbitPlots.createTrackWindows;
const damaged=windows({columns:long.columns,total:250,loadPage:async offset=>({...await loadPage(offset),total:100})},()=>{});
damaged.read("all",0);await flush();
assert.match(damaged.read("all",0).status,/读取失败/);
assert.equal(damaged.read("all",0).raw,undefined,"no silently truncated full track");
damaged.dispose();
let latePages=0,lateDraws=0;
const stale=windows({columns:long.columns,total:250,loadPage:offset=>{latePages++;return loadPage(offset);}},()=>lateDraws++);
stale.read("all",0);stale.dispose();await flush();
assert.equal(latePages,1);assert.equal(lateDraws,0,"a disposed comparison stops paging and drawing");
console.log("13 check groups passed: quantity catalog; circle UTC; escaped provenance/statistics; shared UTC; selection; reference residuals; single assessment; map date-line/styles; zoom/visibility/click; map fallback; independent 100-point windows/start/middle/end; small angular separation; 3D lifecycle/state retention");
console.log("2 regression groups passed: raw 100 points despite sparse curve nodes; request coalescing, stale responses, disposal and explicit errors");
console.log("Comparison playback passed: centered dots, visibility, prefetch, synchronization, seek, speed, pause, replay and disposal");

})().catch(error=>{console.error(error);process.exitCode=1;});
