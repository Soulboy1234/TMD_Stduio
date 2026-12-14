"use strict";
// Synthetic group metadata only. No numerical model or network calls.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const script = fs.readFileSync(path.join(__dirname, "../../src/thermodensity/web/static/app.js"), "utf8");
const picker = {
  options: [],
  replaceChildren() { this.options = []; this.value = ""; },
  add(option) { this.options.push(option); },
};
const elements = {
  output: { selectedIndex: 0, options: [{ textContent: "Synthetic" }] },
  "density-group": picker, "density-title": {}, "density-switch": {}, "density-delete": {},
};
const groups = [
  { kind: "grid", id: "new" }, { kind: "grid", id: "old" },
  { kind: "series", id: "point" },
  { kind: "section", axis: "latitude", id: "lat" },
  { kind: "section", axis: "longitude", id: "lon" },
];
const state = {};
let delay;
const context = vm.createContext({
  S: state, $: id => elements[id],
  Option: function(label, value) { this.value = value; },
  renderSimulation() {}, updateOutputVisibility() {}, toast: assert.fail,
  async api(url, body) {
    if (url === "/api/results/select") return groups.find(g => g.id === body.result_id);
    if (url === "/api/results?page=simulation") return groups[0];
    const kind = url.split("=")[1];
    if (kind === "series" && delay) await delay;
    return { current_id: "new", results: groups.filter(g => g.kind === kind) };
  },
});
vm.runInContext(script.slice(script.indexOf("const densitySelections"), script.indexOf("function driverFillNote")), context);
function show(value) {
  elements.output.value = value;
  return context.refreshResults();
}
(async () => {
  await context.refreshResults("simulation");
  assert.equal(elements.output.value, "global_grid");
  assert.equal(picker.value, "new");
  picker.value = "old";
  context.updateDensityButtons();
  assert.equal(elements["density-delete"].disabled, true);
  assert.equal(elements["density-switch"].disabled, false);
  await context.refreshResults("", "old");
  for (const [output, id] of [["time_series", "point"], ["longitude_time", "lon"], ["latitude_time", "lat"]]) {
    await show(output);
    assert.deepEqual(picker.options.map(o => o.value), [id]);
    assert.equal(state.results.id, id);
  }
  await show("global_grid");
  assert.equal(state.results.id, "old");
  let release;
  delay = new Promise(resolve => { release = resolve; });
  const late = show("time_series");
  await show("latitude_time");
  release();
  await late;
  assert.equal(state.results.id, "lat");
  groups.pop();
  await show("longitude_time");
  assert.equal(state.results, null);
  assert.equal(elements["density-delete"].disabled, true);
  console.log("Density output, group switching, stale response and empty panel checks passed");
})();
