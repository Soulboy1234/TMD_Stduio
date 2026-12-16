/* Download displayed images and saved arrays, manage runs and confirm permanent deletion. */
"use strict";
(() => {
  const guarded = fn => async () => { try { await fn(); } catch (e) { toast(e.message,true); } };
  const managers=[];
  const imageTools=new Map();
  function downloadURL(url,name){const a=document.createElement("a");a.href=url;a.download=name;a.click();}
  function saveBlob(blob,name){const url=URL.createObjectURL(blob);downloadURL(url,name);setTimeout(()=>URL.revokeObjectURL(url),3000);}
  function saveJSON(value,name){if(!value)throw new Error("尚无结果");saveBlob(new Blob([JSON.stringify(value,null,2)],{type:"application/json"}),name);}
  function button(text,fn){const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=text;b.onclick=guarded(fn);return b;}
  function selectedPair(kind){const c=S.compare;return kind==="grid"?[c.a,c.b]:kind==="series"?[c.seriesA,c.seriesB]:[c.sectionA,c.sectionB];}
  async function dataDownload(target){
    if(target.closest("#page-orbit")){await window.OrbitUI.downloadData(target.dataset.orbitChart);return;}
    if(target.id==="browse-image"){
      const result=S.browseResult;
      return submitPanelJob("/api/results/export",{source:"browse",...browseSelection(result)},
        ()=>S.browseResult===result&&result.workspace_id===S.bootstrap.workspace_id);
    }
    const comparison=Boolean(target.closest("#page-comparison")),kind=comparison?S.compare.kind:S.results?.kind;
    if(!kind)throw new Error("尚无模拟结果");
    const payload={kind};
    if(kind==="grid"){
      if(!(comparison?S.compare:S.map).meta)throw new Error("请先加载当前结果的地图");
      if(!comparison)payload.result_ids=[S.densityId];
    }
    if(!comparison&&(kind==="series"||kind==="section")){
      const result=S.results;
      if(!matchesTimeSelection(result))throw new Error("请重新选择时序或剖面结果组");
      payload.workspace_id=result.workspace_id;
      payload.result_ids=[result.result_id];
      payload.run_ids=result.fields.map(field=>field.run_id);
      return submitPanelJob("/api/results/export",payload,
        ()=>S.results===result&&matchesTimeSelection(result));
    }
    if(comparison){
      const c=S.compare, pair=selectedPair(kind).filter(Boolean);
      payload.result_ids=kind==="grid"?[...new Set(pair.map(ref=>ref.split(":")[0]))]:[...c[kind]];
      if(pair.length===2)payload.pair=pair;
      payload.view={kind,view:kind==="grid"?c.view:c[`${kind}View`],quantity:kind==="grid"?"density":c[`${kind}Quantity`],a:pair[0],b:pair[1]};
      if(!payload.result_ids.length)throw new Error("请先选择比较结果组");
      if(kind==="series"||kind==="section"){
        const entries=c[`${kind}Entries`];
        payload.workspace_id=S.bootstrap.workspace_id;
        payload.run_ids=payload.result_ids.flatMap(id=>{
          const group=entries.find(entry=>entry.id===id);
          if(!group)throw new Error("所选结果组已失效，请重新选择");
          return group.models.map(model=>model.run_id);
        });
        return submitPanelJob("/api/results/export",payload,()=>
          S.bootstrap.workspace_id===payload.workspace_id&&c.kind===kind&&
          c[kind].join(",")===payload.result_ids.join(",")&&
          c[`${kind}View`]===payload.view.view&&c[`${kind}Quantity`]===payload.view.quantity&&
          selectedPair(kind).filter(Boolean).join(",")===pair.join(","));
      }
    }
    trackJob(await api("/api/results/export",payload));
  }
  const loadImage=src=>new Promise((resolve,reject)=>{const i=new Image();i.onload=()=>resolve(i);i.onerror=()=>reject(new Error("无法读取图片"));i.src=src;});
  const blobURL=blob=>new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(blob);});
  function wrapText(ctx, text, x, y, width, measureOnly=false) {
    let line = "";
    for (const ch of text) {
      if (ctx.measureText(line + ch).width > width) {
        if (!measureOnly) ctx.fillText(line, x, y);
        y += 18;
        line = "";
      }
      line += ch;
    }
    if (line && !measureOnly) ctx.fillText(line, x, y);
    return y + 18;
  }
  function rasterCrop(target) {
    const frame = target.closest(".map-viewport,.chart-viewport");
    if (!frame) return [0, 0, 1, 1];
    const view = frame.getBoundingClientRect(), image = target.getBoundingClientRect();
    return [(view.left - image.left) / image.width, (view.top - image.top) / image.height,
      view.width / image.width, view.height / image.height];
  }
  function svgDownloadSize(target) {
    // A smaller viewBox is a tighter crop, not a lower resolution.
    const box = target.viewBox.baseVal;
    const width = Math.max(target.id === "orbit-ground" ? 820 : 800, target.clientWidth || 0);
    return [width, Math.round(width * box.height / box.width)];
  }
  async function imageDownload(target){
    if(!target.getClientRects().length||target.closest("[hidden]")||!target.getBoundingClientRect().width)throw new Error("请先展示这张图");
    const loading=target.closest(".globe-view")?.querySelector("[data-globe-loading]");
    if(loading&&!loading.hidden)throw new Error("球面图片正在生成，请稍后下载");
    const grid=target.closest("#page-comparison") ? (S.compare.kind==="grid"?S.compare:null)
      : (target.closest("#page-simulation")&&S.results?.kind==="grid"?S.map:null);
    const shown=grid?.meta;
    if(grid&&!shown)throw new Error("请先加载当前结果的地图");
    let source,temporary=null;
    const [x,yTop,spanX,spanY]=rasterCrop(target);
    // Capture the fixed chart header and cursor value alongside the SVG. Playback
    // can move the cursor while the cloned image is loading.
    const chart=target.closest("#orbit-charts section");
    const heading=chart?.querySelector(".orbit-chart-heading")?.textContent ||
      target.getAttribute("aria-label") || target.alt || "ThermoDensity Studio";
    const readout=chart?.querySelector(".orbit-chart-value")?.textContent;
    const orbitLegend=Array.from(chart?.querySelectorAll(".orbit-chart-legend span") || [],
      item => ({text:item.textContent, color:getComputedStyle(item).borderLeftColor}));
    const orbitNote = target.closest("#page-orbit") ? [
      "假想卫星科研模拟", $("orbit-run-info").innerText.replace(/\n+/g, " · "),
      target.closest("#orbit-globe") ? $("orbit-frame-note").textContent : "",
      target.id === "orbit-ground" ? "WGS84 经纬度 · Plate Carrée" : "",
      chart ? "" : "NASA/GSFC Blue Marble 静态底图 / Natural Earth 海岸线",
      "图片按显示采样，完整数据与模型限制见导出文件。",
    ].filter(Boolean).join(" · ") : "";
    if(target.tagName==="IMG") {
      const src=target.src;
      if(!src)throw new Error("尚无图片");
      source=await loadImage(src);
      if(src!==target.src||target.closest("[hidden]"))throw new Error("图面已切换，请重新下载");
    }
    else if(target.tagName.toLowerCase()==="svg"){
      if(!target.children.length)throw new Error("尚无图片");
      const clone=target.cloneNode(true),[width,height]=svgDownloadSize(target);
      if(chart)for(const text of clone.querySelectorAll("[data-chart-heading],[data-cursor-value]"))text.remove();
      clone.setAttribute("xmlns","http://www.w3.org/2000/svg");clone.setAttribute("width",width);clone.setAttribute("height",height);
      for(const img of clone.querySelectorAll("image")){
        const href=img.getAttribute("href")||img.getAttributeNS("http://www.w3.org/1999/xlink","href");
        if(href&&!href.startsWith("data:")){const response=await fetch(href);if(!response.ok)throw new Error("底图读取失败");img.setAttribute("href",await blobURL(await response.blob()));img.removeAttributeNS("http://www.w3.org/1999/xlink","href");}
      }
      temporary=URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)],{type:"image/svg+xml"}));
      try{source=await loadImage(temporary);}finally{URL.revokeObjectURL(temporary);}
    } else {target.dispatchEvent(new Event("thermodensity-capture"));source=target;}
    if(grid&&shown!==grid.meta)throw new Error("地图已切换，请重新下载");
    const w=source.naturalWidth||source.width,h=source.naturalHeight||source.height;
    if(!w||!h)throw new Error("尚无图片");
    const canvas=document.createElement("canvas");
    canvas.width=Math.max(w,800);
    const ctx=canvas.getContext("2d");
    // Composite transparent canvases and their captions on the same paper as the preview.
    const frame=target.closest(".globe-stage,.figure-frame,.chart-frame,.perturb-chart-box");
    const style=frame && getComputedStyle(frame);
    const ink=frame?.matches(".globe-stage") ? style.color : "#263847";
    function caption(measureOnly) {
      ctx.font="13px system-ui";ctx.fillStyle=ink;
      let y=wrapText(ctx,heading,12,h+24,canvas.width-24,measureOnly);
      if(readout)y=wrapText(ctx,readout,12,y,canvas.width-24,measureOnly);
      for(const item of orbitLegend){
        if(!measureOnly){ctx.fillStyle=item.color;ctx.fillRect(12,y-10,18,3);}
        ctx.fillStyle=ink;y=wrapText(ctx,item.text,38,y,canvas.width-50,measureOnly)+6;
      }
      return y;
    }
    canvas.height=orbitNote?wrapText(ctx,orbitNote.slice(0,650),12,caption(true),canvas.width-24,true):h+330;
    ctx.fillStyle=style?.backgroundColor || "#f6f9fc";ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(source,x*w,yTop*h,spanX*w,spanY*h,0,0,w,h);
    if(target.tagName==="CANVAS"){
      const stage=target.parentElement,rect=target.getBoundingClientRect(),scale=w/rect.width;
      // The screen clips projected labels to the stage. Keep them out of the PNG caption too.
      ctx.save();ctx.beginPath();ctx.rect(0,0,w,h);ctx.clip();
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
      ctx.restore();
    }
    let y=caption(false);
    const globePanel=target.closest(".globe-stage")?S.globe.panels[target.closest("#page-comparison")?"comparison":"simulation"]:null;
    const legend=globePanel?.downloadLegend;
    if(legend?.colors.length){
      const x=12,width=canvas.width-24,gradient=ctx.createLinearGradient(x,0,x+width,0);
      legend.colors.forEach((color,index)=>gradient.addColorStop(index/Math.max(1,legend.colors.length-1),color));
      ctx.fillStyle=gradient;ctx.fillRect(x,y,width,12);y+=30;ctx.fillStyle=ink;ctx.font="11px system-ui";
      legend.ticks.forEach((tick,index)=>{ctx.textAlign=index===0?"left":index===legend.ticks.length-1?"right":"center";ctx.fillText(tick,x+width*index/Math.max(1,legend.ticks.length-1),y);});ctx.textAlign="left";y+=20;
      ctx.font="13px system-ui";y=wrapText(ctx,legend.label,12,y,canvas.width-24);
      y=wrapText(ctx,globePanel.note.textContent,12,y,canvas.width-24);
    }
    let note="";
    if(orbitNote)note=orbitNote;
    else if(target.id==="browse-image")note=$("browse-message").textContent;
    else if(target.id==="perturb-canvas"||target.id==="perturb-image")note=$("perturb-window").textContent+" · "+$(target.id==="perturb-image"?"perturb-diagnostics":"perturb-note").textContent;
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
      const host=target.closest(".figure-frame,.globe-stage,#orbit-globe,.ground-viewport,#browse-chart-layer,#perturb-chart-box")||target;
      if(host===target)target.after(tools);else host.after(tools);
      // Orbit globe canvases are disposed on tab changes; remove their paired tools too.
      if(target.closest("#orbit-globe")){tools.dataset.orbitCanvas="true";}
    }
    for(const tools of document.querySelectorAll('[data-orbit-canvas]'))if(!$("orbit-globe").querySelector("canvas"))tools.remove();
  }
  const densityTypes = new Map([
    ["grid", "全球网格"], ["series", "定点时间序列"],
    ["latitude", "纬度–时间剖面"], ["longitude", "经度–时间剖面"],
    ["other", "其他运行记录"],
  ]);
  function densityType(item) {
    const key = item.result_kind === "section" ? item.axis : item.result_kind;
    return densityTypes.has(key) ? key : "other";
  }
  function densityLabel(item, showType = true) {
    const name = showType && densityTypes.get(densityType(item));
    const group = item.group_id && `组 ${item.group_id.slice(-8)}`;
    return [name, group].filter(Boolean).join(" · ");
  }
  function resultList(host, mode, output) {
    const rows = document.createElement("div");
    rows.className = "result-manager-rows";
    const selection = resultSelectionBar(rows, () => {});
    const list = {rows, mode, selection, output};
    if (output) {
      list.group = document.createElement("details");
      list.group.dataset.output = output;
      list.group.hidden = true;
      list.summary = document.createElement("summary");
      list.group.append(list.summary);
      host.append(list.group);
    }
    const trash = mode === "trash";
    selection.bar.append(button(trash ? "恢复所选" : "删除所选 · 可恢复", () => mutate(list)));
    if (trash) {
      const remove = button("彻底删除所选 · 不可恢复", () => purge(list));
      remove.classList.add("danger");
      selection.bar.append(remove);
    }
    selection.bar.hidden = true;
    (list.group || host).append(selection.bar, rows);
    return list;
  }
  function manager(host, mode, title) {
    const details = document.createElement("details");
    details.className = "result-manager";
    const summary = document.createElement("summary");
    summary.textContent = title;
    const note = document.createElement("p");
    note.className = "hint";
    note.textContent = mode === "trash"
      ? "可同时恢复或彻底删除密度和轨道记录。按组号勾选全部模型记录可恢复整组。共享文件保留至最后一次引用被删除。"
      : "删除所选记录会将其移入回收站，原始文件保留。";
    const error = document.createElement("p");
    error.className = "hint";
    error.hidden = true;
    details.append(summary, note, error);
    const lists = mode === "density"
      ? [...densityTypes.keys()].map(key => resultList(details, mode, key))
      : [resultList(details, mode)];
    const m = {details, summary, error, mode, title, lists, revision: 0};
    managers.push(m);
    details.append(button("刷新列表", () => refreshManager(m)));
    details.addEventListener("toggle", () => {
      if (details.open && details.closest(".page.active")) guarded(() => refreshManager(m))();
    });
    const heading = host.querySelector(":scope > h2, :scope > .settings-head");
    if (heading) heading.after(details);
    else host.prepend(details);
    return m;
  }
  async function listRuns(orbit) {
    const path=orbit?"/api/orbit/history?limit=500&":"/api/history?";
    const runs=[];
    while(true){
      const page=await api(`${path}offset=${runs.length}`);
      runs.push(...page.runs);
      if(page.runs.length<(orbit?500:200))return runs;
    }
  }
  function renderList(list, items) {
    const {rows, mode, output, group, selection} = list;
    const selected = new Set([...rows.querySelectorAll("input:checked")].map(b => b.dataset.kind + ":" + b.value));
    if (group) {
      group.hidden = output === "other" && !items.length;
      if (!items.length || !rows.querySelector("input")) group.open = Boolean(items.length);
      list.summary.textContent = `${densityTypes.get(output)}（${items.length}）`;
    }
    const content = document.createDocumentFragment();
    for (const item of items) {
      const label = document.createElement("label");
      label.className = "result-check";
      const check = document.createElement("input");
      check.type = "checkbox";
      check.value = item.run_id;
      check.dataset.kind = item.kind;
      check.checked = selected.has(item.kind + ":" + check.value);
      const suffix = mode === "trash"
        ? ` · ${item.kind === "orbit" ? "轨道" : densityLabel(item)} · ${item.run_id} · 删除于 ${item.deleted_at}` : "";
      label.append(check, document.createTextNode(item.label + suffix));
      content.append(label);
    }
    rows.replaceChildren(items.length ? content : "暂无结果");
    selection.bar.hidden = !items.length;
    selection.update();
  }
  function clearManager(m, message = "") {
    m.summary.textContent = m.title;
    m.error.textContent = message;
    m.error.hidden = !message;
    for (const list of m.lists) {
      list.rows.replaceChildren();
      list.selection.bar.hidden = true;
      list.selection.update();
      if (list.group) list.group.hidden = true;
    }
  }
  async function refreshManager(m) {
    const root = S.bootstrap?.data_root;
    const revision = ++m.revision;
    let items;
    try {
      if (m.mode === "trash") items = (await api("/api/results/trash")).results;
      else if (m.mode === "orbit") items = (await listRuns(true)).map(r => ({
        ...r, kind: "orbit", label: r.storage_name || `${r.name} · ${r.epoch} → ${r.actual_end} · ${r.model} · ${r.status}`,
      }));
      else items = (await listRuns(false)).map(r => {
        const label = [densityLabel(r, m.mode !== "density"), r.model_name || r.model_id,
          r.time_utc, `${r.altitude_km} km`, r.status, r.run_id].filter(Boolean).join(" · ");
        return {...r, kind: "model", label};
      });
    } catch (error) {
      if (root === S.bootstrap?.data_root && revision === m.revision) clearManager(m, error.message);
      return;
    }
    if (root !== S.bootstrap?.data_root || revision !== m.revision) return;
    m.error.hidden = true;
    m.summary.textContent = `${m.title}（${items.length}）`;
    for (const list of m.lists) {
      renderList(list, list.output ? items.filter(item => densityType(item) === list.output) : items);
    }
  }
  async function purge(m) {
    if (mutating || S.job?.status === "running") throw new Error("正在处理其他任务，请稍候");
    const selected = [...m.rows.querySelectorAll("input:checked")];
    if (!selected.length) throw new Error("请先勾选回收站结果");
    const selection = {};
    for (const box of selected) (selection[box.dataset.kind] ??= []).push(box.value);
    const counts = [
      selection.model && `密度 ${selection.model.length} 条`,
      selection.orbit && `轨道 ${selection.orbit.length} 条`,
    ].filter(Boolean).join("、");
    if (!window.confirm(`将彻底删除所选 ${selected.length} 条记录（${counts}）及其当前工作区结果文件。\n` +
        "此操作不可恢复。共享文件保留至最后一次引用被删除。是否继续？")) return;
    mutating = true;
    try {
      trackJob(await api("/api/results/purge", {selection, confirm: "permanently_delete"}));
    } finally {
      mutating = false;
    }
  }
  async function afterPurge(job) {
    const {model = [], orbit = []} = job.result.selection;
    if (orbit.length) await window.OrbitUI.resultsChanged(orbit);
    if (model.length) await refreshResults();
    if (S.page === "comparison") await loadComparison();
    if (S.page === "settings") await loadHistory();
    toast(`已彻底删除 ${model.length + orbit.length} 条记录，无法恢复`);
    for (const warning of job.result.warnings || []) toast(warning, true);
  }
  let mutating=false;
  async function mutate(m){
    if(mutating)throw new Error("正在处理所选记录，请稍候");
    const selected=[...m.rows.querySelectorAll("input:checked")];
    if(!selected.length)throw new Error("请先勾选结果");
    const restore=m.mode==="trash";
    const root=S.bootstrap?.data_root;
    const orbitIds=[];
    let completed=0,modelChanged=false;
    const counts={restored:0,already_active:0,not_found:0,duplicates:0};
    function restoreSummary(){
      const parts=[counts.restored?`已恢复 ${counts.restored} 条`:"本次未恢复任何记录"];
      if(counts.already_active)parts.push(`已在历史中 ${counts.already_active} 条`);
      if(counts.not_found)parts.push(`不存在 ${counts.not_found} 条`);
      if(counts.duplicates)parts.push(`重复 ${counts.duplicates} 条`);
      return parts.join("，");
    }
    mutating=true;
    try{
      for(const kind of ["model","orbit"]){
        const boxes=selected.filter(b=>b.dataset.kind===kind);
        for(let i=0;i<boxes.length;i+=100){
          if(root!==S.bootstrap?.data_root)return;
          const batch=boxes.slice(i,i+100);
          const response=await api(restore?"/api/results/restore":"/api/results/delete",
            {kind,run_ids:batch.map(b=>b.value)});
          completed+=batch.length;
          if(restore)for(const key of Object.keys(counts))counts[key]+=response[key]?.length||0;
          if(kind==="orbit")orbitIds.push(...(restore?response.restored:response.run_ids));
          else if(!restore||response.restored.length)modelChanged=true;
        }
      }
    }catch(error){
      const summary=restore && completed?`，${restoreSummary()}`:"";
      throw new Error(`已处理 ${completed} / ${selected.length}${summary}，${error.message}`);
    }finally{
      mutating=false;
      if(completed && root===S.bootstrap?.data_root){
        if(orbitIds.length)await window.OrbitUI.resultsChanged(orbitIds);
        if(modelChanged)await refreshResults();
        if(S.page==="comparison")await loadComparison();
        if(S.page==="settings")await loadHistory();
        await refresh();
      }
    }
    if(root===S.bootstrap?.data_root)toast(restore?restoreSummary():"所选结果已移入回收站");
  }
  async function refresh() {
    mountImages();
    const pending = [];
    for (const m of managers) {
      if (m.root !== S.bootstrap?.data_root) {
        m.root = S.bootstrap?.data_root;
        m.revision++;
        clearManager(m);
      }
      if (m.details.open && m.details.closest(".page").id === `page-${S.page}`) {
        pending.push(refreshManager(m));
      }
    }
    await Promise.all(pending);
  }
  async function removeOne(orbit){
    const picker=$(orbit?"orbit-history":"density-group");
    const id=picker.value;
    if(!id||(!orbit&&id!==S.densityId))throw new Error("请先选择要删除的结果");
    const name=picker.selectedOptions[0].textContent;
    if(!window.confirm(`将${orbit?"轨道记录":"整组密度结果"}「${name}」移入回收站？可在模拟结果管理中恢复。`))return;
    const payload=orbit?{kind:"orbit",run_ids:[id]}:{kind:"model",result_ids:[id]};
    const result=await api("/api/results/delete",payload);
    if(orbit)await window.OrbitUI.resultsChanged(result.run_ids);
    else await refreshResults();
    await refresh();
    toast("已移入回收站，可在模拟结果管理中恢复");
  }
  historyBar.bar.append(button("删除所选 · 可恢复",()=>mutate({rows:$("history-table"),mode:"history"})));
  $("density-delete").onclick=guarded(()=>removeOne(false));
  $("orbit-delete").onclick=guarded(()=>removeOne(true));
  manager($("settings-pane-history").firstElementChild,"history","选择 / 删除运行记录");
  manager($("managed-density"),"density","密度模拟").details.open=true;
  manager($("managed-orbit"),"orbit","轨道模拟").details.open=true;
  manager($("managed-trash"),"trash","回收站 · 恢复 / 彻底删除").details.open=true;
  $("orbit-view-data").prepend(button("下载完整轨道数据",()=>window.OrbitUI.downloadData()));
  window.ResultControls={refresh,downloadURL,afterPurge};
  let queued=false;new MutationObserver(()=>{if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;mountImages();});}).observe(document.querySelector("main"),{childList:true,subtree:true,attributes:true,attributeFilter:["hidden","src"]});mountImages();
})();
