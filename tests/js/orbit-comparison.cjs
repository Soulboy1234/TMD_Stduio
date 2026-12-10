"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const context = {window:{}};
for(const file of ["orbit-plots.js","orbit-comparison.js"]){
  vm.runInNewContext(fs.readFileSync(path.resolve(__dirname,"../../src/thermodensity/web/static",file),"utf8"),context);
}
class Chart {
  constructor(key){this.key=key;this.cursor={setAttribute:(_,value)=>this.lastCursor=value};this.value={};}
  querySelector(selector){return selector==="[data-chart-cursor]"?this.cursor:this.value;}
  addEventListener(_,listener){this.listener=listener;}
  getBoundingClientRect(){return {left:0,width:800};}
}
const container={
  time:{},
  set innerHTML(markup){this.markup=markup;this.charts=Array.from(markup.matchAll(/data-comparison-chart="([^"]+)"/g),m=>new Chart(m[1]));},
  querySelectorAll(){return this.charts;},
  querySelector(){return this.time;},
};
const c={elapsed_s:[0,60],time_utc:["2025-01-01T00:00:00+00:00","2025-01-01T00:01:00+00:00"]};
const result={
  columns:c,runs:[{name:"<script>unsafe</script>",model:"synthetic",status:"completed"},{name:"B",model:"synthetic",status:"completed"}],
  source_samples:[2,2],shared_samples:2,start_utc:c.time_utc[0],end_utc:c.time_utc[1],
  confounding_controls:[],different_controls:["environment"],density_only_controls:true,
  warnings:["synthetic test"],metrics:{},metric_method:"full shared samples",alignment:"exact UTC",display_sampling:"display only",breaks:{},
};
for(const panel of context.window.OrbitComparison.panels(result)){
  for(const [key] of panel.curves)c[key]=[1,2];
  if(panel.curves.length===1)result.metrics[panel.key]={valid_samples:2,bias:1.5,rmse:Math.sqrt(2.5),maximum_absolute:2,final:2};
}
context.window.OrbitComparison.render(container,result);
assert.equal(container.charts.length,12);
assert.ok(container.markup.includes("&lt;script&gt;unsafe&lt;/script&gt;")&&!container.markup.includes("<script>"));
assert.ok(container.markup.includes("均值 / 偏差")&&container.markup.includes("RMSE"));
assert.ok(container.markup.includes("各自轨道的密度背景")&&container.markup.includes("非环境控制条件一致"));
container.charts[0].listener({clientX:776});
assert.ok(container.time.textContent.includes(c.time_utc[1]));
assert.ok(container.charts.every(chart=>chart.lastCursor==="M776,30V185"));
result.reference={kind:"synthetic",source:"<reference>",verification:"user supplied",sha256:"a".repeat(64),samples:2};
for(const panel of context.window.OrbitComparison.panels(result))for(const [key] of panel.curves){
  c[key]=[0,null];
  if(key.includes("_reference_"))result.metrics[key]={valid_samples:1,bias:0,rmse:0,maximum_absolute:0,final:null};
}
result.confounding_controls=["spacecraft"];
context.window.OrbitComparison.render(container,result);
assert.equal(container.charts.length,16);
assert.ok(container.markup.includes("合成验证样本（非观测）")&&container.markup.includes("&lt;reference&gt;"));
assert.ok(container.markup.includes("控制条件存在差异")&&container.markup.includes("不可用"));
assert.ok(!container.markup.includes("NaN")&&!container.markup.includes("Infinity"));
assert.ok(container.markup.includes("WGS84 地固坐标")&&container.markup.includes("未提供速度"));
console.log("3 checks passed: evolution overlays/metrics/escaped provenance; shared comparison cursor; explicit synthetic reference and missing residuals");
