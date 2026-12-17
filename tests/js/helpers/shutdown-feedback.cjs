"use strict";
// Never terminate the shared browser fixture. Each case owns an isolated page.
const assert = require("node:assert/strict");

module.exports = async function checkShutdown(browser, url) {
  for (const scenario of ["undelivered", "lost", "still-alive", "timeout", "stopped"]) {
    const context = await browser.newContext({viewport:{width:1366,height:840}});
    const errors = [];
    let requests = 0, probes = 0;
    try {
      await context.route("**/*", async route => {
        const request = route.request(), target = new URL(request.url());
        if (target.origin !== new URL(url).origin) return route.abort();
        if (target.pathname === "/api/shutdown") {
          assert.equal(request.method(), "POST");
          ++requests;
          if (scenario === "undelivered" || scenario === "lost") return route.abort();
          return route.fulfill({json:{ok:true}});
        }
        if (requests && target.pathname === "/api/bootstrap") {
          ++probes;
          if (scenario === "timeout") return; // Let the page's health-check timeout fire.
          if (scenario === "lost" || scenario === "stopped") return route.abort();
        }
        return route.continue();
      });
      const page = await context.newPage();
      page.on("pageerror", error => errors.push(error.message));
      page.on("dialog", dialog => dialog.accept());
      await page.goto(url);
      await page.locator("#version:not(:empty)").waitFor({state:"attached"});
      await page.click("#quit");
      await page.waitForFunction(() => !document.getElementById("quit") ||
        /仍在运行|无法确认/.test(document.getElementById("status").textContent), null, {timeout:12000});
      assert.equal(requests, 1);
      if (scenario === "stopped") {
        assert.match(await page.textContent("body"), /本地服务已停止/);
        assert.equal(await page.locator("#quit").count(), 0);
      } else {
        assert.doesNotMatch(await page.textContent("body"), /本地服务已停止/);
        assert.match(await page.textContent("#status"), ["lost", "timeout"].includes(scenario) ? /无法确认/ : /仍在运行/);
        assert.equal(await page.isEnabled("#quit"), true);
      }
      assert.ok(probes > 0);
      assert.deepEqual(errors, []);
      console.log("Shutdown feedback", scenario, "passed");
    } finally {
      await context.close();
    }
  }
};
