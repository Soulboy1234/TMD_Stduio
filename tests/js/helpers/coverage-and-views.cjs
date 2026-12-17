"use strict";
// The overview fixture contains synthetic time tags only. The button below
// submits an offline coverage check against the temporary console.
const assert = require("node:assert/strict");

async function checkCoverage(page) {
  const start = "2025-01-01T00:00:00Z", end = "2025-01-02T00:00:00Z";
  await page.route("**/api/sync/overview", async route => {
    const response = await route.fetch();
    const data = await response.json();
    const gfz = data.sources.find(item => item.source === "gfz");
    const kp = gfz.products.find(item => item.product_id === "Kp");
    Object.assign(kp, {first_utc:start, last_utc:"2025-01-01T21:00:00Z", rows:8});
    Object.assign(gfz, {first_utc:start, last_utc:kp.last_utc, rows:8, end_utc:end});
    await route.fulfill({response, json:data});
  });
  await page.click('[data-page="sync"]');
  await page.selectOption("#sync-source", "gfz");
  await page.click("#sync-use-coverage");
  const [check] = await Promise.all([
    page.waitForRequest("**/api/sync/batch"), page.click("#sync-check"),
  ]);
  assert.deepEqual(check.postDataJSON(), {source:"gfz", scope:"source", mode:"check", start, end});
  assert.equal(await page.inputValue("#sync-window-start"), start);
  assert.equal(await page.inputValue("#sync-window-end"), end);
  await page.locator("#sync-targets-box").waitFor();
  await page.selectOption("#sync-source", "kyoto");
  assert.ok(await page.isDisabled("#sync-use-coverage"));
}

async function checkUtc(page) {
  await page.click('[data-page="sync"]');
  await page.fill("#sync-window-start", "2024-12-31T22:11:38Z");
  await page.fill("#sync-window-end", "2025-01-01T23:59:59Z");
  await page.locator("#sync-window-end").blur();
  for (const colorScheme of ["light", "dark"]) {
    await page.emulateMedia({colorScheme});
    for (let width = 360; width <= 430; width += 5) {
      await page.setViewportSize({width,height:844});
      const measurements = await page.locator(".sync-config input").evaluateAll(inputs =>
        inputs.map(input => {
          const style = getComputedStyle(input);
          const ctx = document.createElement("canvas").getContext("2d");
          ctx.font = style.font;
          const available = input.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
          const required = Math.ceil(ctx.measureText(input.value).width);
          return {available, required, cropped:input.scrollWidth > input.clientWidth + 1};
        }));
      assert.equal(measurements.length, 2);
      assert.ok(measurements.every(m => m.available >= m.required && !m.cropped),
        `${width}px ${colorScheme} UTC fields: ${JSON.stringify(measurements)}`);
    }
  }
}

async function checkLock(page) {
  await page.setViewportSize({width:1366,height:840});
  await page.click('[data-page="simulation"]');
  await page.uncheck("#sync");
  await page.selectOption("#output", "time_series");
  await page.selectOption("[data-mode=synthetic-a]", "database");
  await page.fill("#time", "2025-01-01T00:00:00Z");
  await page.fill("#series-end", "2025-01-01T03:00:00Z");
  await page.fill("#series-step", "1");
  const image = page.locator("#series-image");
  const badge = page.locator("#series-image + .view-lock");
  const unobstructed = async () => {
    const rect = await image.evaluate(el => {
      const viewport = el.parentElement.getBoundingClientRect();
      const lock = el.nextElementSibling.getBoundingClientRect();
      return {top:viewport.top, bottom:lock.bottom, right:lock.right, width:lock.width};
    });
    assert.ok(rect.width >= 30 && rect.right <= page.viewportSize().width && rect.bottom <= rect.top,
      `Lock overlaps the chart at ${page.viewportSize().width}px: ${JSON.stringify(rect)}`);
  };
  for (const count of [1, 2]) {
    if (count === 2) {
      await page.check('input[data-model="synthetic-b"]');
      await page.selectOption("[data-mode=synthetic-b]", "automatic");
    }
    const [response] = await Promise.all([page.waitForResponse("**/api/simulation"), page.click("#start")]);
    assert.equal(response.status(), 202);
    await page.waitForFunction(n => S.results?.fields?.length === n, count, {timeout:30000});
    await image.waitFor({timeout:60000});
    for (const width of [1366, 390]) {
      await page.setViewportSize({width,height:840});
      await unobstructed();
      await badge.click();
      await badge.press("=");
      assert.equal(await badge.getAttribute("data-zoom"), "150%");
      await unobstructed();
      await badge.press("0");
      await badge.press("Escape");
      assert.equal(await badge.getAttribute("data-zoom"), "100%");
      assert.ok(await image.evaluate(el => el.classList.contains("view-locked")));
    }
  }
}

module.exports = async (browser, url) => {
  const page = await browser.newPage({viewport:{width:1366,height:840}, reducedMotion:"reduce"});
  await page.route("**/*", route => new URL(route.request().url()).origin === url
    ? route.continue() : route.abort());
  try {
    await page.goto(url);
    await page.locator("#version:not(:empty)").waitFor({state:"attached"});
    await checkCoverage(page);
    await checkUtc(page);
    await checkLock(page);
    console.log("Half-open coverage window, narrow UTC fields and unobstructed time-chart controls passed");
  } finally {
    await page.close();
  }
};
