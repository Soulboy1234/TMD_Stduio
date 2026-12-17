"use strict";
// UI-07. Synthetic registry states and an invalid offline window only.
const assert = require("node:assert/strict");

module.exports = async function checkStatusAndTime(page) {
  const models = [
    ["synthetic-a", "available", "可用"],
    ["synthetic-b", "experimental", "实验性"],
    ["synthetic-blocked", "unavailable", "不可用"],
    ["synthetic-restricted", "license_pending", "许可待确认"],
  ];
  const go = id => page.click(`#nav [data-page="${id}"]`);
  await go("models");
  for (const [id, raw, label] of models) {
    const row = page.locator(`#model-list [data-model="${id}"]`);
    assert.equal(await row.locator(".badge").innerText(), label);
    await row.locator("button").click();
    const hint = await page.innerText("#model-summary .hint");
    assert.equal(hint.split(" · ")[0], label);
    assert.ok(!hint.includes(raw));
    assert.equal(JSON.parse(await page.textContent("#model-details")).状态, raw);
    assert.equal(await row.locator("input").isDisabled(), ["unavailable", "license_pending"].includes(raw));
  }
  await page.click('#model-list [data-model="tmd_resnet"] button');
  assert.match(await page.innerText("#model-summary .hint"), /实验性 · 已停用/);

  assert.match(await page.innerText("#model-summary"), /独立基准待验证/);
  assert.match(JSON.parse(await page.textContent("#model-details")).验证, /^experimental:/);

  await go("settings");
  await page.click("#settings-tab-overview");
  await page.locator("#overview-models").filter({hasText:"synthetic-restricted"}).waitFor();
  const overview = await page.innerText("#overview-models");
  assert.doesNotMatch(overview, /experimental|license_pending|unavailable|pending|unknown/);
  for (const [id, , label] of models) assert.ok(overview.includes(`${id} · ${label} ·`));
  await go("orbit");
  await page.locator('#orbit-model option[value="synthetic-a"]').waitFor({state:"attached"});
  for (const [id, , label] of models.slice(0, 2)) {
    assert.ok((await page.textContent(`#orbit-model option[value="${id}"]`)).endsWith(label));
    assert.ok((await page.textContent(`#model-rows .model-row:has([data-model="${id}"]) .meta`)).startsWith(label));
  }

  await go("browse");
  const start = "2025-01-01T00:00:00Z";
  await page.fill("#browse-start", start);
  for (const [end, text] of [[start, "开始时间必须早于结束时间"], ["bad", "时区"]]) {
    await page.fill("#browse-end", end);
    const [response] = await Promise.all([page.waitForResponse("**/api/browse"), page.click("#browse-query")]);
    assert.equal(response.status(), 400);
    const {error, diagnostic} = await response.json();
    assert.ok(error.includes(text) && diagnostic);
    await page.locator("#toast").filter({hasText:text}).waitFor();
    assert.equal(await page.innerText("#toast"), error);
  }
  await go("sync");
  await page.selectOption("#sync-source", "gfz");
  await page.fill("#sync-window-start", start);
  await page.fill("#sync-window-end", "2024-12-31T23:59:59Z");
  await page.click("#sync-check");
  await page.locator("#sync-result").filter({hasText:"开始时间必须早于结束时间"}).waitFor();
  await go("simulation");
};
