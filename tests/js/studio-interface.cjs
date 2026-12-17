"use strict";
// Optional browser regression: node tests/js/studio-interface.cjs with Playwright and Chrome.
// Isolate the synthetic console, preferences and data. Closing stdin shuts down the server.
const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { once } = require("node:events");
const { readFile } = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");
const { chromium } = require("playwright");

const pollingDate = "2025-01-04";
const fixture = `
import os
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from types import SimpleNamespace
from scripts.acceptance.verify_web_console import open_console, SyntheticModel, ModelRegistry
from thermodensity.core.operation import wait_before_retry
from thermodensity.models.base import DriverMode, ModelStatus
from thermodensity.models.tmd_resnet import TmdResNet
from thermodensity.models.nrlmsis21 import Nrlmsis21
from thermodensity.models.jb2008 import Jb2008

def seed_browse_fixture(workspace):
    # Offline test observations only. No agency product or network calls.
    from datetime import datetime, timedelta, timezone
    from thermodensity.data.ingestion.archive import store_raw
    from thermodensity.data.types import Observation, ProcessingLevel, Product, Quality, TimeWindow
    start = datetime(2025, 2, 1, tzinfo=timezone.utc)
    window = TimeWindow(start, start + timedelta(hours=12))
    product = Product("offline-fixture", "browser", 10800, ("Kp", "ap"), timedelta(days=1))
    repository = workspace.data.repository
    job = repository.start_job(product, window, start)
    artifact = store_raw(workspace.settings.data_root, product, "data",
                         "https://example.test/synthetic-browser",
                         b"synthetic browser fixture only", {}, start)
    rows = tuple(
        Observation(start + timedelta(hours=i*3), key, value, str(value), "index",
                    "identity", Quality.VALID, ProcessingLevel.DEFINITIVE, "fixture-v1")
        for key, values in (("Kp", (1, 2, 3, 4)), ("ap", (7, 8, 9, 10)))
        for i, value in enumerate(values)
    )
    repository.complete_job(job, product, window, rows, (artifact,), window.end, 1)

class CancellableModel(SyntheticModel):
    def calculate(self, request, drivers):
        # All four polling cases need a running 202 response, including on fast hosts.
        stamp = request.time_utc.flat[0]
        if stamp.date().isoformat() == "${pollingDate}":
            wait_before_retry(5 if stamp.hour == 6 else 1, sleep)
        return super().calculate(request, drivers)

with TemporaryDirectory(prefix="studio-ui-") as tmp:
    root = Path(tmp)
    os.environ["MPLCONFIGDIR"] = str(root / "matplotlib")
    console = open_console(root / "data", root / "preferences.json", synthetic=True)
    try:
        # Synthetic capabilities for testing the three model selectors only.
        a, b = CancellableModel("synthetic-a"), SyntheticModel("synthetic-b")
        a.metadata = replace(a.metadata, status=ModelStatus.AVAILABLE, orbit_supported=True, orbit_disabled_reason="")
        b.metadata = replace(b.metadata, orbit_supported=True, orbit_disabled_reason="",
                             supported_driver_modes=frozenset({DriverMode.AUTOMATIC, DriverMode.MANUAL}))
        blocked = SyntheticModel("synthetic-blocked")
        blocked.metadata = replace(blocked.metadata, status=ModelStatus.UNAVAILABLE)
        pending = SyntheticModel("synthetic-restricted")
        pending.metadata = replace(pending.metadata, status=ModelStatus.LICENSE_PENDING)
        # Use the actual option definitions with a stub availability probe. No inference.
        tmd = TmdResNet(runtime=SimpleNamespace(availability=lambda: None))
        for name in ("tmd_resnet","nrlmsis21","jb2008"):
            console.state.preferences.set_enabled("models",name,False)
        console.state.workspace.simulation.models.registry = ModelRegistry([a, b, blocked, pending, tmd,Nrlmsis21(),Jb2008()])
        seed_browse_fixture(console.state.workspace)
        print(console.client.base, flush=True)
        sys.stdin.read()
    finally:
        console.stop()
`;

const pages = ["simulation", "comparison", "browse", "orbit", "models", "sync", "results", "settings"];

async function checkPage(page, name) {
  const selected = page.locator('#nav [data-page][aria-current="page"]');
  assert.equal(await selected.getAttribute("data-page"), name);
  const visible = page.locator("main .page:visible");
  assert.equal(await visible.getAttribute("id"), `page-${name}`);
  await visible.evaluate(el => Promise.allSettled(el.getAnimations().map(a => a.finished)));
  const excess = await page.locator("main").evaluate(main =>
    Math.max(main.scrollWidth - main.clientWidth, document.documentElement.scrollWidth - innerWidth));
  assert.ok(excess <= 1, `${name} at ${page.viewportSize().width}px overflows by ${excess}px`);
}

async function checkModelChoices(page) {
  const density = page.locator("#model-rows .model-name");
  const orbit = page.locator('#orbit-model option[value]:not([value=""])');
  const science = page.locator("#orbit-science-list input");
  const values = locator => locator.evaluateAll(nodes => nodes.map(node => node.value));
  const a = "synthetic-a", b = "synthetic-b", both = [a, b];
  assert.deepEqual(await density.allTextContents(), both);
  assert.ok(await page.isDisabled('#model-list [data-model="synthetic-blocked"] input'));
  assert.equal(await page.locator('#history-model option[value="synthetic-blocked"]').count(), 1);
  await page.click('[data-page="orbit"]');
  await orbit.first().waitFor({ state: "attached" });
  assert.deepEqual(await values(orbit), both);
  assert.deepEqual(await values(science), [a]);
  await page.selectOption("#orbit-density-mode", "model");
  assert.equal(await page.inputValue("#orbit-model"), a);

  for (const [id, enabled, expected] of [
    [a, false, [b]], [b, false, []], [a, true, [a]], [b, true, both],
  ]) {
    await page.click('[data-page="models"]');
    const state = enabled ? "attached" : "detached";
    await page.setChecked(`#model-list [data-model="${id}"] input`, enabled);
    await page.locator(`#model-rows [data-model="${id}"]`).waitFor({ state });
    assert.deepEqual(await density.allTextContents(), expected);
    if (!expected.length) assert.match(await page.textContent("#model-rows"), /模型管理/);
    await page.click('[data-page="orbit"]');
    await page.locator(`#orbit-model option[value="${id}"]`).waitFor({ state });
    assert.deepEqual(await values(orbit), expected);
    if (!expected.length) assert.match(await page.textContent("#orbit-model"), /暂无可用/);
    assert.deepEqual(await values(science), expected.includes(a) ? [a] : []);
    assert.equal(await page.inputValue("#orbit-model"), expected.includes(a) ? a : "");
    assert.equal(JSON.parse(await page.inputValue("#orbit-config")).environment.model, a);
    if (!expected.includes(a)) {
      assert.match(await page.textContent("#orbit-model-info"), /重新选择/);
      assert.match(await page.textContent("#orbit-science-list"), /暂无/);
    }
  }
  await page.selectOption("#orbit-density-mode", "constant");
  await page.click('[data-page="simulation"]');
}

async function checkTmdDensityOptions(page) {
  const enable = '#model-list [data-model="tmd_resnet"] input';
  const choice = '#model-rows [data-model="tmd_resnet"]';
  await page.click('[data-page="models"]');
  await page.check(enable);
  await page.locator(choice).waitFor({state:"attached"});
  await page.click('[data-page="simulation"]');
  await page.check(choice);
  const row = page.locator("#model-rows .model-row").filter({has:page.locator('[data-model="tmd_resnet"]')});
  const inputs = row.locator(".model-field");
  const tip = page.locator('#context-help[role="tooltip"]');
  assert.deepEqual(await inputs.locator(".field-name label").allTextContents(),
    ["驱动模式","驱动时间取样","分钟缺测处理","随机采样次数（随机Dropout次数）","随机种子"]);
  const labels = await inputs.locator("option").allTextContents();
  assert.deepEqual(labels.slice(0,2),["Database · 本地历史库","手动驱动文件"]);
  const sampling = row.locator("[data-driver-interpolation]");
  const gap = row.locator('[data-option="current_gap"]');
  const mode = row.locator("[data-mode]");
  const payload = () => page.evaluate(()=>simulationPayload().models.find(m=>m.model==="tmd_resnet"));
  assert.equal(await sampling.inputValue(),"linear");
  assert.deepEqual(await sampling.locator("option").evaluateAll(nodes=>nodes.map(n=>n.value)),
    ["step","minute_linear","linear"]);
  assert.equal((await payload()).driver_interpolation, "linear");
  const hoverHelp = async (field, pattern) => {
    await page.mouse.move(1, 1); // Re-enter even after a keyboard-only change to this field.
    const help = field.locator(".help-trigger");
    await help.hover();
    await tip.waitFor();
    const text = await tip.innerText();
    assert.match(text, pattern);
    assert.doesNotMatch(text, /mc_seed|mc_samples|batch_rows|current_gap|minute_linear/);
    await page.keyboard.press("Escape");
    await tip.waitFor({state:"hidden"});
  };
  for(const [index, pattern] of [/历史库/,/41 天/,/双侧/,/标准差/,/种子/].entries()){
    await hoverHelp(inputs.nth(index),pattern);
  }
  await sampling.selectOption("minute_linear");
  await hoverHelp(inputs.nth(1),/按.*自然日/);
  await sampling.selectOption("step");
  await hoverHelp(inputs.nth(1),/复现旧结果/);
  await gap.selectOption("error");
  await sampling.selectOption("linear");
  await hoverHelp(inputs.nth(1),/41 天/);
  await hoverHelp(inputs.nth(2),/不补缺/);
  assert.equal(await row.locator('[data-option="batch_rows"]').count(),0);
  const count=row.locator('[data-option="mc_samples"]'), custom=row.locator("[data-custom-count]");
  await count.selectOption("custom");
  for(const invalid of ["0","101","1.2",""]) {
    await custom.fill(invalid);
    await assert.rejects(payload(),/1–100/);
  }
  for(const k of ["1","10","30","37","60","100"]){
    await custom.fill(k);
    assert.equal((await payload()).options.mc_samples,k);
    assert.equal(await row.getByText("单次随机采样，无法评估随机离散程度").isVisible(),k==="1");
  }
  await count.selectOption("30");
  const selected = await payload();
  assert.equal(selected.driver_interpolation,"linear");
  assert.equal(selected.options.current_gap,"error");
  assert.ok(!("batch_rows" in selected.options));
  assert.ok(!("driver_interpolation" in selected.options));
  await mode.selectOption("manual");
  assert.ok(await sampling.isHidden() && await gap.isHidden());
  assert.ok(await page.isVisible("#manual-box"));
  assert.ok(!("driver_interpolation" in await payload()));
  assert.ok(!("current_gap" in (await payload()).options));
  await hoverHelp(inputs.first(),/文件/);
  await mode.selectOption("database");
  assert.deepEqual(await payload(),selected);
  await page.click('[data-page="orbit"]');
  await page.locator('#orbit-model option[value="tmd_resnet"]').waitFor({state:"attached"});
  await page.selectOption("#orbit-density-mode","model");
  await page.selectOption("#orbit-model","tmd_resnet");
  const orbit = page.locator("#orbit-model-controls");
  const fields = orbit.locator(".orbit-field-title:visible, .model-field:visible");
  assert.deepEqual(await fields.locator("label:visible").allTextContents(),
    ["密度模型",...await inputs.locator(".field-name label").allTextContents()]);
  const controls = orbit.locator("select:visible");
  for (let i=0; i<5; i++) {
    assert.deepEqual(await controls.nth(i+1).locator("option").allTextContents(),
      await inputs.nth(i).locator("option").allTextContents());
  }
  assert.doesNotMatch(await page.innerText("#orbit-model-info"), /Database|Manual|Dropout|experimental/);
  assert.match(await page.innerText("#orbit-scenario-status"),/本地历史库/);
  assert.equal(await page.inputValue("#orbit-tmd-driver-interpolation"), "linear");
  const env = async () => JSON.parse(await page.inputValue("#orbit-config")).environment;
  assert.equal((await env()).tmd_driver_interpolation, "linear");
  for (const [i, pattern] of [/密度/,/历史库/,/41 天/,/双侧/,/标准差/,/种子/].entries()) {
    await hoverHelp(fields.nth(i),pattern);
  }
  await page.selectOption('[data-orbit-model-option="current_gap"]',"error");
  await page.selectOption('[data-orbit-model-option="mc_samples"]',"60");
  await page.selectOption('[data-orbit-model-option="mc_seed"]',"42");
  await page.selectOption("#orbit-tmd-driver-interpolation","minute_linear");
  await hoverHelp(fields.nth(2),/自然日/);
  await hoverHelp(fields.nth(3),/不补缺/);
  assert.equal((await env()).tmd_driver_interpolation,"minute_linear");
  assert.deepEqual(Object.fromEntries((await env()).model_options),{current_gap:"error",mc_samples:"60",mc_seed:"42"});
  assert.equal(await page.locator("#orbit-tmd-batch_rows").count(),0);
  await page.selectOption("#orbit-driver-input","manual");
  assert.equal((await env()).tmd_driver_interpolation,undefined);
  assert.equal(Object.fromEntries((await env()).model_options).current_gap,undefined);
  assert.deepEqual(await fields.locator("label:visible").allTextContents(),
    ["密度模型","驱动模式","随机采样次数（随机Dropout次数）","随机种子"]);
  await hoverHelp(fields.nth(1),/文件/);
  assert.ok(await page.isVisible("#orbit-manual-drivers [data-do=choose]"));
  assert.equal(await page.locator("#orbit-driver-interpolation,#orbit-period-source").count(),0);
  await page.selectOption("#orbit-model","synthetic-a");
  await page.selectOption("#orbit-density-mode","constant");
  await page.click('[data-page="models"]');
  await page.uncheck(enable);
  await page.locator(choice).waitFor({state:"detached"});
  await page.click('[data-page="simulation"]');
}

async function checkOrbit(page) {
  const tabs = page.locator('#page-orbit [role="tab"]');
  assert.equal(await tabs.count(), 5);
  await tabs.first().focus();
  for (const [key, i] of [["ArrowRight", 1], ["ArrowRight", 2], ["End", 4], ["ArrowLeft", 3], ["Home", 0]]) {
    await page.keyboard.press(key);
    const tab = tabs.nth(i);
    assert.equal(await tab.getAttribute("aria-selected"), "true", key);
    assert.ok(await tab.evaluate(el => document.activeElement === el && el.tabIndex === 0), key);
    const panel = await tab.getAttribute("aria-controls");
    assert.equal(await page.locator("#page-orbit .orbit-view:visible").getAttribute("id"), panel);
  }
  const dynamics = page.getByText("动力学与积分", { exact: true });
  await dynamics.click();
  const drag = await page.isChecked("#orbit-drag");
  await page.click('button[aria-describedby="orbit-drag-help"]');
  assert.match(await page.innerText("#context-help"), /沿轨密度/);
  assert.equal(await page.isChecked("#orbit-drag"), drag);
  await page.keyboard.press("Escape");
  await dynamics.click();
}

// Compare the same data point before and after each gesture, in CSS pixels.
async function checkViewport(page, surface, {dx=33, dy=-16}={}) {
  await surface.evaluate(node => node.scrollIntoView({block:"center", behavior:"instant"}));
  const box = await surface.boundingBox();
  const x = Math.round(box.x+box.width*.34), y = Math.round(box.y+box.height*.45);
  const point = await surface.evaluate((node,{x,y}) => {
    if (node instanceof SVGSVGElement) {
      const p = new DOMPoint(x,y).matrixTransform(node.getScreenCTM().inverse());
      return {x:p.x, y:p.y};
    }
    const r = node.getBoundingClientRect();
    return {x:(x-r.x)/r.width, y:(y-r.y)/r.height};
  }, {x,y});
  async function check(expectedX, expectedY) {
    const actual = await surface.evaluate((node,p) => {
      if (node instanceof SVGSVGElement) {
        const pt = new DOMPoint(p.x,p.y).matrixTransform(node.getScreenCTM());
        return [pt.x, pt.y];
      }
      const r = node.getBoundingClientRect();
      return [r.x + r.width*p.x, r.y + r.height*p.y];
    }, point);
    assert.ok(Math.hypot(actual[0]-expectedX, actual[1]-expectedY)<.15,
      `Expected ${expectedX},${expectedY} on ${surface}, got ${actual}`);
  }
  const badge = surface.locator("..").locator(".view-lock");
  assert.equal(await badge.innerText(), "🔒");
  await page.mouse.click(x,y);
  assert.equal(await badge.innerText(), "🔓");
  for (const percent of ["200%", "400%", "800%"]) {
    await page.mouse.wheel(0,-Math.log(2)/.002);
    await surface.locator("..").locator(`.view-lock[data-zoom="${percent}"]`).waitFor();
    await check(x,y);
  }
  await page.mouse.down();
  await page.mouse.move(x+dx, y+dy, {steps:6});
  assert.equal(await surface.evaluate(el=>getComputedStyle(el).cursor),"grabbing");
  await check(x+dx,y+dy);
  await page.mouse.up();
  return {x:x+dx,y:y+dy,badge};
}

async function checkMapGestures(page) {
  const samples = [];
  const collect = request => {
    if (new URL(request.url()).pathname === "/api/sample") samples.push(request.postDataJSON());
  };
  page.on("request",collect);
  const surface = page.locator("#map-image");
  const {x,y,badge} = await checkViewport(page,surface);
  assert.equal(samples.length,0);
  const expected = await surface.evaluate((node,{x,y}) => {
    const {width,height,axes} = S.map.meta, rect = node.getBoundingClientRect();
    const u = (x-rect.x)/rect.width * width, v = (1-(y-rect.y)/rect.height) * height;
    const {bbox:[left,bottom,w,h]} = axes.find(({bbox:[a,b,c,d]}) =>
      u>=a && u<=a+c && v>=b && v<=b+d);
    return [(u-left)/w*360-180,(v-bottom)/h*180-90];
  }, {x,y});
  await page.mouse.click(x,y);
  await page.locator("#sample-table tbody tr").first().waitFor();
  assert.equal(samples.length,1, "drag must not eat the next click");
  assert.ok(Math.abs(samples[0].longitude-expected[0])<1e-4);
  assert.ok(Math.abs(samples[0].latitude-expected[1])<1e-4);
  await page.mouse.dblclick(x,y);
  assert.equal(await badge.getAttribute("data-zoom"),"100%");
  await page.waitForTimeout(350);
  assert.equal(samples.length,1,"reset must not trigger another sample");
  // Real Chromium touch events, starting at the 1× pan limit.
  const original = await surface.boundingBox();
  const touch = await page.context().newCDPSession(page);
  try {
    const left = {x,y,id:1};
    for (const [type, distance] of [["touchStart",50],["touchMove",100],["touchEnd",0]]) {
      await touch.send("Input.dispatchTouchEvent", {type, touchPoints:distance ? [left,{x:x+distance,y,id:2}] : []});
    }
    const after = await surface.boundingBox();
    assert.ok(Math.abs(after.width/original.width-2)<.001);
    assert.ok(Math.abs(after.x+(x-original.x)*2-x)<.15, "stationary finger drifted");
    assert.ok(Math.abs(after.y+(y-original.y)*2-y)<.15);
  } finally {
    await touch.detach();
  }
  await page.keyboard.press("Escape");
  assert.equal(await badge.innerText(),"🔒");
  assert.equal(await badge.getAttribute("data-zoom"),"200%");
  assert.equal(samples.length,1);
  page.off("request",collect);
}

// Inspect the orange satellite and its short trail in the rendered WebGL frame.
async function satelliteCenter(globe) {
  return globe.evaluate(canvas => {
    canvas.dispatchEvent(new Event("thermodensity-capture"));
    const copy = document.createElement("canvas");
    copy.width = canvas.width;
    copy.height = canvas.height;
    const ctx = copy.getContext("2d");
    ctx.drawImage(canvas, 0, 0);
    const {data} = ctx.getImageData(0, 0, copy.width, copy.height);
    let count = 0, x = 0, y = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i] >= 253 && Math.abs(data[i+1]-160) <= 2 && Math.abs(data[i+2]-75) <= 2) {
        count++;
        x += (i/4) % copy.width;
        y += Math.floor(i/4/copy.width);
      }
    }
    if (!count) throw new Error("Satellite missing from the visible hemisphere");
    return [x/count, y/count];
  });
}

async function checkOrbitPlots(page) {
  await page.click('[data-page="orbit"]');
  await page.click('[data-orbit-view="ground"]');
  await page.click("#orbit-preview");
  await page.locator("#orbit-ground image").waitFor({timeout:30000});
  assert.equal(await page.inputValue("#orbit-ground-range"),"recent");
  assert.equal(await page.locator("#orbit-ground [data-ground-samples] circle").count(),100);
  assert.equal(await page.inputValue("#orbit-speed"), "samples");
  const marker = page.locator("#orbit-ground [data-map-cursor]");
  const initialX = await marker.getAttribute("cx");
  const utc = page.locator("#orbit-sample-time");
  const initialUTC = await utc.innerText();
  await page.click("#orbit-play");
  await page.waitForFunction(() => Number(document.querySelector("#orbit-cursor").value) >= 2, null, {timeout: 2000});
  await page.click("#orbit-play");
  assert.notEqual(await marker.getAttribute("cx"), initialX);
  assert.notEqual(await utc.innerText(), initialUTC);
  assert.match(await page.getAttribute("#orbit-ground [data-ground-trail]", "d"), /L/);
  const paused = await page.inputValue("#orbit-cursor");
  const {badge} = await checkViewport(page,page.locator("#orbit-ground"));
  assert.equal(await page.inputValue("#orbit-cursor"), paused);
  await page.selectOption("#orbit-ground-range","all");
  assert.ok(await page.locator("#orbit-ground [data-ground-samples] path").evaluate(p=>p.getAttribute("d").split("M").length>101));
  await page.selectOption("#orbit-ground-range","recent");
  assert.equal(await badge.getAttribute("data-zoom"),"800%");
  await page.click('[data-orbit-view="3d"]');
  const globe = page.locator("#orbit-globe canvas");
  const [x0,y0] = await satelliteCenter(globe);
  await page.click("#orbit-play");
  await page.waitForFunction(start => Number(document.querySelector("#orbit-cursor").value) >= start+3, Number(paused));
  await page.click("#orbit-play");
  const [x1,y1] = await satelliteCenter(globe);
  assert.ok(Math.hypot(x1-x0,y1-y0)>3, "playback moves the satellite in the WebGL canvas");
  await globe.click();
  await page.mouse.wheel(0,-Math.log(2)/.002);
  await page.locator('#orbit-globe .view-lock[data-zoom="200%"]').waitFor();
  assert.equal(await page.inputValue("#orbit-range"),"recent");
  await page.selectOption("#orbit-range","all");
  await page.selectOption("#orbit-frame","GCRS");
  await page.selectOption("#orbit-range","recent");
  assert.equal(await page.getAttribute("#orbit-globe .view-lock","data-zoom"),"200%");
  const [png] = await Promise.all([
    page.waitForEvent("download"),
    page.locator("#orbit-view-3d .result-downloads").getByText("下载图片 PNG").click(),
  ]);
  assert.equal(await png.failure(),null);
  assert.equal(png.suggestedFilename(),"orbit-globe.png");
  await page.locator("#orbit-cursor").fill("0");
  await page.click('[data-orbit-view="analysis"]');
  assert.equal(await page.locator('[data-orbit-chart="density_kg_m3"] + .view-lock').count(),0,
    "empty preview charts have no gesture controls");
  const chart = page.locator('#orbit-charts [data-orbit-chart="altitude_m"]');
  const {x,y} = await checkViewport(page,chart);
  await page.mouse.click(x,y);
  await page.waitForFunction(() => Number(document.querySelector("#orbit-cursor").value)>0);
  await page.mouse.dblclick(x,y);
  assert.equal(await chart.getAttribute("viewBox"),"0 0 800 230");
}

async function checkOrbitResultDetails(page) {
  // Run a short synthetic orbit. Only the browser receives the simulated driver warnings.
  const warnings = ["bx", "by", "bz", "sw_n", "sw_v", "sw_t"].flatMap(key => [
    `${key}：双侧观测线性补缺，当前分钟1个，空历史窗口1个。影响模拟 UTC 2025-01-01T00:01:00.000001+00:00。补缺误差不包含在Dropout标准差中`,
    `${key}：已从1分钟样本剔除2个异常点；历史窗口最低原始有效比例0.0%`,
  ]);
  await page.route(`${new URL(page.url()).origin}/api/orbit/trajectory?**`, async route => {
    const response = await route.fetch();
    const json = await response.json();
    json.manifest.warnings.push(...warnings);
    await route.fulfill({ response, json });
  }, { times: 1 });
  await page.fill("#orbit-name", "合成轨道测试");
  await page.fill("#orbit-epoch", "2025-01-01T00:00:00Z");
  await page.fill("#orbit-end", "2025-01-01T00:10:00Z");
  await page.fill("#orbit-step","5");
  await page.click("#orbit-run");
  const info = page.locator("#orbit-run-info").filter({ hasText: "合成轨道测试" });
  await info.waitFor({ timeout: 30000 });
  const overview = await info.innerText();
  for (const word of ["已完成", "UTC", "补缺"]) assert.ok(overview.includes(word), overview);
  assert.doesNotMatch(overview, /end_time|空历史窗口|最低原始有效比例/);

  const panels = [["run", /00:01:00\.000001/], ["sample", /椭球高/], ["diagnostics", /模型调用/]];
  for (const [id, content] of panels) {
    const details = page.locator(`#orbit-${id}-details`);
    assert.ok(await details.isVisible(), id);
    assert.equal(await details.evaluate(el => el.open), false, id);
    await details.locator(":scope > summary").press("Enter");
    assert.equal(await details.evaluate(el => el.open), true, id);
    if (id === "run") {
      const parameters = details.locator("details > summary").filter({hasText:/行星际磁场|太阳风/});
      assert.equal(await parameters.count(), 6);
      await parameters.first().press("Enter");
    }
    // Sample values and diagnostics are populated on the native toggle event.
    await details.getByText(content).first().waitFor();
    assert.match(await details.innerText(), content);
  }
  await page.click('[data-orbit-view="ground"]');
  assert.equal(await page.inputValue("#orbit-ground-range"),"recent");
  await page.locator("#orbit-track-window-status").filter({hasText:"1–100 / 121"}).waitFor();
  await page.locator("#orbit-cursor").fill("99");
  const path = page.locator("#orbit-ground [data-ground-path]").first();
  const initialPath = await path.getAttribute("d");
  await page.click("#orbit-play");
  await page.locator("#orbit-track-window-status").filter({hasText:/–10[1-9] \/ 121/}).waitFor();
  await page.click("#orbit-play");
  assert.notEqual(await path.getAttribute("d"), initialPath, "playback advances the saved 100-point window");
  await page.locator("#orbit-cursor").fill("120");
  await page.click("#orbit-play");
  await page.waitForFunction(() => Number(document.querySelector("#orbit-cursor").value) < 120);
  await page.click("#orbit-play");
  await page.selectOption("#orbit-ground-range","all");
  await page.locator("#orbit-track-window-status").filter({hasText:"共 121 点"}).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await checkPage(page, "orbit");
  await page.click('[data-orbit-view="compare"]');
  for (const [id] of panels) assert.ok(await page.isHidden(`#orbit-${id}-details`), id);

  // Two offline constant-density runs. Exercise disambiguation and stale-result labels.
  const name = "SyntheticOrbit".repeat(7);
  await page.fill("#orbit-name", name);
  await page.fill("#orbit-density","8e-11");
  await page.click("#orbit-run");
  await page.locator("#orbit-compare-a option").filter({hasText:name}).waitFor({state:"attached",timeout:30000});
  await page.click('[data-orbit-view="compare"]');
  await page.selectOption("#orbit-compare-a", {index:0});
  await page.selectOption("#orbit-compare-b", {index:1});
  await page.click("#orbit-compare");
  const legend = page.locator("[data-comparison-charts] .orbit-chart-legend").first();
  await legend.waitFor({timeout:30000});
  const original = [`恒定密度 (A) · ${name}`, "恒定密度 (B) · 合成轨道测试"];
  assert.deepEqual(await legend.locator("span").allTextContents(), original);
  for (const kind of ["space","ground"]) {
    assert.deepEqual(await page.locator(`[data-${kind}-toggle]`).evaluateAll(nodes=>nodes.map(n=>n.parentNode.textContent)), original);
    assert.equal(await page.inputValue(`[data-${kind}-range]`),"recent");
    await page.locator(`[data-${kind}-window]`).filter({hasText:"1–100 / 121"}).waitFor();
  }
  await page.locator("[data-comparison-space] canvas").waitFor();
  const compareCursor=page.locator("[data-comparison-cursor]"),comparePlay=page.locator("[data-comparison-play]");
  assert.equal(await page.inputValue("[data-comparison-speed]"),"samples");
  const lastDisplay=Number(await compareCursor.getAttribute("max"));
  const startDisplay=lastDisplay-8;
  await compareCursor.fill(String(startDisplay));
  await page.locator("[data-ground-window]").filter({hasText:"共 100 点"}).waitFor();
  const center=page.locator('[data-ground-center="b"]');
  const beforePlay=await center.getAttribute("cx");
  await comparePlay.click();
  await page.waitForFunction(start=>Number(document.querySelector("[data-comparison-cursor]").value)>start,startDisplay);
  await comparePlay.click();
  const paused=Number(await compareCursor.inputValue());
  assert.equal(await comparePlay.innerText(),"播放");
  assert.notEqual(await center.getAttribute("cx"),beforePlay);
  const outer=page.locator('[data-ground-cursor="b"]');
  assert.equal(await outer.getAttribute("stroke-width"),"1.25");
  for(const [selector,diameter] of [['[data-ground-cursor="a"]',10],['[data-ground-center="b"]',8],
    ['[data-ground-halo="a"]',13],['[data-ground-halo="b"]',11]]){
    const marker=await page.locator(selector).boundingBox();
    assert.ok(Math.abs(marker.width-diameter)<.1,`expected ${diameter}px marker, got ${marker.width}px`);
  }
  for(const axis of ["cx","cy"])assert.equal(await center.getAttribute(axis),await outer.getAttribute(axis));
  // The comparison retains extrema. Its display index can differ from the original 5 s cadence.
  const clock=await page.innerText("[data-comparison-time]");
  assert.ok(clock.includes(`${paused+1} / ${lastDisplay+1}`),clock);
  const rawIndex=(Date.parse(clock.match(/2025-01-01T\S+/)[0])-Date.parse("2025-01-01T00:00:00Z"))/5000;
  assert.ok(rawIndex>=100 && rawIndex<120,clock);
  for(const kind of ["space","ground"]){
    const range=await page.innerText(`[data-${kind}-window]`);
    assert.ok(range.includes(`${rawIndex-98}–${rawIndex+1} / 121`),range);
  }
  await page.click("[data-comparison-peak]");
  await page.locator("[data-ground-window]").filter({hasText:"22–121 / 121"}).waitFor();
  assert.match(await page.innerText("[data-ground-delta]"),/三维距离 [1-9].* m/);
  await page.click("[data-space-focus]");
  await page.click("[data-ground-focus]");
  await page.locator('[data-comparison-space] .view-lock[data-zoom="800%"]').waitFor();
  await page.locator('.orbit-comparison-ground .view-lock[data-zoom="6400%"]').waitFor();
  await page.selectOption("[data-space-range]","all");
  await page.locator("[data-space-window]").filter({hasText:"共 121 点"}).waitFor();
  assert.equal(await page.inputValue("[data-ground-range]"),"recent");
  await page.selectOption("[data-ground-range]","all");
  assert.equal(await page.locator('[data-ground-dots="b"]').evaluate(p=>p.getAttribute("d").match(/M/g).length),121);
  await checkPage(page, "orbit");
  await comparePlay.click();
  await page.waitForFunction(last=>Number(document.querySelector("[data-comparison-cursor]").value)<last,lastDisplay);
  await page.click("#orbit-compare-swap");
  await page.locator("#orbit-comparison-stale").waitFor();
  assert.equal(await comparePlay.innerText(),"播放","editing the comparison pauses the previous result");
  assert.deepEqual(await legend.locator("span").allTextContents(), original);
  await page.click("#orbit-compare");
  await legend.filter({hasText:"恒定密度 (A) · 合成轨道测试"}).waitFor({timeout:30000});
  assert.equal(await page.inputValue("[data-space-range]"),"recent");
  assert.equal(await page.inputValue("[data-ground-range]"),"recent");
  await page.setViewportSize({width:1440, height:900});
  await checkPage(page, "orbit");
}

async function checkFigureBackground(page, globe) {
  const frame = page.locator(globe ? "#globe-stages .globe-stage" : "#simulation-results > .figure-frame").first();
  for (const colorScheme of ["light", "dark"]) {
    await page.emulateMedia({ colorScheme });
    let src;
    if (globe) {
      const [png] = await Promise.all([
        page.waitForEvent("download"),
        page.locator("#globe-stages .result-downloads").first().getByText("下载图片 PNG").click(),
      ]);
      src = "data:image/png;base64," + await readFile(await png.path(), "base64");
    }
    const [background, corner] = await frame.evaluate(async (node, src) => {
      const image = src ? new Image() : node.querySelector("#map-image");
      if (src) image.src = src;
      await image.decode();
      const ctx = document.createElement("canvas").getContext("2d");
      ctx.fillStyle = getComputedStyle(node).backgroundColor;
      ctx.fillRect(0, 0, 1, 1);
      const pixel = () => [...ctx.getImageData(0, 0, 1, 1).data];
      const background = pixel();
      ctx.clearRect(0, 0, 1, 1);
      ctx.drawImage(image, 0, 0);
      return [background, pixel()];
    }, src);
    assert.equal(background[3], 255);
    const rgb = background.slice(0, 3);
    if (globe) assert.ok(Math.max(...rgb) < 64, "globe background should be dark");
    else assert.ok(Math.min(...rgb) > 200 && Math.max(...rgb) < 255
      && Math.max(...rgb) - Math.min(...rgb) < 4, "map paper should be neutral gray");
    assert.deepEqual(corner, background, `${colorScheme} PNG should match the frame`);
  }
}

async function checkGlobe(page) {
  await page.selectOption("#map-projection","globe");
  const first = page.locator("#globe-canvas"), other = page.locator("#globe-canvas-1");
  await other.waitFor();
  await page.locator("#globe-loading").waitFor({state:"hidden", timeout:30000});
  await first.evaluate(node => node.scrollIntoView({block:"center", behavior:"instant"}));
  const mark = first.locator("..").locator(".globe-label--meridian").filter({hasText:/^0°/});
  await mark.waitFor();
  const before = await mark.boundingBox();
  const x = Math.round(before.x+before.width/2), y = Math.round(before.y+before.height/2);
  await page.mouse.click(x,y);
  await page.mouse.wheel(0,-Math.log(2)/.002);
  await page.locator('#globe-canvas + [data-zoom="200%"]').waitFor();
  assert.equal(await other.locator("..").locator(".view-lock").getAttribute("data-zoom"),"100%");
  for (const [button,dx,dy] of [["right",32,12],["left",-16,8]]) {
    await page.mouse.down({button});
    await page.mouse.move(x+dx, y+dy, {steps:4});
    await page.mouse.up({button});
    await page.waitForFunction(({x,y}) => {
      const labels = document.querySelectorAll("#globe-stages .globe-label--meridian");
      const rect = Array.from(labels).find(el=>el.textContent.startsWith("0°")).getBoundingClientRect();
      return Math.hypot(rect.x+rect.width/2-x, rect.y+rect.height/2-y)<1;
    },{x:x+dx,y:y+dy});
  }
  await page.click("#globe-reset");
  await page.locator('#globe-canvas + [data-zoom="100%"]').waitFor();
  await checkFigureBackground(page, true);
  await page.setViewportSize({width:390,height:844});
  const a = await first.boundingBox(), b = await other.boundingBox();
  assert.ok(b.y >= a.y+a.height && b.width <= 390, "narrow paired globes stack");
  await page.setViewportSize({width:1440,height:900});
  await page.selectOption("#map-projection","plate_carree");
  await page.locator("#map-image").waitFor();
}

async function checkDriverHelp(page) {
  const tip = page.locator('#context-help[role="tooltip"]');
  const trigger = id => page.locator(`button.help-trigger[aria-describedby~="${id}"]`);
  const time = trigger("time-hint"), space = trigger("space-hint");
  const policy = () => page.evaluate(() => {
    const { synchronize, quality } = simulationPayload();
    return { synchronize, ...quality };
  });
  const defaults = {
    synchronize: true, allow_provisional: true, allow_unknown: true,
    allow_interpolated: true, allow_predicted: true,
  };
  assert.equal(await page.locator("#driver-strategy input:checked").count(), 5);
  assert.deepEqual(await policy(), defaults);

  await page.focus("#output");
  await page.keyboard.press("Tab");
  assert.ok(await time.evaluate(el => el === document.activeElement));
  await tip.waitFor();
  const gridTime = await tip.innerText();
  await page.keyboard.press("Escape");
  await tip.waitFor({ state: "hidden" });
  await page.keyboard.press("Enter");
  await tip.waitFor();
  await page.keyboard.press("Enter");
  await tip.waitFor({ state: "hidden" });

  await space.hover();
  await tip.hover();
  await page.waitForTimeout(350); // Outlast the pointer-leave grace period.
  assert.ok(await tip.isVisible(), "the popup itself must be hoverable");
  const gridSpace = await tip.innerText();
  await page.mouse.move(1, 1);
  await tip.waitFor({ state: "hidden" });
  await trigger("sync-help").click();
  await page.mouse.move(1, 1);
  await page.waitForTimeout(350);
  assert.ok(await tip.isVisible(), "click pins the popup");
  await page.mouse.click(1, 1);
  await tip.waitFor({ state: "hidden" });
  assert.deepEqual(await policy(), defaults, "help must not toggle a checkbox");

  const readHelp = async button => {
    await button.tap();
    await tip.waitFor();
    assert.ok(await tip.evaluate(el => {
      const r = el.getBoundingClientRect();
      return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight;
    }), "help should fit the narrow viewport");
    const text = await tip.innerText();
    await button.tap();
    await tip.waitFor({ state: "hidden" });
    return text;
  };
  await page.uncheck("#sync");
  await page.uncheck("#q-predicted");
  await page.selectOption("#output", "time_series");
  assert.deepEqual(await policy(), { ...defaults, synchronize: false, allow_predicted: false });
  assert.notEqual(await readHelp(time), gridTime);
  assert.notEqual(await readHelp(space), gridSpace);
  await page.check("#sync");
  await page.check("#q-predicted");
  await page.selectOption("#output", "global_grid");

  const mode = page.locator('[data-mode="synthetic-a"]');
  const original = await mode.inputValue();
  for (const value of ["database", "manual"]) {
    await mode.selectOption(value);
    const text = await readHelp(page.locator("#model-rows .model-field .help-trigger").first());
    assert.ok(text.includes(await page.evaluate(key => S.bootstrap.mode_help[key], value)));
  }
  await mode.selectOption(original);
}

// In Chromium a partially typed exponent looks empty to JS, but is not an
// omitted optional coordinate. Setting .value directly cannot reproduce this.
async function rejectCoordinate(page, id, value, button = "#start") {
  const input = page.locator("#" + id);
  await input.fill("");
  await input.pressSequentially(value);
  if (value.endsWith("e")) {
    assert.ok(await input.evaluate(el => el.validity.badInput && el.value === ""), id);
  }
  const posts = [];
  const collect = request => {
    const { pathname } = new URL(request.url());
    if (["/api/simulation", "/api/manual/preview", "/api/sample"].includes(pathname)) {
      posts.push(request.postDataJSON());
    }
  };
  page.on("request", collect);
  await page.click(button);
  const focused = await input.evaluate(el => document.activeElement === el);
  page.off("request", collect);
  assert.deepEqual(posts, [], `${id}=${value} must not be submitted`);
  assert.ok(focused, id);
  assert.equal(await input.getAttribute("aria-invalid"), "true");
  if (value.endsWith("e")) assert.ok(await input.evaluate(el => el.validity.badInput), "preserve the draft");
  assert.match(await page.innerText("#toast"), id.endsWith("latitude") ? /纬度/ : /经度/);
  await input.fill("0");
  assert.notEqual(await input.getAttribute("aria-invalid"), "true");
  assert.ok(await page.locator("#toast").isHidden(), "corrected coordinate must allow immediate retry");
}

async function checkJobRecovery(page) {
  const query = `${new URL(page.url()).origin}/api/job?id=*`;
  for (const [fault, hour] of [["503", 3], ["abort", 4], ["persistent", 5], ["cancel", 6]]) {
    const polls = [], submissions = [], cancellations = [];
    const observe = request => {
      const pathname = new URL(request.url()).pathname;
      if (pathname === "/api/simulation") submissions.push(request);
      if (pathname === "/api/job/cancel") cancellations.push(request.postDataJSON().id);
    };
    const intercept = route => {
      const request = route.request();
      polls.push({ id: new URL(request.url()).searchParams.get("id"), method: request.method(), at: performance.now() });
      if (polls.length > (fault === "persistent" ? 6 : 1)) return route.continue();
      if (fault === "abort") return route.abort("connectionreset");
      return route.fulfill({ status: 503, json: { error: "Synthetic temporary failure" } });
    };
    page.on("request", observe);
    await page.route(query, intercept);
    try {
      await page.fill("#time", `${pollingDate}T0${hour}:00:00Z`);
      await page.fill("#series-end", `${pollingDate}T0${hour+1}:00:00Z`);
      const [response] = await Promise.all([
        page.waitForResponse("**/api/simulation"), page.waitForRequest(query), page.click("#start"),
      ]);
      assert.equal(response.status(), 202);
      const { id, status } = await response.json();
      assert.equal(status, "running");
      if (fault === "cancel") {
        const [cancel] = await Promise.all([page.waitForResponse("**/api/job/cancel"), page.click("#cancel")]);
        assert.equal(cancel.status(), 200);
      } else if (fault === "persistent") {
        const recheck = page.locator("#job-recheck");
        await recheck.waitFor({ timeout: 30000 });
        assert.equal(polls.length, 6);
        [500, 1000, 2000, 4000, 8000].forEach((delay, i) => {
          assert.ok(polls[i+1].at - polls[i].at >= delay - 50, "retrying too early");
        });
        await page.click('[data-page="models"]');
        await page.click('[data-page="simulation"]');
        assert.match(await page.innerText("#status"), /状态未知/);
        assert.ok(await page.isDisabled("#start"));
        await Promise.all([page.waitForRequest(query, { timeout: 2000 }), recheck.click()]);
      }
      await page.waitForFunction(id => S.job?.id === id && S.job.status !== "running", id);
      assert.equal(await page.evaluate(() => S.job.status), fault === "cancel" ? "cancelled" : "completed");
      assert.ok(await page.isEnabled("#start"));
      assert.ok(await page.isDisabled("#cancel"));
      assert.ok(await page.isHidden("#job-recheck"));
      if (fault !== "cancel") await page.locator("#series-image").waitFor();
      assert.ok(polls.length >= 2 && polls.every(p => p.id === id && p.method === "GET"));
      assert.equal(submissions.length, 1, "recovery must not resubmit a job");
      assert.deepEqual(cancellations, fault === "cancel" ? [id] : []);
    } finally {
      page.off("request", observe);
      await page.unroute(query, intercept);
    }
  }
}

async function checkCoordinates(page) {
  const history = async () => {
    const response = await page.request.get(new URL("/api/history", page.url()).href);
    assert.equal(response.status(), 200);
    return (await response.json()).runs.map(run => run.run_id);
  };
  await page.click('[data-page="simulation"]');
  await page.selectOption("#output", "time_series");
  await page.uncheck("#sync");
  await page.selectOption('[data-mode="synthetic-a"]', "database");
  const stamps = ["2025-01-03T07:00:00Z", "2025-01-03T08:00:00Z"];
  await page.fill("#time", stamps[0]);
  await page.fill("#series-end", stamps[1]);
  await page.fill("#series-step", "1");
  await page.fill("#latitude", "35");
  await page.fill("#longitude", "60");
  const before = await history();
  // A lingering error toast can cover the submit button on a narrow screen.
  const originalSize = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 844 });
  await rejectCoordinate(page, "latitude", "35e");
  await page.click("#start", { trial: true, timeout: 1500 });
  await page.setViewportSize(originalSize);
  await rejectCoordinate(page, "longitude", "120e");
  await rejectCoordinate(page, "latitude", "-90.1");
  await rejectCoordinate(page, "longitude", "181");
  assert.deepEqual(await history(), before);

  for (const id of ["latitude", "longitude"]) {
    assert.match(await page.getAttribute("#" + id, "placeholder"), /0°/);
  }
  for (const [lat, lon] of [
    ["35", "0"], ["31.230456", "-120.987654"], ["-90", "180"], ["90", "-180"], ["", ""],
  ]) {
    await page.fill("#latitude", lat);
    await page.fill("#longitude", lon);
    const [response] = await Promise.all([page.waitForResponse("**/api/simulation"), page.click("#start")]);
    assert.equal(response.status(), 202);
    const { series } = response.request().postDataJSON();
    assert.deepEqual([series.latitude, series.longitude], [Number(lat || 0), Number(lon || 0)]);
    await page.waitForFunction(id => S.job?.id === id && S.job.status !== "running", (await response.json()).id,
      { timeout: 30000 });
    assert.equal(await page.evaluate(() => S.job.status), "completed");
    const run = await page.evaluate(() => S.job.result.fields[0].run_id);
    const result = await page.request.post(new URL("/api/history/details", page.url()).href, {
      data: { run_ids: [run] },
    });
    const { request } = (await result.json()).details[0];
    assert.deepEqual(request.latitude_deg, [series.latitude, series.latitude]);
    assert.deepEqual(request.longitude_deg, [series.longitude, series.longitude]);
    await page.locator("#series-image").waitFor();
  }
  await checkJobRecovery(page);
  await page.fill("#time", stamps[0]);
  await page.fill("#series-end", stamps[1]);
  const saved = await history();
  const selected = await page.inputValue("#density-group");
  await rejectCoordinate(page, "longitude", "120e");
  assert.ok(await page.isVisible("#series-image"));
  assert.equal(await page.inputValue("#density-group"), selected);
  await page.selectOption('[data-mode="synthetic-a"]', "manual");
  const panel = page.locator("#density-manual-drivers");
  const [preview] = await Promise.all([
    page.waitForResponse("**/api/manual/preview"),
    panel.locator("input[type=file]").setInputFiles({
      name: "synthetic.csv", mimeType: "text/csv",
      buffer: Buffer.from("time_utc,flux (sfu)\n" + stamps.map(t => t + ",10\n").join("")),
    }),
  ]);
  assert.equal(preview.status(), 202);
  await panel.locator(".md-ok").waitFor();
  await rejectCoordinate(page, "latitude", "35e");
  for (const [mode, field] of [["latitude_time", "section-longitude"], ["longitude_time", "section-latitude"]]) {
    await page.selectOption("#output", mode);
    await rejectCoordinate(page, field, "");
    await rejectCoordinate(page, field, "35e");
    await rejectCoordinate(page, field, "181");
    assert.equal(await page.evaluate(() => simulationPayload().section.fixed), 0);
  }
  const draft = page.locator("#section-latitude");
  await draft.fill("");
  await draft.pressSequentially("35e");
  await page.evaluate(() => applyBootstrap(S.bootstrap));
  assert.ok(await draft.evaluate(el => el.validity.badInput), "settings refresh preserves the draft");
  assert.deepEqual(await history(), saved);
}

async function checkSampleCoordinates(page, prefix, button) {
  await page.fill(`#${prefix}-latitude`, "0");
  await page.fill(`#${prefix}-longitude`, "0");
  await rejectCoordinate(page, `${prefix}-latitude`, "35e", button);
  await rejectCoordinate(page, `${prefix}-longitude`, "120e", button);
  await rejectCoordinate(page, `${prefix}-longitude`, "", button);
  const expected = prefix === "comparison" ? 0 : 31.230456;
  await page.fill(`#${prefix}-latitude`, String(expected));
  const [sample] = await Promise.all([page.waitForRequest("**/api/sample"), page.click(button)]);
  const { latitude, longitude } = sample.postDataJSON();
  assert.deepEqual([latitude, longitude], [expected, 0]);
}

async function checkSimulation(page) {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.click('[data-page="simulation"]');
  for (const id of ["simulation-results", "sim-form"]) {
    await page.click(`a[href="#${id}"]`);
    await page.waitForFunction(id => document.activeElement.id === id, id);
  }
  await checkDriverHelp(page);
  const output = page.locator("#output");
  for (const [value, input] of [
    ["time_series", "latitude"], ["latitude_time", "section-longitude"],
    ["longitude_time", "section-latitude"],
  ]) {
    await output.selectOption(value);
    await page.locator("#open-history").waitFor();
    assert.ok(await page.locator("#resolution").isDisabled());
    assert.ok(await page.locator("#resolution").isHidden());
    await page.fill("#" + input, "24.89");
  }
  await output.selectOption("time_series");
  assert.equal(await page.inputValue("#latitude"), "24.89");
  await output.selectOption("global_grid");
  await page.locator("#open-history").waitFor();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.fill("#time", "2025-01-01T12:00:00Z");
  await page.selectOption("#resolution", "5");
  await page.uncheck("#sync");
  await page.selectOption('[data-mode="synthetic-a"]', "database");
  await page.check('input[data-model="synthetic-b"]');
  await page.selectOption('[data-mode="synthetic-b"]', "automatic");
  const [request] = await Promise.all([page.waitForRequest("**/api/simulation"), page.click("#start")]);
  const submitted = request.postDataJSON();
  assert.equal(submitted.synchronize, false);
  assert.deepEqual(submitted.quality, {
    allow_provisional: true, allow_unknown: true, allow_interpolated: true, allow_predicted: true,
  });
  await page.locator("#map-image").waitFor({ timeout: 60000 });
  assert.ok(await page.locator("#open-history").isHidden());
  await checkMapGestures(page);
  await checkSampleCoordinates(page, "sample", "#sample-query");
  await page.locator("#sample-table tbody tr").first().waitFor();
  assert.equal(await page.locator("#sample-table tbody tr").count(), 2);
  const draft = page.locator("#sample-latitude");
  await draft.fill("");
  await draft.pressSequentially("35e");
  await checkGlobe(page);
  await page.locator("#sample-query:enabled").waitFor();
  assert.ok(await draft.evaluate(el => el.validity.badInput), "redrawing a map preserves the draft");
  await checkRetainedGrid(page);
}

async function checkRetainedGrid(page) {
  const group = await page.inputValue("#density-group");
  assert.ok(group);
  const requests = [];
  const collect = request => {
    const { pathname } = new URL(request.url());
    if (["/api/results", "/api/results/select", "/api/map", "/api/globe"].includes(pathname)) {
      requests.push(request.url());
    }
  };
  page.on("request", collect);
  await page.reload();
  await page.locator("#density-picker").waitFor();
  await page.locator("#density-welcome").waitFor();
  assert.equal(await page.inputValue("#density-group"), "");
  assert.ok(await page.isEnabled("#density-group"));
  assert.ok(await page.isDisabled("#density-switch"));
  assert.ok(await page.isDisabled("#density-delete"));
  assert.ok(await page.isHidden("#map-image"));
  assert.deepEqual(requests, [], "reload should only list saved groups");
  await page.selectOption("#density-group", group);
  await page.click("#density-switch");
  await page.locator("#map-image").waitFor();
  assert.equal(await page.inputValue("#density-group"), group);
  await checkFigureBackground(page, false);

  requests.length = 0;
  await page.click('[data-page="comparison"]');
  await page.locator("#comparison-a optgroup option").first().waitFor({ state: "attached" });
  assert.equal(await page.inputValue("#comparison-a"), "");
  assert.equal(await page.inputValue("#comparison-b"), "");
  assert.ok(await page.isVisible("#comparison-empty"));
  assert.ok(await page.isDisabled("#comparison-sample"));
  // The number of groups allowed for an overlay must never become a grid color limit.
  for (const kind of ["series", "section"]) {
    await page.selectOption("#comparison-kind", kind);
    await page.locator(`#comparison-${kind}-picker .empty`).waitFor();
    await page.click("#comparison-help");
    assert.equal(await page.innerText("#context-help"), await page.textContent(`#comparison-${kind}-help`));
    await page.keyboard.press("Escape");
  }
  await page.selectOption("#comparison-kind", "grid");
  assert.deepEqual(requests, [], "opening comparison should not render an implicit pair");
  page.off("request", collect);
  await page.selectOption("#comparison-a", `${group}:synthetic-a`);
  await page.locator("#comparison-image").waitFor();
  assert.equal(await page.inputValue("#comparison-b"), "");
  assert.equal(await page.inputValue("#comparison-view"), "0");
  await page.selectOption("#comparison-b", `${group}:synthetic-b`);
  await page.locator("#comparison-image").waitFor();
  await page.selectOption("#comparison-view", "diff:absolute");
  await checkSampleCoordinates(page, "comparison", "#comparison-sample");
  await page.locator("#comparison-table tbody tr").first().waitFor();
  assert.match(await page.innerText("#comparison-diagnostics"), /synthetic-a − synthetic-b/);
  assert.match(await page.innerText("#comparison-analysis-note"), /参照模型 · synthetic-b/);
  await page.click("#comparison-swap");
  await page.locator("#comparison-diagnostics").filter({hasText:"synthetic-b − synthetic-a"}).waitFor();
  assert.equal(await page.innerText("#comparison-analysis-table tbody tr:first-child td:first-child"), "synthetic-b");
  assert.match(await page.innerText("#comparison-analysis-note"), /参照模型 · synthetic-a/);
  const originalSize = page.viewportSize();
  await page.setViewportSize({width:390, height:844});
  await checkPage(page, "comparison");
  await page.setViewportSize(originalSize);
  await page.selectOption("#comparison-projection", "globe");
  await page.click("#comparison-apply");
  const globe = page.locator("#comparison-globe-view");
  await globe.locator("[data-globe-caption]").filter({hasText:"synthetic-b − synthetic-a"}).waitFor();
  assert.match(await globe.innerText(), /synthetic-b − synthetic-a \[kg m-3\]/);
}

async function checkResultManagement(page) {
  assert.equal(await page.locator("#page-comparison .result-manager, #orbit-view-data .result-manager").count(), 0);
  await page.click('[data-orbit-view="data"]');
  assert.ok(await page.isVisible("#orbit-history"));
  assert.ok(await page.getByText("下载完整轨道数据", {exact:true}).isVisible());

  // Add both directions to the synthetic grid, time series and orbit runs from earlier checks.
  await page.click('[data-page="simulation"]');
  await page.selectOption('[data-mode="synthetic-a"]', "database");
  for (const [mode, fixed] of [["latitude_time","longitude"], ["longitude_time","latitude"]]) {
    await page.selectOption("#output", mode);
    await page.fill("#section-" + fixed, "0");
    const [response] = await Promise.all([page.waitForResponse("**/api/simulation"), page.click("#start")]);
    assert.equal(response.status(), 202);
    await page.waitForFunction(id => S.job?.id === id && S.job.status === "completed", (await response.json()).id);
    await page.locator("#section-image").waitFor();
  }

  await page.click('[data-page="results"]');
  const density = page.locator("#managed-density");
  const orbit = page.locator("#managed-orbit");
  const trash = page.locator("#managed-trash");
  const button = (list, name) => list.getByRole("button", { name, exact: true });
  const grid = density.locator('[data-output="grid"]');
  await orbit.locator("input").first().waitFor();
  await trash.getByText("暂无结果").waitFor();
  const history = await (await page.request.get(new URL("/api/history", page.url()).href)).json();
  for (const key of ["grid", "series", "latitude", "longitude"]) {
    const list = density.locator(`[data-output="${key}"]`);
    const expected = history.runs.filter(r => (r.axis || r.result_kind) === key).map(r => r.run_id);
    assert.ok(expected.length, key);
    assert.deepEqual(await list.locator("input").evaluateAll(nodes => nodes.map(n => n.value)), expected);
  }
  await button(grid, "全选").click();
  const count = await grid.locator("input").count();
  assert.equal(await density.locator("input:checked").count(), count);
  await page.setViewportSize({width:390, height:844});
  await checkPage(page, "results");
  await page.setViewportSize({width:1440, height:900});
  await button(grid, "删除所选 · 可恢复").click();
  await trash.locator('input[data-kind="model"]').first().waitFor();
  await orbit.locator("input").first().check();
  await button(orbit, "删除所选 · 可恢复").click();
  await trash.locator('input[data-kind="orbit"]').waitFor();
  assert.equal(await trash.locator("[data-pick]").count(), 0);
  await button(trash, "全选").click();
  assert.equal(await trash.locator("input:checked").count(), count + 1);
  const purge = button(trash, "彻底删除所选 · 不可恢复");
  const requests = [];
  page.on("request", request => {
    if (new URL(request.url()).pathname === "/api/results/purge") requests.push(request.postDataJSON());
  });
  let confirmation;
  page.once("dialog", dialog => { confirmation = dialog.message(); return dialog.dismiss(); });
  await purge.click();
  assert.match(confirmation, /密度.*轨道.*不可恢复/s);
  assert.equal(requests.length, 0);
  assert.equal(await trash.locator("input:checked").count(), count + 1);
  page.once("dialog", dialog => dialog.accept());
  await purge.click();
  await trash.getByText("暂无结果").waitFor();
  assert.equal(requests.length, 1);
  assert.equal(requests[0].selection.model.length, count);
  assert.equal(requests[0].selection.orbit.length, 1);
  assert.equal(await orbit.locator("input").count(), 1);
  assert.ok(await density.locator('[data-output="series"] input').count() > 0);
}

async function checkScience(browser,url) {
  const page=await browser.newPage({viewport:{width:1280,height:850}});
  page.setDefaultTimeout(18000);
  const errors=[];
  page.on("pageerror",error=>errors.push(error.message));
  await page.route("**/*",route=>new URL(route.request().url()).origin===url?route.continue():route.abort());
  await page.goto(url);
  await page.click('[data-page="orbit"]');
  await page.waitForFunction(()=>document.querySelector("#orbit-model").options.length>1);
  assert.equal(await page.inputValue("#orbit-gravity"),"j2");
  await page.locator("#orbit-gravity").locator("xpath=ancestor::details/summary").click();
  await page.selectOption("#orbit-gravity","egm96");
  assert.ok(await page.isVisible("#orbit-gravity-file"));
  await page.selectOption("#orbit-gravity","central");
  await page.fill("#orbit-name","科学验证合成对照");
  await page.fill("#orbit-epoch","2025-01-01T00:00:00Z");
  await page.fill("#orbit-end","2025-01-01T00:40:00Z");
  await page.fill("#orbit-density","1.5e-11");
  await page.fill("#orbit-step","60");
  await page.click("#orbit-run");
  await page.locator("#orbit-run-info").filter({hasText:"科学验证合成对照"}).waitFor();
  const id=await page.inputValue("#orbit-history");
  const c=(await (await page.request.get(url+"/api/orbit/trajectory?run_id="+id)).json()).columns;
  const csv=(name,body)=>({name,mimeType:"text/csv",buffer:Buffer.from(body)});
  const state="time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s\n"+c.time_utc.map((t,i)=>[t,...c.position_gcrs_m[i],...c.velocity_gcrs_m_s[i]].join(",")).join("\n");
  await page.click("#orbit-state-panel summary");
  await page.fill("#orbit-state-source","Synthetic states");
  await page.fill("#orbit-state-satellite","S01");
  await page.selectOption("#orbit-state-purpose","synthetic");
  await page.setInputFiles("#orbit-state-file",csv("state.csv",state));
  await page.click("#orbit-state-load");
  await page.locator("#orbit-state-info").filter({hasText:"Synthetic states"}).waitFor();
  await page.click("#orbit-state-use");
  const position=page.locator('[data-orbit-initial="position_km"]');
  const original=await position.inputValue();
  const attempted=[];
  page.on("request",req=>{if(req.url().endsWith("/api/orbit/validate"))attempted.push(req.url());});
  for(const invalid of ["6778,,0","6778,0","6778,1e,0"]){
    await position.fill(invalid);
    await page.click("#orbit-validate");
    assert.match(await page.innerText("#orbit-error"),/位置/);
    assert.equal(attempted.length,0);
  }
  await position.fill(original);
  await page.selectOption("#orbit-density-mode","series");
  await page.selectOption("#orbit-density-purpose","synthetic");
  await page.fill("#orbit-density-source","Synthetic test");
  await page.setInputFiles("#orbit-density-file",csv("rho.csv","time_utc,density_kg_m3\n"+c.time_utc.map(t=>t+",1e-11").join("\n")));
  await page.click("#orbit-density-load");
  await page.locator("#orbit-density-info svg").waitFor();
  await page.selectOption("#orbit-fit-mode","auto");
  await page.fill("#orbit-fit-hours","0.5");
  await page.click("#orbit-fit-start");
  await page.locator("#orbit-fit-result").filter({hasText:"1.5000"}).waitFor({timeout:45000});
  await page.click('[data-orbit-view="compare"]');
  await page.click('[data-orbit-compare-mode="science"]');
  assert.equal(await page.locator(".orbit-score").count(),2);
  await page.locator(".orbit-score summary").last().click();
  assert.ok(await page.locator(".orbit-score svg").last().isVisible());
  await page.setViewportSize({width:390,height:844});
  await checkPage(page,"orbit");
  await page.setViewportSize({width:1280,height:850});
  await page.click("#orbit-fit-result button");
  assert.equal(await page.inputValue("#orbit-fit-mode"),"reuse");
  await page.locator(".orbit-score button").last().click();
  await page.locator("#orbit-view-analysis").waitFor();
  await page.check('#orbit-quantities input[value="reference_along_m"]');
  assert.deepEqual(errors,[]);
  await page.close();
}

async function checkOrbitAverages(page) {
  // The isolated console propagates a synthetic constant-density orbit for two UTC days.
  await page.click('[data-page="orbit"]');
  await page.click('[data-orbit-view="analysis"]');
  await page.fill("#orbit-name","逐圈逐日合成测试");
  await page.fill("#orbit-epoch","2025-01-01T00:00:00Z");
  await page.fill("#orbit-end","2025-01-03T00:00:00Z");
  await page.fill("#orbit-step","120");
  await page.fill("#orbit-density","4e-12");
  await page.click("#orbit-run");
  await page.locator("#orbit-run-info").filter({hasText:"逐圈逐日合成测试"}).waitFor({timeout:60000});
  await page.click('[data-orbit-view="analysis"]');
  assert.deepEqual(await page.locator("#orbit-quantities details:visible").evaluateAll(nodes=>nodes.map(n=>n.id)),
    ["point","orbit","day","drivers","context"].map(id=>"orbit-group-"+id));
  const chart=key=>page.locator(`[data-orbit-chart="${key}"]`);
  await page.click("#orbit-group-orbit summary");
  for(const key of ["mean_semimajor_drop_m","mean_drag_semimajor_drop_m","mean_drag_reference_height_drop_m"]){
    await page.check(`#orbit-quantities input[value="${key}"]`);
  }
  await page.locator("#orbit-averages-status").filter({hasText:"完整 UTC 日 2 个"}).waitFor({timeout:30000});
  assert.ok(await chart("mean_semimajor_drop_m").locator("circle").count()>25);
  assert.equal(await chart("mean_drag_semimajor_drop_m").locator("path[fill=none]").getAttribute("d"),
    await chart("mean_drag_reference_height_drop_m").locator("path[fill=none]").getAttribute("d"));
  await page.click("#orbit-group-day summary");
  const key="daily_mean_semimajor_drop_m";
  await page.check(`#orbit-quantities input[value="${key}"]`);
  assert.equal(await chart(key).locator("circle").count(),1);
  const section=page.locator("#orbit-charts section").filter({has:chart(key)});
  await page.fill("#orbit-cursor","720");
  await section.locator(".orbit-chart-value").filter({hasText:"完整 UTC 日损失"}).waitFor();
  const [download]=await Promise.all([
    page.waitForEvent("download"),section.getByText("下载完整数据").click(),
  ]);
  const averages=JSON.parse(await readFile(await download.path(),"utf8"));
  assert.equal(averages.daily.rows.length,2);
  assert.equal(averages.daily.units.mean_semimajor_drop_m,"m/day");
  assert.equal(averages.units.mean_drag_reference_height_drop_m,"m/orbit");
  assert.ok(averages.daily.rows[1].mean_drag_semimajor_drop_m>0);
  for(const width of [1440,700,390]){
    await page.setViewportSize({width,height:844});
    await checkPage(page,"orbit");
    assert.ok(await page.locator("#orbit-quantities").evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  }
}

// Both tabs share one synthetic console. The last group activated on the server
// must never determine the other tab's chart, quiet inputs or write target.
async function checkTimeTabs(browser, url) {
  const context = await browser.newContext({viewport: {width:1366, height:840}});
  await context.route("**/*", route => new URL(route.request().url()).origin === url
    ? route.continue() : route.abort());
  try {
    const [a, b] = await Promise.all([context.newPage(), context.newPage()]);
    for (const output of ["time_series", "latitude_time", "longitude_time"]) {
      const kind = output === "time_series" ? "series" : "section";
      const start = async (tab, day) => {
        await tab.bringToFront();
        await tab.goto(url);
        await tab.locator("#version:not(:empty)").waitFor({state:"attached"});
        await tab.uncheck("#sync");
        await tab.selectOption("[data-mode=synthetic-a]", "database");
        await tab.selectOption("#output", output);
        await tab.fill("#time", `2025-01-0${day}T00:00:00Z`);
        await tab.fill("#series-end", `2025-01-0${day}T0${day * 2}:00:00Z`);
        await tab.fill("#series-step", "1");
        if (kind === "section") {
          await tab.fill(output === "latitude_time" ? "#section-longitude" : "#section-latitude", "0");
          await tab.selectOption("#section-resolution", "5");
        }
        const [inputs] = await Promise.all([
          tab.waitForResponse(resp => new URL(resp.url()).pathname === "/api/perturbation/inputs"),
          tab.click("#start"),
        ]);
        await tab.locator(`#${kind}-image`).waitFor({timeout:60000});
        await tab.locator("#perturb-forms [data-compute]").waitFor();
        const selection = await tab.evaluate(() => ({group:S.densityId, run:S.perturb.models[0].run_id}));
        const params = new URL(inputs.url()).searchParams;
        assert.equal(params.get("workspace_id"), await tab.evaluate(() => S.bootstrap.workspace_id));
        assert.equal(params.get("result_id"), selection.group);
        assert.equal(params.get("run_ids"), selection.run);
        return selection;
      };
      const perturb = async (tab, flux) => {
        await tab.fill("#perturb-forms [data-driver=flux]", String(flux));
        const [response] = await Promise.all([
          tab.waitForResponse("**/api/perturbation"), tab.click("#perturb-forms [data-compute]"),
        ]);
        assert.equal(response.status(), 202);
        await tab.waitForFunction(id => S.job?.id === id && S.job.status !== "running",
          (await response.json()).id, {timeout:45000});
        await tab.locator("#perturb-image").waitFor();
        return tab.evaluate(() => S.job.result.rows[0][1]);
      };
      const reopen = async (tab, selection, reference, samples) => {
        await tab.bringToFront();
        await tab.reload();
        await tab.selectOption("#output", output);
        await tab.selectOption("#density-group", selection.group);
        await tab.click("#density-switch");
        await tab.locator("#perturb-forms [data-compute]").waitFor();
        assert.deepEqual(await tab.evaluate(() => ({
          group:S.densityId, run:S.perturb.models[0].run_id,
          reference:S.perturb.result?.rows[0][1], samples:S.perturb.window.samples,
        })), {...selection, reference, samples}, output);
      };
      const first = await start(a, 1);
      const second = await start(b, 2);
      const referenceB = await perturb(b, 9);
      await a.bringToFront();
      await a.click('[data-page="models"]');
      const [chart] = await Promise.all([
        a.waitForResponse(resp => new URL(resp.url()).pathname === `/api/${kind}`),
        a.click('[data-page="simulation"]'),
      ]);
      const referenceA = await perturb(a, 2);
      await checkTimeArchive(a, first);
      const diagnostics = (await chart.json()).diagnostics[0];
      await reopen(b, second, referenceB, 5);
      await reopen(a, first, referenceA, 3);
      assert.match(diagnostics, /3 个 UTC 采样点 · 2025-01-01/);
      await checkLateTimeChart(a, kind, first, second);
      console.log(output, "two tabs preserved both synthetic references and UTC windows");
    }
  } finally {
    await context.close();
  }
}

// Inspect the actual saved CSVs and archives through the same local Python
// interpreter as the fixture. A requested group ID alone cannot prove identity.
function readPanelData(file, zipped = true) {
  const root = path.resolve(__dirname, "../..");
  const venv = path.resolve(root, process.env.UV_PROJECT_ENVIRONMENT || ".venv");
  const python = path.join(venv, process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
  const inspect = `
import csv, io, json, sys
from pathlib import Path
from zipfile import ZipFile
def rows(contents):
    return list(csv.DictReader(io.StringIO(contents.decode("utf-8"))))
def observations(contents):
    return [[r["time_utc"][:13].replace(" ", "T"), r["parameter"], float(r["value"])]
            for r in rows(contents)]
if sys.argv[2] == "csv":
    result = observations(Path(sys.argv[1]).read_bytes())
else:
    with ZipFile(sys.argv[1]) as package:
        if "observations.csv" in package.namelist():
            result = observations(package.read("observations.csv"))
        else:
            field = json.loads(package.read("result-1.json"))
            result = {"run": field["run_id"], "count": field["shape"][0],
                      "utc": sorted({r["time_utc"][:13] for r in rows(package.read("result-1.csv"))})}
print(json.dumps(result))
`;
  return JSON.parse(execFileSync(python, ["-B", "-c", inspect, file, zipped ? "zip" : "csv"]));
}

async function panelArchive(tab, panel) {
  const [download] = await Promise.all([
    tab.waitForEvent("download"),
    tab.locator(panel + " .result-downloads:visible").first().getByText("下载完整数据").click(),
  ]);
  return readPanelData(await download.path());
}

async function checkTimeArchive(tab, selected) {
  assert.match(await tab.innerText("#map-diagnostics"), /3 个 UTC 采样点 · 2025-01-01/);
  assert.deepEqual(await panelArchive(tab, "#simulation-results"), {
    run: selected.run, count: 3, utc: ["2025-01-01T00", "2025-01-01T01", "2025-01-01T02"],
  });
}

async function checkLateTimeChart(tab, kind, first, second) {
  // Deliver the real server image for A only after B is visible in this tab.
  const image = tab.locator(`#${kind}-image`);
  await image.waitFor();
  let release, held;
  const delay = new Promise(resolve => { release = resolve; });
  const pending = new Promise(resolve => { held = resolve; });
  const matchesOld = url => url.pathname === `/api/${kind}` &&
    url.searchParams.get("result_id") === first.group && url.searchParams.get("scale") === "linear";
  await tab.route(matchesOld, async route => {
    const response = await route.fetch();
    held();
    await delay;
    await route.fulfill({response});
  }, {times: 1});
  try {
    await Promise.all([
      tab.waitForRequest(request => matchesOld(new URL(request.url()))),
      tab.selectOption(`#${kind}-scale`, "linear"),
    ]);
    await pending;
    await tab.selectOption("#density-group", second.group);
    await tab.click("#density-switch");
    await tab.locator("#map-diagnostics").filter({hasText:/5 个 UTC 采样点 · 2025-01-02/}).waitFor();
    const src = await image.getAttribute("src");
    const old = tab.waitForResponse(response => matchesOld(new URL(response.url())));
    release();
    await (await old).finished();
    await tab.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.equal(await image.getAttribute("src") === src, true, "late scale response changed B's image");
    assert.match(await tab.innerText("#map-diagnostics"), /5 个 UTC 采样点 · 2025-01-02/);
    assert.deepEqual(await panelArchive(tab, "#simulation-results"), {
      run: second.run, count: 5,
      utc: ["2025-01-02T00", "2025-01-02T01", "2025-01-02T02", "2025-01-02T03", "2025-01-02T04"],
    });
    await tab.click('[data-page="comparison"]');
    await tab.selectOption("#comparison-kind", kind);
    await tab.check(`#comparison-${kind}-picker input[value="${first.group}"]`);
    await tab.locator(`#comparison-${kind}-image`).waitFor();
    const saved = await panelArchive(tab, `#comparison-${kind}-pane`);
    assert.equal(saved.run, first.run);
    assert.equal(saved.count, 3);
  } finally {
    release();
  }
}

async function checkBrowseTabs(browser, url) {
  const context = await browser.newContext({viewport: {width:1366, height:840}});
  await context.route("**/*", route => new URL(route.request().url()).origin === url
    ? route.continue() : route.abort());
  try {
    const [a, b] = await Promise.all([context.newPage(), context.newPage()]);
    for (const tab of [a, b]) {
      await tab.goto(url);
      await tab.locator("#version:not(:empty)").waitFor({state:"attached"});
      await tab.click('[data-page="browse"]');
    }
    const stamp = hour => "2025-02-01T" + String(hour).padStart(2, "0");
    const query = async (tab, name, hour) => {
      await tab.bringToFront();
      await tab.fill("#browse-start", stamp(hour) + ":00:00Z");
      await tab.fill("#browse-end", stamp(hour+6) + ":00:00Z");
      await tab.click("#browse-param-none");
      await tab.check(`#browse-parameters input[value="${name}"]`);
      const [response] = await Promise.all([tab.waitForResponse("**/api/browse"), tab.click("#browse-query")]);
      assert.equal(response.status(), 202);
      await tab.waitForFunction(id => S.job?.id === id && S.job.status !== "running",
        (await response.json()).id, {timeout:60000});
      await tab.locator("#browse-image").waitFor();
      await tab.locator("#browse-image").evaluate(el => el.decode());
      assert.deepEqual(await tab.locator("#browse-table tbody tr td:nth-child(2)").allTextContents(), [name, name]);
    };
    const checkFirst = async () => {
      await a.bringToFront();
      const image = a.locator("#browse-image");
      await image.evaluate(el => el.scrollIntoView({block:"center", behavior:"instant"}));
      await a.mouse.move(2, 1);
      const box = await image.boundingBox();
      const [probe] = await Promise.all([
        a.waitForResponse("**/api/browse/probe**"),
        a.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.5),
      ]);
      assert.equal(probe.status(), 200);
      const point = await probe.json();
      assert.equal(point.parameter, "Kp");
      assert.equal(point.time, "2025-02-01T03:00:00Z");
      assert.equal(point.samples[0].value, 2);
      await a.locator("#browse-tooltip:visible .tt-value").first().waitFor();
      assert.equal(await a.locator("#browse-tooltip .tt-value").first().innerText(), "2");
      await a.click("#browse-export");
      const status = a.locator("#browse-export-status");
      await status.filter({hasText:"已导出"}).waitFor();
      const file = (await status.innerText()).replace(/^已导出：/, "");
      assert.equal(path.dirname(file), path.join(await a.innerText("#data-root"), "exports"));
      const expected = [[stamp(0), "Kp", 1], [stamp(3), "Kp", 2]];
      assert.deepEqual(readPanelData(file, false), expected);
      assert.deepEqual(await panelArchive(a, "#page-browse"), expected);
    };
    await query(a, "Kp", 0);
    await query(b, "Kp", 6);
    await checkFirst();
    await query(b, "ap", 0);
    await checkFirst();
    // Hold a real probe while changing the chart. The old answer must not
    // reopen its tooltip or change the new table.
    let release, held;
    const delay = new Promise(resolve => { release = resolve; });
    const pending = new Promise(resolve => { held = resolve; });
    await a.route("**/api/browse/probe**", async route => {
      const response = await route.fetch();
      held();
      await delay;
      await route.fulfill({response});
    }, {times:1});
    try {
      await a.mouse.move(2, 1);
      const image = a.locator("#browse-image");
      await image.evaluate(el => el.scrollIntoView({block:"center", behavior:"instant"}));
      const box = await image.boundingBox();
      await Promise.all([
        a.waitForRequest("**/api/browse/probe**"),
        a.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.5),
      ]);
      await pending;
      await query(a, "ap", 6);
      const old = a.waitForResponse("**/api/browse/probe**");
      release();
      await (await old).finished();
      assert.ok(await a.locator("#browse-tooltip").isHidden());
      assert.deepEqual(await panelArchive(a, "#page-browse"), [[stamp(6), "ap", 9], [stamp(9), "ap", 10]]);
    } finally {
      release();
    }
    console.log("Two synthetic browser windows kept probe, CSV and ZIP on their own UTC samples");
  } finally {
    await context.close();
  }
}

async function verify(browser, url) {
  const page = await browser.newPage({
    viewport: { width: 1366, height: 840 }, colorScheme: "light", reducedMotion: "no-preference", hasTouch:true,
  });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(8000);
  await page.route("**/*", route =>
    new URL(route.request().url()).origin === url ? route.continue() : route.abort());
  await page.goto(url);
  await page.locator("#version:not(:empty)").waitFor({ state: "attached" });
  await checkPage(page, "simulation");
  await require("./helpers/status-and-time.cjs")(page);
  await checkModelChoices(page);
  await checkTmdDensityOptions(page);
  assert.equal(await page.locator("#nav [data-page]").count(), pages.length);
  const sidebar = page.locator("#toggle-sidebar");
  const width = await page.locator("main").evaluate(el => el.clientWidth);
  for (const expanded of [false, true]) {
    await sidebar.click();
    assert.equal(await sidebar.getAttribute("aria-expanded"), String(expanded));
    await page.waitForFunction(({ width, expanded }) => {
      const current = document.querySelector("main").clientWidth;
      return expanded ? current === width : current > width;
    }, { width, expanded });
  }
  const log = page.locator("#toggle-log");
  for (const expanded of [true, false]) {
    await log.click();
    assert.equal(await log.getAttribute("aria-expanded"), String(expanded));
    assert.equal(await page.locator("#log").isVisible(), expanded);
  }

  await page.locator("#open-history").click();
  await checkPage(page, "settings");
  assert.ok(await page.locator("#settings-pane-history").isVisible());
  for (const width of [1366, 390]) {
    await page.setViewportSize({ width, height: 840 });
    for (const name of pages) {
      await page.locator(`#nav [data-page="${name}"]`).click();
      await checkPage(page, name);
      if (name === "orbit") await checkOrbit(page);
    }
  }

  // Issue several switches in the same task, before any entrance animation completes.
  const rapidSwitch = () => page.evaluate(() => {
    for (const name of ["models", "simulation", "browse"]) {
      document.querySelector(`#nav [data-page="${name}"]`).click();
    }
    return document.querySelector("#page-browse").getAnimations()
      .some(a => a.effect.getComputedTiming().duration > 1);
  });
  const colors = () => page.evaluate(() => {
    const { color, backgroundColor } = getComputedStyle(document.body);
    return [color, backgroundColor];
  });
  const [lightText, lightBackground] = await colors();
  assert.equal(await rapidSwitch(), true, "Page transition should animate");
  await checkPage(page, "browse");
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  assert.equal(await rapidSwitch(), false, "Reduced motion should suppress page transitions");
  await checkPage(page, "browse");
  const [darkText, darkBackground] = await colors();
  assert.notEqual(darkText, lightText);
  assert.notEqual(darkBackground, lightBackground);
  await checkSimulation(page);
  await checkCoordinates(page);
  await checkOrbitPlots(page);
  await checkOrbitResultDetails(page);
  await checkResultManagement(page);
  await checkScience(browser,url);
  await checkOrbitAverages(page);
  await require("./helpers/grid-integrity.cjs")(browser, url, panelArchive);
  await checkTimeTabs(browser, url);
  await checkBrowseTabs(browser, url);
  await require("./helpers/coverage-and-views.cjs")(browser, url);
  await require("./helpers/three-runtime.cjs")(browser, url);
  await require("./helpers/shutdown-feedback.cjs")(browser, url);
  await require("./helpers/workspace-integrity.cjs")(browser, url);
  assert.deepEqual(errors, []);
}

async function run() {
  const cwd = path.resolve(__dirname, "../..");
  const venv = path.resolve(cwd, process.env.UV_PROJECT_ENVIRONMENT || ".venv");
  const python = path.join(venv, process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
  const env = { ...process.env, PYTHONPATH: path.join(cwd, "src") };
  for (const key of Object.keys(env)) {
    if (key.startsWith("THERMODENSITY_")) delete env[key];
  }
  const server = spawn(python, ["-B", "-c", fixture], {
    cwd, env, stdio: ["pipe", "pipe", "inherit"],
  });
  await once(server, "spawn");
  const stopped = once(server, "close");
  let browser;
  try {
    let url;
    for await (const line of createInterface({ input: server.stdout })) {
      if (/^http:\/\/127\.0\.0\.1:\d+$/.test(line)) { url = line; break; }
    }
    assert.ok(url, "Synthetic console did not start");
    browser = await chromium.launch({ channel: "chrome", env });
    console.log("Chrome", browser.version());
    await require("./helpers/manual-drivers.cjs")(browser,url,python);
    await require("./helpers/shared-settings.cjs")(browser,url);
    await verify(browser, url);
  } finally {
    server.stdin.end();
    await browser?.close();
    assert.equal((await stopped)[0], 0, "Synthetic console failed");
  }
  console.log("Studio navigation, keyboard, layout, driver policy, contextual help, empty startup, retained maps, coordinates and history, sampling, WebGL globes, PNG backgrounds, orbit playback and gestures, result details, grouped lists and mixed trash purge passed");
}

run().catch(error => { console.error(error); process.exitCode = 1; });
