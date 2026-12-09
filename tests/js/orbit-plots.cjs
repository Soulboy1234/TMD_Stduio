"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const context = {window:{}};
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
const rho = plots.chartMarkup(data,density);
assert.ok(rho.includes("log10") && rho.includes("M74.000,182.000 M776.000,36.000"));
assert.ok(!rho.includes("NaN") && !rho.includes("Infinity"));
assert.ok(plots.chartMarkup(data,plots.quantities.find(q=>q.key==="drag_work_j_kg")).includes("未计算"));
const constant = plots.chartMarkup({...data,altitude_m:[4,4,4,4]},altitude);
assert.ok(constant.includes("74.000,105.000") && !constant.includes("NaN"));
assert.equal(plots.quantities.length,10);
assert.ok(plots.quantities.filter(q=>q.checked).length>1);

class SVG {
  constructor(key) {this.dataset={orbitChart:key};this.listener=null;this.cursor={setAttribute:(name,value)=>{this.lastCursor=value;}};this.value={};}
  querySelector(selector) {return selector==="[data-chart-cursor]"?this.cursor:this.value;}
  addEventListener(_,listener) {this.listener=listener;}
  getBoundingClientRect() {return {left:0,width:800};}
}
const container = {
  set innerHTML(markup) {
    this.markup=markup;
    this.charts=Array.from(markup.matchAll(/data-orbit-chart="([^"]+)"/g),match=>new SVG(match[1]));
  },
  querySelectorAll(){return this.charts;},
};
let picked = null;
const view = plots.createCharts(container,data,["density_kg_m3","altitude_m"],index=>picked=index);
assert.equal(container.charts.length,2);
view.update(1);
assert.ok(container.charts.every(chart=>chart.lastCursor==="M81.02,30V185"));
container.charts[1].listener({clientX:74+702*.9});
assert.equal(picked,2);
plots.createCharts(container,data,[],()=>{});
assert.equal(container.charts.length,0);
assert.ok(container.markup.includes("勾选"));
console.log("6 checks passed: offline map/ticks/dateline; nearest UTC; independent axes/gaps; constants/missing; multiselect; shared cursor/click");
