/* Both simulators keep only workspace upload references in the draft.
   The server rechecks every binding before starting the computation. */
window.ManualDrivers = (() => {
  "use strict";
  const purposes = {hypothetical:"情景模拟", historical:"历史回算", forecast:"外部预报"};
  const sampling = {step:"左保持阶梯",linear:"全部驱动线性",tmd_minute_linear:"仅分钟驱动线性"};
  const esc = value => escapeHtml(String(value ?? ""));
  const button = (action, title, extra="") =>
    `<button type="button" class="secondary" data-do="${action}" ${extra}>${title}</button>`;
  const field = (name, title, value, extra="") =>
    `<label>${title}<input type="text" data-note="${name}" value="${esc(value)}" ${extra}></label>`;
  const option = (key, title, current) =>
    `<option value="${esc(key)}" ${key===current?"selected":""}>${esc(title)}</option>`;
  const release = file => {
    if (file?.upload) api("/api/manual/import", {upload:file.upload,release:true}).catch(()=>{});
  };
  // Studio has one background job slot, including the previews of both panels.
  let queue = Promise.resolve();
  function enqueue(work) {
    const pending = queue.then(work);
    queue = pending.catch(()=>{});
    return pending;
  }
  async function job(path, payload, control) {
    if (control.cancelled) throw new Error("已取消");
    let item = await api(path, payload);
    control.id = item.id;
    while (item?.status==="running") {
      if (control.cancelled) await api("/api/job/cancel",{id:item.id}).catch(()=>{});
      await new Promise(resolve=>setTimeout(resolve,100));
      item = (await api("/api/job?id="+encodeURIComponent(item.id))).job;
    }
    if(control.cancelled)throw new Error("已取消");
    if (item?.status!=="completed") throw new Error(item?.error || "校验任务已失效，请重试");
    return item.result;
  }
  function matches(row, file) {
    const [first,...cols] = file.headings;
    const labels = new Set(cols);
    if(first!=="time_utc" || labels.size!==cols.length) return false;
    const meta = row.meta, mode = row.options.geomagnetic_activity;
    for(const {name} of [...meta.required_drivers,...meta.optional_drivers]) {
      const group = meta.manual_columns[name];
      if(name==="ap_history" && mode==="daily") continue;
      if(meta.optional_drivers.some(d=>d.name===name) && !group.some(h=>labels.has(h)) &&
          !(name==="ap_history" && mode==="storm")) continue;
      if(!group.every(h=>labels.delete(h))) return false;
    }
    return !labels.size;
  }
  async function upload(file,valid) {
    if(!file.size || file.size>16*1024*1024) throw new Error("请选择非空 CSV，单份最大 16 MiB");
    let result;
    try {
      for(let offset=0;offset<file.size;) {
        const bytes = new Uint8Array(await file.slice(offset,offset+1024*1024).arrayBuffer());
        if(!valid()) throw new Error("上传已取消");
        let raw="";
        for(let i=0;i<bytes.length;i+=8192) raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
        result=await api("/api/manual/import",{filename:file.name,total:file.size,offset,
          upload:result?.upload || "",content_base64:btoa(raw)});
        offset=result.size;
      }
      return result;
    } catch(error) { release(result); throw error; }
  }
  function notes(row) {
    const n=row.note, forecast=n.scenario==="forecast";
    return `<details class="md-notes" ${row.open?"open":""}>
      <summary>输入文件说明（可选） · ${purposes[n.scenario||"hypothetical"]}</summary>
      <label>数据用途<select data-note="scenario">${Object.entries(purposes).map(([key,title])=>
        option(key,title,n.scenario||"hypothetical")).join("")}</select></label>
      ${field("source",forecast?"预报来源（必填）":n.scenario==="historical"?"来源或版本（可选）":"场景或来源（可选）",n.source,n.scenario==="historical"?'maxlength="500" placeholder="来源未说明"':'maxlength="500"')}
      ${forecast?`${field("issued_at","签发 UTC",n.issued_at,'placeholder="YYYY-MM-DDTHH:mm:ssZ"')}
        <label class="checkbox"><input type="checkbox" data-note="use_coverage" ${n.use_coverage?"checked":""}>有效期与文件覆盖一致</label>
        ${n.use_coverage?"":field("valid_start","有效期起始 UTC",n.valid_start)+field("valid_end","有效期结束 UTC",n.valid_end)}
        <p>请核实签发时确实可取得这份数据。</p>`:""}
    </details>`;
  }
  function binding(row) {
    const n=row.note;
    const fields={model:row.model,upload:row.file.upload,sha256:row.file.sha256,
      scenario:n.scenario,source:n.source?.trim() || undefined,interpolation:row.interpolation};
    if(n.scenario==="forecast") Object.assign(fields,{issued_at:n.issued_at},
      n.use_coverage?{use_coverage:true}:{valid_start:n.valid_start,valid_end:n.valid_end});
    return fields;
  }
  function result(row) {
    const info=row.result;
    function interval([a,b]) {
      const format=t=>esc(t.replace("T"," ").replace(/:00Z$/,"Z").replace(/Z$/,""));
      if(a===b)return format(a)+" UTC";
      return format(a)+" 至 "+format(a.slice(0,10)===b.slice(0,10)?b.slice(11):b)+" UTC";
    }
    if(!info) return row.coverage?`<small>文件覆盖 · ${interval(row.coverage)}</small>`:"";
    const mode=row.model==="nrlmsis21"&&!row.options.geomagnetic_activity?(info.columns.some(c=>c.startsWith("ap_history["))?"风暴":"日 Ap"):"";
    const cells = (a,tag="td") => a.map(x=>`<${tag}>${esc(x)}</${tag}>`).join("");
    return `<small>${interval(info.coverage)} · ${info.rows} 行 ${mode}</small>
      <details><summary>查看详情</summary>
      <p>实际使用 UTC（首尾） · ${info.used.map(esc).join(" / ")}</p>
      <div class="md-table" tabindex="0"><table><thead><tr>${cells(info.columns,"th")}</tr></thead>
        <tbody>${info.sample.map(a=>`<tr>${cells(a)}</tr>`).join("")}</tbody></table></div>
      <p>模型要求的时间标签（首末 UTC）</p><pre class="code small">${esc(JSON.stringify(info.tags,null,2))}</pre>
      <p>SHA-256 · ${esc(info.sha256)}</p></details>`;
  }
  function create(root, {orbit=false, context, changed=()=>{}, onFile=()=>{}}) {
    const drafts=new Map(), backups=new Set();
    let rows=[], pending=[], available=[], revision=0, serial=0, active, uploading=false, target, signature="";
    const find = sel => root.querySelector(sel);
    const settings = row => ({model:row.model,mode:"manual",options:row.options});
    function message(text,error=false) {
      const node=find(".md-message");
      if(node) {node.textContent=text;node.classList.toggle("md-error",error);}
    }
    // Legacy orbit endpoints also include short English translations.
    const localError=text=>text.replace(/（[a-z][a-z ]+）/g,"").replace("（dTc requires integer K）","");
    function status(row) {
      const node=root.querySelectorAll(".md-row")[rows.indexOf(row)];
      if(!node) return;
      const s=node.querySelector(".md-status"), info=row.result;
      s.className="md-status "+(row.error?"md-error":info?"md-ok":"");
      s.textContent=row.error?"⚠ "+localError(row.error):info?"✓ "+(orbit?sampling[info.sampling]:
        `${info.matched} 个时刻均匹配${info.unused?" · 未用 "+info.unused+" 行":""}`):
        row.file?"正在校验…":"未选择文件";
      node.querySelector(".md-detail").innerHTML=result(row);
      node.querySelector("[data-do=retry]").hidden=!row.error;
      if(rows.length>1) find(".md-count").textContent=`${rows.filter(r=>r.result).length} / ${rows.length} 已就绪`;
    }
    function rowHTML(row,i) {
      const multiple=rows.length>1;
      const nrl=row.model==="nrlmsis21" && !row.options.geomagnetic_activity;
      const variant=({daily:" · 日 Ap",storm:" · 风暴"})[row.options.geomagnetic_activity]||"";
      return `<div class="md-row" data-row="${i}">
        <div class="md-line"><strong>${esc(row.meta.name)}${variant}${orbit&&multiple?(i?" · 备选":" · 本次使用"):""}</strong>
          ${multiple?button("download","下载 CSV 模板"):""}</div>
        ${nrl?`<label>模板类型<select data-template>${option("storm","风暴 · 6 个历史分量",row.template)}${option("daily","日 Ap",row.template)}</select></label>`:""}
        <div class="md-line"><b>${esc(row.file?.filename)}</b>
          ${row.file||multiple?button("choose",row.file?"更换":"选择"):""}
          ${row.file?button("remove","移除"):""}
          ${orbit&&i?button("forget","取消备选"):""}</div>
        <div class="md-status" role="status"></div>${button("retry","重新校验","hidden")}
        <div class="md-detail"></div>${row.file?notes(row):""}</div>`;
    }
    function render() {
      root.hidden=!rows.length;
      if(!rows.length){root.replaceChildren();return;}
      const multiple=rows.length>1;
      const extra=available.filter(m=>!rows.some(r=>r.model===m.model));
      root.innerHTML=`<div class="md-line"><strong>手动驱动文件（CSV）</strong><small class="md-count"></small></div>
        <div class="md-line md-primary">${button("choose",multiple?"选择 CSV（可多选）":"选择 CSV 文件")}
        ${button("download",multiple?"下载全部模板 ZIP":"下载 CSV 模板")}</div>
        <input type="file" accept=".csv,text/csv" hidden aria-label="选择 CSV 文件" ${multiple?"multiple":""}>
        <details class="md-help"><summary>填写要求 · UTF-8，每份 ≤ 16 MiB</summary>
          <p>首列为请求 UTC，严格递增。填入按模型时标准备的值，替换全部占位符。${orbit?"至少两个节点，覆盖传播全程。JB2008 的 dTc 仅限整数 K 阶梯取样。":"按请求 UTC 精确匹配，不自动补值或重复滞后。"}</p>
          <p>每份最多 300,001 行、120 万个驱动值。工作区临时文件共 64 MiB，闲置 2 小时后失效。</p></details>
        <div class="md-message" role="status"></div>${button("cancel","取消处理",active||uploading?"":"hidden")}
        ${pending.map((file,i)=>`<div class="md-pending" data-index="${i}"><strong>${esc(file.filename)} · 待分配</strong><br><small>SHA-256 · ${esc(file.sha256.slice(0,12))}…</small>
          <p>${matchesAny(file)?"表头重复、目标已有文件或归属不唯一":"没有匹配的完整表头，请核对字段和单位"}</p>
          <select aria-label="选择文件对应模型">${rows.map((r,j)=>option(String(j),r.meta.name+(r.file?"（替换已有文件）":""),"")).join("")}</select>
          ${button("assign","确认分配")}${button("discard","移除")}</div>`).join("")}
        ${rows.map(rowHTML).join("")}
        ${orbit&&extra.length?`<select data-backup aria-label="添加备选模型"><option value="">＋ 添加备选模型</option>${extra.map(m=>option(m.model,m.meta.name,"")).join("")}</select>`:""}`;
      rows.forEach(status);
      for(const detail of root.querySelectorAll(".md-notes")) {
        const row=rows[Number(detail.closest(".md-row").dataset.row)];
        detail.ontoggle=()=>{if(detail.isConnected) row.open=detail.open;};
      }
    }
    const matchesAny=file=>rows.some(r=>matches(r,file));
    function validate(row,delay=0) {
      revision++;row.rev++; clearTimeout(row.timer);
      row.result=null;row.error="";status(row);
      if(!row.file||!rows.includes(row))return;
      const rev=row.rev;
      row.timer=setTimeout(()=>{
        row.timer=null;
        row.work=enqueue(async()=>{
          if(rev!==row.rev)return;
          const control={}; active=control;
          find("[data-do=cancel]").hidden=false;
          try {
            const payload=await context(false);
            if(rev!==row.rev)return;
            const data=await job("/api/manual/preview",{...payload,models:[settings(row)],manual:null,
              manual_files:[binding(row)]},control);
            if(rev===row.rev){
              row.result=orbit?data:data[row.model];
              row.coverage=row.result.coverage;
            }
          } catch(error) { if(rev===row.rev)row.error=error.message; }
          finally {
            if(active===control)active=null;
            if(rows.length)find("[data-do=cancel]").hidden=!uploading;
            if(rev===row.rev)status(row);
          }
        });
      },delay);
    }
    function attach(row,file) {
      release(row.file);
      if(!file||row.file?.sha256!==file.sha256){row.note={};row.open=false;row.coverage=null;}
      row.file=file;
      if(file)onFile(row.model);
      changed();validate(row);
    }
    async function select(files) {
      const id=++serial, current=()=>id===serial;
      for(const control of root.querySelectorAll("button[data-do]"))control.disabled=control.dataset.do!=="cancel";
      const incoming=[], errors=[];
      revision++;uploading=true; changed();
      find("[data-do=cancel]").hidden=false;
      const single=target || (rows.length===1?rows[0]:null);
      for(const file of files){
        if(!current())break;
        message("正在读取 "+file.name);
        try { incoming.push(await upload(file,current)); }
        catch(error){errors.push(file.name+" · "+error.message);}
      }
      if(!current()){incoming.forEach(release);return;}
      uploading=false;
      const mapping=incoming.map(f=>rows.filter(r=>matches(r,f)));
      incoming.forEach((file,i)=>{
        const [row]=mapping[i];
        if(single && files.length===1 && rows.includes(single)) attach(single,file);
        else if(mapping[i].length===1&&!row.file&&mapping.filter(a=>a.includes(row)).length===1)attach(row,file);
        else pending.push(file);
      });
      render();message(errors.join("\n"),!!errors.length);
    }
    async function download(selected) {
      const version=revision;
      await enqueue(async()=>{
        if(version!==revision)return;
        const control={};active=control;
        find("[data-do=cancel]").hidden=false;message("正在生成模板…");
        try {
          const models=selected.map(row=>{
            const entry=settings(row);
            if(row.model==="nrlmsis21"&&!row.options.geomagnetic_activity)
              entry.options={...entry.options,geomagnetic_activity:row.template};
            return entry;
          });
          const input=await context(true);
          if(version!==revision)return;
          const data=await job("/api/manual/template",{...input,models},control);
          if(version!==revision)return;
          const blob=new Blob([Uint8Array.from(atob(data.content_base64),c=>c.charCodeAt(0))],
            {type:models.length>1?"application/zip":"text/csv;charset=utf-8"});
          const a=document.createElement("a");
          a.download=data.filename;a.href=URL.createObjectURL(blob);a.click();
          setTimeout(()=>URL.revokeObjectURL(a.href),30000);message("");
        } catch(error){ if(version===revision)message(error.message,true); }
        finally { if(active===control)active=null;if(rows.length)find("[data-do=cancel]").hidden=!uploading; }
      });
    }

    function rebuild() {
      const interrupted=uploading;
      serial++; uploading=false; revision++;
      const before=rows;
      rows=available.filter((m,i)=>!orbit || i===0 || backups.has(m.model)).map(m=>{
        const row=drafts.get(m.model)||{rev:0,note:{},template:"storm"};
        drafts.set(m.model,row);
        const key=JSON.stringify([m.options,m.interpolation,signature]);
        const stale=key!==row.key || !before.includes(row);
        Object.assign(row,m,{key,stale});
        return row;
      });
      before.filter(row=>!rows.includes(row)).forEach(row=>{row.rev++;clearTimeout(row.timer);});
      render();
      rows.filter(r=>r.stale).forEach(r=>validate(r));
      if(interrupted)message("上传期间模型或时段已变化，请重新选择文件",true);
    }
    function update(models,timeKey) {
      const next=models.map(m=>({...m,meta:S.bootstrap.models.find(x=>x.id===m.model)})).filter(m=>m.meta?.enabled);
      const key=JSON.stringify(timeKey);
      if(signature===key&&JSON.stringify(next)===JSON.stringify(available))return;
      if(orbit&&rows[0]?.file)backups.add(rows[0].model);
      available=next;signature=key;
      rebuild();
    }
    function reset(forget=false) {
      if(!forget)[...drafts.values()].forEach(r=>release(r.file));
      if(!forget)pending.forEach(release);
      serial++;revision++;uploading=false;
      drafts.forEach(row=>{row.rev++;clearTimeout(row.timer);});
      drafts.clear(); backups.clear(); pending=[]; available=[]; rows=[];signature="";
      if(active)active.cancelled=true;
      render();
    }
    async function ready() {
      const version=revision;
      if(uploading)throw new Error("正在上传，请稍候");
      if(!orbit&&pending.length)throw new Error("请分配或移除待处理文件");
      const required=orbit?rows.slice(0,1):rows;
      if(!required.length)throw new Error("请选择已启用的手动模型");
      for(const row of required) {
        if(!row.file)throw new Error(row.meta.name+" 需要选择 CSV 文件");
        const rev=row.rev;
        while(row.timer && rev===row.rev)await new Promise(resolve=>setTimeout(resolve,30));
        await row.work;
        if(version!==revision||rev!==row.rev)throw new Error("输入已改变，请核对后再提交");
        if(!row.result)throw new Error(row.meta.name+" · "+(row.error||"请先校验文件"));
      }
      await queue;
      if(version!==revision||uploading)throw new Error("输入已改变，请重新提交");
      return required.map(binding);
    }
    root.addEventListener("click",event=>{
      const b=event.target.closest("button[data-do]");
      if(!b)return;
      const line=b.closest(".md-row"), row=line&&rows[Number(line.dataset.row)];
      const group=b.closest(".md-pending");
      switch(b.dataset.do) {
        case "choose": {
          if(uploading)return;
          target=row;
          const input=find('input[type="file"]');
          input.multiple=!row&&rows.length>1;input.value="";input.click();break;
        }
        case "download": download(row?[row]:rows);break;
        case "remove": attach(row,null);render();break;
        case "retry":validate(row);break;
        case "forget":backups.delete(row.model);rebuild();break;
        case "assign":
        case "discard": {
          const [file]=pending.splice(Number(group.dataset.index),1);
          if(b.dataset.do==="discard")release(file);
          else attach(rows[Number(group.querySelector("select").value)],file);
          render();break;
        }
        case "cancel":
          if(active)active.cancelled=true;
          serial++;uploading=false;render();message("已请求取消");break;
      }
    });
    function edit(event) {
      event.stopPropagation();
      const input=event.target;
      if(event.type==="input" && input.type!=="text")return;
      if(input.type==="file"){if(input.files.length)select([...input.files]);return;}
      if(input.hasAttribute("data-backup")){backups.add(input.value);rebuild();return;}
      const line=input.closest(".md-row");
      if(!line)return;
      const row=rows[Number(line.dataset.row)], key=input.dataset.note;
      if(input.hasAttribute("data-template")){revision++;row.template=input.value;return;}
      if(!key)return;
      const value=input.type==="checkbox"?input.checked:input.value;
      if(row.note[key]===value)return;
      row.open=true;row.note[key]=value;
      if(!row.note.scenario)row.note.scenario="hypothetical";
      if(key==="scenario"||key==="use_coverage"){
        render();
        root.querySelectorAll(".md-row")[rows.indexOf(row)].querySelector("[data-note="+key+"]").focus();
      }
      changed();validate(row,input.type==="text"?350:0);
    }
    root.addEventListener("change",edit);root.addEventListener("input",edit);
    return {update,ready,reset,hasFile:()=>!!rows[0]?.file,
      previous:model=>drafts.get(model)};
  }
  return {create,expand:payload=>enqueue(()=>job("/api/orbit/manual-config",payload,{}))};
})();
