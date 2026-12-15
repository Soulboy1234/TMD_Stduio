"use strict";
// Synthetic checkboxes exercise the shared controls without a browser or data root.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = fs.readFileSync(path.join(__dirname, "../../src/thermodensity/web/static/app.js"), "utf8");
const document = {
  createElement() {
    return { children: [], setAttribute() {}, append(child) { this.children.push(child); } };
  },
};
const context = vm.createContext({ document });
vm.runInContext(source.slice(source.indexOf("function resultSelectionBar("), source.indexOf("let historyBar;")), context);
function fixture(n, limit) {
  const inputs = Array.from({ length: n }, () => ({ checked: false }));
  const container = { querySelectorAll: () => inputs };
  let changes = 0;
  const { bar } = context.resultSelectionBar(container, () => changes++, limit);
  const [all, clear, count] = bar.children;
  return { inputs, container, all, clear, count, changes: () => changes };
}
const list = fixture(205);
const comparison = fixture(6, 2);
assert.equal(list.clear.disabled, true);
list.all.onclick();
assert.equal(list.count.textContent, "已选 205 / 205");
assert.equal(list.all.disabled, true);
assert.equal(list.changes(), 1);
assert.ok(list.inputs.every(input => input.checked));
assert.ok(comparison.inputs.every(input => !input.checked));
comparison.inputs[5].checked = true;
comparison.container.onchange();
comparison.all.onclick();
assert.equal(comparison.inputs.filter(i => i.checked).length, 2);
assert.equal(comparison.inputs[5].checked, true);
assert.equal(comparison.all.disabled, true);
comparison.clear.onclick();
assert.equal(comparison.clear.disabled, true);
assert.ok(comparison.inputs.every(input => !input.checked));
list.clear.onclick();
assert.equal(list.count.textContent, "已选 0 / 205");
assert.equal(list.changes(), 2);
assert.equal(fixture(0).all.disabled, true);
console.log("Bulk result selection, clearing, counts, limits and list isolation passed");

const controls = fs.readFileSync(path.join(__dirname, "../../src/thermodensity/web/static/result-controls.js"), "utf8");
const box = (value, kind) => ({ value, dataset: { kind } });

async function checkPurge() {
  const requests = [], jobs = [], confirmations = [], orbits = [];
  let densityRefreshes = 0;
  const scope = vm.createContext({
    S: {}, toast() {},
    window: {
      confirm(message) { confirmations.push(message); return true; },
      OrbitUI: { resultsChanged: ids => orbits.push(...ids) },
    },
    refreshResults: () => densityRefreshes++,
    trackJob: job => jobs.push(job),
    api: async (path, payload) => {
      assert.equal(path, "/api/results/purge");
      assert.equal(payload.confirm, "permanently_delete");
      requests.push(payload.selection);
      return { result: { selection: payload.selection } };
    },
  });
  vm.runInContext(controls.slice(controls.indexOf("async function purge("), controls.indexOf("async function refresh()")), scope);
  const purge = boxes => scope.purge({ rows: { querySelectorAll: () => boxes } });
  await assert.rejects(purge([]), /请先勾选/);
  const ids = Array.from({length: 201}, (_, i) => String(i));
  const orbit = box("1", "orbit"); // IDs are scoped to a kind.
  await purge([orbit, ...ids.map(id => box(id, "model"))]);
  assert.equal(confirmations.length, 1);
  assert.match(confirmations[0], /202 条.*密度 201 条.*轨道 1 条/);
  assert.equal(requests.length, 1);
  assert.deepEqual([...requests[0].model], ids);
  assert.deepEqual([...requests[0].orbit], ["1"]);
  await scope.afterPurge(jobs.shift());
  await purge([orbit]);
  assert.deepEqual(Object.keys(requests[1]), ["orbit"]);
  await scope.afterPurge(jobs.shift());
  assert.equal(densityRefreshes, 1);
  assert.deepEqual(orbits, ["1", "1"]);
}

async function checkRestoreFeedback() {
  const models = Array.from({length: 101}, (_, i) => box(String(i), "model"));
  const orbit = box("orbit", "orbit");
  const messages = [], orbits = [];
  let densityRefreshes = 0, listRefreshes = 0;
  const scope = vm.createContext({
    S: { bootstrap: { data_root: "synthetic" } },
    toast: message => messages.push(message),
    window: { OrbitUI: { resultsChanged: ids => orbits.push(...ids) } },
    refreshResults: () => densityRefreshes++,
    refresh: () => listRefreshes++,
    api: async (path, {kind, run_ids: ids}) => {
      assert.equal(path, "/api/results/restore");
      if (kind === "orbit") return { restored: ids.slice(0, 1), duplicates: ids.slice(1) };
      if (ids[0] === "100") return { restored: ids };
      return { restored: [], already_active: ids.slice(1), not_found: ids.slice(0, 1) };
    },
  });
  vm.runInContext(controls.slice(controls.indexOf("let mutating="), controls.indexOf("async function refresh()")), scope);
  const restore = rows => scope.mutate({ mode: "trash", rows: { querySelectorAll: () => rows } });
  await restore(models.slice(0, 2));
  assert.match(messages.pop(), /未恢复.*已在历史中 1 条.*不存在 1 条/);
  assert.equal(densityRefreshes, 0);
  assert.equal(listRefreshes, 1);
  await restore([...models, orbit, orbit]);
  assert.match(messages.pop(), /已恢复 2 条.*已在历史中 99 条.*不存在 1 条.*重复 1 条/);
  assert.deepEqual(orbits, ["orbit"]);
  assert.equal(densityRefreshes, 1);
  const api = scope.api;
  scope.api = (path, payload) => {
    if (payload.kind === "orbit") throw new Error("synthetic interruption");
    return api(path, payload);
  };
  await assert.rejects(restore([models.at(-1), orbit]), /已恢复 1 条.*synthetic interruption/);
  assert.equal(densityRefreshes, 2);
  assert.equal(listRefreshes, 3);
  assert.deepEqual(messages, []);
}
checkRestoreFeedback().then(checkPurge).then(() => console.log("Restore counts, partial batches and mixed trash purge passed"))
  .catch(error => { console.error(error); process.exitCode = 1; });
