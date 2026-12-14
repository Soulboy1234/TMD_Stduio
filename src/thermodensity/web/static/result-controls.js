/* Downloads use the displayed image and original saved arrays; deletion is reversible. */
"use strict";
(() => {
  const guarded = fn => async () => { try { await fn(); } catch (e) { toast(e.message,true); } };
  const managers=[];
  const imageTools=new Map();
  let refreshToken=0;
  function downloadURL(url,name){const a=document.createElement("a");a.href=url;a.download=name;a.click();}
  function saveBlob(blob,name){const url=URL.createObjectURL(blob);downloadURL(url,name);setTimeout(()=>URL.revokeObjectURL(url),3000);}
  function saveJSON(value,name){if(!value)throw new Error("尚无结果");saveBlob(new Blob([JSON.stringify(value,null,2)],{type:"application/json"}),name);}
  function button(text,fn){const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=text;b.onclick=guarded(fn);return b;}
  function selectedPair(kind){const c=S.compare;return kind==="grid"?[c.a,c.b]:kind==="series"?[c.seriesA,c.seriesB]:[c.sectionA,c.sectionB];}
  async function dataDownload(target){
    if(target.closest("#page-orbit")){await window.OrbitUI.downloadData(target.dataset.orbitChart);return;}
    if(target.id==="browse-image"){trackJob(await api("/api/results/export",{source:"browse"}));return;}
    const comparison=Boolean(target.closest("#page-comparison")),kind=comparison?S.compare.kind:S.results?.kind;
    if(!kind)throw new Error("尚无模拟结果");
    const payload={kind};
    if(comparison){
      const c=S.compare, pair=selectedPair(kind).filter(Boolean);
      payload.result_ids=kind==="grid"?[...new Set(pair.map(ref=>ref.split(":")[0]))]:[...c[kind]];
      if(pair.length===2)payload.pair=pair;
      payload.view={kind,view:kind==="grid"?c.view:c[`${kind}View`],quantity:kind==="grid"?"density":c[`${kind}Quantity`],a:pair[0],b:pair[1]};
      if(!payload.result_ids.length)throw new Error("请先选择比较结果组");
    }
    trackJob(await api("/api/results/export",payload));
  }
  const loadImage=src=>new Promise((resolve,reject)=>{const i=new Image();i.onload=()=>resolve(i);i.onerror=()=>reject(new Error("无法读取图片"));i.src=src;});
  const blobURL=blob=>new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(blob);});
  function wrapText(ctx,text,x,y,width){let line="";for(const ch of text){if(ctx.measureText(line+ch).width>width){ctx.fillText(line,x,y);y+=18;line="";}line+=ch;}if(line)ctx.fillText(line,x,y);return y+18;}
  async function imageDownload(target){
    if(!target.getClientRects().length||target.closest("[hidden]")||!target.getBoundingClientRect().width)throw new Error("请先展示这张图");
    const loading=target.closest(".globe-view")?.querySelector("[data-globe-loading]");
    if(loading&&!loading.hidden)throw new Error("球面图片正在生成，请稍后下载");
    let source,temporary=null;
    if(target.tagName==="IMG") {if(!target.src)throw new Error("尚无图片");source=await loadImage(target.src);}
    else if(target.tagName.toLowerCase()==="svg"){
      if(!target.children.length)throw new Error("尚无图片");
      const clone=target.cloneNode(true),box=target.viewBox.baseVal;
      clone.setAttribute("xmlns","http://www.w3.org/2000/svg");clone.setAttribute("width",box.width||800);clone.setAttribute("height",box.height||440);
      for(const img of clone.querySelectorAll("image")){
        const href=img.getAttribute("href")||img.getAttributeNS("http://www.w3.org/1999/xlink","href");
        if(href&&!href.startsWith("data:")){const response=await fetch(href);if(!response.ok)throw new Error("底图读取失败");img.setAttribute("href",await blobURL(await response.blob()));img.removeAttributeNS("http://www.w3.org/1999/xlink","href");}
      }
      temporary=URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)],{type:"image/svg+xml"}));
      try{source=await loadImage(temporary);}finally{URL.revokeObjectURL(temporary);}
    } else {target.dispatchEvent(new Event("thermodensity-capture"));source=target;}
    const w=source.naturalWidth||source.width,h=source.naturalHeight||source.height;
    if(!w||!h)throw new Error("尚无图片");
    const orbitLegend=target.closest("#orbit-charts section")?.querySelectorAll(".orbit-chart-legend span")||[];
    const canvas=document.createElement("canvas");canvas.width=Math.max(w,800);canvas.height=h+330+orbitLegend.length*54;const ctx=canvas.getContext("2d");ctx.fillStyle="#f6f9fc";ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(source,0,0,w,h);
    if(target.tagName==="CANVAS"){
      const stage=target.parentElement,rect=target.getBoundingClientRect(),scale=w/rect.width;
      for(const label of stage.querySelectorAll(".orbit-earth-label,.globe-label")){
        const style=getComputedStyle(label),r=label.getBoundingClientRect();if(style.visibility==="hidden"||style.display==="none"||Number(style.opacity)===0)continue;
        const x=(r.left-rect.left)*scale,y=(r.top-rect.top)*scale;
        ctx.globalAlpha=Number(style.opacity);ctx.fillStyle=style.backgroundColor;ctx.fillRect(x,y,r.width*scale,r.height*scale);
        ctx.textBaseline="top";
        for(const part of label.children.length?[...label.children]:[label]){
          const textStyle=getComputedStyle(part),textRect=part.getBoundingClientRect();
          ctx.font=`${textStyle.fontWeight} ${parseFloat(textStyle.fontSize)*scale}px ${textStyle.fontFamily}`;ctx.fillStyle=textStyle.color;
          ctx.fillText(part.textContent,(textRect.left-rect.left+(part===label?3:0))*scale,(textRect.top-rect.top+(part===label?1:0))*scale);
        }
        ctx.globalAlpha=1;ctx.textBaseline="alphabetic";
      }
    }
    ctx.font="13px system-ui";ctx.fillStyle="#263847";let y=h+24;
    y=wrapText(ctx,target.getAttribute("aria-label")||target.alt||"ThermoDensity Studio",12,y,canvas.width-24);
    for(const item of orbitLegend){
      ctx.fillStyle=getComputedStyle(item).borderLeftColor;ctx.fillRect(12,y-10,18,3);
      ctx.fillStyle="#263847";y=wrapText(ctx,item.textContent,38,y,canvas.width-50)+6;
    }
    const globePanel=target.closest(".globe-stage")?S.globe.panels[target.closest("#page-comparison")?"comparison":"simulation"]:null;
    const legend=globePanel?.downloadLegend;
    if(legend?.colors.length){
      const x=12,width=canvas.width-24,gradient=ctx.createLinearGradient(x,0,x+width,0);
      legend.colors.forEach((color,index)=>gradient.addColorStop(index/Math.max(1,legend.colors.length-1),color));
      ctx.fillStyle=gradient;ctx.fillRect(x,y,width,12);y+=30;ctx.fillStyle="#263847";ctx.font="11px system-ui";
      legend.ticks.forEach((tick,index)=>{ctx.textAlign=index===0?"left":index===legend.ticks.length-1?"right":"center";ctx.fillText(tick,x+width*index/Math.max(1,legend.ticks.length-1),y);});ctx.textAlign="left";y+=20;
      ctx.font="13px system-ui";y=wrapText(ctx,legend.label,12,y,canvas.width-24);
      y=wrapText(ctx,globePanel.note.textContent,12,y,canvas.width-24);
    }
    let note="";
    if(target.closest("#page-orbit")) note=$("orbit-run-info").textContent+" · "+$("orbit-frame-note").textContent+" · NASA/GSFC Blue Marble 静态底图 / Natural Earth 海岸线（含地图时）。图片按显示采样；数值分析请下载完整数据。";
    else note=target.closest("#page-comparison")?JSON.stringify({selection:S.compare.kind,a:selectedPair(S.compare.kind)[0],b:selectedPair(S.compare.kind)[1],view:S.compare.kind==="grid"?S.compare.view:S.compare[`${S.compare.kind}View`],quantity:S.compare.kind==="grid"?"density":S.compare[`${S.compare.kind}Quantity`]}):$("map-diagnostics")?.textContent||"当前面板视图；原始 UTC、坐标、单位与来源见数据下载。";
    wrapText(ctx,note.slice(0,650),12,y,canvas.width-24);
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/png"));if(!blob)throw new Error("图片编码失败");saveBlob(blob,`${target.id||target.dataset.orbitChart||(target.closest("#orbit-globe")?"orbit-globe":"density-globe")}.png`);
  }
  function mountImages(){
    const targets=document.querySelectorAll(".figure-frame img,.globe-stage canvas,#orbit-globe canvas,#orbit-ground,#orbit-charts svg,#perturb-canvas,#browse-image");
    for(const [target,tools] of imageTools){
      if(!target.isConnected){tools.remove();imageTools.delete(target);continue;}
      const hidden=Boolean(target.hidden||target.closest("[hidden]"));if(tools.hidden!==hidden)tools.hidden=hidden;
    }
    for(const target of targets){
      if(target.dataset.resultDownload)continue;target.dataset.resultDownload="true";
      const tools=document.createElement("div");tools.className="result-downloads toolbar";
      tools.append(button("下载图片 PNG",()=>imageDownload(target)),button("下载完整数据",()=>dataDownload(target)));
      if(target.id==="perturb-canvas")tools.append(button("下载输入展示 JSON",()=>saveJSON(S.perturb,"displayed-driver-inputs.json")));
      imageTools.set(target,tools);tools.hidden=Boolean(target.hidden||target.closest("[hidden]"));
      const host=target.closest(".figure-frame,.globe-stage,#orbit-globe")||target;
      if(host===target)target.after(tools);else host.after(tools);
      // Orbit globe canvases are disposed on tab changes; remove their paired tools too.
      if(target.closest("#orbit-globe")){tools.dataset.orbitCanvas="true";}
    }
    for(const tools of document.querySelectorAll('[data-orbit-canvas]'))if(!$("orbit-globe").querySelector("canvas"))tools.remove();
  }
  function manager(host,mode,title){
    const details=document.createElement("details");details.className="result-manager";
    const summary=document.createElement("summary");summary.textContent=title;details.append(summary);
    const note=document.createElement("p");note.className="hint";note.textContent=mode==="trash"?"可恢复所选结果，或彻底删除以清理当前工作区文件。彻底删除不可恢复；共享文件保留至最后引用删除。":"勾选后移入回收站，可恢复；原始文件保留，不清理磁盘。";details.append(note);
    const rows=document.createElement("div");rows.className="result-manager-rows";details.append(rows);
    const tools=document.createElement("div");tools.className="toolbar";details.append(tools);
    const m={details,rows,mode};managers.push(m);
    tools.append(button("刷新列表",()=>refreshManager(m)),button(mode==="trash"?"恢复所选":"删除所选 · 可恢复",()=>mutate(m)));
    if(mode==="trash"){const remove=button("彻底删除所选 · 不可恢复",()=>purge(m));remove.classList.add("danger");tools.append(remove);}
    details.addEventListener("toggle",()=>{if(details.open)guarded(()=>refreshManager(m))();});
    const heading=host.querySelector(":scope > h2, :scope > .settings-head");
    if(heading)heading.after(details);
    else host.prepend(details);
    return m;
  }
  async function refreshManager(m){
    const root=S.bootstrap?.data_root;
    let items=[];
    if(m.mode==="trash")items=(await api("/api/results/trash")).results;
    else if(m.mode==="orbit")items=(await api("/api/orbit/history")).runs.map(r=>({...r,kind:"orbit",label:r.storage_name||`${r.name} · ${r.epoch} → ${r.actual_end} · ${r.model} · ${r.status}`}));
    else if(m.mode==="history")items=(await api("/api/history")).runs.map(r=>({...r,kind:"model",label:`${r.model_name} · ${r.time_utc} · ${r.altitude_km} km · ${r.run_id}`}));
    else {const libraries=await Promise.all(["grid","series","section"].map(k=>api(`/api/library?kind=${k}`)));items=libraries.flatMap(l=>l.results.map(r=>({...r,kind:"model",result_id:r.id,label:`${l.kind} · ${r.label} · ${r.id}`})));}
    if(root!==S.bootstrap?.data_root)return;
    const selected=new Set([...m.rows.querySelectorAll("input:checked")].map(b=>b.value));
    m.rows.replaceChildren();
    for(const item of items||[]){const label=document.createElement("label");label.className="result-check";const check=document.createElement("input");check.type="checkbox";check.value=item.result_id||item.run_id;check.dataset.kind=item.kind;check.dataset.group=Boolean(item.result_id);check.checked=selected.has(check.value);label.append(check,document.createTextNode(item.label+ (m.mode==="trash"?` · ${item.kind==="orbit"?"轨道":"密度"} · ${item.run_id}`:"")));m.rows.append(label);}
    if(!items?.length)m.rows.textContent="暂无结果";
  }
  async function purge(m){
    const selected=[...m.rows.querySelectorAll("input:checked")];
    if(!selected.length)throw new Error("请先勾选回收站结果");
    if(selected.length>100)throw new Error("每次最多选择 100 条记录");
    const kinds=new Set(selected.map(b=>b.dataset.kind));
    if(kinds.size!==1)throw new Error("请分开选择轨道结果或密度结果，再彻底删除");
    if(!window.confirm(`将彻底删除所选 ${selected.length} 条记录及其当前工作区结果文件，此操作不可恢复。共享文件保留至最后引用删除。是否继续？`))return;
    trackJob(await api("/api/results/purge",{kind:selected[0].dataset.kind,run_ids:selected.map(b=>b.value),confirm:"permanently_delete"}));
  }
  async function afterPurge(job){
    if(job.result?.kind==="orbit")await window.OrbitUI.resultsChanged(job.result.run_ids||[]);
    await refreshResults();if(S.page==="comparison")await loadComparison();if(S.page==="settings")await loadHistory();
    await refresh();toast("所选结果已彻底删除；无法恢复");
    for(const warning of job.result?.warnings||[])toast(warning,true);
  }
  async function mutate(m){
    const selected=[...m.rows.querySelectorAll("input:checked")];if(!selected.length)throw new Error("请先勾选结果");
    if(selected.length>100)throw new Error("每次最多选择 100 条记录");
    const root=S.bootstrap?.data_root;
    for(const kind of ["model","orbit"]){const boxes=selected.filter(b=>b.dataset.kind===kind);if(!boxes.length)continue;
      const group=boxes[0].dataset.group==="true",payload={kind,[group?"result_ids":"run_ids"]:boxes.map(b=>b.value)};
      const response=await api(m.mode==="trash"?"/api/results/restore":"/api/results/delete",payload);
      if(root!==S.bootstrap?.data_root)return;
      if(kind==="orbit")await window.OrbitUI.resultsChanged(response.run_ids||[]);
    }
    await refreshResults();if(S.page==="comparison")await loadComparison();if(S.page==="settings")await loadHistory();
    await refresh();toast(m.mode==="trash"?"已恢复所选结果":"所选结果已移入回收站");
  }
  async function refresh(){const token=++refreshToken;mountImages();for(const m of managers){if(token!==refreshToken)return;if(m.details.open){try{await refreshManager(m);}catch(_){/* busy jobs can defer until completion */}}}}
  const sim=$("page-simulation").querySelector(".split").lastElementChild;
  manager(sim,"model","选择 / 删除模拟结果组");manager($("page-comparison").firstElementChild,"model","选择 / 删除模拟结果组");
  manager($("orbit-view-data"),"orbit","选择 / 删除轨道历史");manager($("settings-pane-history").firstElementChild,"history","选择 / 删除运行记录");
  manager($("page-settings"),"trash","结果回收站 · 恢复 / 彻底删除");manager($("orbit-view-data"),"trash","结果回收站 · 恢复 / 彻底删除");
  $("orbit-view-data").prepend(button("下载完整轨道数据",()=>window.OrbitUI.downloadData()));
  window.ResultControls={refresh,downloadURL,afterPurge};
  let queued=false;new MutationObserver(()=>{if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;mountImages();});}).observe(document.querySelector("main"),{childList:true,subtree:true,attributes:true,attributeFilter:["hidden","src"]});mountImages();
})();
