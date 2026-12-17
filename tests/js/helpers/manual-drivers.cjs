"use strict";
// Isolated page. Only the two synthetic adapters are ever submitted.
const assert=require("node:assert/strict");
const {execFileSync}=require("node:child_process");
const {readFile}=require("node:fs/promises");

module.exports=async function checkManualDrivers(browser,url,python){
  const page=await browser.newPage({viewport:{width:1200,height:820},colorScheme:"dark"});
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.setDefaultTimeout(8500);
  await page.route("**/*",route=>new URL(route.request().url()).origin===url?route.continue():route.abort());
  const download=async button=>{
    const [item]=await Promise.all([page.waitForEvent("download"),button.click()]);
    const body=await readFile(await item.path());
    if(!item.suggestedFilename().endsWith(".zip"))return body;
    assert.equal(body.subarray(0,2).toString(),"PK");
    return execFileSync(python,["-c",`
from zipfile import ZipFile
import sys,io
body=sys.stdin.buffer.read()
with ZipFile(io.BytesIO(body)) as z:
    names=z.namelist()
    csv=[n for n in names if n.endswith(".csv")]
    assert len(names)==2*len(csv)
    for n in csv:
        assert "合成示例" in z.read(n[:-4]+".README.txt").decode()
    sys.stdout.buffer.write(z.read(csv[0]) if len(csv)==1 else body)
`],{input:body});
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
  const purpose=row=>row.locator("[data-note=scenario]");
  const source=row=>row.locator("[data-note=source]");
  const mark=async row=>{
    assert.ok(await purpose(row).isVisible());
    assert.equal(await purpose(row).inputValue(),"");
    await purpose(row).selectOption("hypothetical");
    assert.equal(await purpose(row).inputValue(),"hypothetical");
    await purpose(row).selectOption("historical");
    await purpose(row).press("Tab");
    assert.ok(await source(row).evaluate(el=>el===document.activeElement));
    await source(row).fill("离线合成测试");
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
    assert.equal(await page.locator("#manual-box input[accept*=json]").count(),0);
    await mark(first);
    const single=await download(panel.locator(".md-primary [data-do=download]"));
    assert.match(single.toString(),/^time_utc,flux \(sfu\)\r?\n/);
    await panel.locator(input).setInputFiles(csv(single));
    await first.locator(".md-error").filter({hasText:"第 2 行"}).waitFor();
    assert.equal(await purpose(first).inputValue(),"historical");
    assert.equal(await source(first).inputValue(),"离线合成测试");
    await choose(first.locator("[data-do=choose]"),csv(value(single),"a <b>.csv"));
    await ready(first);
    assert.equal(await purpose(first).inputValue(),"");
    assert.equal(await source(first).inputValue(),"");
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
    await first.locator(".md-error").filter({hasText:"覆盖"}).waitFor();
    await page.fill("#time",initial);
    await page.locator("#time").press("Tab");
    await ready(first);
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
      assert.equal(await purpose(first).inputValue(),"");
      await mark(first);
      const files=[csv(value(single)),csv(value(template))];
      await choose(panel.locator(".md-primary [data-do=choose]"),order?files:files.reverse());
      await panel.locator(".md-count").filter({hasText:"2 / 2"}).waitFor();
      assert.equal(await source(first).inputValue(),"离线合成测试");
      assert.equal(await purpose(first).inputValue(),"historical");
      assert.equal(await purpose(tmdRow).inputValue(),"");
      assert.equal(await source(tmdRow).inputValue(),"");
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
    const current=orbit.locator(".md-row").first();
    await mark(current);
    await orbit.locator(input).setInputFiles(csv(value(orbitFile)));
    await ready(current);
    assert.equal(await source(current).inputValue(),"离线合成测试");
    assert.equal(await purpose(current).inputValue(),"historical");
    await current.locator(".md-ok").filter({hasText:"线性"}).waitFor();
    assert.equal(await orbit.locator("[data-backup]").count(),0);
    await page.selectOption("#orbit-model","synthetic-b");
    await page.selectOption("#orbit-driver-input","manual");
    assert.equal(await orbit.locator(".md-row").count(),1);
    assert.equal(await purpose(current).inputValue(),"");
    await choose(orbit.locator(".md-primary [data-do=choose]"),csv(orbitFile,"bad.csv"));
    await current.locator(".md-error").waitFor();
    await page.selectOption("#orbit-model","synthetic-a");
    await ready(current);
    const [preflight]=await Promise.all([page.waitForRequest("**/api/orbit/validate"),page.click("#orbit-validate")]);
    assert.deepEqual(preflight.postDataJSON().manual_files.map(f=>f.model),["synthetic-a"]);
    await page.waitForFunction(()=>S.job?.kind==="orbit_validate"&&S.job.status!=="running");
    assert.equal(await page.evaluate(()=>S.job.status),"completed");
    await page.locator("#orbit-config").evaluate(node=>node.closest("details").open=true);
    const saved=JSON.parse(await download(page.locator("#orbit-save-json")));
    assert.ok(!saved.manual_files);
    assert.equal(saved.environment.scenario,"historical");
    assert.equal(saved.environment.source,"离线合成测试");
    assert.equal(saved.environment.manual_csv.declared,true);
    assert.equal(saved.environment.drivers[0][1][0].interpolation,"linear");
    await page.selectOption("#orbit-model","synthetic-b");
    await current.locator(".md-error").waitFor();
    assert.match(await current.innerText(),/bad\.csv/);
    await page.selectOption("#orbit-model","synthetic-a");
    await ready(current);
    assert.equal(await purpose(current).inputValue(),"historical");
    await page.fill("#orbit-config",JSON.stringify(saved));
    await page.click("#orbit-apply-json");
    await page.locator("#orbit-input-notes #orbit-scenario").waitFor();
    assert.equal(await page.inputValue("#orbit-scenario"),"historical");
    assert.equal(await purpose(current).count(),0);
    await page.click('[data-page="models"]');
    await page.uncheck(tmd);
    await check("tmd_resnet").waitFor({state:"detached"});
    assert.deepEqual(errors,[]);
    console.log("Shared CSV panels passed templates, reverse order, conflicting files, notes, sampling and one-model orbit configuration");
  } finally {await page.close();}
};
