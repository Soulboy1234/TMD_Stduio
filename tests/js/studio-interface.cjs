"use strict";
// Optional browser regression: node tests/js/studio-interface.cjs with Playwright and Chrome.
// Isolate the synthetic console, preferences and data. Closing stdin shuts down the server.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const path = require("node:path");
const { createInterface } = require("node:readline");
const { chromium } = require("playwright");

const fixture = `
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.acceptance.verify_web_console import open_console

with TemporaryDirectory(prefix="studio-ui-") as tmp:
    root = Path(tmp)
    os.environ["MPLCONFIGDIR"] = str(root / "matplotlib")
    console = open_console(root / "data", root / "preferences.json", synthetic=True)
    try:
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
}

async function checkSimulation(page) {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.click('[data-page="simulation"]');
  for (const id of ["simulation-results", "sim-form"]) {
    await page.click(`a[href="#${id}"]`);
    await page.waitForFunction(id => document.activeElement.id === id, id);
  }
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
  await page.click("#start");
  await page.locator("#map-image").waitFor({ timeout: 60000 });
  assert.ok(await page.locator("#open-history").isHidden());
  await page.click("#sample-query");
  await page.locator("#sample-table tbody tr").first().waitFor();
  assert.equal(await page.locator("#sample-table tbody tr").count(), 2);
  await page.click('[data-page="comparison"]');
  await page.locator("#comparison-image").waitFor();
  await page.selectOption("#comparison-view", "diff:absolute");
  await page.click("#comparison-sample");
  await page.locator("#comparison-table tbody tr").first().waitFor();
  assert.match(await page.innerText("#comparison-diagnostics"), /A − B/);
}

async function verify(browser, url) {
  const page = await browser.newPage({
    viewport: { width: 1366, height: 840 }, colorScheme: "light", reducedMotion: "no-preference",
  });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(8000);
  await page.route("**/*", route =>
    new URL(route.request().url()).origin === url ? route.continue() : route.abort());
  await page.goto(url);
  await page.locator("#version:not(:empty)").waitFor({ state: "attached" });
  await checkPage(page, "simulation");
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
  assert.deepEqual(errors, []);
}

async function run() {
  const cwd = path.resolve(__dirname, "../..");
  const python = path.join(cwd, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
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
    await verify(browser, url);
  } finally {
    server.stdin.end();
    await browser?.close();
    assert.equal((await stopped)[0], 0, "Synthetic console failed");
  }
  console.log("Studio navigation, controls, keyboard, responsive layout, appearance, synthetic maps and sampling passed");
}

run().catch(error => { console.error(error); process.exitCode = 1; });
