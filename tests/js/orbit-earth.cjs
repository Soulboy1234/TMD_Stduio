/* Run with node tests/js/orbit-earth.cjs; uses bundled three.js, no WebGL/network. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const root = path.resolve(__dirname, "../..");
const T = require(path.join(root, "src/thermodensity/web/static/vendor/three.min.js"));
const source = fs.readFileSync(path.join(root, "src/thermodensity/web/static/orbit-earth.js"), "utf8");
const asset = JSON.parse(fs.readFileSync(path.join(root, "src/thermodensity/web/static/orbit-coastlines.geojson"), "utf8"));
class Element {
  constructor() { this.children = []; this.style = {}; this.textContent = ""; }
  appendChild(child) { child.parentElement = this; this.children.push(child); }
  setAttribute() {}
  get offsetWidth() { return this.textContent.length * 7 + 10; }
  get offsetHeight() { return 18; }
  remove() { this.parentElement.children = this.parentElement.children.filter(child => child !== this); }
}
let fetchCount = 0;
const context = {window: {}, document: {createElement: () => new Element()}, fetch: async url => {
  assert.equal(url, "/static/orbit-coastlines.geojson");
  fetchCount++;
  return {ok: true, json: async () => asset};
}};
vm.runInNewContext(source, context);
const geography = context.window.OrbitEarth;
const q = 6356752.314245 / 6378137;
function near(a, b) { assert.ok(Math.abs(a - b) < 1e-12, `${a} differs from ${b}`); }
const greenwich = geography.point(T, 0, 0, 1);
near(greenwich.x, 1); near(greenwich.y, 0); near(greenwich.z, 0);
const east = geography.point(T, 90, 0, 1);
near(east.x, 0); near(east.y, 1); near(east.z, 0);
near(geography.point(T, 0, 90, 1).z, q);
assert.equal(geography.longitudeLabel(-120), "120°W");
assert.equal(geography.longitudeLabel(90), "90°E");
assert.equal(geography.longitudeLabel(-180), "180°");
assert.equal(asset.properties.license, "Public domain");
assert.equal(asset.geometry.coordinates.length, 134);
for (const part of asset.geometry.coordinates) {
  assert.ok(part.length >= 2);
  for (const [lon, lat] of part) assert.ok(Number.isFinite(lon) && Math.abs(lon) <= 180 && Number.isFinite(lat) && Math.abs(lat) <= 90);
}

const stage = new Element(); stage.clientWidth = 800; stage.clientHeight = 440;
const earth = new T.Group();
const display = geography.create(T, earth, stage, asset.geometry.coordinates);
const coast = earth.getObjectByName("coastlines");
assert.ok(coast && coast.isLineSegments);
const vertices = coast.geometry.getAttribute("position");
assert.ok(vertices.count > 10000 && vertices.count < 100000);
// Every displayed chord, including dateline parts, remains above the ellipsoid.
for (let i = 0; i < vertices.count; i += 2) {
  const mid = new T.Vector3().fromBufferAttribute(vertices, i)
    .add(new T.Vector3().fromBufferAttribute(vertices, i + 1)).multiplyScalar(.5);
  assert.ok(mid.x ** 2 + mid.y ** 2 + (mid.z / q) ** 2 > 1);
}
const camera = new T.PerspectiveCamera(40, 800 / 440, .01, 100);
camera.up.set(0, 0, 1); camera.position.set(4, 0, 0); camera.lookAt(0, 0, 0);
camera.updateProjectionMatrix();
display.updateLabels(camera);
const labels = stage.children[0].children;
assert.equal(labels.length, 17);
const label = name => labels.find(element => element.textContent === name);
assert.equal(label("0°").style.visibility, "visible");
assert.equal(label("180°").style.visibility, "hidden");
assert.equal(label("90°W").style.visibility, "hidden");
assert.ok(labels.some(element => element.textContent.endsWith("N") && element.style.visibility === "visible"));
earth.rotation.z = Math.PI / 2;
display.updateLabels(camera);
assert.equal(label("90°W").style.visibility, "visible");
assert.equal(label("90°E").style.visibility, "hidden");
stage.clientWidth = 280; stage.clientHeight = 350;
camera.aspect = 280 / 350; camera.updateProjectionMatrix();
display.updateLabels(camera);
for (const element of labels.filter(item => item.style.visibility === "visible")) {
  assert.ok(element.style.transform.includes("translate("));
}
display.dispose(); assert.equal(stage.children.length, 0);
const emptyStage = new Element();
const fallback = geography.create(T, new T.Group(), emptyStage, null);
assert.equal(emptyStage.children[0].children.length, 17);
fallback.dispose();

(async () => {
  await Promise.all([geography.loadCoastlines(), geography.loadCoastlines()]);
  assert.equal(fetchCount, 1);
  let attempts = 0;
  const retryContext = {window: {}, fetch: async () => {
    attempts++;
    return attempts === 1 ? {ok: false} : {ok: true, json: async () => asset};
  }};
  vm.runInNewContext(source, retryContext);
  await assert.rejects(retryContext.window.OrbitEarth.loadCoastlines());
  await retryContext.window.OrbitEarth.loadCoastlines();
  assert.equal(attempts, 2);
  console.log("7 checks passed: ITRS/WGS84 axes; offline asset; surface chords; front/back labels; inertial rotation; responsive/dispose/fallback; cached load/retry");
})().catch(error => { console.error(error); process.exitCode = 1; });
