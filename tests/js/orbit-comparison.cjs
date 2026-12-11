"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const context = {window:{}};
for(const file of ["orbit-plots.js","orbit-comparison.js"]){
  vm.runInNewContext(fs.readFileSync(path.resolve(__dirname,"../../src/thermodensity/web/static",file),"utf8"),context);
}
class Node {
  constructor(){this.listeners={};this.value="";}
  addEventListener(type,listener){this.listeners[type]=listener;}
  fire(type,event={}){this.listeners[type]?.(event);}
  setAttribute(key,value){this[key]=value;}
}
class Chart extends Node {
  constructor(key){super();this.key=key;this.cursor=new Node();this.valueNode=new Node();}
  querySelector(selector){return selector==="[data-chart-cursor]"?this.cursor:this.valueNode;}
  getBoundingClientRect(){return {left:0,width:800};}
}
const target={
  set innerHTML(markup){this.markup=markup;this.charts=Array.from(markup.matchAll(/data-comparison-chart="([^"]+)"/g),m=>new Chart(m[1]));},
  querySelectorAll(){return this.charts;},
};
const container={
  set innerHTML(markup){
    this.markup=markup;this.nodes=new Map();
    for(const key of ["cursor","time","prev","next","defaults"])this.nodes.set(`[data-comparison-${key}]`,new Node());
    this.nodes.set("[data-comparison-charts]",target);
    this.inputs=Array.from(markup.matchAll(/<input type="checkbox" data-comparison-quantity value="([^"]+)" (checked)?/g),m=>Object.assign(new Node(),{value:m[1],checked:!!m[2]}));
  },
  querySelectorAll(){return this.inputs;},
  querySelector(selector){return this.nodes.get(selector);},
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
let controller=context.window.OrbitComparison.render(container,result);
assert.equal(target.charts.length,3,"show only the principal evolution curves by default");
assert.equal(container.inputs.length,12,"all original quantities remain selectable");
assert.ok(container.markup.includes("&lt;script&gt;unsafe&lt;/script&gt;")&&!container.markup.includes("<script>"));
assert.ok(container.markup.includes("均值 / 偏差")&&container.markup.includes("RMSE"));
assert.ok(container.markup.includes("各自轨道的密度背景")&&container.markup.includes("非环境控制条件一致"));
assert.ok(target.markup.includes("A · &lt;script&gt;unsafe&lt;/script&gt;"),"legend uses escaped saved names");
target.charts[0].fire("click",{clientX:776});
assert.ok(container.querySelector("[data-comparison-time]").textContent.includes(c.time_utc[1]));
assert.ok(target.charts.every(chart=>chart.cursor.d==="M776,30V185"));
assert.equal(container.querySelector("[data-comparison-cursor]").value,1);
container.inputs.forEach(input=>input.checked=true);container.inputs[0].fire("change");
assert.equal(target.charts.length,12);
assert.ok(target.charts.every(chart=>chart.cursor.d==="M776,30V185"),"quantity changes preserve UTC cursor");
container.querySelector("[data-comparison-prev]").fire("click");
assert.equal(controller.snapshot().index,0);
container.querySelector("[data-comparison-cursor]").value=1;container.querySelector("[data-comparison-cursor]").fire("input");
assert.equal(controller.snapshot().index,1);
container.inputs.forEach(input=>input.checked=false);container.inputs[0].fire("change");
assert.equal(target.charts.length,0);assert.ok(target.markup.includes("请勾选"));
container.querySelector("[data-comparison-defaults]").fire("click");
assert.equal(target.charts.length,3);assert.equal(controller.snapshot().index,1);
controller=context.window.OrbitComparison.render(container,result,{view:controller.snapshot()});
assert.equal(controller.snapshot().index,1,"rename redraw preserves cursor and quantity selection");
result.reference={kind:"synthetic",source:"<reference>",verification:"user supplied",sha256:"a".repeat(64),samples:2};
for(const panel of context.window.OrbitComparison.panels(result))for(const [key] of panel.curves){
  c[key]=[0,null];
  if(key.includes("_reference_"))result.metrics[key]={valid_samples:1,bias:0,rmse:0,maximum_absolute:0,final:null};
}
result.confounding_controls=["spacecraft"];
controller=context.window.OrbitComparison.render(container,result);
assert.equal(target.charts.length,2,"reference mode prioritizes residuals");
assert.equal(container.inputs.length,16);
assert.ok(container.markup.includes("合成验证样本（非观测）")&&container.markup.includes("&lt;reference&gt;"));
assert.ok(container.markup.includes("控制条件存在差异")&&container.markup.includes("不可用"));
assert.ok(!container.markup.includes("NaN")&&!container.markup.includes("Infinity"));
assert.ok(container.markup.includes("WGS84 地固坐标")&&container.markup.includes("未提供速度"));
target.charts[0].fire("click",{clientX:776});
assert.ok(target.charts[0].valueNode.textContent.includes("不可用"));
context.window.OrbitComparison.render(container,result,{single:true});
assert.equal(target.charts.length,2);assert.equal(container.inputs.length,8);
assert.ok(!container.markup.includes("B − 参考")&&!container.markup.includes("RTN 分量"),"single assessment does not duplicate B or show zero A-B differences");
const overlay=container.inputs.find(input=>input.value==="altitude_m");overlay.checked=true;overlay.fire("change");
assert.ok(target.markup.includes('stroke="#7962b1"'),"reference keeps purple in single assessment");
console.log("7 check groups passed: principal/selectable evolution curves; escaped saved names/provenance; shared UTC navigation; quantity/rename cursor retention; reference residuals and missing values; single assessment; stable reference color");
