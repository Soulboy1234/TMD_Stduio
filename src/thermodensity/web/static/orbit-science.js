/* Form integration for local inputs and independent validation jobs. */
"use strict";
window.OrbitScience = function({el,O,read,fill,history,submit,download,attempt,open,duration,syncJSON,dirty,syncComparison}){
  let ref=null,series=null,gravity=null,pending=null,last=null,records=[],options=null;
  const fmt=x=>Number(x).toPrecision(6);
  const captions={observation:"观测",synthetic:"合成验证",numerical:"数值参考"};
  const headers={state:"time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s",density:"time_utc,density_kg_m3",eop:"time_utc,dut1_s,xp_arcsec,yp_arcsec"};
  const text=(tag,value)=>{const n=document.createElement(tag);n.textContent=value;return n;};
  const auto=()=>el("fit-mode").value==="auto";
  const view=name=>document.querySelector('[data-orbit-view="'+name+'"]').click();
  function status(msg){
    el("science-status").textContent=msg;
    if(auto())el("fit-result").textContent=msg;
  }
  function chart(box,lines,labels,axis,times){
    const w=580,h=148,all=lines.flat(),lo=Math.min(...all),hi=Math.max(...all);
    const colors=["#218680","#d38b36","#6080cd","#b96a94"];
    const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
    svg.setAttribute("viewBox","0 0 600 170");
    svg.setAttribute("aria-label",labels.join(" / ")+" · "+axis);
    svg.setAttribute("role","img");
    const legend=text("div","");legend.className="orbit-research-legend";
    lines.forEach((line,i)=>{
      const color=colors[i%colors.length],path=document.createElementNS(ns,"polyline");
      path.setAttribute("points",line.map((y,j)=>[10+w*(times?times[j]/(times.at(-1)||1):j/Math.max(1,line.length-1)),10+h*(hi-y)/(hi-lo||1)].join(",")).join(" "));
      path.setAttribute("fill","none");path.setAttribute("stroke",color);path.setAttribute("stroke-width","2.5");
      svg.append(path);
      const key=text("span",labels[i]);key.style.borderColor=color;legend.append(key);
    });
    box.append(legend,svg,text("small",axis+" · 范围 "+fmt(lo)+" 至 "+fmt(hi)));
  }
  function recordList(link){
    const choices=el("fit-saved");
    const previous=link?.sha256||choices.value;
    choices.replaceChildren(new Option("请选择标定记录",""));
    for(const f of records)choices.add(new Option(f.satellite+" · "+f.end.slice(0,10)+" · ×"+fmt(f.scale)+" · "+f.sha256.slice(0,8),f.sha256));
    if(link&&!records.some(f=>f.sha256===link.sha256))choices.add(new Option("配置中的标定 · "+link.sha256.slice(0,12),link.sha256));
    choices.value=previous;
  }
  function describeFit(f,box){
    box.replaceChildren(text("strong","标定完成 · 倍率 "+fmt(f.scale)),
      text("p",f.start+" 至 "+f.end+" · "+f.samples+" 点"),
      text("p","起点 K "+fmt(f.original_k)+" → "+fmt(f.effective_k)+" m²/kg · 等效 B "+fmt(f.effective_b)+" kg/m²"),
      text("p","沿轨 RMSE "+fmt(f.rmse_before_m)+" → "+fmt(f.rmse_after_m)+" m"));
    if(f.curve)chart(box,[1,2].map(i=>f.curve.map(row=>row[i])),["标定前","标定后"],"标定段 · 沿轨残差 (m)",f.curve.map(row=>row[0]));
  }
  function settings(){
    el("fit-settings").hidden=!auto();
    el("fit-reuse").hidden=el("fit-mode").value!=="reuse";
    el("run").textContent=auto()?"标定并按设置检验":"开始模拟";
    el("gravity-input").hidden=el("gravity").value!=="egm96";
    el("gravity-info").textContent=gravity?"本地文件 SHA-256 · "+gravity:"请导入 EGM96.gfc";
    const type=el("experiment").value;
    el("science-gravity").hidden=!["gravity","matrix"].includes(type);
    el("science-models").hidden=!["density","matrix"].includes(type);
    const fitting=["calibration","matrix"].includes(type);
    el("science-fit").textContent=fitting?"按卫星参数区设置标定前 "+el("fit-hours").value+" h，每 "+el("fit-step").value+" s 取样，随后从参考状态检验。":"使用当前卫星参数，检验期间保持同一气动设置。";
    const info=ref?ref.reference.satellite+" · "+captions[ref.reference.purpose]+" · "+ref.reference.source+" · "+ref.start+" 至 "+ref.end:"请先在「初始轨道」导入精密参考轨道。";
    el("state-info").textContent=el("science-ref").textContent=info;
    el("state-use").disabled=!ref;
  }
  function setModels(models) {
    const list = el("science-list");
    const checked = new Set(Array.from(list.querySelectorAll("input:checked"), box => box.value));
    list.replaceChildren();
    for (const m of models) {
      if (!m.supported_driver_modes?.includes("database")) continue;
      const label = text("label", ""), box = document.createElement("input");
      label.className = "result-check";
      box.type = "checkbox";
      box.value = m.id;
      box.checked = checked.has(m.id);
      const altitude = m.altitude_range_km ? " · " + m.altitude_range_km.join("–") + " km" : "";
      label.append(box, m.name + altitude);
      list.append(label);
    }
    if (!list.childElementCount) list.textContent = "暂无支持本地历史库的沿轨模型。";
  }
  function show(d){
    if(options!==O.options){
      options=O.options;records=options?.calibrations||[];
      gravity=options?.egm96_sha256||null;
    }
    if(d.environment.series){
      series=d.environment;
      el("density-info").textContent=series.series.satellite+" · "+captions[series.series.purpose]+" · "+series.source+" · "+series.valid_start+" 至 "+series.valid_end;
    }
    el("eop-info").textContent=(d.eop.mode==="iers"?"IERS · "+d.eop.samples.length+" 点 · ":"简化 EOP · ")+d.eop.source;
    if(d.forces.egm96){
      gravity=d.forces.egm96.sha256;
      el("gravity-degree").value=d.forces.egm96.degree;
    }
    if(d.spacecraft.calibration)el("fit-mode").value="reuse";
    else if(!auto())el("fit-mode").value="off";
    recordList(d.spacecraft.calibration);
    settings();
  }
  function collect(d){
    d.forces.egm96=el("gravity").value==="egm96"?{sha256:gravity||"",degree:Number(el("gravity-degree").value)}:null;
    if(el("fit-mode").value==="reuse"){
      const id=el("fit-saved").value;
      const fit=records.find(f=>f.sha256===id);
      if(fit)d.spacecraft.calibration={sha256:id,scale:fit.scale};
      else if(!id||id!==d.spacecraft.calibration?.sha256)throw new Error("请先选择已有标定记录");
    }else delete d.spacecraft.calibration;
  }
  async function upload(type){
    read();
    const files=Array.from(el(type+"-file").files);
    if(!files.length)throw new Error("请选择要导入的文件");
    if(files.reduce((s,f)=>s+f.size,0)>128*1024*1024)throw new Error("输入总大小上限为 128 MiB");
    const format=el("state-format").value;
    const kind=type==="state"&&format==="sp3"?"sp3":type;
    if(files.length>1&&kind!=="sp3")throw new Error("仅 SP3 支持多文件");
    const payload={kind,files:[],source:el(type+"-source")?.value.trim(),satellite:el(type+"-satellite")?.value.trim(),
      purpose:el(type+"-purpose")?.value,frame:kind==="state"?format:"ITRS",predicted:el("eop-predicted").checked};
    if(type!=="gravity"&&!payload.source)throw new Error("请填写数据来源与版本");
    if(["state","density"].includes(type)&&!payload.satellite)throw new Error("请填写卫星编号");
    const generation=O.generation;
    const button=el(type+"-load");
    button.disabled=true;
    try{
      for(const file of files){
        let part={size:0};
        if(!file.size)throw new Error("文件为空");
        while(part.size<file.size){
          const bytes=new Uint8Array(await file.slice(part.size,part.size+2**21).arrayBuffer());
          if(generation!==O.generation)return;
          let raw="";
          for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
          part=await api("/api/orbit/input-chunk",{offset:part.size,upload:part.upload,content_base64:btoa(raw)});
          if(generation!==O.generation)return;
          el(type+"-info").textContent="本地导入 · "+file.name+" · "+Math.round(part.size/file.size*100)+"%";
        }
        payload.files.push(part);
      }
      await launch("ingest",payload,type);
    }finally{button.disabled=false;}
  }
  async function launch(path,payload,type){
    if(pending)throw new Error("请等待当前任务完成");
    const ticket={type,generation:O.generation};
    pending=ticket;
    try{
      const task=await submit(path,payload);
      if(pending===ticket){ticket.id=task.id;el("science-cancel").hidden=path!=="science";}
    }catch(error){if(ticket===pending)pending=null;throw error;}
  }
  async function start(fromForm){
    if(!ref)throw new Error("请先导入带速度的参考轨道");
    await duration();
    const req=read(),mode=fromForm?"calibration":el("experiment").value;
    const fit=["matrix","calibration"].includes(mode);
    if(req.forces.egm96&&!req.forces.egm96.sha256)throw new Error("请先在动力学与积分中导入 EGM96.gfc");
    if(req.environment.kind==="series"&&!req.environment.series)throw new Error("请先导入密度序列");
    if(fit&&req.spacecraft.calibration)throw new Error("重新拟合前请将卫星参数切换为原始参数或自动标定");
    const plan={request:req,reference:ref.reference,experiment:mode,fit_hours:Number(el("fit-hours").value),
      fit_step_s:Number(el("fit-step").value),daily:el(fromForm?"fit-daily":"science-daily").checked,
      holdout:!fromForm||el("fit-holdout").checked,control:!fromForm||el("fit-control").checked,
      compare_degrees:el("degree-check").checked?[60,90]:[],path:el("science-path").value,
      models:["matrix","density"].includes(mode)?Array.from(el("science-list").querySelectorAll("input:checked"),n=>n.value):[]};
    await launch("science",plan,"science");
    last=null;el("science-result").replaceChildren();el("science-export").disabled=true;
    status("正在校验输入并准备计算…");
  }
  function imported(r){
    read();
    if(r.kind==="gravity")gravity=r.sha256;
    else if(r.kind==="eop")O.draft.eop=r.eop;
    else if(r.kind==="density")O.draft.environment=r.environment;
    else{ref=r;el("density-satellite").value=r.reference.satellite;}
    collect(O.draft);fill();
    if(r.kind==="density"){
      const box=el("density-info");
      box.append(text("p",r.count+" 点 · 每 "+r.cadence_s+" s · 线性取样"));
      chart(box,[r.preview],["密度预览"],"按 UTC 抽样 · kg/m³");
    }
    toast("轨道输入已校验并保存至当前工作区");
  }
  function renderResult(result){
    last=result;el("science-export").disabled=false;
    const box=el("science-result");box.replaceChildren();
    if(result.fit){
      const card=text("div","");card.className="orbit-fit-card";box.append(card);
      describeFit(result.fit,card);describeFit(result.fit,el("fit-result"));
      const f={...result.fit,satellite:result.reference.reference.satellite};
      records=[f,...records.filter(old=>old.sha256!==f.sha256)];recordList(f);
      const use=text("button","沿用此标定结果");use.type="button";
      use.onclick=attempt(()=>{el("fit-mode").value="reuse";el("fit-saved").value=f.sha256;read();syncJSON();settings();dirty();});
      el("fit-result").append(use);
    }
    if(result.runs.length)box.append(text("h4","检验段 · 模拟减参考（m）"));
    if(result.density)box.append(text("p",captions[result.density.purpose]+"密度 · "+result.density.source+" · 原路径按 UTC 取样"));
    if(result.model_sampling)box.append(text("p","模型密度取样 · "+(result.model_sampling==="reference"?"参考轨道":"模拟位置")));
    for(const group of result.daily_summary||[]){
      box.append(text("p",group.label+" · "+group.days+" 天 · 每日末端中位数 "+fmt(group.median_end_m)+" m · 最大 "+fmt(group.max_end_m)+" m"));
    }
    for(const run of result.runs){
      const node=text("details","");node.className="orbit-score";
      node.append(text("summary",run.label+" · 末端 "+fmt(run.end_m)+" m · RMSE "+fmt(run.rmse_m)+" m"));
      const field=run.forces.egm96?"EGM96 "+run.forces.egm96.degree+" 阶":run.forces.j2?"J2":"中心引力";
      node.append(text("p",field+" · "+(run.forces.drag?"K 倍率 "+fmt(run.k_multiplier):"无阻力")));
      node.append(text("p",run.start+" 至 "+run.end+" · "+run.samples+" 点 · 最大 "+fmt(run.max_m)+" m"),
        text("p","R / T / N 均方根 "+run.rtn_rmse_m.map(fmt).join(" / ")+" m"));
      if(run.daily_end_m.length)node.append(text("p","逐日末端 (m) "+run.daily_end_m.map(fmt).join("、")));
      if(!result.daily)chart(node,[run.curve.map(row=>row[1])],["三维距离"],"检验段 · 位置误差 (m)",run.curve.map(row=>row[0]));
      const button=text("button","打开轨道分析");button.type="button";
      button.onclick=attempt(async()=>{await open(run.run_id);view("analysis");});
      node.append(button);box.append(node);
    }
  }
  async function afterJob(job){
    if(!pending||pending.id!==job.id||pending.generation!==O.generation)return;
    const ticket=pending,{type}=ticket;
    el("science-cancel").hidden=true;
    try{if(type==="science")await history();}
    finally{if(pending===ticket)pending=null;}
    if(ticket.generation!==O.generation)return;
    if(job.status!=="completed"){
      const msg=job.error||"任务已取消，请从历史查看已保存的记录。";
      if(type==="science")status(msg);else el(type+"-info").textContent=msg;
      toast(msg,true);return;
    }
    if(type!=="science")return imported(job.result);
    status("计算完成 · 已保存 "+job.result.runs.length+" 条检验轨迹。");
    renderResult(job.result);
    toast("科学验证完成，请在轨道演化比较中查看");
  }
  function reset(){
    pending=ref=series=gravity=last=options=null;records=[];
    for(const k of ["fit-result","science-result","science-list","science-status","density-info","state-info"])el(k).replaceChildren();
    for(const type of ["state","density","gravity","eop"]){
      el(type+"-file").value="";
      if(el(type+"-source"))el(type+"-source").value="";
      if(el(type+"-satellite"))el(type+"-satellite").value="";
    }
    el("fit-mode").value="off";el("science-export").disabled=true;el("science-cancel").hidden=true;
  }
  for(const [key,header] of Object.entries(headers))el(key+"-template").onclick=()=>download(key+".csv",header+"\n","text/csv");
  for(const key of ["state","density","eop","gravity"])el(key+"-load").onclick=attempt(()=>upload(key));
  for(const key of ["gravity","experiment","fit-mode","fit-hours","fit-step"])el(key).addEventListener("change",settings);
  el("fit-saved").onchange=()=>{const f=records.find(r=>r.sha256===el("fit-saved").value);if(f)describeFit(f,el("fit-result"));};
  el("eop-reset").onclick=attempt(()=>{read();O.draft.eop={mode:"simplified_zero",source:"显式简化 EOP"};fill();});
  el("state-use").onclick=attempt(()=>{read();O.draft.initial_state=structuredClone(ref.initial_state);O.draft.end=ref.end;fill();});
  el("fit-start").onclick=attempt(()=>start(true));
  el("science-start").onclick=attempt(async()=>{try{await start(false);}catch(e){status(e.message);throw e;}});
  el("science-cancel").onclick=attempt(()=>pending?.id&&api("/api/job/cancel",{id:pending.id}));
  el("science-export").onclick=()=>{if(last)download("orbit-validation.json",JSON.stringify(last,null,2));};
  return {fill:show,read:collect,reset,setModels,series:()=>series,auto,startFit:()=>start(true),afterJob,
    removed(ids){if(last?.runs.some(run=>ids.includes(run.run_id))){last=null;el("science-result").replaceChildren();el("science-export").disabled=true;status("原轨迹已移除");}}};
};
