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
