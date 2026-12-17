"use strict";
// Only inspect registry definitions and payloads. Never invoke a model kernel here.
const assert = require("node:assert/strict");
module.exports = async function checkSharedSettings(browser,url) {
  const page = await browser.newPage({viewport:{width:1180,height:860}});
  page.setDefaultTimeout(8500);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.route("**/*",r=>new URL(r.request().url()).origin===url?r.continue():r.abort());
  const go=name=>page.click(`#nav [data-page="${name}"]`);
  const choices = {
    nrlmsis21:["automatic","database","manual"],
    jb2008:["automatic","database","manual"],
    tmd_resnet:["database","manual"],
  };
  const snapshot=root=>root.locator(".model-field:visible").evaluateAll(nodes=>nodes.map(node=>{
    const combo=node.querySelector("select");
    return {title:node.querySelector(".field-name label").textContent, value:combo.value,
      help:node.querySelector("p").textContent,
      options:Array.from(combo.options, o=>[o.value,o.textContent])};
  }));
  const env=()=>page.evaluate(()=>JSON.parse(document.querySelector("#orbit-config").value).environment);
  const enable=async (model,enabled)=>{
    await go("models");
    await page.setChecked(`#model-list [data-model="${model}"] input`,enabled);
    await page.locator(`#model-rows [data-model="${model}"]`).waitFor({state:enabled?"attached":"detached"});
  };
  try {
    await page.goto(url);
    await page.waitForSelector("#model-rows .model-row");
    for(const id of Object.keys(choices))await enable(id,true);
    await go("orbit");
    await page.locator('#orbit-model option[value="nrlmsis21"]').waitFor({state:"attached"});
    await page.selectOption("#orbit-density-mode","model");
    assert.equal(await page.locator("#orbit-strategy input:checked").count(),5);
    for(const [id,modes] of Object.entries(choices)) {
      await page.selectOption("#orbit-model",id);
      assert.equal((await env()).driver_mode,modes[0]);
      const row=page.locator("#model-rows .model-row").filter({has:page.locator(`[data-model="${id}"]`)});
      const expected=()=>page.evaluate(model=>simulationPayload().models.find(m=>m.model===model),id);
      await go("simulation");
      await row.locator("[data-model]").check();
      assert.equal(await row.locator("[data-mode]").inputValue(),modes[0]);
      assert.deepEqual(await row.locator("[data-mode] option").evaluateAll(nodes=>nodes.map(n=>n.value)),modes);
      for(const mode of modes) {
        await go("simulation");
        await row.locator("[data-mode]").selectOption(mode);
        const state=await snapshot(row);
        const choice=await expected();
        assert.ok(!("time_sampling" in choice.options || "batch_rows" in choice.options));
        if(id==="nrlmsis21")assert.equal(choice.options.geomagnetic_activity,mode==="manual"?undefined:"storm");
        if(id==="jb2008")assert.equal(choice.options.latitude_convention,"geodetic");
        if(id==="tmd_resnet")assert.equal(choice.options.mc_samples,"30");
        await go("orbit");
        await page.selectOption("#orbit-driver-input",mode);
        assert.deepEqual(await snapshot(page.locator("#orbit-model-options")),state);
        const config=await env();
        assert.deepEqual(Object.fromEntries(config.model_options),choice.options);
        assert.equal(config.tmd_driver_interpolation,choice.driver_interpolation);
        assert.equal(config.driver_mode,choice.mode);
        if(mode==="manual" && id==="nrlmsis21") {
          const panel=page.locator("#orbit-manual-drivers");
          assert.equal(await panel.locator("[data-template]").inputValue(),"storm");
          assert.match(await panel.locator("[data-template-hint]").textContent(),/36–57/);
          await panel.locator("[data-template]").selectOption("daily");
          assert.doesNotMatch(await panel.locator("[data-template-hint]").textContent(),/36–57/);
          assert.equal(await page.inputValue("#density-manual-drivers [data-template]"),"storm");
        }
      }
    }
    for(const id of ["sync","q-provisional","q-unknown","q-interpolated","q-predicted"]) {
      await page.uncheck("#orbit-"+id);
      const cfg=await env();
      assert.equal(id==="sync"?cfg.synchronize:cfg.quality["allow_"+id.slice(2)],false);
      assert.equal(await page.isChecked("#"+id),true);
    }
    await page.selectOption('#orbit-model-options [data-orbit-model-option="mc_samples"]',"custom");
    const count=page.locator("#orbit-model-options [data-custom-count]");
    await count.fill("37");
    await count.press("Tab");
    assert.equal(Object.fromEntries((await env()).model_options).mc_samples,"37");
    for(const id of Object.keys(choices))await enable(id,false);
    assert.deepEqual(errors,[]);
    console.log("Shared settings matched all eight model/mode combinations and five policy controls");
  } finally {await page.close();}
};
