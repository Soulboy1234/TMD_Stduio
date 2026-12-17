/* Orbit page. Scientific calculations live in Python services; JS only displays saved samples. */
"use strict";
(() => {
  const el = (id) => document.getElementById(`orbit-${id}`);
  const results = window.OrbitResults;
  const O = { root:null, draft:null, run:null, data:null, history:[], view:"3d", generation:0, playback:null,
    sequence:0, historySequence:0, compareRevision:0, compareSubmitted:null, comparison:null, comparisonValid:false, compareState:"empty", compareMessage:"", compareView:null, compareSingle:false, auxiliaryPending:null, auxiliaryResult:null, auxiliaryJobIds:new Set(), globe:null, trackWindows:null, active:false, checked:null, configDirty:false, groundView:null, analysisView:null, context:null, contextPending:false, averages:null, averagesPending:null, averagesQueued:null };
  const initialFields = {
    elements:[["a_km","半长轴 (km)"],["e","偏心率"],["i_deg","倾角 (°)"],["raan_deg","升交点赤经 (°)"],["argp_deg","近地点幅角 (°)"],["nu_deg","真近点角 (°)"]],
    cartesian:[["position_km","位置 x,y,z (km)"],["velocity_km_s","速度 x,y,z (km/s)"]],
    geographic:[["longitude_deg","东经 (°)"],["latitude_deg","纬度 (°)"],["altitude_km","椭球高 (km)"],["speed_km_s","速度 (km/s)"],["heading_deg","自北顺时针航向 (°)"],["flight_path_deg","飞行路径角 (°)"]],
  };
  const units = {mass_kg:"kg",area_m2:"m2",cd:"1",area_mass_ratio_m2_kg:"m2/kg",ballistic_coefficient_kg_m2:"kg/m2"};
  const labels = {mass_kg:"质量 (kg)",area_m2:"迎风面积 (m²)",cd:"Cd (无量纲)",area_mass_ratio_m2_kg:"面质比 (m²/kg)",ballistic_coefficient_kg_m2:"B (kg/m²)"};
  const constant = (key,value) => ({mode:"constant",unit:units[key],value,source:"合成假想卫星，可编辑假设"});
  const showError = (error) => { el("error").textContent=error.message; toast(error.message,true); };
  const attempt = (fn) => async (event) => { try { await fn(event); } catch(error) { showError(error); } };
  function defaultName() {
    const now=new Date(),date=[now.getFullYear(),String(now.getMonth()+1).padStart(2,"0"),String(now.getDate()).padStart(2,"0")].join("");
    return `Run${date}001`;
  }
  function template(defaults) {
    const day = new Date().toISOString().slice(0, 10);
    const start = defaults?.time ?? day + "T00:00:00Z";
    const end = defaults?.series_end ?? day + "T23:00:00Z";
    const request={schema_version:1,name:O.options?.next_name||defaultName(),
      initial_state:{mode:"elements",epoch:start,a_km:6778.137,e:0,i_deg:28.5,raan_deg:0,argp_deg:0,nu_deg:0},
      spacecraft:{parameterization:"mass_area_cd",mass_kg:constant("mass_kg",500),area_m2:constant("area_m2",10),cd:constant("cd",2.2)},
      environment:{kind:"constant",scenario:"hypothetical",source:"合成恒密度示例，非观测",density_kg_m3:4e-12,valid_start:start,valid_end:end},
      eop:{mode:"simplified_zero",source:"用户显式选择的合成模板：UT1−UTC=0、极移=0"},
      forces:{j2:true,drag:true,corotation:true},integration:{max_step_s:60,rtol:1e-10,position_atol_m:1e-3,velocity_atol_m_s:1e-6},
      end,output_step_s:60,stop_altitude_km:120};
    return request;
  }
  const missingModelHint = "请重新选择可用的沿轨密度模型，或切换密度模式。";
  const tmdDatabase=env=>env.model==="tmd_resnet"&&env.driver_mode==="database";
  const tmdMeta=()=>S.bootstrap?.models.find(model=>model.id==="tmd_resnet");
  const tmdSampling=env=>env.tmd_driver_interpolation??(env.snapshot?.length?"step":tmdMeta().default_database_interpolation);
  const optionLabels=id=>Object.fromEntries(Array.from(el(id).options,o=>[o.value,o.textContent]));
  const driverLabels=optionLabels("driver-input"), csvLabels=optionLabels("driver-interpolation");
  const driverHelp=el("driver-help").textContent;
  const manualPanel=window.ManualDrivers.create(el("manual-drivers"),{
    orbit:true,changed:()=>{dirty();el("csv-config").hidden=!manualPanel.hasFile();},
    onFile:model=>{
      const env=O.draft.environment;
      if(model!==env.model)return;
      delete env.manual_csv;env.drivers=[];env.scenario=el("scenario").value="hypothetical";
      env.source=el("source").value="手动 CSV（保存配置时写入序列和说明）";
      env.issued_at=null;el("input-notes").hidden=true;el("scenario-status").hidden=true;el("driver-summary").textContent="";
      if(!O.configDirty)syncJSON();
    },
    context:async()=>{
      const time=el("epoch").value, unit=el("duration-unit").value;
      const end=unit==="end"?el("end").value:(await api("/api/orbit/duration",{
        epoch:time,value:Number(el("duration").value),unit})).end;
      return {time,end,orbit:true};
    },
  });
  function updateManualPanel(){
    const env=O.draft.environment;
    const available=env.kind==="model"&&env.driver_mode==="manual"&&el("model").value?
      (O.options?.models||[]).filter(m=>m.supported_driver_modes?.includes("manual")):[];
    const models=available.map(m=>{
      const current=m.id===env.model, previous=manualPanel.previous(m.id);
      const options=current?Object.fromEntries(env.model_options||[]):previous?.options||{};
      if(current&&m.id==="nrlmsis21"&&!options.geomagnetic_activity){
        options.geomagnetic_activity=document.querySelector('[data-orbit-model-option="geomagnetic_activity"]')?.value||"storm";
      }
      const interpolation=current?el("driver-interpolation").value:previous?.interpolation||(m.id==="tmd_resnet"?"linear":"step");
      return {model:m.id,options,interpolation,embedded:current&&!!env.drivers?.length};
    }).sort((a,b)=>Number(b.model===env.model)-Number(a.model===env.model));
    manualPanel.update(models[0]?.model===env.model?models:[],["epoch","duration-unit","duration","end"].map(k=>el(k).value));
    el("csv-config").hidden=!manualPanel.hasFile();
  }
  let science;
  let modelRevision = 0;
  function dirty() { O.checked=null; el("preflight").textContent="配置已修改，需要重新检查覆盖；正在查看的结果仍属于其冻结快照。"; }
  function fields() {
    const i=O.draft.initial_state;
    el("initial-fields").innerHTML=initialFields[i.mode].map(([key,label])=>`<label>${label}<input data-orbit-initial="${key}" value="${escapeHtml(Array.isArray(i[key])?i[key].join(", "):i[key])}" ${Array.isArray(i[key])?'type="text"':'type="number" step="any"'}></label>`).join("");
    if(i.mode==="cartesian") el("initial-fields").insertAdjacentHTML("beforeend",`<label>参考系<select id="orbit-input-frame"><option>GCRS</option><option>ITRS</option></select></label>`);
    if(i.mode==="cartesian") el("input-frame").value=i.frame||"GCRS";
    if(i.mode==="geographic") {
      el("initial-fields").insertAdjacentHTML("beforeend",'<label>速度定义<select id="orbit-velocity-kind"><option value="earth_relative">地固相对速度</option><option value="inertial_enu">惯性速度在当地 ENU 的分量</option></select></label>');
      el("velocity-kind").value=i.velocity_kind;
    }
    const s=O.draft.spacecraft;
    el("spacecraft-fields").innerHTML=Object.keys(units).filter(key=>s[key]).map(key=>`<label>${labels[key]}${s[key].mode==="series"?`<span class="hint">${s[key].samples.length} 点 · ${escapeHtml(s[key].interpolation)} · 在完整配置中编辑</span>`:`<input type="number" step="any" data-orbit-spacecraft="${key}" value="${s[key].value}">`}</label>`).join("");
  }
  function fill() {
    const d=O.draft;
    el("name").value=d.name; el("epoch").value=d.initial_state.epoch; el("mode").value=d.initial_state.mode;
    el("parameterization").value=d.spacecraft.parameterization;
    el("density").value=d.environment.density_kg_m3??4e-12;
    el("density-mode").value=d.environment.kind;
    el("driver-input").value=d.environment.kind==="constant"||d.environment.driver_mode!=="manual"?"period":"manual";
    el("period-source").value=d.environment.driver_mode==="automatic"?"automatic":"database";
    el("scenario").value=d.environment.scenario; el("source").value=d.environment.source;
    el("end").value=d.end; el("duration-unit").value="end"; el("step").value=d.output_step_s;
    ["drag","corotation"].forEach(key=>el(key).checked=d.forces[key]);
    el("gravity").value=d.forces.egm96?"egm96":d.forces.j2?"j2":"central";
    science?.fill(d);
    el("max-step").value=d.integration.max_step_s; el("rtol").value=d.integration.rtol; el("stop").value=d.stop_altitude_km;
    el("issued").value=d.environment.issued_at||"";
    el("valid-start").value=d.environment.valid_start;el("valid-end").value=d.environment.valid_end;
    fields(); heightDisplay(); modelInfo(); scenarioInfo(); syncJSON(); dirty();
  }
  function scenarioInfo() {
    const env=O.draft.environment, scenario=el("scenario").value, model=env.kind==="model";
    const period=model&&env.driver_mode!=="manual";
    for(const option of el("scenario").options) option.disabled=period?option.value!=="historical":!model&&option.value!=="hypothetical";
    el("model-controls").hidden=!model;
    el("manual-controls").hidden=!model||period;
    el("period-controls").hidden=!period;
    el("input-notes").hidden=!model||period||!env.drivers?.length;
    updateManualPanel();
    el("environment-window").hidden=!model||period||scenario==="hypothetical";
    el("issued-label").hidden=scenario!=="forecast";
    const legacyForecast=period&&env.scenario==="forecast";
    el("use-historical").hidden=!legacyForecast;
    const status=el("scenario-status");
    const source=env.model==="tmd_resnet"?window.ModelOptions.tmdModes[env.driver_mode]:env.driver_mode;
    const manual=env.model==="tmd_resnet"?window.ModelOptions.tmdModes.manual:"手动驱动文件";
    if (env.kind==="series") {
      status.textContent="按输入 UTC 使用原路径的密度，仅用于回算或合成验证。";
    } else if (legacyForecast) {
      status.textContent=`此配置使用 ${source}，无法核验签发时（${env.issued_at}）的驱动可得性，不能用于预报。可将当前配置改为历史回算，或选择“${manual}”并提供外部预报。原记录保持不变。`;
    } else if (period) {
      status.textContent=`使用 ${source} 的对应时段环境变化进行历史回算。${env.snapshot?.length?"本配置已有冻结快照，切换输入来源可重新取数。":"预检和运行会检查真实模型驱动覆盖。"}`;
    } else {
      status.textContent=!model?"合成恒密度只支持假设情景。":
        scenario==="hypothetical"?"请上传自定义模型驱动序列，用于合成对照实验。":
        scenario==="historical"?"请上传历史驱动并核对来源、模型时标与覆盖。":
        "请提供预报驱动并填写签发时间及有效期。来源与签发时间由用户声明，软件不自动预报或外推。";
    }
    status.hidden=model&&!period&&!env.drivers?.length;
    el("driver-summary").textContent=model&&env.drivers?.length?"当前驱动（完整值及来源见配置 JSON）：\n"+(env.drivers||[]).map(([name,parts])=>`${name}: ${parts.map(p=>p.mode==="series"?`${p.samples.length} 点时序 · ${p.interpolation==="linear"?"线性插值":"左保持阶梯"}`:`${p.value} ${p.unit}`).join(" / ")} · ${[...new Set(parts.map(p=>p.source))].join("；")}`).join("\n"):"";
  }
  function heightDisplay(summary) {
    const i=O.draft.initial_state;
    el("mean-height").value=summary?.mean_reference_height_km??(i.mode==="elements"?Number((i.a_km-6378.137).toFixed(6)):"");
    el("mean-height").placeholder="先检查初值与转换";
    el("height-info").textContent=summary?`半长轴 ${summary.a_km.toFixed(3)} km · 近地点 ${summary.perigee_reference_height_km.toFixed(3)} km · 远地点 ${summary.apogee_reference_height_km.toFixed(3)} km · 二体周期 ${(summary.period_s/60).toFixed(2)} 分钟${summary.i_deg?` · 倾角 ${summary.i_deg.toFixed(4)}°（J2 一阶近似，未指定地方时）`:""}`:"";
  }
  function frameNote() {
    el("frame-note").textContent=el("frame").value==="ITRS"?
      "ITRS 地球参考系：随地球自转，海岸线和经纬网固定；适合查看星下点、地面覆盖和地面轨迹。":
      "GCRS 地心天球参考系：以地心为原点、轴向相对远方天体近似固定；适合观察轨道平面、倾角和空间运动，地球按当前 UTC 的地球定向旋转。两种显示使用同一组保存结果。";
  }
  function requiredNumber(raw,label) {
    const text=String(raw??"").trim();
    const value=Number(text);
    if(!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(text)||!Number.isFinite(value))
      throw new Error(label+" 需要完整、有限的数值");
    return value;
  }
  function initialValue(input,mode) {
    const key=input.dataset.orbitInitial;
    const label=initialFields[mode].find(([field])=>field===key)[1];
    if(key!=="position_km"&&key!=="velocity_km_s")return requiredNumber(input.value,label);
    const parts=input.value.split(",");
    if(parts.length!==3)throw new Error(label+" 需要用逗号分隔的三个分量");
    return parts.map(part=>requiredNumber(part,label));
  }
  function read() {
    if(O.configDirty) throw new Error("完整 JSON 尚未应用，请先点“应用配置”");
    const d=structuredClone(O.draft), i=d.initial_state;
    if (d.environment.kind === "model" && el("density-mode").value === "model" && !el("model").value) {
      throw new Error(missingModelHint);
    }
    d.name=el("name").value.trim()||O.options?.next_name||defaultName(); i.epoch=el("epoch").value;
    document.querySelectorAll("[data-orbit-initial]").forEach(input=>{
      i[input.dataset.orbitInitial]=initialValue(input,i.mode);
    });
    if(i.mode==="cartesian") i.frame=el("input-frame").value;
    if(i.mode==="geographic") i.velocity_kind=el("velocity-kind").value;
    document.querySelectorAll("[data-orbit-spacecraft]").forEach(input=>{
      const key=input.dataset.orbitSpacecraft;
      d.spacecraft[key].value=requiredNumber(input.value,labels[key]);
    });
    d.end=el("end").value;
    d.output_step_s=requiredNumber(el("step").value,"输出间隔");
    d.stop_altitude_km=requiredNumber(el("stop").value,"停止椭球高");
    if(d.environment.kind==="model"&&d.environment.driver_mode==="manual") {
      d.environment.source=el("source").value.trim()||d.environment.source;
      d.environment.scenario=el("scenario").value;
    }
    if(d.environment.kind==="model"&&d.environment.driver_mode!=="manual") {
      // Keep a legacy forecast intact for inspection and explicit conversion.
      if(d.environment.scenario!=="forecast") {
        d.environment.valid_start=i.epoch;d.environment.valid_end=d.end;d.environment.issued_at=null;
      }
    } else if(d.environment.kind==="model"&&d.environment.scenario!=="hypothetical") {
      d.environment.valid_start=el("valid-start").value;d.environment.valid_end=el("valid-end").value;
      d.environment.issued_at=d.environment.scenario==="forecast"?(el("issued").value.trim()||null):null;
    } else d.environment.issued_at=null;
    if(d.environment.kind==="constant") d.environment.density_kg_m3=requiredNumber(el("density").value,"恒密度");
    if(d.environment.kind!=="series"&&d.environment.scenario==="hypothetical") { d.environment.valid_start=i.epoch; d.environment.valid_end=d.end; }
    if(d.environment.kind==="model") readModelOptions(d.environment);
    ["drag","corotation"].forEach(key=>d.forces[key]=el(key).checked);
    d.forces.j2=el("gravity").value==="j2";
    science?.read(d);
    d.integration.max_step_s=requiredNumber(el("max-step").value,"最大积分步长");
    d.integration.rtol=requiredNumber(el("rtol").value,"相对容差");
    O.draft=d; return d;
  }
  function syncJSON() { el("config").value=JSON.stringify(O.draft,null,2); O.configDirty=false; }
  function readModelOptions(env) {
    const options=new Map(env.model_options||[]);
    const defaults=O.options?.models.find(m=>m.id===env.model)?.orbit_model_options;
    document.querySelectorAll("[data-orbit-model-option]").forEach(input=>{
      const key=input.dataset.orbitModelOption;
      // Showing a newer default on an old frozen request must not invalidate its snapshot.
      if(env.snapshot?.length&&!options.has(key)&&defaults?.[key]===input.value)return;
      options.set(key,input.value);
    });
    const updated=[...options];
    let changed=JSON.stringify(updated)!==JSON.stringify(env.model_options||[]);
    if(tmdDatabase(env)){
      const sampling=el("tmd-driver-interpolation").value;
      changed ||= sampling!==tmdSampling(env);
      if(changed||!env.snapshot?.length)env.tmd_driver_interpolation=sampling;
    }
    if(changed){delete env.snapshot;delete env.snapshot_provider;delete env.snapshot_status;}
    env.model_options=updated;
  }
  function tmdOptionMarkup(values, help, preferred, selected) {
    return values.map(value=>{
      const label=window.ModelOptions.label(value,help,preferred);
      return `<option value="${escapeHtml(value)}"${value===selected?" selected":""}>${escapeHtml(label)}</option>`;
    }).join("");
  }
  function renderTmdOptions(model, options, manual) {
    const help=tmdMeta().option_help;
    // Orbital integration evaluates one point at a time. Never submit the grid batch option.
    el("model-options").innerHTML=window.ModelOptions.tmdOrder.map(key=>{
      if(key==="driver_interpolation" || (key==="current_gap" && manual))return "";
      const id=`orbit-tmd-${key}`, info=help[key], title=escapeHtml(info.title);
      const attrs=`id="${id}" aria-describedby="${id}-help"`;
      const control=key==="batch_rows" ? `<input ${attrs} readonly>` :
        `<select ${attrs} data-orbit-model-option="${key}">${tmdOptionMarkup(
          model.model_options[key],info,model.orbit_model_options[key],options.get(key))}</select>`;
      return `<div class="orbit-field-title">
          <label for="${id}">${title}</label>
          <button type="button" class="help-trigger" aria-label="${title}说明" aria-describedby="${id}-help"></button>
        </div>${control}<p id="${id}-help" hidden></p>`;
    }).join("");
  }
  function syncTmdHelp() {
    const env=O.draft.environment;
    if(env.model!=="tmd_resnet"||!el("model").value)return;
    const help=tmdMeta().option_help;
    if(tmdDatabase(env)) {
      el("tmd-driver-help").textContent=help.driver_interpolation.values[el("tmd-driver-interpolation").value]
        +" 切换后将重新读取本地驱动。需要逐秒结果时，请把输出间隔设为 1 秒。";
    } else {
      const description={
        step:"所有驱动保持左侧节点值，直到下一节点。",
        tmd_minute_linear:"八组分钟驱动在文件相邻节点间线性插值，太阳通量及其居中 81 日均值取左侧节点值。",
        linear:"所有驱动在文件相邻节点间线性插值，包括太阳通量及其居中 81 日均值。",
      };
      el("csv-sampling-help").textContent=description[el("driver-interpolation").value]
        +" 修改后自动重新校验 CSV。";
    }
    for(const key of window.ModelOptions.tmdOrder) {
      if(key==="driver_interpolation")continue;
      const input=el("tmd-"+key);
      if(!input)continue;
      const info=help[key];
      if(key==="batch_rows")input.value=el("tmd-mc_samples").value+" 行（随随机采样次数）";
      el("tmd-"+key+"-help").textContent=info.orbit_values?.[input.value]||info.values?.[input.value]
        ||info.orbit_description||info.description;
    }
  }
  function driverControls(env) {
    const meta=env.model==="tmd_resnet"?tmdMeta():null;
    const tmd=!!meta, manual=env.driver_mode==="manual";
    const mode=window.ModelOptions.tmdModes, input=el("driver-input");
    el("driver-title").textContent=tmd?"驱动模式":"空间环境输入";
    el("driver-trigger").setAttribute("aria-label",el("driver-title").textContent+"说明");
    for(const option of input.options) {
      option.textContent=tmd?mode[option.value==="period"?"database":"manual"]:driverLabels[option.value];
    }
    el("driver-help").textContent=!tmd?driverHelp:manual?
      "使用手工驱动文件。请按模板准备完整的太阳通量、居中 81 日均值和八组分钟驱动，时间范围须覆盖整个模拟时段。文件缺测不自动补齐。":
      "只从本地历史库读取驱动，运行前冻结输入和来源。需此前 57 小时加 8 分钟的分钟数据和目标日前后各 40 天的太阳通量。线性取样还需要后继节点。缺少资料请到数据源管理同步。";
    el("period-source-field").hidden=tmd;
    el("tmd-driver-controls").hidden=!tmd||!tmdDatabase(env);
    if(tmd && tmdDatabase(env)) {
      const sampling=el("tmd-driver-interpolation");
      sampling.innerHTML=tmdOptionMarkup(meta.driver_interpolations,meta.option_help.driver_interpolation,
        meta.default_database_interpolation,tmdSampling(env));
      sampling.value=tmdSampling(env);
    }
    const csv=el("driver-interpolation"), tmdCSV=el("tmd-csv-sampling"), tmdManual=tmd&&manual;
    el("csv-sampling-controls").hidden=env.kind!=="model"||!manual;
    el("csv-sampling-title").textContent="驱动时间取样";
    el("csv-sampling-trigger").setAttribute("aria-label",el("csv-sampling-title").textContent+"说明");
    el("csv-sampling-help").textContent="按 CSV 相邻 UTC 节点取样，修改后自动重验。完整配置已冻结的序列仍使用原取样方式。";
    for(const option of csv.options)if(option.value==="linear")option.disabled=env.model==="jb2008";
    if(env.model==="jb2008")csv.value="step";
    // Keep a deliberate CSV choice while editing the same model.
    const wasTmdManual=!tmdCSV.disabled;
    if(tmdManual!==wasTmdManual) {
      tmdCSV.hidden=tmdCSV.disabled=!tmdManual;
      csv.value=manualPanel.previous(env.model)?.interpolation || (tmdManual?meta.default_database_interpolation:"step");
      for(const option of csv.options) {
        const key=option.value==="tmd_minute_linear"?"minute_linear":option.value;
        option.textContent=tmdManual?
          window.ModelOptions.label(key,meta.option_help.driver_interpolation,meta.default_database_interpolation):
          csvLabels[option.value];
      }
    }
  }
  function modelInfo() {
    const env=O.draft.environment, id=env.model, m=(O.options?.models||[]).find(x=>x.id===id);
    driverControls(env);
    el("model").value=m?.id||"";
    el("density-input").hidden=O.draft.environment.kind!=="series";
    el("model-info").hidden=O.draft.environment.kind==="series";
    el("density-label").hidden=O.draft.environment.kind!=="constant";
    for (const option of el("period-source").options) {
      option.disabled=!!m?.supported_driver_modes && !m.supported_driver_modes.includes(option.value);
    }
    const modelTitle=id==="tmd_resnet"?m?.name:`${m?.name} ${m?.version}`;
    el("model-info").textContent=m?`${modelTitle} · ${window.ModelOptions.status(m.status)}\n${window.ModelOptions.note(m.license)}\n驱动在积分前冻结；沿轨原生验证仍待补齐\n${(m.warnings||[]).join("；")}`:
      O.draft.environment.kind==="model"?missingModelHint:"恒密度为合成假设，不代表真实热层观测或预报。";
    const options=new Map([...Object.entries(m?.orbit_model_options||{}),...(O.draft.environment.model_options||[])]);
    el("model-options").className=id==="tmd_resnet"?"":"field-grid";
    if(m && id==="tmd_resnet"){
      renderTmdOptions(m,options,env.driver_mode==="manual");
      syncTmdHelp();
      return;
    }
    const optionNames={latitude_convention:"内核纬度",geomagnetic_activity:"地磁活动"};
    el("model-options").innerHTML=Object.entries(m?.model_options||{}).filter(([key])=>key!=="time_sampling" && !(key==="current_gap" && O.draft.environment.driver_mode==="manual")).map(([key,values])=>`<label>${optionNames[key]||escapeHtml(key)}<select data-orbit-model-option="${escapeHtml(key)}">${values.map(value=>`<option value="${escapeHtml(value)}" ${(options.get(key)||"storm")===value?"selected":""} ${value==="storm_interp"&&O.draft.environment.driver_mode==="manual"?"disabled":""}>${escapeHtml(({geodetic:"大地纬度",geocentric:"地心纬度（敏感性分析）",linear:"双侧观测线性补缺",error:"遇缺测报错",daily:"daily · 日 Ap",storm:"storm · 暴时 ap 历史（磁暴推荐）",storm_interp:"storm_interp · 暴时历史线性过渡"})[value]||value)}</option>`).join("")}</select></label>`).join("");
  }
  function syncRecordPickers() {
    document.querySelectorAll("[data-orbit-run]").forEach(select=>{select.value=O.run||"";});
  }
  function referenceMode(){return el("compare-mode").value==="reference";}
  function singleReference(){return referenceMode()&&el("reference-count").value==="one";}
  function comparisonProblem(){
    const a=el("compare-a").value,b=singleReference()?a:el("compare-b").value;
    if(!a||!b||![a,b].every(id=>O.history.some(r=>r.run_id===id)))return "请选择已保存的模拟记录。";
    if(!singleReference()&&a===b)return referenceMode()?"两条模拟需选择不同记录；评估单条轨道请选择“单条模拟”。":"请选择两条不同的模拟记录。";
    if(referenceMode()){
      const file=el("reference-file").files?.[0];
      if(!file)return "请上传参考轨道 CSV。";
      if(file.size>2*1024*1024)return "参考轨道 CSV 最大 2 MiB。";
      if(!el("reference-source").value.trim())return "请填写参考来源、版本与精度说明。";
    }
    return "";
  }
  function recordInfo(id){
    const r=O.history.find(r=>r.run_id===id);
    return r?`${r.name} · ${results.model(r)} · ${results.status(r)}\n${r.epoch||"未记录起点"} → ${r.actual_end||"未记录终点"}`:"尚未选择记录。";
  }
  function syncComparison(){
    el("science").hidden=el("compare-mode").value!=="science";
    el("standard-comparison").hidden=!el("science").hidden;
    const ref=referenceMode(),single=singleReference(),pending=O.compareSubmitted;
    const busy=Boolean(pending||O.auxiliaryPending||S.job?.status==="running");
    el("reference-inputs").hidden=!ref;el("reference-count-label").hidden=!ref;
    el("compare-a-label").textContent=ref?"A · 评估轨道":"A · 待比较轨道";
    el("compare-b-label").textContent=ref?"B · 评估轨道":"B · 差值基准";
    el("compare-b-card").hidden=single;el("compare-swap").hidden=single;
    el("compare-help").textContent=ref?"上传有来源与用途的参考轨道，评估所选模拟在精确共同 UTC 上的位置残差。":"选择同一卫星在不同密度背景下的两条模拟，核对控制条件后比较轨道演化。";
    const pair=["a","b"].map(key=>O.history.find(run=>run.run_id===el(`compare-${key}`).value));
    const [left,right]=pair.every(Boolean)?results.comparisonModels(pair):["A","B"];
    el("compare-direction").textContent=ref?"评估残差为模拟 − 参考；不插值、不外推。位置残差不能直接认定为密度模型误差。":`差值为 ${left} − ${right}，RTN 基于 ${right} 的 GCRS 状态。控制条件不一致时，差异不能单独归因于密度模型。`;
    document.querySelectorAll("[data-orbit-compare-mode]").forEach(button=>button.setAttribute("aria-pressed",String(button.dataset.orbitCompareMode===el("compare-mode").value)));
    ["a","b"].forEach(key=>{el(`compare-${key}-info`).textContent=recordInfo(el(`compare-${key}`).value);el(`compare-${key}`).disabled=!O.history.length;});
    const problem=comparisonProblem();
    if(!pending&&["empty","ready"].includes(O.compareState))O.compareState=problem?"empty":"ready";
    el("compare").disabled=busy||Boolean(problem);
    const action=(pending?pending.reference:ref)?"评估":"比较";
    el("compare").textContent=pending?(pending.id?`正在${action}…`:"正在准备…"):["failed","cancelled"].includes(O.compareState)?`重试${action}`:`开始${action}`;
    el("compare-swap").disabled=!O.history.length;
    el("compare-cancel").hidden=!pending;
    el("compare-cancel").disabled=!pending?.id||Boolean(pending?.cancelling);
    el("compare-cancel").textContent=pending?.cancelling?"正在取消…":"取消比较";
    el("compare-progress").hidden=!pending;
    el("compare-status").dataset.state=O.compareState;
    el("compare-status").textContent=(pending?O.compareMessage:problem||O.compareMessage)||"配置就绪，可开始计算。";
    if(!pending&&busy)el("compare-status").textContent+=" 当前有其他任务运行，请等待任务结束。";
    el("comparison-stale").hidden=!O.comparison||O.comparisonValid;
    el("comparison-stale").textContent=pending?"以下为上次结果，本次计算尚未完成。":"比较条件已修改或计算未完成，以下为上次结果，待重新计算。";
    el("comparison-download").disabled=!O.comparisonValid;
    el("no-drag-source-info").textContent=recordInfo(el("no-drag-source").value);
    el("no-drag-source").disabled=!O.history.length;
    el("no-drag").disabled=busy||!el("no-drag-source").value;
    el("no-drag-use").hidden=!O.auxiliaryResult||!O.history.some(r=>r.run_id===O.auxiliaryResult.run_id);
    el("no-drag-use-b").hidden=single;
  }
  function clearComparison(message="比较条件已修改，请重新计算。",discard=false){
    O.compareView?.pause?.();
    O.compareRevision++;O.comparisonValid=false;
    O.compareState=O.comparison?"stale":"empty";
    O.compareMessage=O.comparison?message:"";
    if(discard){
      O.compareView?.dispose?.();O.comparison=null;O.compareView=null;O.compareState="empty";O.compareMessage=message;
      el("comparison").innerHTML='<p class="hint">完成比较后，在这里查看主要指标和曲线。</p>';
    }
    if(O.compareSubmitted)O.compareMessage="比较输入已改变，当前任务结果不会用于新配置；可取消后重新计算。";
    syncComparison();
  }
  function drawComparison(preserve=false){
    const view=preserve?O.compareView?.snapshot():undefined;
    O.compareView?.dispose?.();
    const token=encodeURIComponent(O.comparison.track_window_id||"expired");
    O.compareView=window.OrbitComparison.render(el("comparison"),O.comparison,{
      single:O.compareSingle,view,active:O.active&&O.view==="compare",ensureRuntime:()=>ensureGlobeRuntime(),
      loadRecent:index=>api(`/api/orbit/compare-window?window_id=${token}&index=${index}`),
      loadPage:offset=>api(`/api/orbit/track-points?window_id=${token}&offset=${offset}`),
    });
  }
  function comparisonProgress(job){
    const pending=O.compareSubmitted;
    if(pending&&pending.id===job.id&&pending.generation===O.generation&&job.status==="running"){
      const progress=el("compare-progress");
      if(job.total>0){progress.max=job.total;progress.value=job.completed;}else progress.removeAttribute("value");
      if(pending.revision===O.compareRevision)O.compareMessage=job.message||"正在按完整保存样本计算…";
    }
    syncComparison();
  }
  async function startComparison(){
    if(O.compareSubmitted||O.auxiliaryPending||S.job?.status==="running")return;
    const problem=comparisonProblem();
    if(problem){O.compareMessage=problem;syncComparison();return;}
    const single=singleReference(),ref=referenceMode();
    const pending={revision:O.compareRevision,generation:O.generation,single,reference:ref,id:null,a:el("compare-a").value,b:single?el("compare-a").value:el("compare-b").value};
    O.compareView?.pause?.();
    O.compareSubmitted=pending;O.comparisonValid=false;O.compareState="submitting";O.compareMessage="正在准备比较输入…";
    el("compare-progress").removeAttribute("value");syncComparison();
    try{
      const payload={a:pending.a,b:pending.b,mode:"evolution"};
      if(ref){
        const file=el("reference-file").files[0],source=el("reference-source").value.trim(),kind=el("reference-kind").value;
        const bytes=new Uint8Array(await file.arrayBuffer());let raw="";
        for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
        payload.reference={kind,source,content_base64:btoa(raw)};
      }
      if(pending.generation!==O.generation||pending!==O.compareSubmitted)return;
      if(pending.revision!==O.compareRevision){O.compareSubmitted=null;O.compareMessage="读取文件时输入已改变，请重新计算。";syncComparison();return;}
      // Register the task before tracking it so local progress/cancellation target the exact job.
      const job=await api("/api/orbit/compare",payload);
      if(pending!==O.compareSubmitted||pending.generation!==O.generation)return;
      pending.id=job.id;O.compareState="running";O.compareMessage=pending.revision===O.compareRevision?"正在按完整保存样本计算…":"比较输入已改变，当前任务结果不会用于新配置。";trackJob(job);syncComparison();
    }catch(error){
      if(pending!==O.compareSubmitted||pending.generation!==O.generation)return;
      O.compareSubmitted=null;O.compareState="failed";O.compareMessage=error.message;syncComparison();
    }
  }
  async function afterComparison(job){
    const pending=O.compareSubmitted;
    if(!pending||pending.id!==job.id||pending.generation!==O.generation)return;
    O.compareSubmitted=null;
    if(pending.revision!==O.compareRevision){O.compareState=O.comparison?"stale":"empty";O.compareMessage="输入已改变，本次结果未采用，请重新计算。";syncComparison();return;}
    if(job.status==="completed"){
      O.comparison=job.result;O.compareSingle=pending.single;O.comparisonValid=true;O.compareState="success";
      O.compareMessage=`${job.result.reference?"评估":"比较"}完成 · ${job.result.shared_samples} 个精确共同 UTC 样本。`;
      drawComparison();
    }else{
      O.compareState=job.status==="cancelled"?"cancelled":"failed";
      O.compareMessage=job.status==="cancelled"?"比较已取消，可重新运行。":job.error||"比较失败，请检查输入后重试。";
    }
    syncComparison();
  }
  async function startNoDrag(){
    if(O.auxiliaryPending||O.compareSubmitted||S.job?.status==="running")return;
    const source=el("no-drag-source").value;
    if(!O.history.some(r=>r.run_id===source))return;
    const pending={source,generation:O.generation,id:null};O.auxiliaryPending=pending;O.auxiliaryResult=null;
    el("no-drag-status").textContent=`正在基于 ${recordInfo(source).split("\n")[0]} 生成无阻力轨道…`;syncComparison();
    try{
      const d=await api(`/api/orbit/request?run_id=${encodeURIComponent(source)}`);
      if(pending.generation!==O.generation||pending!==O.auxiliaryPending)return;
      d.parent_run_id=source;d.name+=" · 无阻力参考";d.forces.drag=false;
      const job=await api("/api/orbit/run",d);
      O.auxiliaryJobIds.add(job.id);
      if(pending.generation!==O.generation||pending!==O.auxiliaryPending)return;
      pending.id=job.id;trackJob(job);syncComparison();
    }catch(error){
      if(pending!==O.auxiliaryPending||pending.generation!==O.generation)return;
      O.auxiliaryPending=null;el("no-drag-status").textContent=error.message;syncComparison();
    }
  }
  async function afterNoDrag(job){
    const pending=O.auxiliaryPending;
    if(!pending||pending.id!==job.id||pending.generation!==O.generation)return O.auxiliaryJobIds.has(job.id);
    if(job.result?.run_id){
      try{
        await history();
        if(pending!==O.auxiliaryPending||pending.generation!==O.generation)return true;
        O.auxiliaryResult={run_id:job.result.run_id,source:pending.source};
        el("no-drag-result-name").textContent=O.history.find(r=>r.run_id===job.result.run_id)?.name||job.result.run_id;
        el("no-drag-status").textContent=job.status==="completed"?"无阻力轨道已保存，选择下方按钮将其用于比较。":"任务已停止并保留部分结果；用于比较前请核对实际时段与状态。";
      }catch(error){
        if(pending!==O.auxiliaryPending||pending.generation!==O.generation)return true;
        el("no-drag-status").textContent=`结果已保存，但刷新记录失败：${error.message}；请刷新记录后选择。`;
      }
    }else el("no-drag-status").textContent=job.error||"无阻力轨道生成已取消。";
    O.auxiliaryPending=null;
    syncComparison();return true;
  }
  async function history() {
    const generation=O.generation, sequence=++O.historySequence;
    const runs=[];
    let data;
    do {
      data=await api(`/api/orbit/history?limit=500&offset=${runs.length}`);
      if(generation!==O.generation||sequence!==O.historySequence)return;
      runs.push(...data.runs);
    } while(data.runs.length===500);
    const previousPair=[el("compare-a").value,el("compare-b").value];
    O.history=runs;
    if(O.options)O.options.next_name=data.next_name;
    if(O.draft.name===O.autoName&&el("name").value===O.autoName){O.draft.name=data.next_name;O.autoName=data.next_name;el("name").value=data.next_name;if(!O.configDirty)syncJSON();}
    const markup=O.history.map(r=>`<option value="${escapeHtml(r.run_id)}">${escapeHtml(results.recordLabel(r))}</option>`).join("");
    // Keep the three plot selectors short, but disambiguate runs sharing a name and day.
    const labels = O.history.map(r => results.recordLabel(r, true));
    const seen = new Set(), repeated = new Set();
    for (const label of labels) {
      if (seen.has(label)) repeated.add(label);
      seen.add(label);
    }
    const pickerOptions = O.history.map((r, index) => {
      const label = repeated.has(labels[index]) ? `${results.recordLabel(r)} · ${r.run_id.slice(0,8)}` : labels[index];
      return `<option value="${escapeHtml(r.run_id)}">${escapeHtml(label)}</option>`;
    }).join("");
    const comparisonOptions=O.history.map(r=>`<option value="${escapeHtml(r.run_id)}">${escapeHtml(`${r.name} · ${results.model(r)} · ${r.run_id.slice(0,8)}`)}</option>`).join("");
    ["history","compare-a","compare-b","no-drag-source"].forEach(id=>{
      const select=el(id), previous=select.value;
      select.innerHTML=id==="history"?markup:comparisonOptions;
      if([...select.options].some(x=>x.value===previous))select.value=previous;
      else if(id==="compare-b"&&O.history.length>1)select.value=O.history[1].run_id;
    });
    document.querySelectorAll("[data-orbit-run]").forEach(select=>{
      select.innerHTML='<option value="">选择已保存的模拟结果</option>'+pickerOptions;
      select.disabled=!O.history.length;
    });
    syncRecordPickers();savedName();
    const removed=O.comparison?.runs?.some(r=>!runs.some(item=>item.run_id===r.run_id));
    if(removed)clearComparison("比较记录已移入回收站，请选择其他记录。",true);
    else if(previousPair.some((id,i)=>id&&(!i||!singleReference())&&id!==el(i?"compare-b":"compare-a").value))clearComparison();
    syncComparison();
    if(O.comparison?.runs) {
      let renamed=false;
      for(const run of O.comparison.runs) {
        const current=O.history.find(item=>item.run_id===run.run_id);
        if(current&&current.name!==run.name){run.name=current.name;renamed=true;}
      }
      if(renamed)drawComparison(true);
    }
  }
  function savedName(){el("delete").disabled=!el("history").value;el("saved-name").value=O.history.find(r=>r.run_id===el("history").value)?.name||"";el("rename").disabled=!el("history").value;}
  async function open(runId) {
    if(!runId) throw new Error("请先选择历史运行");
    const generation=O.generation, sequence=++O.sequence;
    const current=()=>generation===O.generation&&sequence===O.sequence;
    const url=`/api/orbit/trajectory?run_id=${encodeURIComponent(runId)}&budget=auto`;
    const data=await api(url);
    if(!current())return;
    while(data.next_offset!=null){
      const page=await api(`${url}&offset=${data.next_offset}`);
      if(!current())return;
      for(const [key,values] of Object.entries(page.columns))data.columns[key].push(...values);
      data.next_offset=page.next_offset;
    }
    setTrajectory(runId, data);
    if([...el("quantities").querySelectorAll("input:checked")].some(i=>window.OrbitPlots.quantities.find(q=>q.key===i.value)?.average))await loadAverages();
  }
  function setTrajectory(runId, data) {
    clearTrajectoryDisplay("");
    O.run = runId;
    O.data = data;
    el("group-reference").hidden=!window.OrbitPlots.residuals.some(q=>data.columns[q.key]);
    for(const q of window.OrbitPlots.residuals){
      for(const input of document.querySelectorAll('#orbit-quantities input[value="'+q.key+'"]')){
        input.closest("label").hidden=!data.columns[q.key];
      }
    }
    O.playback=window.OrbitPlots.createPlayback({
      times:data.columns.elapsed_s,cursor:el("cursor"),button:el("play"),speed:el("speed"),
      wait:el("play-wait"),render:sample,prepareFrame,
    });
    el("range").value = el("ground-range").value = "recent";
    const run=encodeURIComponent(runId);
    O.trackWindows=window.OrbitPlots.createTrackWindows({
      columns:data.columns,total:runId?data.total:data.columns.elapsed_s.length,
      loadRecent:i=>api(`/api/orbit/track-window?run_id=${run}&at_s=${data.columns.elapsed_s[i]}`),
      loadPage:offset=>api(`/api/orbit/track-points?run_id=${run}&offset=${offset}`),
    },()=>{if(O.data===data&&O.active)sample();});
    data.manifest.diagnostics ??= {};
    el("cursor").max = Math.max(0, data.columns.elapsed_s.length - 1);
    if (runId) {
      el("history").value = runId;
      savedName();
      const orbits = data.manifest.diagnostics.orbit_statistics || [];
      el("revolution").innerHTML = '<option value="0">起点</option>' + orbits.map((r,i) =>
        `<option value="${r.end_s}">${i+1}${r.complete ? "" : " · 不完整圈"}</option>`).join("");
      el("context-status").textContent = "尚未读取本地环境观测；勾选环境分析量后读取，或点击刷新。";
      results.showRun(data);
    } else {
      el("context-status").textContent = "二体预览不读取环境观测。";
      results.showPreview(data);
    }
    syncRecordPickers();
    render();
  }
  function bindViewTabs() {
    const tabs = [...document.querySelectorAll("[data-orbit-view]")];
    function selectView(view) {
      const changed = O.view !== view;
      O.view = view;
      for (const tab of tabs) {
        const active = tab.dataset.orbitView === view;
        tab.tabIndex = active ? 0 : -1;
        tab.setAttribute("aria-selected", String(active));
        el(`view-${tab.dataset.orbitView}`).hidden = !active;
      }
      if (changed && view !== "3d") disposeGlobe();
      if (view === "compare") O.playback?.pause();
      render();
    }
    tabs.forEach((tab, index) => {
      const view = tab.dataset.orbitView;
      const panel = el(`view-${view}`);
      tab.id = `orbit-tab-${view}`;
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", panel.id);
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", tab.id);
      panel.tabIndex = 0;
      tab.onclick = () => selectView(view);
      tab.addEventListener("keydown", (event) => {
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        let next;
        switch (event.key) {
          case "ArrowLeft": next = (index + tabs.length - 1) % tabs.length; break;
          case "ArrowRight": next = (index + 1) % tabs.length; break;
          case "Home": next = 0; break;
          case "End": next = tabs.length - 1; break;
          default: return;
        }
        event.preventDefault();
        selectView(tabs[next].dataset.orbitView);
        tabs[next].focus();
      });
    });
    selectView(O.view);
  }
  function syncViewChrome() {
    const compare = O.view === "compare";
    el("copy").hidden = compare;
    el("export").hidden = compare;
    el("export").disabled = !O.run;
    el("empty").hidden = Boolean(O.data) || compare || O.view === "data";
    el("player").hidden = compare || !O.data;
    el("play").disabled = !O.data || O.data.columns.elapsed_s.length < 2;
    el("track-window-status").hidden = compare || !O.data;
    el("sample-details").hidden = compare || !O.data;
    el("run-info").hidden = compare;
    el("run-details").hidden = compare || !O.run;
    el("diagnostics-details").hidden = compare || !O.run || !Object.keys(O.data.manifest.diagnostics).length;
    el("error").hidden = compare;
  }
  function disposePlots() {
    O.groundView?.controller.dispose();
    O.groundView=null;
    O.analysisView?.controller.dispose();
    O.analysisView=null;
  }
  function clearTrajectoryDisplay(message) {
    dispose();
    disposePlots();
    O.trackWindows?.dispose();
    O.trackWindows=null;
    O.playback=null;
    O.run = null;
    syncRecordPickers();
    O.data = null;
    O.context = null;
    O.contextPending = false;
    el("group-reference").hidden=true;
    O.averages = null;
    O.averagesPending = null;
    O.averagesQueued = null;
    results.reset();
    for (const id of ["ground", "charts", "table", "analysis-time",
      "averages-status", "context-status", "track-window-status"]) {
      el(id).replaceChildren();
    }
    el("cursor").max = 0;
    el("cursor").value = 0;
    el("revolution").innerHTML = '<option value="0">起点</option>';
    el("run-info").textContent = message;
    syncViewChrome();
  }
  function render() {
    syncViewChrome();
    O.compareView?.setActive?.(O.active&&O.view==="compare");
    if(!O.data) return;
    if(O.view==="3d"&&O.active) globe().catch(showError);
    sample();
  }
  function sample() {
    if(!O.data)return;
    const index=Number(el("cursor").value);
    results.showSample(O.data.columns,index);
    if(O.globe)updateGlobe();
    else if(O.view==="ground")ground();
    else {
      el("track-window-status").textContent="";
      if(O.view==="analysis")chart();
    }
  }
  function trackWindow(range,index) {
    const {raw,status}=O.trackWindows.read(range,index);
    el("track-window-status").textContent=status;
    return raw;
  }
  function ground() {
    const c=O.data.columns,index=Number(el("cursor").value),range=el("ground-range").value;
    if(O.groundView?.columns!==c) {
      O.groundView?.controller.dispose();
      const maxGap=(O.data.manifest.diagnostics.initial_period_s||Infinity)/30;
      O.groundView={columns:c,controller:window.OrbitPlots.createGround(el("ground"),c,()=>showError(new Error("地面轨迹底图未能加载，已保留经纬网与轨迹。")),maxGap)};
    }
    O.groundView.controller.update(index,range,trackWindow(range,index));
  }
  function chart() {
    const c=O.data.columns, selected=Array.from(el("quantities").querySelectorAll("input:checked"),input=>input.value), key=selected.join(",");
    const previous=O.analysisView;
    if(previous?.columns!==c||previous.key!==key||previous.context!==O.context||previous.averages!==O.averages) {
      const saved=previous?.columns===c?previous.controller.snapshot():undefined;
      previous?.controller.dispose();
      const controller=window.OrbitPlots.createCharts(el("charts"),c,selected,O.playback.seek,O.context,O.averages,saved);
      O.analysisView={columns:c,key,context:O.context,averages:O.averages,controller};
      el("analysis-time").textContent=`共同 UTC 时间轴：${c.time_utc[0]} → ${c.time_utc.at(-1)}。各分析量使用独立纵轴。单击曲线联动游标并解锁，可独立缩放、拖动，双击复位。`;
    }
    O.analysisView.controller.update(Number(el("cursor").value));
  }
  async function loadAverages(force=false, save=false) {
    if(!O.run){el("averages-status").textContent="逐圈和逐日平均需要已保存的轨道结果。";return;}
    if(O.averagesPending||(!force&&O.averages))return;
    if(S.job?.status==="running"){
      O.averagesQueued={run:O.run,generation:O.generation,force,save};
      el("averages-status").textContent="当前任务结束后将自动读取逐圈和逐日平均。";return;
    }
    const pending={run:O.run,generation:O.generation,id:null};
    O.averagesPending=pending;O.averagesQueued=null;
    el("averages-status").textContent=force?"正在从完整保存样本重新计算逐圈和逐日平均…":"正在读取逐圈和逐日平均；无有效缓存时从完整保存样本重算…";
    try{
      const job=await submit("averages",{run_id:pending.run,download:save,recompute:force});pending.id=job.id;
    }catch(error){
      if(O.averagesPending===pending){O.averagesPending=null;el("averages-status").textContent="逐圈和逐日平均读取失败，可点击重试。";}
      throw error;
    }
  }
  function afterAverages(job) {
    const pending=O.averagesPending;
    if(!pending||pending.generation!==O.generation||pending.run!==O.run||pending.id!==job.id)return;
    O.averagesPending=null;
    if(job.status!=="completed"){el("averages-status").textContent=job.error||"逐圈和逐日平均计算已取消，可重试。";return;}
    if(job.result.run_id!==O.run)return;
    O.averages=job.result;
    const {complete_count,daily,warnings}=job.result;
    el("averages-status").textContent=[
      `完整圈 ${complete_count} 个 · 完整 UTC 日 ${daily?.complete_count??0} 个。损失按相邻均值计算，下降为正。`,
      ...warnings,...(daily?.warnings||[]),
    ].join("\n");
    if(job.result.download)download("orbit-averages.json",JSON.stringify(job.result,null,2));
    if(O.view==="analysis")chart();
  }
  async function loadContext(force=false) {
    if(O.contextPending||(!force&&O.context))return;
    if(O.averagesPending){el("context-status").textContent="请等待逐圈和逐日平均任务结束后点击读取环境观测。";return;}
    if(!O.run){el("context-status").textContent="环境对照需要已保存的模拟结果；二体预览不读取观测。";return;}
    O.contextPending=true;el("context-status").textContent="正在读取结果时段内的本地观测，不联网下载…";
    try{await submit("context",{run_id:O.run});}catch(error){O.contextPending=false;el("context-status").textContent="读取失败，可点击刷新重试。";throw error;}
  }
  function afterContext(job) {
    O.contextPending=false;
    if(job.status!=="completed") {
      el("context-status").textContent=job.error||"环境观测读取已取消，可点击刷新重试。";
      return;
    }
    const result=job.result;
    if(result.run_id!==O.run)return;
    if(result.download) {
      download("orbit-environment-observations.json",JSON.stringify(result,null,2));
      return;
    }
    O.context=result;
    el("context-status").textContent=[
      result.purpose,`读取时间：${result.queried_at_utc}`,result.sampling,
      ...result.series.map(s=>`${s.parameter} · ${s.source}/${s.product_id} · ${s.cadence_seconds} s · ${s.valid_count}/${s.original_count} 个有效点`),
      result.missing.length?`本地缺少：${result.missing.join("、")}；可在数据源管理中同步对应时段后刷新。`:"",
    ].filter(Boolean).join("\n");
    if(O.view==="analysis")chart();
  }
  async function globe() {
    if(O.globe) { updateGlobe(); return; }
    const generation=O.generation;
    const [,coastlines]=await Promise.all([ensureGlobeRuntime(),window.OrbitEarth.loadCoastlines().catch(()=>{showError(new Error("海岸线未能加载，暂时仅显示经纬网；请刷新重试。"));return null;})]);
    if(generation!==O.generation||!O.data||!O.active||O.view!=="3d") return;if(O.globe){updateGlobe();return;}
    const T=window.Globe3D.three, stage=el("globe"), renderer=new T.WebGLRenderer({antialias:true});
    renderer.domElement.addEventListener("thermodensity-capture",()=>renderer.render(scene,camera));
    stage.replaceChildren(renderer.domElement); renderer.setPixelRatio(Math.min(devicePixelRatio,2));
    const scene=new T.Scene(), camera=new T.PerspectiveCamera(40,1,.01,100); camera.up.set(0,0,1);
    const earth=new T.Group(); scene.add(earth);
    const surface=window.OrbitEarth.createSurface(T,{anisotropy:renderer.capabilities.getMaxAnisotropy(),onError:()=>showError(new Error("自然色底图未能加载，已保留海岸线与经纬网。"))});earth.add(surface.mesh);
    const geography=window.OrbitEarth.create(T,earth,stage,coastlines);
    const marker=new T.Mesh(new T.SphereGeometry(.018,12,8),new T.MeshBasicMaterial({color:0xffa04b}));scene.add(marker);
    const line=new T.LineSegments(new T.BufferGeometry(),new T.LineBasicMaterial({color:0x5ee3dd}));scene.add(line);
    const samples=new T.Points(new T.BufferGeometry(),new T.PointsMaterial({color:0x5ee3dd,size:2,sizeAttenuation:false}));scene.add(samples);
    const link=new T.Line(new T.BufferGeometry(),new T.LineBasicMaterial({color:0xffa04b}));scene.add(link);
    const trail=new T.LineSegments(new T.BufferGeometry(),new T.LineBasicMaterial({color:0xffa04b}));
    trail.renderOrder=1;
    scene.add(trail);
    const g={renderer,scene,camera,earth,surface,geography,marker,line,samples,trail,link,frame:0,dirty:true}; O.globe=g;
    const view={yaw:.8,pitch:.5,zoom:1,panX:0,panY:0};
    g.gestures=window.Globe3D.navigation(renderer,camera,stage,view,{minDistance:3.8,invalidate(){g.dirty=true;}});
    function tick(){
      if(O.globe!==g)return;
      if(g.dirty||g.map!==surface.mesh.material.map){
        g.dirty=false;g.map=surface.mesh.material.map;
        renderer.render(scene,camera);geography.updateLabels(camera);
      }
      g.frame=requestAnimationFrame(tick);
    }
    updateGlobe();g.gestures.focus(g.marker.position.toArray());tick();
  }
  function updateGlobe() {
    const g=O.globe,c=O.data.columns,T=window.Globe3D.three,index=Number(el("cursor").value),inertial=el("frame").value==="GCRS";
    g.dirty=true;
    const positionKey=inertial?"position_gcrs_m":"position_itrs_m", range=el("range").value;
    const raw=trackWindow(range,index), track=raw?.columns, source=track?.[positionKey]||[];
    const maxGap=(O.data.manifest.diagnostics.initial_period_s||Infinity)/30;
    function setVertices(object,values) {
      object.geometry.dispose();
      object.geometry=new T.BufferGeometry();
      object.geometry.setAttribute("position",new T.Float32BufferAttribute(values,3));
    }
    const key=`${inertial}:${range}:${raw?.start_index}:${raw?.stop_index}`;
    if(g.pathKey!==key){
      const data=window.OrbitComparison3D.segments(source,track?.elapsed_s,maxGap);
      setVertices(g.line,data.vertices);
      setVertices(g.samples,data.points);
      g.pathKey=key;
    }
    const [start,stop]=window.OrbitPlots.trailWindow(track,c.elapsed_s[index]);
    setVertices(g.trail,window.OrbitComparison3D.segments(source,track?.elapsed_s,maxGap,start,stop).vertices);
    g.marker.position.set(...c[positionKey][index].map(v=>v/6378137));
    const p=g.marker.position;g.link.geometry.dispose();g.link.geometry=new T.BufferGeometry().setFromPoints([p,p.clone().normalize()]);
    if(inertial) {const matrix=new T.Matrix4().makeBasis(new T.Vector3(...c.earth_x_gcrs[index]),new T.Vector3(...c.earth_y_gcrs[index]),new T.Vector3(...c.earth_z_gcrs[index]));g.earth.quaternion.setFromRotationMatrix(matrix);} else g.earth.quaternion.identity();
  }
  function disposeGlobe() {const g=O.globe;if(!g)return;g.gestures.dispose();cancelAnimationFrame(g.frame);g.surface.dispose();g.geography.dispose();g.scene.traverse(obj=>{obj.geometry?.dispose();if(obj.material)obj.material.dispose();});g.renderer.dispose();g.renderer.forceContextLoss();O.globe=null;el("globe").replaceChildren();}
  function dispose() {O.playback?.pause();disposeGlobe();}
  function prepareFrame(index) {
    const recent=(O.view==="3d" && el("range").value==="recent") ||
      (O.view==="ground" && el("ground-range").value==="recent");
    return !recent || O.trackWindows.prepareRecent(index);
  }
  function download(name,content,type="application/json"){const url=URL.createObjectURL(new Blob([content],{type})),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  async function duration(){if(el("duration-unit").value!=="end"){const result=await api("/api/orbit/duration",{epoch:el("epoch").value,value:Number(el("duration").value),unit:el("duration-unit").value});el("end").value=result.end;}}
  async function withFiles(request) {
    const env=request.environment;
    if(env.kind!=="model"||env.driver_mode!=="manual"||env.drivers?.length)return request;
    updateManualPanel();
    const manual_files=await manualPanel.ready();
    return {...request,manual_files};
  }
  async function submit(path,payload){
    if(["validate","run","preview"].includes(path))payload=await withFiles(payload);
    if(path==="science")payload={...payload,request:await withFiles(payload.request)};
    const job=await api(`/api/orbit/${path}`,payload);trackJob(job);return job;
  }
  async function bind() {
    science=window.OrbitScience?.({el,O,read,fill,history,submit,download,attempt,open,duration,syncJSON,dirty,syncComparison});
    el("form").addEventListener("submit",attempt(async e=>{e.preventDefault();if(science?.auto())return science.startFit();await duration();await history();const d=read();syncJSON();await submit("run",d);}));
    el("form").addEventListener("change",event=>{
      dirty();
      const modelChanged=event.target===el("tmd-driver-interpolation")||
        event.target===el("driver-interpolation")||event.target.dataset.orbitModelOption;
      if(modelChanged)syncTmdHelp();
      if(!O.configDirty){
        try{
          read();syncJSON();
          if(modelChanged)scenarioInfo();else updateManualPanel();
        }catch(_){}
      }
    });
    el("name").addEventListener("input",dirty);
    el("config").addEventListener("input",()=>{O.configDirty=true;dirty();});
    el("scenario").addEventListener("change",scenarioInfo);
    el("use-historical").onclick=attempt(()=>{
      const d=read(), env=d.environment;
      if(env.kind!=="model"||env.driver_mode==="manual"||env.scenario!=="forecast")return;
      env.scenario=el("scenario").value="historical";
      env.issued_at=null;
      el("issued").value="";
      env.valid_start=el("valid-start").value=d.initial_state.epoch;
      env.valid_end=el("valid-end").value=d.end;
      scenarioInfo();syncJSON();dirty();
    });
    el("context-load").onclick=attempt(()=>loadContext(true));
    el("averages-load").onclick=attempt(()=>loadAverages(true));
    el("template").addEventListener("change",attempt(async()=>{const d=read(),r=await api("/api/orbit/initial-preset",{template:el("template").value,epoch:d.initial_state.epoch});O.draft.initial_state=r.initial_state;el("height-sso").checked=el("template").value==="sso";fill();heightDisplay(r.summary);}));
    el("apply-height").onclick=attempt(async()=>{const height=el("mean-height").value;if(!height.trim())throw new Error("请输入平均参考高度");const r=await api("/api/orbit/mean-height",{request:read(),height_km:Number(height),sun_synchronous:el("height-sso").checked});O.draft.initial_state=r.initial_state;if(O.draft.name===O.autoName){O.draft.name=O.draft.name.replace(/[0-9.]+ km/,`${Number(height)} km`);O.autoName=O.draft.name;}fill();heightDisplay(r.summary);});
    el("initial-fields").addEventListener("change",attempt(()=>{read();heightDisplay();}));
    el("mode").addEventListener("change",attempt(async()=>{const target=el("mode").value;const response=await api("/api/orbit/convert",read());O.draft.initial_state=response.representations[target];fill();}));
    el("parameterization").addEventListener("change",()=>{const mode=el("parameterization").value;O.draft.spacecraft=mode==="mass_area_cd"?template().spacecraft:mode==="area_mass_ratio_cd"?{parameterization:mode,area_mass_ratio_m2_kg:constant("area_mass_ratio_m2_kg",.02),cd:constant("cd",2.2)}:{parameterization:mode,ballistic_coefficient_kg_m2:constant("ballistic_coefficient_kg_m2",500/22)};fields();syncJSON();dirty();});
    function selectEnvironment() {
      read();
      if(el("density-mode").value==="series") {
        O.draft.environment=science.series()||{kind:"series",scenario:"historical",source:"请导入密度序列",valid_start:O.draft.initial_state.epoch,valid_end:O.draft.end};
      } else if(el("density-mode").value==="constant") {
        O.draft.environment={...template().environment,valid_start:O.draft.initial_state.epoch,valid_end:O.draft.end};
      } else {
        const models = O.options?.models || [];
        const id = el("model").value || models[0]?.id;
        const model = models.find(m => m.id === id);
        if (!model) {
          el("density-mode").value = O.draft.environment.kind;
          throw new Error("当前没有可用的沿轨密度模型");
        }
        const period=el("period-source").value;
        const mode=el("driver-input").value==="manual"?"manual":
          model.supported_driver_modes && !model.supported_driver_modes.includes(period)?"database":period;
        const lower=model.altitude_range_km?.[0];
        if(id==="tmd_resnet" && O.draft.stop_altitude_km<lower) O.draft.stop_altitude_km=lower;
        O.draft.environment={kind:"model",model:id,driver_mode:mode,scenario:mode==="manual"?"hypothetical":"historical",source:mode==="manual"?"用户上传的模型时标输入":"对应时段的模型驱动与来源",valid_start:O.draft.initial_state.epoch,valid_end:O.draft.end,drivers:[],model_options:id==="nrlmsis21"?[["geomagnetic_activity","storm"]]:Object.entries(model?.orbit_model_options||{})};
        if(mode==="manual"){
          const previous=manualPanel.previous(id);
          if(previous?.options&&Object.keys(previous.options).length)O.draft.environment.model_options=Object.entries(previous.options);
          if(previous?.interpolation)el("driver-interpolation").value=previous.interpolation;
        }
        if(tmdDatabase(O.draft.environment))O.draft.environment.tmd_driver_interpolation=tmdSampling(O.draft.environment);
      }
      fill();
    }
    ["density-mode","model","driver-input","period-source"].forEach(id=>el(id).addEventListener("change",attempt(selectEnvironment)));
    el("convert").onclick=attempt(async()=>{const converted=await api("/api/orbit/convert",read());el("mean-height").value=converted.mean_reference_height_km.toFixed(6);el("initial-info").textContent=JSON.stringify({mean_reference_height_km:converted.mean_reference_height_km,period_s:converted.period_s,elements:converted.elements,geodetic:converted.geodetic},null,2);});
    el("preview").onclick=attempt(async()=>{await duration();return submit("preview",read());});
    el("revolution").onchange=()=>{
      O.playback?.seek(window.OrbitPlots.nearestIndex(O.data.columns.elapsed_s,Number(el("revolution").value)));
    };
    el("validate").onclick=attempt(async()=>{await duration();const d=read();syncJSON();O.checked=JSON.stringify(d);await submit("validate",d);});
    el("apply-json").onclick=attempt(async()=>{const d=await api("/api/orbit/normalize",JSON.parse(el("config").value));manualPanel.reset();O.draft=d;O.configDirty=false;fill();});
    el("json-file").onchange=attempt(async e=>{const f=e.target.files[0];if(!f)return;if(f.size>2*1024*1024)throw new Error("配置文件最大 2 MiB");el("config").value=await f.text();O.configDirty=true;dirty();});
    el("save-json").onclick=attempt(async()=>{
      await duration();
      const d=await withFiles(read());
      const saved=d.manual_files?await window.ManualDrivers.expand(d):d;
      download("orbit-request.json",JSON.stringify(saved,null,2));
    });
    el("csv").onchange=attempt(async e=>{const f=e.target.files[0];if(!f)return;if(f.size>2*1024*1024)throw new Error("CSV 最大 2 MiB");const result=await api("/api/orbit/import",{content_base64:await (async()=>{const bytes=new Uint8Array(await f.arrayBuffer());let text="";for(let i=0;i<bytes.length;i+=8192)text+=String.fromCharCode(...bytes.subarray(i,i+8192));return btoa(text);})(),interpolation:el("interpolation").value});read();Object.assign(O.draft.spacecraft,result.fields);el("import-info").textContent=JSON.stringify(result.fields,null,2);fields();syncJSON();dirty();});
    el("csv-template").onclick=()=>{const d=read(),s=d.spacecraft,keys=Object.keys(units).filter(k=>s[k]);download("synthetic-spacecraft.csv",["time_utc,"+keys.join(","),...[d.initial_state.epoch,d.end].map(t=>t+","+keys.map(k=>s[k].value??s[k].samples[0][1]).join(","))].join("\n"),"text/csv");};
    el("copy").onclick=attempt(async()=>{if(O.run){O.draft=await api(`/api/orbit/request?run_id=${encodeURIComponent(O.run)}`);manualPanel.reset();}else read();delete O.draft.assessment; O.draft.name+=" · 副本";O.draft.parent_run_id=O.run;fill();});
    el("history").addEventListener("change",savedName);
    el("rename").onclick=attempt(async()=>{const id=el("history").value;if(!id)throw new Error("请先选择历史运行");await api("/api/orbit/rename",{run_id:id,name:el("saved-name").value});await history();if(O.run===id)await open(id);await window.ResultControls?.refresh();toast("模拟名称已保存");});
    document.querySelectorAll("[data-orbit-run]").forEach(select=>select.onchange=attempt(async()=>{
      if(!select.value){syncRecordPickers();return;}
      try{await open(select.value);}finally{syncRecordPickers();}
    }));
    document.querySelectorAll("[data-orbit-refresh]").forEach(button=>button.onclick=attempt(history));
    el("history-refresh").onclick=attempt(history);el("open").onclick=attempt(()=>open(el("history").value));
    el("frozen-rerun").onclick=attempt(()=>submit("rerun",{run_id:el("history").value}));
    el("export").onclick=attempt(()=>{if(!O.run)throw new Error("请先打开轨道结果");return submit("export",{run_id:O.run});});
    document.querySelectorAll("[data-orbit-compare-mode]").forEach(button=>button.onclick=()=>{
      if(el("compare-mode").value===button.dataset.orbitCompareMode)return;
      el("compare-mode").value=button.dataset.orbitCompareMode;clearComparison();
    });
    ["compare-a","compare-b","compare-mode","reference-count","reference-kind","reference-source","reference-file"].forEach(id=>el(id).addEventListener("change",()=>clearComparison()));
    el("reference-source").addEventListener("input",()=>clearComparison());
    el("reference-template").onclick=()=>download("reference-orbit-template.csv","time_utc,longitude_deg,latitude_deg,altitude_m\n","text/csv");
    el("compare-swap").onclick=()=>{const a=el("compare-a").value;el("compare-a").value=el("compare-b").value;el("compare-b").value=a;clearComparison();};
    el("compare-refresh").onclick=attempt(history);
    el("compare").onclick=startComparison;
    el("compare-cancel").onclick=async()=>{
      const pending=O.compareSubmitted;
      if(!pending?.id||pending.cancelling)return;
      pending.cancelling=true;syncComparison();
      try{await api("/api/job/cancel",{id:pending.id});}
      catch(error){if(O.compareSubmitted===pending){pending.cancelling=false;O.compareMessage=error.message;syncComparison();}}
    };
    el("comparison-download").onclick=attempt(()=>window.OrbitUI.downloadComparison());
    el("no-drag-source").addEventListener("change",syncComparison);
    el("no-drag").onclick=startNoDrag;
    ["a","b"].forEach(key=>el(`no-drag-use-${key}`).onclick=()=>{
      const result=O.auxiliaryResult;
      if(!result||!O.history.some(r=>r.run_id===result.run_id))return;
      el(`compare-${key}`).value=result.run_id;
      // Pair the generated orbit with its explicit source for a useful first comparison.
      if(!singleReference()&&O.history.some(r=>r.run_id===result.source))el(key==="a"?"compare-b":"compare-a").value=result.source;
      clearComparison();
    });
    el("page").onclick=attempt(async()=>{if(!O.run)throw new Error("请先打开轨道结果");const result=await api(`/api/orbit/sample?run_id=${O.run}&offset=${Number(el("offset").value)}&limit=100`);el("table").textContent=JSON.stringify(result.columns,null,2);});
    bindViewTabs();
    el("sample-details").ontoggle = () => {
      if (O.data && el("sample-details").open) results.showSample(O.data.columns, Number(el("cursor").value));
    };
    el("diagnostics-details").ontoggle = () => {
      if (O.run && el("diagnostics-details").open && !el("diagnostics").textContent) {
        results.showDiagnostics(O.data.manifest.diagnostics);
      }
    };
    ["frame","range"].forEach(id=>el(id).onchange=()=>{frameNote();if(O.globe)updateGlobe();});frameNote();
    el("ground-range").onchange=()=>{if(O.data)ground();};
    el("focus").onclick=()=>O.globe?.gestures.focus(O.globe.marker.position.toArray());
    const groups=[...window.OrbitPlots.groups,["reference","参考轨道残差",window.OrbitPlots.residuals]];
    el("quantities").innerHTML=groups.map(([id,title,items])=>{
      const fields=items.map(q=>`<label title="${escapeHtml(q.label)}">
        <input type="checkbox" value="${q.key}" aria-label="${escapeHtml(q.label)} (${escapeHtml(q.unit)})" ${q.checked?"checked":""}>
        <span>${escapeHtml(q.short||q.label)}</span><small>${escapeHtml(q.unit)}</small></label>`).join("");
      const count=items.filter(q=>q.checked).length;
      return `<details id="orbit-group-${id}" ${id==="point"?"open":id==="reference"?"open hidden":""}>
        <summary>${title}<span>${count?"已选 "+count:""}</span></summary><div>${fields}</div></details>`;
    }).join("");
    el("quantities").onchange=attempt(async event=>{
      const group=event.target.closest("details"), count=group.querySelectorAll("input:checked").length;
      group.querySelector("summary span").textContent=count?"已选 "+count:"";
      if(!O.data)return;
      chart();
      const q=window.OrbitPlots.quantities.find(q=>q.key===event.target.value);
      if(event.target.checked&&q?.average)await loadAverages();
      else if(event.target.checked&&q?.context)await loadContext();
    });
    el("cursor").oninput=()=>O.playback?.seek(el("cursor").value);
    el("play").onclick=()=>O.playback?.toggle();
    el("speed").onchange=()=>O.playback?.changeSpeed();
    ["duration","duration-unit","epoch"].forEach(id=>el(id).addEventListener("change",attempt(duration)));
  }
  window.OrbitUI={
    jobProgress:comparisonProgress,
    async resumeAnalysis(){
      const queued=O.averagesQueued;
      if(queued&&queued.run===O.run&&queued.generation===O.generation)await loadAverages(queued.force,queued.save);
    },
    async resultList(){await history();return O.history;},
    async resultsChanged(ids) {
      science?.removed(ids);
      await history();
      if (O.compareSubmitted && ids.some(id => id === O.compareSubmitted.a || id === O.compareSubmitted.b)) {
        clearComparison("比较记录已移入回收站，请选择其他记录。", true);
      }
      if (ids.includes(O.run)) {
        O.sequence++;
        clearTrajectoryDisplay("结果已移入回收站，可打开其他历史结果。");
      }
    },
    downloadData(quantity){if(window.OrbitPlots.quantities.find(q=>q.key===quantity)?.average){if(O.averages)return download("orbit-averages.json",JSON.stringify(O.averages,null,2));return loadAverages(true,true);}if(window.OrbitPlots.quantities.find(q=>q.key===quantity)?.context){if(!O.run)throw new Error("请先打开已保存的轨道结果");return submit("context",{run_id:O.run,download:true});}if(O.run)return submit("export",{run_id:O.run});if(!O.data)throw new Error("没有轨道结果");download("synthetic-orbit-preview.json",JSON.stringify({kind:"synthetic_two_body_preview",...O.data},null,2));},
    downloadComparison(){if(!O.comparison||!O.comparisonValid)throw new Error("比较结果已失效，请先重新计算");download("orbit-comparison.json",JSON.stringify({...O.comparison,assessment_scope:O.comparison.reference?(O.compareSingle?"single":"two"):"evolution"},null,2));},
    workspace(data) {
      if (O.root === data.data_root && O.workspaceId===data.workspace_id) return;
      O.workspaceId=data.workspace_id;manualPanel.reset(true);
      O.compareView?.dispose?.();
      clearTrajectoryDisplay(O.root === null ? "" : "工作区已切换，尚未选择轨道结果。");
      el("template").value = "circular";
      O.draft = template(data.defaults);
      O.autoName = O.draft.name;
      O.root = data.data_root;
      O.generation++;
      science?.reset();
      O.compareSubmitted = null;
      O.compareRevision++;
      O.comparisonValid = false;
      O.compareState = "empty";
      O.compareMessage = "";
      O.compareView = null;
      O.auxiliaryPending = null;
      O.auxiliaryResult = null;
      el("no-drag-status").textContent = "";
      el("reference-file").value = "";
      el("reference-source").value = "";
      O.comparison = null;
      O.history = [];
      for (const id of ["history", "compare-a", "compare-b", "no-drag-source", "comparison"]) {
        el(id).replaceChildren();
      }
      for (const select of document.querySelectorAll("[data-orbit-run]")) {
        select.replaceChildren();
        select.disabled = true;
      }
      el("height-sso").checked = false;
      O.options = null;
      syncComparison();
    },
    modelsChanged() {
      modelRevision++;
      if (O.active) this.show("orbit");
    },
    async show(page) {
      O.active = page === "orbit";
      if (!O.active) {
        O.compareView?.setActive?.(false);
        dispose();
        return;
      }
      try {
        if (!O.options || O.loadedModelRevision !== modelRevision) {
          const generation = O.generation, revision = modelRevision;
          const options = await api("/api/orbit/options");
          if (generation !== O.generation || revision !== modelRevision) return;
          O.loadedModelRevision = revision;
          const models = options.models.filter(m => m.enabled);
          const prompt = models.length ? "请选择模型" : "暂无可用的沿轨密度模型";
          el("model").innerHTML = `<option value="" disabled>${prompt}</option>` + models.map(m =>
            `<option value="${escapeHtml(m.id)}">${escapeHtml(m.name)} · ${escapeHtml(window.ModelOptions.status(m.status))}</option>`).join("");
          science?.setModels(models);
          if (!O.options) {
            O.options = {...options, models};
            fill();
            await history();
          } else {
            // A settings change must not overwrite the rest of the orbit draft.
            O.options.models = models;
            modelInfo();updateManualPanel();
          }
        }
        render();
      } catch (error) { showError(error); }
    },
    async afterJob(job) {
      if (job.kind==="orbit_ingest"||job.kind==="orbit_science")return science?.afterJob(job);
      if (job.kind === "orbit_compare") return afterComparison(job);
      if (await afterNoDrag(job)) return;
      if (job.kind === "orbit_averages") return afterAverages(job);
      if (job.kind === "orbit_context") return afterContext(job);
      // Task logs already live in the console footer. Keep saved diagnostics tied to O.run.
      el("error").textContent = "";
      if (job.kind !== "orbit_export" && job.result?.run_id) {
        await history();
        await open(job.result.run_id);
        if (job.status !== "completed") toast(job.error || job.status, true);
        return;
      }
      if (job.status !== "completed") {
        showError(new Error(job.error || job.status));
        return;
      }
      if (job.kind === "orbit_preview") {
        O.sequence++;
        const {columns, assumptions, status} = job.result;
        setTrajectory(null, {columns, assumptions, status, manifest:{diagnostics:{}}});
      } else if (job.kind === "orbit_validate") {
        const current = JSON.stringify(read());
        el("preflight").textContent = O.checked === current ? [
          `覆盖检查通过 · 结束 UTC ${job.result.end_utc}`,
          `预计 ${job.result.estimated_output_points} 个输出点 · 约 ${(job.result.estimated_bytes/1048576).toFixed(2)} MiB`,
          `环境覆盖 ${job.result.coverage.environment_start} → ${job.result.coverage.environment_end}`,
          ...job.result.warnings,
        ].join("\n") : "预检期间配置已改变，请重新检查覆盖。";
      } else if (job.kind === "orbit_export") {
        const a = document.createElement("a");
        a.href = job.result.download_url;
        a.download = job.result.download_name || "orbit-export.zip";
        a.click();
      }
    }
  };
  bind(); syncComparison(); O.draft=template();O.autoName=O.draft.name;fill();window.addEventListener("pagehide",()=>{O.compareView?.pause?.();dispose();});
})();
