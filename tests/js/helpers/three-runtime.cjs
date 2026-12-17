"use strict";
const assert = require("node:assert/strict");

// A cold page must stay fully offline, including retries after a failed module fetch.
module.exports = async function checkThreeRuntime(browser, url) {
  const page = await browser.newPage();
  const paths = [], warnings = [];
  page.on("console", msg => {
    if (/build\/three.*deprecated|Multiple instances of Three/i.test(msg.text())) warnings.push(msg.text());
  });
  await page.route("**/*", route => {
    const target = new URL(route.request().url());
    if (target.origin !== url) return route.abort();
    if (target.pathname.includes("/vendor/three.")) {
      paths.push(target.pathname);
      if (paths.length === 1) return route.abort();
    }
    return route.continue();
  });
  try {
    await page.goto(url);
    await page.locator("#version:not(:empty)").waitFor({state:"attached"});
    assert.deepEqual(paths, []);
    const result = await page.evaluate(async () => {
      const failed = await ensureGlobeRuntime().then(() => false, () => true);
      const [a,b] = await Promise.all([ensureGlobeRuntime(),ensureGlobeRuntime()]);
      return {failed, revision:a.three.REVISION, shared:a === b && b === await ensureGlobeRuntime(),
        noGlobal:typeof window.THREE === "undefined"};
    });
    assert.deepEqual(result, {failed:true, revision:"155", shared:true, noGlobal:true});
    assert.deepEqual(paths, Array(2).fill("/static/vendor/three.module.min.mjs"));
    assert.deepEqual(warnings, []);
    console.log("Offline Three.js r155 cold load, failure retry and shared ES module passed");
  } finally {
    await page.close();
  }
};
