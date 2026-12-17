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
const state = {bootstrap: {workspace_id:"fixture"}};
for (const group of groups) {
  group.workspace_id = state.bootstrap.workspace_id;
  group.result_id = group.id;
  group.fields = group.models = [{run_id: `run-${group.id}`}];
}
const requests = [];
let delay;
const context = vm.createContext({
  S: state, $: id => elements[id],
  Option: function(label, value) { this.value = value; },
  renderSimulation() {}, updateOutputVisibility() {}, toast: assert.fail,
  async api(url, body) {
    requests.push(url);
    if (url === "/api/results/select") return groups.find(g => g.id === body.result_id);
    const kind = url.split("=")[1];
    if (kind === "series" && delay) await delay;
    return { workspace_id: "fixture", current_id: "new", results: groups.filter(g => g.kind === kind) };
  },
});
vm.runInContext(script.slice(script.indexOf("const densitySelections"), script.indexOf("function driverFillNote")), context);
function show(value) {
  elements.output.value = value;
  return context.refreshResults();
}
(async () => {
  const modes = [["time_series", "point"], ["longitude_time", "lon"], ["latitude_time", "lat"]];
  for (const [output, ...ids] of [["global_grid", "new", "old"], ...modes]) {
    await show(output);
    assert.deepEqual(picker.options.map(o => o.value), ["", ...ids]);
    assert.equal(picker.value, "");
    assert.equal(state.results, null);
    assert.equal(picker.disabled, false);
    assert.equal(elements["density-delete"].disabled, true);
    assert.equal(elements["density-switch"].disabled, true);
  }
  assert.ok(requests.every(url => url.startsWith("/api/library?")));
  // A just-finished job should switch to its own output and show that result.
  await context.refreshResults({completed: groups[0]});
  assert.equal(elements.output.value, "global_grid");
  assert.equal(picker.value, "new");
  picker.value = "old";
  context.updateDensityButtons();
  assert.equal(elements["density-delete"].disabled, true);
  assert.equal(elements["density-switch"].disabled, false);
  await context.refreshResults({requestedId:"old"});
  for (const [output, id] of modes) {
    await show(output);
    assert.equal(state.results, null);
    await context.refreshResults({requestedId:id});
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
  // A stale completion must not fall back to the shared current_id or
  // activate another group, even if the ID is still present after a restart.
  const errors = [];
  context.toast = message => errors.push(message);
  const before = requests.length;
  for (const change of [{result_id:""}, {workspace_id:"previous"}, {fields:[]},
    {fields:[{run_id:"run-new"}]}, {result_id:"expired"}]) {
    const result = {...groups[1], ...change};
    await context.refreshResults({completed:result});
    assert.equal(state.results, null);
    assert.equal(state.densityId, "");
    assert.equal(elements["density-delete"].disabled, true);
    assert.match(errors.pop(), /失效|变更|不匹配/);
  }
  assert.ok(requests.slice(before).every(url => url.startsWith("/api/library?")));
  await context.refreshResults({requestedId:"old"});
  groups.splice(1, 1);
  await show("global_grid");
  assert.equal(state.results, null, "removing a selected group must not select its neighbour");
  assert.equal(picker.disabled, false);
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
  await browser.loadComparisonGrid();
  assert.equal(get("comparison-empty").hidden, false);
  browser.api = async url => {
    assert.equal(url, "/api/library?kind=grid");
    return {results: [{id: "g", models: [{model_id: "B"}]}]};
  };
  S.compare.b = "g:B";
  await browser.loadComparisonGrid();
  assert.equal(S.compare.b, "g:B", "choosing B first must not invent an A");
  assert.equal(get("comparison-empty").hidden, false);
  console.log("Explicit flat-map pair, retained group, sample identity, expiry and late reply checks passed");
}
checkGridViews().catch(error => { console.error(error); process.exitCode = 1; });

// VM harness for the actual event bindings. Requests finish in the order chosen by each test.
function controls(S) {
  const nodes = {};
  const $ = name => nodes[name] ||= {
    value: "", style: {}, classList: { add() {}, remove() {} }, replaceChildren() {},
    addEventListener(event, fn) { this[event] = fn; },
  };
  const browser = vm.createContext({
    S, $, URLSearchParams, window: {}, document: { querySelectorAll: () => [] },
    updateDensityButtons() {}, clearTimeout() {}, setTimeout() {}, toast: assert.fail,
  });
  const include = (from, to) => vm.runInContext(script.slice(script.indexOf(from), script.indexOf(to)), browser);
  return { $, browser, include };
}

async function checkEmptyComparisons() {
  const S = { compare: { series: [], section: [] } };
  const { $, browser, include } = controls(S);
  const entries = ["new", "old"].map(id => ({ id, models: [{ model_id: "A" }] }));
  Object.assign(browser, {
    mapToken: 0,
    async api(url) {
      assert.match(url, /^\/api\/library\?kind=(series|section)$/);
      return { results: entries };
    },
    fillModelSelect() {}, renderResultPicker() {}, renderDeviationAnalysis() {},
  });
  include("function fillComparisonModels(", "function renderResultPicker(");
  include("async function loadComparisonSeries(", "let perturbViewport;");
  for (const kind of ["series", "section"]) {
    const load = kind === "series" ? browser.loadComparisonSeries : browser.loadComparisonSection;
    await load();
    assert.equal(S.compare[kind].length, 0);
    assert.equal($(`comparison-${kind}-empty`).hidden, false);
    assert.equal($(`comparison-${kind}-image`).hidden, true);
    S.compare[kind] = ["expired"];
    S.compare[kind + "A"] = "expired:A";
    await load();
    assert.equal(S.compare[kind].length, 0);
    assert.equal(S.compare[kind + "A"], "");
  }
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
  include('$("cancel").addEventListener(', '$("map-projection").addEventListener(');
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
  let orbitState = "running";
  browser.window.OrbitUI = {jobProgress(job) { orbitState = job.status; }};
  browser.api = async () => ({ job: null });
  browser.toast = () => {};
  await browser.pollJob("next");
  assert.equal($("start").disabled, false);
  assert.equal($("cancel").disabled, true);
  assert.match($("export-status").textContent, /无法确认/);
  assert.equal(orbitState, "unknown", "other views release the lost task");
}

Promise.all([checkEmptyComparisons(), checkQuickSwap(), checkExportControls()]).then(() => {
  console.log("Empty comparisons, rapid swap/view/apply and export publication/cancellation checks passed");
}).catch(error => { console.error(error); process.exitCode = 1; });

// Simulate transport errors and arbitrary response order, without waiting in real time.
async function checkPolling() {
  const S = {};
  const { $, browser, include } = controls(S);
  const running = { id: "one", kind: "result_download", status: "running", message: "working" };
  const done = { ...running, status: "completed", result: { download_url: "first.zip" } };
  const timers = new Map(), calls = [], errors = [], downloads = [];
  let reply = () => { throw new Error("HTTP 503"); };
  let message;
  Object.assign(browser, {
    setTimeout(fn, delay) { timers.set(fn, delay); return fn; },
    clearTimeout(fn) { timers.delete(fn); },
    async api(url, body) { calls.push([url,body]); return reply(); },
    status(value) { message = value; }, toast(value) { errors.push(value); },
    window: { ResultControls: { refresh() {}, downloadURL(url) { downloads.push(url); } } },
  });
  include("function updateBusy(", "const densitySelections");
  include('$("cancel").addEventListener(', '$("map-projection").addEventListener(');
  const tick = async delay => {
    assert.deepEqual([...timers.values()], [delay]);
    const [fn] = timers.keys();
    timers.delete(fn);
    await fn();
  };
  await browser.trackJob(running);
  await tick(300);
  assert.equal($("start").disabled, true);
  reply = () => ({job:running});
  await tick(500);
  assert.equal(message, "working");
  reply = () => { throw new Error("offline"); };
  for(const delay of [300,500,1000,2000,4000,8000]) await tick(delay);
  assert.equal(timers.size, 0);
  assert.match(message,/状态未知/);
  assert.equal($("start").disabled, true);
  assert.equal($("job-recheck").hidden, false);
  reply = () => ({job:done});
  await Promise.all([$("job-recheck").click(), $("job-recheck").click()]);
  assert.equal($("job-recheck").hidden, true);
  assert.equal($("start").disabled, false);
  assert.equal(calls.length, 9);
  assert.ok(calls.every(([url,body]) => url==="/api/job?id=one" && body===undefined));
  assert.deepEqual(downloads, ["first.zip"]);
  assert.equal(timers.size, 0);

  let reject;
  reply = () => new Promise((_,fail)=>{reject=fail;});
  await browser.trackJob(running);
  const old = tick(300);
  await browser.trackJob({...running,id:"next"});
  reject(new Error("late error"));
  await old;
  assert.equal(message, "working");
  reply = () => ({job:done}); // wrong ID
  await tick(300);
  assert.equal(S.job.id,"next");
  reply = () => ({job:{...done,id:"next"}});
  browser.window.ResultControls.refresh = () => { throw new Error("render error"); };
  await tick(500);
  assert.equal(timers.size,0,"rendering must never replay a terminal job");
  assert.deepEqual(errors,["render error"]);
  assert.deepEqual(downloads,["first.zip"]);
  browser.window.ResultControls.refresh = () => {};
  const count = calls.length;
  await browser.trackJob({...done,id:"instant",result:{download_url:"second.zip"}});
  await tick(0);
  await browser.pollJob("instant");
  assert.equal(calls.length,count,"an already completed submission needs no extra GET");
  assert.deepEqual(downloads,["first.zip","second.zip"]);
  console.log("Job GET retry, bounded backoff, recovery, late delivery and single download passed");
}
checkPolling().catch(error => { console.error(error); process.exitCode = 1; });
