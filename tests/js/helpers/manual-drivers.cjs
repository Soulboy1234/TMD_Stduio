"use strict";
// Isolated page. Only the two synthetic adapters are ever submitted.
const assert=require("node:assert/strict");
const {readFile}=require("node:fs/promises");

module.exports=async function checkManualDrivers(browser,url){
  const page=await browser.newPage({viewport:{width:1200,height:820},colorScheme:"dark"});
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.setDefaultTimeout(8500);
  await page.route("**/*",route=>new URL(route.request().url()).origin===url?route.continue():route.abort());
  const download=async button=>{
    const [item]=await Promise.all([page.waitForEvent("download"),button.click()]);
    return readFile(await item.path());
  };
  const csv=(contents,name="same.csv")=>({name,mimeType:"text/csv",buffer:Buffer.from(contents)});
  const value=body=>body.toString().replaceAll("REPLACE_WITH_VALUE","100");
  const input='input[type="file"]';
  const choose=async (element,files)=>{
    const [picker]=await Promise.all([page.waitForEvent("filechooser"),element.click()]);
    await picker.setFiles(files);
  };
  const ready=async row=>{
    try {await row.locator(".md-ok").first().waitFor();}
    catch(error){throw new Error(error.message+" · "+await row.innerText());}
  };
  try {
    await page.goto(url);
    await page.waitForSelector('#model-rows [data-model="synthetic-a"]');
    const check=id=>page.locator('#model-rows [data-model="'+id+'"]');
    const mode=id=>page.locator('#model-rows [data-mode="'+id+'"]');
    const tmd='#model-list [data-model="tmd_resnet"] input';
    await page.click('[data-page="models"]');
    await page.check(tmd);
    await check("tmd_resnet").waitFor({state:"attached"});
    await page.click('[data-page="simulation"]');
    await check("synthetic-b").uncheck();
    await check("synthetic-a").check();
    await mode("synthetic-a").selectOption("manual");
    const panel=page.locator("#density-manual-drivers");
    const first=panel.locator(".md-row").first();
    const single=await download(panel.locator(".md-primary [data-do=download]"));
    assert.match(single.toString(),/^time_utc,flux \(sfu\)\r?\n/);
    await panel.locator(input).setInputFiles(csv(single));
    await first.locator(".md-error").filter({hasText:"第 2 行"}).waitFor();
    await choose(first.locator("[data-do=choose]"),csv(value(single),"a <b>.csv"));
    await ready(first);
    assert.match(await first.innerText(),/a <b>.csv/);
    const initial=await page.inputValue("#time");
    // Deliver an obsolete success after a time change. It must never mark the new UTC ready.
    let unblock,received;
    const held=new Promise(resolve=>{unblock=resolve;});
    const started=new Promise(resolve=>{received=resolve;});
    await page.route("**/api/manual/preview",async route=>{
      const response=await route.fetch();
      received();await held;
      await route.fulfill({response});
    },{times:1});
    await choose(first.locator("[data-do=choose]"),csv(value(single)));
    await started;
    await page.fill("#time","2001-01-01T00:00:00Z");
    await page.locator("#time").press("Tab");
    unblock();
    await first.locator(".md-error").filter({hasText:"缺少"}).waitFor();
    await page.fill("#time",initial);
    await page.locator("#time").press("Tab");
    await ready(first);
    await first.locator(".md-notes summary").press("Enter");
    await first.locator("[data-note=scenario]").selectOption("forecast");
    await first.locator(".md-error").filter({hasText:"签发"}).waitFor();
    await first.locator("[data-note=source]").fill("离线预报测试");
    await first.locator("[data-note=issued_at]").fill("2000-01-01T00:00:00Z");
    await first.locator("[data-note=use_coverage]").check();
    await page.check("#q-predicted");
    await ready(first);
    await first.locator("[data-note=scenario]").selectOption("historical");
    await ready(first);
    assert.equal(await first.locator("[data-note=issued_at]").count(),0);
    await check("tmd_resnet").check();
    await mode("tmd_resnet").selectOption("manual");
    const zip=await download(panel.locator(".md-primary [data-do=download]"));
    assert.equal(zip.subarray(0,2).toString(),"PK");
    const tmdRow=panel.locator(".md-row").last();
    const template=await download(tmdRow.locator("[data-do=download]"));
    assert.equal(template.toString().split("\n")[0].split(",").length,59);
    for(const order of [true,false]){
      await first.locator("[data-do=remove]").click();
      const files=[csv(value(single)),csv(value(template))];
      await choose(panel.locator(".md-primary [data-do=choose]"),order?files:files.reverse());
      await panel.locator(".md-count").filter({hasText:"2 / 2"}).waitFor();
      assert.equal(await first.locator("[data-note=source]").inputValue(),"");
      await tmdRow.locator("[data-do=remove]").click();
    }
    await check("tmd_resnet").uncheck();
    await check("synthetic-b").check();
    await mode("synthetic-b").selectOption("manual");
    await choose(panel.locator(".md-primary [data-do=choose]"),csv(value(single),"other.csv"));
    const conflict=panel.locator(".md-pending");
    await conflict.locator("select").selectOption("1");
    await conflict.locator("[data-do=assign]").click();
    await panel.locator(".md-count").filter({hasText:"2 / 2"}).waitFor();
    assert.match(await first.innerText(),/same\.csv/);
    assert.equal(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth+1),true);
    await page.emulateMedia({colorScheme:"light"});
    await page.click('[data-page="orbit"]');
    await page.locator('#orbit-model option[value="synthetic-a"]').waitFor({state:"attached"});
    await page.selectOption("#orbit-density-mode","model");
    await page.selectOption("#orbit-model","synthetic-a");
    await page.selectOption("#orbit-driver-input","manual");
    const orbit=page.locator("#orbit-manual-drivers");
    const orbitFile=await download(orbit.locator(".md-primary [data-do=download]"));
    assert.equal(single.toString().split("\n")[0],orbitFile.toString().split("\n")[0]);
    await orbit.locator(input).setInputFiles(csv(value(orbitFile)));
    const current=orbit.locator(".md-row").first();
    await ready(current);
    await page.selectOption("#orbit-driver-interpolation","linear");
    await current.locator(".md-ok").filter({hasText:"线性"}).waitFor();
    await orbit.locator("[data-backup]").selectOption("synthetic-b");
    const backup=orbit.locator(".md-row").last();
    await choose(backup.locator("[data-do=choose]"),csv(orbitFile,"bad.csv"));
    await backup.locator(".md-error").waitFor();
    const [preflight]=await Promise.all([page.waitForRequest("**/api/orbit/validate"),page.click("#orbit-validate")]);
    assert.deepEqual(preflight.postDataJSON().manual_files.map(f=>f.model),["synthetic-a"]);
    await page.waitForFunction(()=>S.job?.kind==="orbit_validate"&&S.job.status!=="running");
    assert.equal(await page.evaluate(()=>S.job.status),"completed");
    await page.locator("#orbit-config").evaluate(node=>node.closest("details").open=true);
    const saved=JSON.parse(await download(page.locator("#orbit-save-json")));
    assert.ok(!saved.manual_files);
    assert.equal(saved.environment.drivers[0][1][0].interpolation,"linear");
    await page.selectOption("#orbit-model","synthetic-b");
    await current.locator(".md-error").waitFor();
    assert.match(await current.innerText(),/bad\.csv/);
    await page.selectOption("#orbit-model","synthetic-a");
    await ready(current);
    await page.click('[data-page="models"]');
    await page.uncheck(tmd);
    await check("tmd_resnet").waitFor({state:"detached"});
    assert.deepEqual(errors,[]);
    console.log("Shared CSV panels passed templates, reverse order, conflicting files, notes, sampling and one-model orbit configuration");
  } finally {await page.close();}
};
