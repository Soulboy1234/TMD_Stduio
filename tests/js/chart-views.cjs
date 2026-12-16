"use strict";
// Synthetic CSS, bitmap and UTC coordinates, with no network or observation data.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const read = name => fs.readFileSync(path.resolve(__dirname, "../../src/thermodensity/web/static", name), "utf8");
const fields = new Map(), bindings = new Map();
const viewport = { left: 100, top: 50, width: 240, height: 100 };
const rect = { left: -20, top: 10, width: 480, height: 200 };
const frame = { getBoundingClientRect: () => viewport, clientWidth: 240, clientHeight: 100 };
function field(id) {
  if (!fields.has(id)) fields.set(id, {
    ...frame, id, parentElement: frame, style: {}, hidden: true, offsetWidth: 100, offsetHeight: 40,
    addEventListener() {}, getBoundingClientRect: () => rect,
  });
  return fields.get(id);
}
const scope = vm.createContext({
  document: { getElementById: field, querySelector: field },
  ViewGestures: { image(node, options = {}) {
    bindings.set(node.id, options);
    return { reset() {}, lock() {} };
  } },
  clearTimeout() {}, setTimeout() {}, URLSearchParams,
});
const app = read("app.js");
vm.runInContext(app.slice(0, app.lastIndexOf("bindWorkspace();")) + "\nthis.state = S;", scope);
scope.bindChartViews();
const charts = ["map-image", "comparison-image", "series-image", "section-image", "comparison-series-image",
  "comparison-section-image", "perturb-image", "browse-image", "perturb-canvas"];
assert.deepEqual([...bindings.keys()].sort(), charts.sort());
for (const id of ["map-image", "comparison-image"]) {
  const onPick = bindings.get(id).onPick;
  scope.mapClick = (event, page) => assert.equal(page, id === "map-image" ? "simulation" : "comparison");
  onPick({});
}
const {state} = scope;
for (const format of [scope.formatBrowseValue, scope.formatPerturbValue]) {
  assert.equal(format(null), "—", "a missing sample is not a zero measurement");
  assert.equal(format(""), "—");
  assert.equal(format(0), "0");
  assert.notEqual(format(2e-9), "0");
}
const start = Date.UTC(2025, 1, 1);
state.browseView = { start, end: start + 100000, axes: [{ bbox: [100, 50, 800, 400], parameter: "fixture" }] };
Object.assign(field("browse-image"), { naturalWidth: 1000, naturalHeight: 500 });
const event = { clientX: 220, clientY: 110 };
scope.browseHover(event);
assert.equal(field("browse-crosshair").style.left, "120px");
scope.showBrowseProbe({ parameter: "fixture", time: new Date(start + 75000).toISOString() });
assert.equal(field("browse-crosshair").style.left, "216px", "snapped time remains relative to the viewport");
assert.equal(field("browse-tooltip").style.left, "134px");
bindings.get("browse-image").onChange();
assert.equal(field("browse-crosshair").hidden, true);
assert.equal(field("browse-tooltip").hidden, true);
scope.browseHover({ ...event, buttons: 1 });
assert.equal(field("browse-crosshair").hidden, true, "do not probe while dragging");
const row = { name: "fixture", unit: "unit", components: 1, domain: [0, 2], series: [
  { model: "plateau", color: "#222", times: [start, start + 120000], values: [2, 2] },
  { model: "test", color: "#000", times: [start, start + 60000, start + 120000], values: [0, 1, 2] },
] };
state.perturbView = { start, end: start + 120000, rows: [row] };
const layout = scope.perturbLayout();
const x = rect.left + (layout.left + (layout.width - layout.left - layout.right) / 2) * rect.width / layout.width;
const y = rect.top + 55 * rect.height / layout.height;
scope.drawPerturbChart = () => assert.fail("hover must not repaint the time series");
scope.perturbHover({clientX: x, clientY: y});
assert.match(field("perturb-tooltip").innerHTML, /2025-02-01 00:01 UTC/);
assert.match(field("perturb-tooltip").innerHTML, /class="tt-at">00:00/, "show the compressed series' own timestamp");
assert.ok(Math.abs(parseFloat(field("perturb-crosshair").style.left) - (x - viewport.left)) < 1e-6);
bindings.get("perturb-canvas").onChange();
assert.equal(field("perturb-tooltip").hidden, true);
assert.equal(field("perturb-crosshair").hidden, true);
const downloads = read("result-controls.js");
vm.runInContext(downloads.slice(downloads.indexOf("function rasterCrop("), downloads.indexOf("async function imageDownload(")), scope);
const crop = scope.rasterCrop({ ...field("browse-image"), closest: () => frame });
assert.deepEqual([...crop], [.25, .2, .5, .5]);
assert.deepEqual([...scope.svgDownloadSize({id: "orbit-ground", viewBox: {baseVal: {width: 41, height: 22.5}}})], [820, 450]);
assert.deepEqual([...scope.svgDownloadSize({viewBox: {baseVal: {width: 80, height: 23}}})], [800, 230]);
async function lateReplies() {
  // Changing scale or swapping A/B keeps the same result IDs. A late response must not
  // replace the user's new image, diagnostics or manually adjusted viewport.
  const queue = [];
  scope.api = url => {
    if (!url.includes("results=")) {
      const params = new URL(url, "http://localhost").searchParams;
      assert.equal(params.get("workspace_id"), "workspace");
      assert.equal(params.get("result_id"), "group");
      assert.equal(params.get("run_ids"), "source");
    }
    return new Promise(resolve => queue.push(resolve));
  };
  for (const kind of ["series", "section"]) {
    state.bootstrap = {workspace_id:"workspace"};
    state.densityId = "group";
    state.results = {kind, workspace_id:"workspace", result_id:"group", fields:[{run_id:"source"}]};
    const load = kind === "series" ? scope.loadSeries : scope.loadSection;
    const old = load();
    state[kind + "Scale"] = "linear";
    const current = load();
    queue.pop()({image: "new"});
    await current;
    queue.pop()({image: "old"});
    await old;
    assert.equal(field(kind + "-image").src, "new");

    // Delayed quiet inputs and terminal jobs must never replace another panel.
    const pending = scope.loadPerturbation();
    vm.runInContext("densityRevision += 1", scope);
    const panel = {kind, workspace_id:"workspace", result_id:"group", models:[{run_id:"source"}]};
    state.perturb = panel;
    queue.pop()({...panel, result_id:"old"});
    await pending;
    assert.equal(state.perturb, panel);
    scope.window = {};
    scope.document.querySelectorAll = () => [];
    const rendered = [];
    scope.renderPerturbResult = result => rendered.push(result);
    const expected = {kind, workspace_id:"workspace", result_id:"group", run_id:"source"};
    for (const delta of [{workspace_id:"old"}, {result_id:"old"}, {run_id:"old"}, {}]) {
      await scope.afterJob({kind:"perturbation", status:"completed", result:{...expected, ...delta}});
    }
    assert.deepEqual(rendered, [expected]);
    const config = {
      kind, image: field("comparison-" + kind + "-image"), empty: {}, select: {}, diagnostics: {},
      ids: ["fixture"], view: () => "overlay", setView() {},
    };
    state.compare[kind] = config.ids;
    const previous = scope.loadSeriesOrSectionImage(config);
    const next = scope.loadSeriesOrSectionImage({...config, params: () => ({a: "B", b: "A"})});
    queue.pop()({image: "new pair"});
    await next;
    queue.pop()({image: "old pair"});
    await previous;
    assert.equal(config.image.src, "new pair");
  }
}
lateReplies().then(() => console.log("Chart gestures, transformed hover, PNG crop/size and late response checks passed"));
