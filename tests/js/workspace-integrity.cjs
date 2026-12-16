"use strict";
// Fresh pages on the disposable studio-interface server. Only loopback traffic is allowed.
const assert = require("node:assert/strict");
const {createHash} = require("node:crypto");
const {readFile} = require("node:fs/promises");
const path = require("node:path");

async function checkMapExport(page) {
  await page.uncheck("#sync");
  await page.selectOption("[data-mode=synthetic-a]", "database");
  await page.fill("#time", "2025-01-01T00:00:00Z");
  await page.selectOption("#resolution", "5");
  await page.click("#start");
  await page.locator("#map-image").waitFor({timeout:60000});
  const first = await page.evaluate(() => S.results.fields[0].run_id);
  const image = () => page.getAttribute("#map-image", "src");
  const apply = async (scale, limits) => {
    await page.selectOption("#map-scale", scale);
    await page.check("#manual-limits");
    await page.fill("#limit-min", String(limits[0]));
    await page.fill("#limit-max", String(limits[1]));
    await page.click("#apply-style");
  };
  const save = async (scale, limits) => {
    const [response] = await Promise.all([page.waitForResponse("**/api/export"), page.click("#export")]);
    const body = response.request().postDataJSON();
    assert.equal(body.scale, scale);
    assert.deepEqual(body.limits, limits);
    assert.equal(body.result_id, await page.evaluate(() => S.densityId));
    const ticket = await response.json();
    await page.waitForFunction(id => S.job?.id === id && S.job.status !== "running", ticket.id, {timeout:60000});
    const job = await page.evaluate(() => S.job);
    assert.equal(job.status, "completed", job.error);
    const dir = job.result.path;
    const summary = JSON.parse(await readFile(path.join(dir, "summary.json"), "utf8"));
    assert.equal(summary.scale, scale);
    assert.equal(summary.projection, "plate_carree");
    assert.deepEqual(summary.color_limits, limits);
    const file = summary.files.find(f => f.path === "synthetic-a.png");
    assert.deepEqual(file.run_ids, [first]);
    const png = await readFile(path.join(dir, file.path));
    assert.equal(createHash("sha256").update(png).digest("hex"), file.sha256);
    // Both scale ranges bracket the known synthetic field. A saturated red export
    // would lack this large green/cyan band, even if the labels were correct.
    const bands = await page.evaluate(async data => {
      const green = async src => {
        const img = new Image();
        img.src = src;
        await img.decode();
        const ctx = document.createElement("canvas").getContext("2d");
        ctx.drawImage(img, 0, 0, 300, 150);
        const {data} = ctx.getImageData(0, 0, 300, 150);
        let n = 0;
        for (let i = 0; i < data.length; i += 4)
          if (data[i+1] > 165 && data[i+1] > data[i]+30) n++;
        return n;
      };
      return Promise.all([green(document.getElementById("map-image").src), green(data)]);
    }, "data:image/png;base64,"+png.toString("base64"));
    assert.ok(bands.every(n => n > 1000), JSON.stringify(bands));
    console.log("PNG", scale, limits, "preview and exported green pixels", bands, "SHA-256", file.sha256);
  };
  const log = [-12.06, -11.94], linear = [8.8e-13, 1.12e-12];
  const initial = await image();
  await apply("log10", log);
  const changed = src => page.waitForFunction(prev => {
    const img = document.getElementById("map-image");
    return !img.hidden && img.src !== prev && img.complete && img.naturalWidth;
  }, src);
  await changed(initial);
  const applied = await image();
  await page.selectOption("#map-scale", "linear");
  await save("log10", log);
  await page.route("**/api/map?**", route => route.fulfill({status:400,json:{error:"synthetic rejected map"}}), {times:1});
  await apply("linear", linear);
  await page.locator("#map-diagnostics").filter({hasText:"synthetic rejected map"}).waitFor();
  assert.ok((await image()) === applied);
  assert.ok(await page.locator("#map-image").isVisible());
  await save("log10", log);
  let release, sent;
  const delayed = new Promise(resolve => { sent=resolve; });
  const gate = new Promise(resolve => { release=resolve; });
  await page.route("**/api/map?**", async route => {
    const response = await route.fetch();
    sent();
    await gate;
    await route.fulfill({response});
  }, {times:1});
  await apply("log10", [-13, -11]);
  await Promise.race([delayed, page.waitForTimeout(30000).then(() => { throw Error("old frame missing"); })]);
  await apply("linear", linear);
  await changed(applied);
  const newest = await image();
  const late = page.waitForResponse("**/api/map?**");
  release();
  await (await late).finished();
  await save("linear", linear);
  assert.equal((await image()) === newest, true);
}

async function checkWorkspace(page) {
  const root = await page.textContent("#data-root");
  assert.equal(path.basename(root), "data");
  const second = path.join(path.dirname(root), "workspace-b");
  const nav = name => page.click('[data-page="'+name+'"]');
  let submits = 0;
  await page.route("**/api/sync", route => {
    submits++;
    return route.fulfill({status:400,json:{error:"offline stop"}});
  });
  const oldRows = {columns:["来源","产品","状态","开始 UTC","结束 UTC"],rows:[
    ["gfz","Kp","failed","2025-01-01T00:00:00Z","2025-01-01T03:00:00Z"],
  ]};
  await page.route("**/api/sync/jobs", r=>r.fulfill({json:oldRows}), {times:1});
  await nav("sync");
  await page.locator("#sync-jobs tbody tr").filter({hasText:"failed"}).first().click();
  assert.match(await page.innerText("#sync-job-details"), /gfz/);
  assert.equal(await page.isEnabled("#sync-retry"), true);
  await nav("settings");
  await page.evaluate(() => {
    for (const id of ["log","history-details-text","overview-recent","sync-run-note"]) {
      document.getElementById(id).textContent = "synthetic-previous";
    }
    const get = window.fetch;
    window.fetch = async (...args) => {
      const response = await get(...args);
      if (args[0] === "/api/sync/jobs" && !window.delayedJobs) {
        window.delayedJobs = true;
        await new Promise(r => {window.releaseJobs = r;});
        return new Response(JSON.stringify({columns:["状态"],rows:[["synthetic-previous"]]}));
      }
      return response;
    };
    window.previousJobs = loadSyncJobs();
  });
  await page.waitForFunction(() => window.delayedJobs);
  const change = async target => {
    page.once("dialog", d => d.accept(target));
    const [r] = await Promise.all([page.waitForResponse("**/api/workspace"),page.click("#change-root")]);
    assert.equal(r.status(), 200);
    await page.waitForFunction(x => document.getElementById("data-root")?.textContent === x, target);
    await page.waitForFunction(() => !selectingDensity &&
      document.getElementById("overview-message").textContent.trim().length > 0);
    return (await r.json()).workspace_id;
  };
  const previous = await page.evaluate(() => S.bootstrap.workspace_id);
  const current = await change(second);
  assert.notEqual(current,previous);
  assert.equal(await page.evaluate(() => S.syncSelection), null);
  for (const id of ["log","history-details-text","overview-recent","sync-run-note","sync-job-details"])
    assert.doesNotMatch(await page.textContent("#"+id), /synthetic-previous|gfz/);
  await nav("sync");
  assert.equal(await page.isDisabled("#sync-retry"), true);
  await page.evaluate(() => document.getElementById("sync-retry").click());
  assert.equal(submits,0);
  await nav("settings");
  assert.notEqual(await change(root), previous);
  await page.evaluate(async () => {
    window.releaseJobs();
    await Promise.race([window.previousJobs, new Promise((_, reject) =>
      setTimeout(() => reject(new Error("delayed jobs did not settle")), 5000))]);
  });
  assert.doesNotMatch(await page.textContent("#sync-jobs"), /synthetic-previous/);
  assert.equal(await page.evaluate(() => S.syncSelection),null);
  assert.equal(await page.evaluate(() => S.job),null);
  console.log("Workspace A-B-A preserved isolation across delayed jobs, selections and retries");
}

module.exports = async function checkIntegrity(browser, url, only) {
  for (const check of [checkMapExport,checkWorkspace]) {
    if (only && only !== check.name) continue;
    const context = await browser.newContext({viewport:{width:1366,height:840}});
    await context.route("**/*", route => new URL(route.request().url()).origin===url ? route.continue():route.abort());
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    try {
      await page.goto(url);
      await page.locator("#version:not(:empty)").waitFor({state:"attached"});
      await check(page,url);
      assert.deepEqual(errors,[]);
    } finally { await context.close(); }
  }
};
