/* Saved orbit evolution and explicitly sourced reference assessment. */
"use strict";
(() => {
  const escape = value => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const format = value => typeof value === "number" && Number.isFinite(value) ? value.toPrecision(6) : "不可用";
  const angle = value => typeof value === "number" && Number.isFinite(value) ? value.toFixed(8) : "不可用";
  const controls = {
    initial_state:"初始状态与起始 UTC", spacecraft:"卫星质量 / 面积 / Cd 及其时序",
    forces:"力模型开关", integration:"积分精度与步长", eop:"地球定向设置",
    environment:"密度背景及驱动", end:"请求终止 UTC", output_step_s:"输出间隔",
    stop_altitude_km:"停止高度", constants:"物理常数", versions:"计算依赖版本",
    code_revision:"代码修订", code_sha256:"代码内容",
  };
  const metrics = [
    ["distance_m","空间分离","m"],
    ["difference_altitude_m","椭球高差","m"],
    ["difference_longitude_deg","最短经度差","°"],
    ["difference_latitude_deg","纬度差","°"],
    ["semimajor_difference_m","半长轴差","m"],
    ["radial_m","径向 R 差","m"],
    ["transverse_m","沿轨 T 差","m"],
    ["normal_m","法向 N 差","m"],
  ];
  const referenceKinds = {observed:"实测轨道（用户声明）",numerical:"数值参考（非观测）",synthetic:"合成验证样本（非观测）"};
  const catalog = result => result.quantities || window.OrbitPlots.quantities.filter(q=>!q.context&&!q.driver&&!q.average).map(q=>({...q,group:"轨道叠加与密度"}));

  // Use the saved pair even when the form is already editing the next comparison.
  function comparisonLabels(result,single) {
    const runs=single?result.runs.slice(0,1):result.runs;
    const models=window.OrbitResults.comparisonModels(runs);
    const names=runs.map((run,i)=>`${models[i]} · ${run.name}`);
    return {runs,models,names,difference:models.join(" − "),ratio:models.join(" / "),distance:models.join(" ↔ ")};
  }

  function panels(result, single=false, labels=comparisonLabels(result,single)) {
    const {names,models,difference,ratio,distance}=labels;
    const simulationCurves=key=>names.map((name,i)=>[`${i?"b":"a"}_${key}`,name,models[i]]);
    const overlay = catalog(result).map(q => ({
      ...q,group:`叠加 · ${q.group}`,
      curves:[...simulationCurves(q.key),
        ...(result.reference && ["altitude_m","longitude_deg","latitude_deg"].includes(q.key) ? [[`reference_${q.key}`,referenceKinds[result.reference.kind],"参考"]] : [])],
    }));
    const averages=window.OrbitPlots.quantities.filter(q=>["mean_altitude_m","mean_altitude_drop_m","mean_density_kg_m3"].includes(q.key)).map(q=>({
      ...q,group:"逐圈统计 · 各自完整圈叠加",
      curves:simulationCurves(q.key),
    }));
    const differences=single?[]:catalog(result).filter(q=>!["altitude_m","longitude_deg","latitude_deg","semimajor_axis_m"].includes(q.key)).map(q=>({
      ...q,key:`difference_${q.key}`,label:`${q.label}差`,group:`差值 · ${q.group}`,log:false,
      curves:[[`difference_${q.key}`,difference]],
    }));
    if(!single)differences.push({key:"density_ratio",label:"沿轨密度比",unit:"1",group:"差值 · 密度、阻力与能量",curves:[["density_ratio",ratio]]});
    const residuals = result.reference ? [
      ["distance_m","相对参考轨道的三维位置距离","m"],
      ["altitude_m","相对参考轨道的椭球高残差","m"],
      ["longitude_deg","相对参考轨道的最短经度残差","°"],
      ["latitude_deg","相对参考轨道的纬度残差","°"],
    ].map(([key,label,unit]) => ({key:`reference_${key}`,label,unit,group:"相对参考的残差",wrap:key==="longitude_deg",
      curves:[[`a_reference_${key}`,`${models[0]} − 参考`],...(!single?[[`b_reference_${key}`,`${models[1]} − 参考`]]:[])],
    })) : [];
    return [...overlay,...averages,...residuals,...(!single?metrics:[]).map(([key,label,unit]) => ({
      key,label,unit,group:["radial_m","transverse_m","normal_m"].includes(key)?"RTN 分量":"模拟间差值",wrap:key==="difference_longitude_deg",curves:[[key,key==="distance_m"?distance:difference]],
    })),...differences];
  }

  function groundLines(result,{names,models}) {
    return [
      {key:"a",label:names[0],short:models[0],color:"#237fae",dash:""},
      ...(names.length>1?[{key:"b",label:names[1],short:models[1],color:"#c06e30",dash:"7 3"}]:[]),
      ...(result.reference?[{key:"reference",label:referenceKinds[result.reference.kind],short:"参考",color:"#7962b1",dash:"3 3"}]:[]),
    ];
  }

  const trackOptions='<option value="recent">最近 100 点</option><option value="all">全部点</option>';
  function createGround(container,result,lines,onSelect,windows,view={}) {
    const svg=container.querySelector("[data-comparison-ground]"), c=result.columns;
    const hidden=new Set(view.hiddenTracks||[]);
    let current=0,range=view.groundRange==="all"?"all":"recent",windowKey=null,raw;
    // Draw every halo first. An opaque outline over A used to hide A even in B's dash gaps.
    const outlines=lines.map(({key})=>`<path data-ground-outline="${key}" fill="none" stroke="white" stroke-width="4.5" vector-effect="non-scaling-stroke"/>`);
    const dots=lines.map(({key,color},i)=>`<path data-ground-dots="${key}" fill="none" stroke="${color}" stroke-width="${4-i}" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`);
    const paths=lines.map(({key,color,dash})=>`<g data-ground-line="${key}" fill="none" stroke="${color}">
      <path data-ground-colored="${key}" stroke-width="2.6" stroke-dasharray="${dash}" vector-effect="non-scaling-stroke"/></g>`);
    const sizes=lines.map((_,i)=>window.OrbitPlots.comparisonMarker(i));
    // Paint every white border beneath all the dots, including at identical coordinates.
    const halos=lines.map(({key})=>`<circle data-ground-halo="${key}" fill="white"/>`);
    const markers=lines.map(({key,color},i)=>{
      const {ring,ringWidth}=sizes[i];
      if(!ring)return `<circle data-ground-cursor="${key}" fill="${color}"/>`;
      return `<circle data-ground-cursor="${key}" fill="none" stroke="${color}" stroke-width="${ringWidth}" vector-effect="non-scaling-stroke"/>
        <circle data-ground-center="${key}" fill="${color}"/>`;
    });
    svg.innerHTML=window.OrbitPlots.groundBackground()+[...outlines,...dots,...paths,...halos,...markers].join("");
    const cursors=lines.map(({key},i)=>{
      const circles=[svg.querySelector(`[data-ground-halo="${key}"]`),svg.querySelector(`[data-ground-cursor="${key}"]`)];
      if(sizes[i].ring)circles.push(svg.querySelector(`[data-ground-center="${key}"]`));
      return circles;
    });
    const radii=sizes.flatMap(({halo,ring,dot})=>ring?[halo,ring,dot]:[halo,dot]);
    const viewport=window.OrbitPlots.groundViewport(svg,cursors.flat(),radii,{
      zoom:view.groundZoom,x:view.groundX,y:view.groundY,onPick:pick,
    });
    const image=svg.querySelector("image");
    image.addEventListener("error",()=>{
      image.remove();container.querySelector("[data-comparison-map-note]").textContent="离线底图不可用，保留经纬网和轨迹。";
    },{once:true});
    const update=index=>{
      current=index;
      const windowData=windows.read(range,index);
      raw=windowData.raw;
      const key=`${range}:${raw?.start_index}:${raw?.stop_index}`;
      lines.forEach((line,i)=>{
        const outline=svg.querySelector(`[data-ground-outline="${line.key}"]`);
        const dots=svg.querySelector(`[data-ground-dots="${line.key}"]`);
        if(windowKey!==key){
          const track=raw&&{longitude_deg:raw.columns[`${line.key}_longitude_deg`],latitude_deg:raw.columns[`${line.key}_latitude_deg`],elapsed_s:raw.columns.elapsed_s};
          const path=track?window.OrbitPlots.groundPath(track,0,track.longitude_deg.length,result.track_max_gap_s?.[line.key]??Infinity):"";
          outline.setAttribute("d",path);
          svg.querySelector(`[data-ground-colored="${line.key}"]`).setAttribute("d",path);
          dots.setAttribute("d",window.OrbitPlots.groundDots(track));
        }
        const visible=!hidden.has(line.key);
        dots.style.display=outline.style.display=svg.querySelector(`[data-ground-line="${line.key}"]`).style.display=visible?"":"none";
        const lon=c[`${line.key}_longitude_deg`]?.[index],lat=c[`${line.key}_latitude_deg`]?.[index];
        const valid=typeof lon==="number"&&Number.isFinite(lon)&&typeof lat==="number"&&Number.isFinite(lat);
        const point=valid?window.OrbitPlots.mapPoint(lon,lat):null;
        for(const cursor of cursors[i]){
          cursor.style.visibility=visible&&valid?"visible":"hidden";
          if(point){cursor.setAttribute("cx",point[0]);cursor.setAttribute("cy",point[1]);}
        }
      });
      windowKey=key;
      container.querySelector("[data-ground-readout]").textContent=lines.filter(line=>!hidden.has(line.key)).map(line=>`${line.short}: 经度 ${angle(c[`${line.key}_longitude_deg`]?.[index])}° · 纬度 ${angle(c[`${line.key}_latitude_deg`]?.[index])}°`).join("；");
      container.querySelector("[data-ground-window]").textContent=windowData.status;
    };
    container.querySelectorAll("[data-ground-toggle]").forEach(input=>{
      input.checked=!hidden.has(input.value);
      input.addEventListener("change",()=>{input.checked?hidden.delete(input.value):hidden.add(input.value);update(current);});
    });
    const selector=container.querySelector("[data-ground-range]");selector.value=range;selector.addEventListener("change",()=>{range=selector.value;update(current);});
    function focus(magnify){
      const points=lines.filter(line=>!hidden.has(line.key))
        .map(({key})=>[c[`${key}_longitude_deg`][current],c[`${key}_latitude_deg`][current]])
        .filter(pair=>pair.every(Number.isFinite)).map(([lon,lat])=>window.OrbitPlots.mapPoint(lon,lat));
      viewport.fit(points,magnify);
    }
    container.querySelector("[data-ground-focus]").addEventListener("click",()=>focus(true));
    for(const [action,factor] of [["in",2],["out",.5],["reset",0]])container.querySelector(`[data-ground-${action}]`).addEventListener("click",()=>{factor?viewport.zoom(factor):viewport.reset();update(current);});
    function pick(event) {
      const at=viewport.local({x:event.clientX,y:event.clientY});
      if(at.x<50||at.x>770||at.y<24||at.y>384)return;
      let best=Infinity,picked=null;
      // Curve cursor nodes remain the selectable UTCs; restrict picking to the raw window.
      const first=raw?.columns.elapsed_s[0],last=raw?.columns.elapsed_s.at(-1);
      if(first===undefined||last===undefined)return;
      const start=c.elapsed_s.findIndex(t=>t>=first);
      if(start<0)return;
      for(const line of lines) {
        if(hidden.has(line.key))continue;
        const longitudes=c[`${line.key}_longitude_deg`],latitudes=c[`${line.key}_latitude_deg`];
        for(let i=start;i<c.elapsed_s.length&&c.elapsed_s[i]<=last;i++) {
          const lon=longitudes?.[i],lat=latitudes?.[i];
          if(!Number.isFinite(lon)||!Number.isFinite(lat))continue;
          const [x,y]=window.OrbitPlots.mapPoint(lon,lat),distance=(x-at.x)**2+(y-at.y)**2;
          if(distance<best){best=distance;picked=i;}
        }
      }
      if(picked!==null)onSelect(picked);
    }
    return {update,focus,get range(){return range;},dispose:viewport.dispose,snapshot:()=>({groundZoom:viewport.snapshot().zoom,groundX:viewport.snapshot().x,groundY:viewport.snapshot().y,groundRange:range,hiddenTracks:[...hidden]})};
  }

  function render(container, result, options={}) {
    const c=result.columns, ref=result.reference, single=Boolean(options.single&&ref);
    const labels=comparisonLabels(result,single), lines=groundLines(result,labels);
    const {runs,models,names,difference}=labels;
    const sides=single?["a"]:["a","b"];
    const residual=side=>`${models[side==="a"?0:1]} − 参考`;
    const referenceMetrics=ref ? sides.flatMap(label=>[
      ["distance_m","三维位置距离","m"], ["altitude_m","椭球高残差","m"],
      ["longitude_deg","最短经度残差","°"], ["latitude_deg","纬度残差","°"],
    ].map(([key,title,unit])=>[`${label}_reference_${key}`,`${residual(label)} · ${title}`,unit])) : [];
    const available=panels(result,single,labels);
    const pairMetrics=available.filter(p=>p.curves.length===1 && p.curves[0][0]===p.key)
      .map(p=>[p.key,`${p.label} · ${p.curves[0][1]}`,p.unit]);
    const rows=[...referenceMetrics,...pairMetrics].filter(([key])=>result.metrics[key]).map(([key,title,unit])=>{
      const m=result.metrics[key];
      return `<tr><th scope="row">${escape(title)} (${unit})</th><td>${m.valid_samples}</td><td>${format(m.bias)}</td><td>${format(m.rmse)}</td><td>${format(m.maximum_absolute)}</td><td>${format(m.final)}</td></tr>`;
    }).join("");
    const attribution=single?"单条模拟相对参考评估；残差不能直接认定为密度模型误差。":result.density_effect_limit?result.density_effect_limit:result.confounding_controls.length?
      "控制条件存在差异，不能将轨道差异单独归因于密度模型。":result.density_only_controls?
      "非环境控制条件一致，可比较所选密度背景对轨道演化的影响。":"所选记录的密度背景相同，不能据此区分密度模型。";
    const card=(label,value,unit)=>`<div class="orbit-comparison-kpi"><span>${escape(label)}</span><strong>${format(value)} <small>${escape(unit)}</small></strong></div>`;
    const warnings=result.warnings.filter(w=>w!==attribution&&(!single||!w.startsWith("A 与 B 为同一条记录")));
    const kpis=ref?sides.map(label=>card(`${residual(label)} · 位置距离 RMSE`,result.metrics[`${label}_reference_distance_m`].rmse,"m")).join(""):
      card("最大空间分离",result.metrics.distance_m.maximum_absolute,"m")+card(`共同终点高度差 · ${difference}`,result.metrics.difference_altitude_m.final,"m");
    // The service retains the extrema of every scalar curve at their exact common UTC.
    const pairs=(ref?sides:["difference"]).map(label=>{
      const title=ref?residual(label):difference;
      const prefix=ref?`${label}_reference_`:"difference_";
      const distance=ref?`${label}_reference_distance_m`:"distance_m";
      const maximum=result.metrics[distance]?.maximum_absolute;
      const peak=Number.isFinite(maximum)&&maximum>0?c[distance].indexOf(maximum):-1;
      return {title,prefix,distance,maximum,peak};
    });
    const defaults=ref?["reference_distance_m","reference_altitude_m"]:["altitude_m","difference_altitude_m","distance_m"];
    let selected=new Set(options.view?.selected||defaults), index=options.view?.index||0, chartViews=null, shown=[], ground=null,space=null;
    let spaceRange=options.view?.spaceRange==="all"?"all":"recent",hiddenSpace=new Set(options.view?.hiddenSpaceTracks||[]);
    container.innerHTML=`
      <div class="orbit-comparison-summary">
        <div class="orbit-comparison-records">${runs.map((run,i)=>`<p><strong>${escape(names[i])}</strong><br>${escape(window.OrbitResults.status(run))}<br>${escape(run.epoch)} → ${escape(run.actual_end)}</p>`).join("")}</div>
        <p><strong>共同 UTC：${escape(result.start_utc)} → ${escape(result.end_utc)}</strong><br>共同样本 ${result.shared_samples} 个（${runs.map((_,i)=>`${escape(models[i])} ${result.source_samples[i]}`).join(" / ")}${ref?` / 参考 ${ref.samples}`:""} 个原始样本）</p>
        <p class="${!single&&result.confounding_controls.length?"orbit-comparison-warning":"orbit-comparison-attribution"}">${escape(attribution)}</p>
        ${warnings.length?`<ul class="orbit-comparison-warning">${warnings.map(w=>`<li>${escape(w)}</li>`).join("")}</ul>`:""}
        ${ref?`<p><strong>${escape(referenceKinds[ref.kind])}</strong> · ${escape(ref.source)}</p>`:""}
        <div class="orbit-comparison-kpis">${kpis}</div>
      </div>
      <div class="orbit-comparison-tracks">
      <div class="orbit-comparison-navigation">
        <div class="toolbar">
          <button type="button" data-comparison-play>播放</button>
          <select data-comparison-speed aria-label="比较播放速度">
            <option value="samples">逐点 · 5 点/秒</option>
            <option value="1">1×</option><option value="10">10×</option><option value="100">100×</option>
          </select>
          <div class="orbit-comparison-seek">
            <button type="button" data-comparison-prev aria-label="上一个比较样本">上一点</button>
            <input type="range" data-comparison-cursor min="0" max="${c.elapsed_s.length-1}" value="0" aria-label="比较 UTC 游标">
            <button type="button" data-comparison-next aria-label="下一个比较样本">下一点</button>
          </div>
        </div>
        <div class="hint" aria-live="off"><span data-comparison-time></span> <span data-comparison-wait hidden></span></div>
      </div>
      <div class="toolbar">${pairs.map(({peak,title},i)=>peak<0?"":`<button type="button" data-comparison-peak="${i}">定位最大分离${ref?` · ${escape(title)}`:""}</button>`).join("")}</div>
      <p class="hint">点击曲线或拖动游标联动所有比较图。全球视图中，位置差可能小于一个像素，请核对同一 UTC 的读数。</p>
      <p data-comparison-separation class="orbit-comparison-separation" aria-live="off"></p>
      <section class="orbit-comparison-space">
        <h4>三维轨迹比较<button type="button" class="help-trigger" aria-label="三维轨迹比较说明" aria-describedby="globe-gestures orbit-compare-space-help"></button></h4>
        <p id="orbit-compare-space-help" hidden>地固 ITRS 坐标，保留真实高度，不夸大差异。同一 UTC 的位置由亮色线连接。实心点的中心表示位置，细圆环和点的大小仅用于区分轨道。可取消勾选以查看重叠轨迹。</p>
        <div class="orbit-chart-legend">${lines.map(line=>`<label style="border-color:${line.color}"><input type="checkbox" data-space-toggle value="${line.key}" checked>${escape(line.label)}</label>`).join("")}</div>
        <div class="toolbar"><label>显示窗口 <select data-space-range aria-label="三维比较显示窗口">${trackOptions}</select></label><button type="button" data-space-focus>放大到当前点</button><button type="button" data-space-in>放大</button><button type="button" data-space-out>缩小</button><button type="button" data-space-reset>复位视角</button><button type="button" data-space-retry>重试加载</button></div>
        <p class="hint">单击图像解锁旋转与缩放</p>
        <div data-comparison-space class="orbit-comparison-globe"></div>
        <p data-space-status class="hint" role="status"></p><p data-space-window class="hint"></p>
      </section>
      <section class="orbit-comparison-ground">
        <h4>地面轨迹比较<button type="button" class="help-trigger" aria-label="地面轨迹比较说明" aria-describedby="map-gestures orbit-compare-ground-help"></button></h4>
        <p id="orbit-compare-ground-help" hidden>共同 UTC 原始点独立生成轨迹，在跨日界线、极区与稀疏处断线。解锁后点击地图可选取最近的显示样本，移动 UTC 游标会保留当前视野。可取消勾选以查看重叠轨迹。</p>
        <div class="orbit-chart-legend">${lines.map(line=>`<label style="border-color:${line.color}"><input type="checkbox" data-ground-toggle value="${line.key}" checked>${escape(line.label)}</label>`).join("")}</div>
        <div class="toolbar"><label>显示窗口 <select data-ground-range aria-label="地面比较显示窗口">${trackOptions}</select></label><button type="button" data-ground-focus>放大到当前点</button><button type="button" data-ground-in>放大</button><button type="button" data-ground-out>缩小</button><button type="button" data-ground-reset>全球视图</button></div>
        <p class="hint"><span data-comparison-map-note>NASA/GSFC 静态合成底图</span> · 投影不含高度差，请结合高度与三维残差查看。</p>
        <p class="hint">单击图像解锁平移与缩放</p><div class="ground-viewport"><svg data-comparison-ground viewBox="0 0 820 450" role="img" aria-label="模拟与参考轨道的 WGS84 地面轨迹比较"></svg></div>
        <p data-ground-delta class="orbit-comparison-separation" aria-live="off"></p>
        <p data-ground-readout class="hint" aria-live="off"></p><p data-ground-window class="hint"></p>
      </section>
      </div>
      <div class="orbit-comparison-analysis">
      <aside class="orbit-comparison-options"><h4>选择比较物理量<button type="button" class="help-trigger" aria-label="比较物理量说明" aria-describedby="orbit-compare-quantities-help"></button></h4>
        <p id="orbit-compare-quantities-help" hidden>各量独立纵轴，共用 UTC。未计算或奇异角显示不可用。逐圈量使用各自完整圈与圈中点 UTC，仅叠加，不计算异圈差值，不含空间环境驱动。</p>
        <div class="orbit-comparison-groups">${[...new Set(available.map(p=>p.group))].map(group=>`<fieldset><legend>${escape(group)}</legend>${available.filter(p=>p.group===group).map(p=>`<label><input type="checkbox" data-comparison-quantity value="${p.key}" ${selected.has(p.key)?"checked":""}>${escape(p.label)}</label>`).join("")}</fieldset>`).join("")}</div>
        <button type="button" data-comparison-defaults>恢复主要曲线</button>
        <p class="hint">单击曲线选择时刻并解锁，可独立缩放、拖动，双击复位。</p>
      </aside>
      <div data-comparison-charts class="orbit-charts"></div>
      </div>
      <details class="orbit-comparison-details"><summary>完整统计 · 全部共同有效样本</summary>
        <p class="hint">${escape(result.metric_method)}。距离为非负量，其均值表示平均距离；有符号差值的均值表示偏差。缺测显示“不可用”。</p>
        <div class="orbit-metric-table"><table><thead><tr><th>指标</th><th>有效样本</th><th>均值 / 偏差</th><th>RMSE</th><th>最大绝对值</th><th>共同终点值</th></tr></thead><tbody>${rows}</tbody></table></div>
      </details>
      ${!single?`<details class="orbit-comparison-details"><summary>控制条件核对 · ${result.confounding_controls.length} 项非环境差异</summary><table><thead><tr><th>条件</th><th>${escape(models.join(" 与 "))}</th></tr></thead><tbody>${Object.entries(controls).map(([key,label])=>`<tr><th>${escape(label)}</th><td>${result.different_controls.includes(key)||result.confounding_controls.includes(key)?"存在差异":"一致"}</td></tr>`).join("")}</tbody></table></details>`:""}
      <details class="orbit-comparison-details"><summary>来源、科学假设与计算口径</summary>
        <ul>${result.warnings.map(w=>`<li>${escape(w)}</li>`).join("")}</ul>
        ${runs.map((run,i)=>`<p><strong>${escape(names[i])}</strong>：${escape((run.warnings||[]).join("；")||"未记录额外警告")}<br>轨迹 SHA-256：<code>${escape(run.trajectory_sha256||"未记录")}</code></p>`).join("")}
        ${ref?`<p>${escape(ref.verification)}<br>参考 CSV SHA-256：<code>${escape(ref.sha256)}</code></p><p class="hint">三维位置距离由同一 UTC 的 WGS84 地固坐标计算；参考轨道未提供速度，不计算参考 RTN。残差同时包含初始状态、卫星参数、其他力与参考误差，不能直接认定为密度模型误差。</p>`:""}
        <p class="hint">${escape(result.alignment)}。${escape(result.display_sampling)}。${single?"":`差值为 ${escape(difference)}，RTN 以 ${escape(models[1])} 的 GCRS 状态定义。`}经度跨 ±180° 断线；不插值、不外推。模型间差异不是真实轨道误差或置信区间。</p>
      </details>`;
    const cursor=container.querySelector("[data-comparison-cursor]");
    const windows=window.OrbitPlots.createTrackWindows({
      columns:c,total:result.shared_samples,shared:true,loadRecent:options.loadRecent,loadPage:options.loadPage,
    },()=>update(index));
    const update=next=>{
      index=Math.max(0,Math.min(c.elapsed_s.length-1,Number(next)||0));
      cursor.value=index;
      container.querySelector("[data-comparison-time]").textContent=`比较游标 UTC：${c.time_utc[index]} · 显示样本 ${index+1} / ${c.elapsed_s.length}`;
      container.querySelector("[data-comparison-prev]").disabled=index===0;
      container.querySelector("[data-comparison-next]").disabled=index===c.elapsed_s.length-1;
      chartViews.update(index,i=>shown[i].curves.map(([key,legend,label=legend])=>{
        if(shown[i].average){
          const row=result.averages?.[key.startsWith("a_")?"a":"b"]?.rows.find(r=>r.start_s<=c.elapsed_s[index]&&c.elapsed_s[index]<=r.end_s);
          return `${label}: ${format(row?.[shown[i].key])} ${shown[i].unit} · 所在完整圈`;
        }
        return `${label}: ${format(c[key]?.[index])} ${shown[i].unit}`;
      }).join("；"));
      ground?.update(index);
      const deltas=pairs.map(({prefix,title,distance})=>
        `${title} · 三维距离 ${format(c[distance]?.[index])} m · 高度差 ${format(c[`${prefix}altitude_m`]?.[index])} m · 当前经差 ${format(c[`${prefix}longitude_deg`]?.[index])}° · 纬差 ${format(c[`${prefix}latitude_deg`]?.[index])}°`);
      container.querySelector("[data-ground-delta]").textContent=deltas.join("；");
      container.querySelector("[data-comparison-separation]").textContent=pairs.map(({prefix,maximum},i)=>
        `${deltas[i]}。全区间最大距离 ${format(maximum)} m · 最大绝对经差 ${format(result.metrics[`${prefix}longitude_deg`]?.maximum_absolute)}° · 纬差 ${format(result.metrics[`${prefix}latitude_deg`]?.maximum_absolute)}°`).join("；");
      const {raw,status}=windows.read(spaceRange,index);
      space?.update(index,spaceRange,[...hiddenSpace],raw);
      container.querySelector("[data-space-window]").textContent=status;
    };
    const button=container.querySelector("[data-comparison-play]"),speed=container.querySelector("[data-comparison-speed]");
    speed.value=options.view?.playSpeed||"samples";
    const playback=window.OrbitPlots.createPlayback({
      times:c.elapsed_s,cursor,button,speed,wait:container.querySelector("[data-comparison-wait]"),render:update,
      prepareFrame:i=>(spaceRange==="all"&&ground.range==="all")||windows.prepareRecent(i),
    });
    const draw=()=>{
      const saved=chartViews?.snapshot()??options.view?.charts;
      chartViews?.dispose();
      shown=available.filter(p=>selected.has(p.key));
      const target=container.querySelector("[data-comparison-charts]");
      target.innerHTML=shown.length?shown.map(panel=>{
        const series=panel.curves.map(([key,label])=>({source:label,product_id:panel.unit,color:key.startsWith("reference_")?"#7962b1":key.startsWith("b_")?"#c06e30":"#237fae",
          points:panel.average?(result.averages?.[key.startsWith("a_")?"a":"b"]?.rows||[]).map((r,i,rows)=>({elapsed_s:r.elapsed_s,time_utc:r.time_utc,value:r[panel.key],break_before:i>0&&Math.abs(r.start_s-rows[i-1].end_s)>1e-6,interval:`第 ${r.orbit} 圈 · ${r.start_utc} → ${r.end_utc}`})):c.elapsed_s.map((t,i)=>({elapsed_s:t,time_utc:c.time_utc[i],value:c[key]?.[i],break_before:result.breaks?.[key]?.[i]})),
        }));
        const legend=`<div class="orbit-chart-legend">${series.map((line,i)=>`<span style="border-color:${line.color}">${escape(line.source)}</span>`).join("")}</div>`;
        return window.OrbitPlots.chartPanel(legend,c,{...panel,comparison:true,color:"#237fae"},series);
      }).join(""):'<p class="hint">请勾选至少一项显示曲线。</p>';
      const charts=Array.from(target.querySelectorAll("[data-comparison-chart]"));
      chartViews=window.OrbitPlots.bindChartViews(charts,c.elapsed_s,playback.seek,saved);
      update(index);
    };
    const inputs=Array.from(container.querySelectorAll("[data-comparison-quantity]"));
    inputs.forEach(input=>input.addEventListener("change",()=>{
      selected=new Set(inputs.filter(i=>i.checked).map(i=>i.value));draw();
    }));
    container.querySelector("[data-comparison-defaults]").addEventListener("click",()=>{
      selected=new Set(defaults);inputs.forEach(i=>i.checked=selected.has(i.value));draw();
    });
    button.addEventListener("click",playback.toggle);
    speed.addEventListener("change",playback.changeSpeed);
    cursor.addEventListener("input",()=>playback.seek(cursor.value));
    container.querySelector("[data-comparison-prev]").addEventListener("click",()=>playback.seek(index-1));
    container.querySelector("[data-comparison-next]").addEventListener("click",()=>playback.seek(index+1));
    ground=createGround(container,result,lines,playback.seek,windows,options.view);
    if(window.OrbitComparison3D)space=window.OrbitComparison3D.create(container.querySelector("[data-comparison-space]"),result,{lines,view:options.view,ensureRuntime:options.ensureRuntime,onStatus:message=>container.querySelector("[data-space-status]").textContent=message});
    container.querySelector("[data-space-focus]").addEventListener("click",()=>space?.focus(true));
    pairs.forEach(({peak},i)=>{
      if(peak>=0)container.querySelector(`[data-comparison-peak="${i}"]`).addEventListener("click",()=>{
        playback.seek(peak);ground.focus(false);space?.focus();
      });
    });
    const spaceSelector=container.querySelector("[data-space-range]");spaceSelector.value=spaceRange;spaceSelector.addEventListener("change",()=>{spaceRange=spaceSelector.value;update(index);});
    container.querySelectorAll("[data-space-toggle]").forEach(input=>{input.checked=!hiddenSpace.has(input.value);input.addEventListener("change",()=>{input.checked?hiddenSpace.delete(input.value):hiddenSpace.add(input.value);update(index);});});
    for(const [action,factor] of [["in",1.5],["out",1/1.5],["reset",0]])container.querySelector(`[data-space-${action}]`).addEventListener("click",()=>space?.zoom(factor));
    container.querySelector("[data-space-retry]").addEventListener("click",()=>space?.setActive(true));
    draw();
    space?.setActive(options.active!==false);
    return {update:playback.seek,pause:playback.pause,
      setActive(value){if(!value)playback.pause();space?.setActive(value);},
      dispose(){playback.pause();windows.dispose();chartViews.dispose();ground?.dispose();space?.dispose();},
      snapshot:()=>({index,playSpeed:speed.value,selected:[...selected],charts:chartViews.snapshot(),spaceRange,hiddenSpaceTracks:[...hiddenSpace],...ground.snapshot(),...space?.snapshot()}),
    };
  }
  window.OrbitComparison={render,panels};
})();
