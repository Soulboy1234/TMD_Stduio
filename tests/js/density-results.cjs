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

// Replay the actual comparison and sampling handlers with two independent tabs.
async function checkGridViews() {
  const rows = { innerHTML: "" };
  const nodes = new Map();
  const get = key => {
    if (!nodes.has(key)) nodes.set(key, { value: "", querySelector: () => rows });
    return nodes.get(key);
  };
  const S = {
    densityId: "saved-grid",
    map: { view: "1", projection: "plate_carree", scale: "linear" },
    compare: { a: "group:B", b: "group:A", view: "diff:absolute",
      projection: "plate_carree", scale: "log10" },
  };
  const requests = [];
  let release;
  const browser = vm.createContext({
    S, $: get, mapToken: 0, densityRevision: 0, URLSearchParams, hideGlobe() {}, toast: assert.fail,
    escapeHtml: String,
    async api(url, body) {
      requests.push({ url, body });
      if (body) {
        await new Promise(resolve => { release = resolve; });
        return { message: "old", rows: [["old"]], sample_run_ids: body.sample_run_ids };
      }
      return { image: "mock", diagnostics: [], sample_run_ids: ["id-B", "id-A"] };
    },
  });
  vm.runInContext(script.slice(script.indexOf("async function loadMap("), script.indexOf("function sampleCenter(")), browser);
  vm.runInContext(script.slice(script.indexOf("async function samplePoint("), script.indexOf("function mapClick(")), browser);
  await browser.loadMap("comparison");
  const query = new URL(requests[0].url, "http://localhost").searchParams;
  assert.equal(query.get("a"), "group:B");
  assert.equal(query.get("b"), "group:A");
  const late = browser.samplePoint(5, 20, "comparison");
  assert.deepEqual([...requests[1].body.sample_run_ids], ["id-B", "id-A"]);
  [S.compare.a, S.compare.b] = [S.compare.b, S.compare.a];
  const changing = browser.loadMap("comparison");
  assert.equal(get("comparison-sample").disabled, true, "wait for new sample IDs before enabling lookup");
  await changing;
  assert.equal(get("comparison-sample").disabled, false);
  release();
  await late;
  assert.equal(get("comparison-table").hidden, true);
  assert.equal(get("comparison-sample-message").textContent, "");
  await browser.loadMap("simulation");
  assert.equal(new URL(requests.at(-1).url, "http://localhost").searchParams.get("result_id"), "saved-grid");
  Object.assign(browser, {
    renderComparisonAnalysis() {}, fillResultSelect() {}, fillViewSelect() {},
    async api(url) {
      assert.equal(url, "/api/library?kind=grid"); // no request for an unrelated latest pair
      return { results: [] };
    },
  });
  vm.runInContext(script.slice(script.indexOf("async function loadComparisonGrid("), script.indexOf("async function loadComparisonSeries(")), browser);
  await browser.loadComparisonGrid();
  assert.match(get("comparison-diagnostics").textContent, /已失效/);
  assert.equal(S.compare.meta, null);
  assert.equal(get("comparison-sample").disabled, true, "an expired pair cannot be sampled");
  console.log("Explicit flat-map pair, retained group, sample identity, expiry and late reply checks passed");
}
checkGridViews().catch(error => { console.error(error); process.exitCode = 1; });

// VM harness for the actual event bindings. Requests finish in the order chosen by each test.
function controls(S) {
  const nodes = {};
  const $ = name => nodes[name] ||= {
    value: "", style: {}, classList: { add() {}, remove() {} },
    addEventListener(event, fn) { this[event] = fn; },
  };
  const browser = vm.createContext({
    S, $, URLSearchParams, window: {}, document: { querySelectorAll: () => [] },
    updateDensityButtons() {}, clearTimeout() {}, setTimeout() {}, toast: assert.fail,
  });
  const include = (from, to) => vm.runInContext(script.slice(script.indexOf(from), script.indexOf(to)), browser);
  return { $, browser, include };
}

async function checkQuickSwap() {
  const S = { compare: { a: "g:A", b: "g:B", kind: "grid", view: "both", projection: "plate_carree" } };
  const { $, browser, include } = controls(S);
  let release;
  const waiting = new Promise(resolve => { release = resolve; });
  const maps = [];
  let analysis;
  Object.assign(browser, {
    mapToken: 0, hideGlobe() {},
    fillResultSelect(el, entries, selected) { el.value = selected; },
    fillViewSelect(el, views, selected) { el.value = selected; },
    renderComparisonAnalysis(value) { analysis = value; },
    async api(path) {
      const url = new URL(path, "http://localhost");
      if (url.pathname === "/api/library") {
        await waiting;
        return { results: [{ id: "g", models: [{ model_id: "A" }, { model_id: "B" }] }] };
      }
      const { a, b, view, scale } = Object.fromEntries(url.searchParams);
      if (url.pathname === "/api/results") return { selection: { a, b }, views: [{}], analysis: [a, b] };
      assert.equal(url.pathname, "/api/map");
      maps.push([a, b, view, scale]);
      return { image: "mock", diagnostics: [], sample_run_ids: [a,b] };
    },
  });
  include("async function loadMap(", "function sampleCenter(");
  include("async function loadComparison()", "function fillResultSelect(");
  include("async function loadComparisonGrid(", "async function loadComparisonSeries(");
  include('$("comparison-swap").addEventListener(', '$("comparison-series-scale").addEventListener(');
  $("comparison-a").value = S.compare.a;
  $("comparison-b").value = S.compare.b;
  $("comparison-swap").click();
  $("comparison-view").value = "diff:absolute";
  $("comparison-view").change();
  $("comparison-projection").value = "plate_carree";
  $("comparison-scale").value = "linear";
  $("comparison-apply").click();
  release();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual([$("comparison-a").value, $("comparison-b").value], ["g:B", "g:A"]);
  assert.deepEqual(analysis, ["g:B", "g:A"]);
  assert.deepEqual(maps, [["g:B", "g:A", "diff:absolute", "linear"]]);
}

async function checkExportControls() {
  const S = {};
  const { $, browser, include } = controls(S);
  let release, message;
  const running = { id: "first", kind: "export", status: "running", stage: "pending", message: "export" };
  Object.assign(browser, {
    status(value) { message = value; },
    async api(path) {
      if (path === "/api/job/cancel") return new Promise(resolve => { release = resolve; });
      return { job: { ...running, status: "cancelled", message: "cancelled" } };
    },
  });
  include("function updateBusy(", "const densitySelections");
  include('$("cancel").addEventListener(', '$("manual-file").addEventListener(');
  await browser.trackJob({ ...running, stage: "committing" });
  assert.equal($("cancel").disabled, true);
  $("export-status").textContent = "old export";
  await browser.trackJob(running);
  assert.equal($("export-status").textContent.includes("old export"), false);
  const pending = $("cancel").click();
  assert.equal($("cancel").disabled, true);
  await browser.pollJob(running.id);
  assert.equal(message, "cancelled");
  assert.match($("export-status").textContent, /已取消/);
  await browser.trackJob({ ...running, id: "next", message: "new export" });
  release({ ...running, message: "old cancellation" });
  await pending;
  assert.equal(message, "new export");
  assert.equal($("cancel").disabled, false);

  // A job from another tab can replace the old one before the final poll.
  browser.api = async () => ({ job: null });
  browser.toast = () => {};
  await browser.pollJob("next");
  assert.equal($("start").disabled, false);
  assert.equal($("cancel").disabled, true);
  assert.match($("export-status").textContent, /无法确认/);
}

Promise.all([checkQuickSwap(), checkExportControls()]).then(() => {
  console.log("Rapid swap/view/apply and export publication/cancellation checks passed");
}).catch(error => { console.error(error); process.exitCode = 1; });
