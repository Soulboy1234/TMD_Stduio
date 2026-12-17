"use strict";
const assert = require("node:assert/strict");

// Let the other tab activate its own group after publication but before
// delivery of the original response. Never substitute a synthetic job reply.
module.exports = async function checkGridTabs(browser, url, panelArchive) {
  const context = await browser.newContext({viewport: {width:1366, height:840}});
  await context.route("**/*", route => new URL(route.request().url()).origin === url
    ? route.continue() : route.abort());
  const errors = [];
  try {
    const a = await context.newPage(), b = await context.newPage();
    for (const tab of [a, b]) {
      tab.on("pageerror", error => errors.push(error.message));
      await tab.goto(url);
      await tab.locator("#version:not(:empty)").waitFor({state:"attached"});
      await tab.selectOption("#resolution", "5");
      await tab.uncheck("#sync");
      await tab.selectOption("[data-mode=synthetic-a]", "database");
      await tab.fill("#time", tab === a ? "2025-01-02T09:00:00Z" : "2025-01-01T03:00:00Z");
    }
    const shown = tab => tab.evaluate(() => ({
      id:S.densityId, picker:document.querySelector("#density-group").value,
      runs:S.results.fields.map(field => field.run_id), map:S.map.meta.sample_run_ids,
    }));
    const verify = async (tab, id, runs) => {
      await tab.bringToFront();
      await tab.locator("#sample-query:enabled").waitFor();
      assert.deepEqual(await shown(tab), {id, picker:id, runs, map:runs});
      await tab.fill("#sample-latitude", "0");
      await tab.fill("#sample-longitude", "0");
      const [sample] = await Promise.all([tab.waitForResponse("**/api/sample"), tab.click("#sample-query")]);
      assert.equal(sample.status(), 200);
      assert.deepEqual(sample.request().postDataJSON().sample_run_ids, runs);
      const [archive, request] = await Promise.all([
        panelArchive(tab, "#simulation-results"), tab.waitForRequest("**/api/results/export"),
      ]);
      assert.equal(archive.run, runs[0]);
      assert.deepEqual(request.postDataJSON().result_ids, [id]);
      assert.deepEqual(request.postDataJSON().run_ids, runs);
      assert.equal(request.postDataJSON().workspace_id, await tab.evaluate(() => S.bootstrap.workspace_id));
    };
    const race = async (tab, other, selected, kind, source) => {
      await other.reload();
      await other.selectOption("#density-group", selected.id);
      await other.locator("#density-switch:enabled").waitFor();
      await tab.bringToFront();
      const start = kind === "grid" ? "/api/simulation" : "/api/history/" + kind;
      let completed, switched;
      const intercept = async route => {
        const response = await route.fetch();
        try {
          const body = await response.json(), job = body.job || body;
          if (!completed && job.kind === kind && job.status === "completed") {
            completed = job.result;
            const [reply] = await Promise.all([
              other.waitForResponse("**/api/results/select"), other.click("#density-switch"),
            ]);
            switched = (await reply.json()).result_id;
          }
        } finally {
          await route.fulfill({response});
        }
      };
      await tab.route("**/api/job?*", intercept);
      await tab.route("**" + start, intercept);
      const [map] = await Promise.all([
        tab.waitForResponse(reply => new URL(reply.url()).pathname === "/api/map", {timeout:45000}),
        source ? tab.evaluate(async ([path, ids]) => trackJob(await api(path, {run_ids:ids})),
          [start, source.runs]) : tab.click("#start"),
      ]);
      await tab.unroute("**/api/job?*", intercept);
      await tab.unroute("**" + start, intercept);
      assert.equal(switched, selected.id);
      const id = completed.result_id, runs = completed.fields.map(field => field.run_id);
      assert.notEqual(id, switched);
      assert.equal(new URL(map.url()).searchParams.get("result_id"), id, kind);
      assert.equal(completed.workspace_id, await tab.evaluate(() => S.bootstrap.workspace_id));
      assert.equal(await tab.evaluate(async () => (await api("/api/library?kind=grid")).current_id), switched);
      await verify(tab, id, runs);
      await verify(other, selected.id, selected.runs);
      return {id, runs};
    };
    await b.click("#start");
    await b.locator("#sample-query:enabled").waitFor({timeout:45000});
    const first = await shown(b);
    const second = await race(a, b, first, "grid");
    assert.equal(await a.inputValue("#time"), "2025-01-02T09:00:00Z");
    assert.deepEqual(await race(a, b, first, "open", second), second);
    const rerun = await race(b, a, second, "rerun", first);
    assert.notDeepEqual(rerun.runs, first.runs);
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
  }
};
