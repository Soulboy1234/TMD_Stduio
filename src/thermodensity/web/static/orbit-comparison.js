/* Saved orbit evolution and explicitly sourced reference assessment. */
"use strict";
(() => {
  const escape = value => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const format = value => typeof value === "number" && Number.isFinite(value) ? value.toPrecision(6) : "不可用";
  const controls = {
    initial_state:"初始状态与起始 UTC", spacecraft:"卫星质量 / 面积 / Cd 及其时序",
    forces:"力模型开关", integration:"积分精度与步长", eop:"地球定向设置",
    environment:"密度背景及驱动", end:"请求终止 UTC", output_step_s:"输出间隔",
    stop_altitude_km:"停止高度", constants:"物理常数", versions:"计算依赖版本",
    code_revision:"代码修订", code_sha256:"代码内容",
  };
  const metrics = [
    ["distance_m","A、B 空间分离","m"],
    ["difference_altitude_m","椭球高差 A − B","m"],
    ["difference_longitude_deg","最短经度差 A − B","°"],
    ["difference_latitude_deg","纬度差 A − B","°"],
    ["semimajor_difference_m","半长轴差 A − B","m"],
    ["radial_m","径向 R 差 A − B","m"],
    ["transverse_m","沿轨 T 差 A − B","m"],
    ["normal_m","法向 N 差 A − B","m"],
  ];
  const referenceKinds = {observed:"实测轨道（用户声明）",numerical:"数值参考（非观测）",synthetic:"合成验证样本（非观测）"};

  function panels(result, single=false) {
    const names=result.runs.map((run,i)=>`${i?"B":"A"} · ${run.name}`);
    const overlay = [
      ["altitude_m","椭球高度演化","m"],
      ["longitude_deg","卫星经度 · 东经为正","°"],
      ["latitude_deg","卫星纬度 · 北纬为正","°"],
      ["density_kg_m3","各自轨道的密度背景","kg/m³"],
    ].map(([key,label,unit]) => ({
      key,label,unit,group:"轨道叠加与密度",log:key==="density_kg_m3",wrap:key==="longitude_deg",
      curves:[[`a_${key}`,names[0]],...(!single?[[`b_${key}`,names[1]]]:[]),
        ...(result.reference && key!=="density_kg_m3" ? [[`reference_${key}`,referenceKinds[result.reference.kind]]] : [])],
    }));
    const residuals = result.reference ? [
      ["distance_m","相对参考轨道的三维位置距离","m"],
      ["altitude_m","相对参考轨道的椭球高残差","m"],
      ["longitude_deg","相对参考轨道的最短经度残差","°"],
      ["latitude_deg","相对参考轨道的纬度残差","°"],
    ].map(([key,label,unit]) => ({key:`reference_${key}`,label,unit,group:"相对参考的残差",wrap:key==="longitude_deg",
      curves:[[`a_reference_${key}`,`${names[0]} − 参考`],...(!single?[[`b_reference_${key}`,`${names[1]} − 参考`]]:[])],
    })) : [];
    return [...overlay,...residuals,...(!single?metrics:[]).map(([key,label,unit]) => ({
      key,label,unit,group:["radial_m","transverse_m","normal_m"].includes(key)?"RTN 分量":"模拟间差值",wrap:key==="difference_longitude_deg",curves:[[key,"A − B"]],
    }))];
  }

  function render(container, result, options={}) {
    const c=result.columns, ref=result.reference, single=Boolean(options.single&&ref);
    const runs=single?result.runs.slice(0,1):result.runs;
    const referenceMetrics=ref ? (single?["a"]:["a","b"]).flatMap(label=>[
      ["distance_m","三维位置距离","m"], ["altitude_m","椭球高残差","m"],
      ["longitude_deg","最短经度残差","°"], ["latitude_deg","纬度残差","°"],
    ].map(([key,title,unit])=>[`${label}_reference_${key}`,`${label.toUpperCase()} − 参考 · ${title}`,unit])) : [];
    const rows=[...referenceMetrics,...(single?[]:metrics)].map(([key,title,unit])=>{
      const m=result.metrics[key];
      return `<tr><th scope="row">${escape(title)} (${unit})</th><td>${m.valid_samples}</td><td>${format(m.bias)}</td><td>${format(m.rmse)}</td><td>${format(m.maximum_absolute)}</td><td>${format(m.final)}</td></tr>`;
    }).join("");
    const attribution=single?"单条模拟相对参考评估；残差不能直接认定为密度模型误差。":result.confounding_controls.length?
      "控制条件存在差异，不能将轨道差异单独归因于密度模型。":result.density_only_controls?
      "非环境控制条件一致，可比较所选密度背景对轨道演化的影响。":"所选记录的密度背景相同，不能据此区分密度模型。";
    const card=(label,value,unit)=>`<div class="orbit-comparison-kpi"><span>${escape(label)}</span><strong>${format(value)} <small>${escape(unit)}</small></strong></div>`;
    const warnings=result.warnings.filter(w=>!single||!w.startsWith("A 与 B 为同一条记录"));
    const kpis=ref?(single?["a"]:["a","b"]).map(label=>card(`${label.toUpperCase()} − 参考 · 位置距离 RMSE`,result.metrics[`${label}_reference_distance_m`].rmse,"m")).join(""):
      card("最大空间分离",result.metrics.distance_m.maximum_absolute,"m")+card("共同终点高度差 A − B",result.metrics.difference_altitude_m.final,"m");
    const available=panels(result,single);
    const defaults=ref?["reference_distance_m","reference_altitude_m"]:["altitude_m","difference_altitude_m","distance_m"];
    let selected=new Set(options.view?.selected||defaults), index=options.view?.index||0, charts=[], shown=[];
    container.innerHTML=`
      <div class="orbit-comparison-summary">
        <div class="orbit-comparison-records">${runs.map((run,i)=>`<p><strong>${i?"B":"A"} · ${escape(run.name)}</strong><br>${escape(run.model)} · ${escape(run.status)}<br>${escape(run.epoch)} → ${escape(run.actual_end)}</p>`).join("")}</div>
        <p><strong>共同 UTC：${escape(result.start_utc)} → ${escape(result.end_utc)}</strong><br>共同样本 ${result.shared_samples} 个（${runs.map((_,i)=>`${i?"B":"A"} ${result.source_samples[i]}`).join(" / ")}${ref?` / 参考 ${ref.samples}`:""} 个原始样本）</p>
        <p class="${!single&&result.confounding_controls.length?"orbit-comparison-warning":"orbit-comparison-attribution"}">${escape(attribution)}</p>
        ${warnings.length?`<ul class="orbit-comparison-warning">${warnings.map(w=>`<li>${escape(w)}</li>`).join("")}</ul>`:""}
        ${ref?`<p><strong>${escape(referenceKinds[ref.kind])}</strong> · ${escape(ref.source)}</p>`:""}
        <div class="orbit-comparison-kpis">${kpis}</div>
      </div>
      <div class="orbit-comparison-navigation">
        <p data-comparison-time class="hint" aria-live="off"></p>
        <div class="toolbar"><button type="button" data-comparison-prev aria-label="上一个比较样本">上一点</button><input type="range" data-comparison-cursor min="0" max="${c.elapsed_s.length-1}" value="0" aria-label="比较 UTC 游标"><button type="button" data-comparison-next aria-label="下一个比较样本">下一点</button></div>
        <p class="hint">点击曲线或拖动游标联动所有比较图；读数来自显示样本，完整统计见下方。</p>
      </div>
      <details class="orbit-comparison-options"><summary>选择显示曲线</summary>
        <div class="orbit-comparison-groups">${[...new Set(available.map(p=>p.group))].map(group=>`<fieldset><legend>${escape(group)}</legend>${available.filter(p=>p.group===group).map(p=>`<label><input type="checkbox" data-comparison-quantity value="${p.key}" ${selected.has(p.key)?"checked":""}>${escape(p.label)}</label>`).join("")}</fieldset>`).join("")}</div>
        <button type="button" data-comparison-defaults>恢复主要曲线</button>
      </details>
      <div data-comparison-charts class="orbit-charts"></div>
      <details class="orbit-comparison-details"><summary>完整统计 · 全部共同有效样本</summary>
        <p class="hint">${escape(result.metric_method)}。距离为非负量，其均值表示平均距离；有符号差值的均值表示偏差。缺测显示“不可用”。</p>
        <div class="orbit-metric-table"><table><thead><tr><th>指标</th><th>有效样本</th><th>均值 / 偏差</th><th>RMSE</th><th>最大绝对值</th><th>共同终点值</th></tr></thead><tbody>${rows}</tbody></table></div>
      </details>
      ${!single?`<details class="orbit-comparison-details"><summary>控制条件核对 · ${result.confounding_controls.length} 项非环境差异</summary><table><thead><tr><th>条件</th><th>A / B</th></tr></thead><tbody>${Object.entries(controls).map(([key,label])=>`<tr><th>${escape(label)}</th><td>${result.different_controls.includes(key)||result.confounding_controls.includes(key)?"存在差异":"一致"}</td></tr>`).join("")}</tbody></table></details>`:""}
      <details class="orbit-comparison-details"><summary>来源、科学假设与计算口径</summary>
        <ul>${result.warnings.map(w=>`<li>${escape(w)}</li>`).join("")}</ul>
        ${runs.map((run,i)=>`<p><strong>${i?"B":"A"} · ${escape(run.name)}</strong>：${escape((run.warnings||[]).join("；")||"未记录额外警告")}<br>轨迹 SHA-256：<code>${escape(run.trajectory_sha256||"未记录")}</code></p>`).join("")}
        ${ref?`<p>${escape(ref.verification)}<br>参考 CSV SHA-256：<code>${escape(ref.sha256)}</code></p><p class="hint">三维位置距离由同一 UTC 的 WGS84 地固坐标计算；参考轨道未提供速度，不计算参考 RTN。残差同时包含初始状态、卫星参数、其他力与参考误差，不能直接认定为密度模型误差。</p>`:""}
        <p class="hint">${escape(result.alignment)}。${escape(result.display_sampling)}。${single?"":"差值为 A − B，RTN 以模拟 B 的 GCRS 状态定义。"}经度跨 ±180° 断线；不插值、不外推。模型间差异不是真实轨道误差或置信区间。</p>
      </details>`;
    const cursor=container.querySelector("[data-comparison-cursor]");
    const update=next=>{
      index=Math.max(0,Math.min(c.elapsed_s.length-1,Number(next)||0));
      cursor.value=index;
      container.querySelector("[data-comparison-time]").textContent=`比较游标 UTC：${c.time_utc[index]} · 显示样本 ${index+1} / ${c.elapsed_s.length}`;
      container.querySelector("[data-comparison-prev]").disabled=index===0;
      container.querySelector("[data-comparison-next]").disabled=index===c.elapsed_s.length-1;
      charts.forEach((svg,i)=>{
        svg.querySelector("[data-chart-cursor]")?.setAttribute("d",`M${window.OrbitPlots.chartX(c.elapsed_s,index)},30V185`);
        const value=svg.querySelector("[data-cursor-value]");
        if(value)value.textContent=shown[i].curves.map(([key,label])=>`${key.startsWith("a_")?"A":key.startsWith("b_")?"B":key.startsWith("reference_")?"参考":"A − B"}: ${format(c[key]?.[index])} ${shown[i].unit}`).join("；");
      });
    };
    const draw=()=>{
      shown=available.filter(p=>selected.has(p.key));
      const target=container.querySelector("[data-comparison-charts]");
      target.innerHTML=shown.length?shown.map(panel=>{
        const series=panel.curves.map(([key,label])=>({source:label,product_id:panel.unit,color:key.startsWith("reference_")?"#7962b1":key.startsWith("b_")?"#c06e30":"#237fae",
          points:c.elapsed_s.map((t,i)=>({elapsed_s:t,time_utc:c.time_utc[i],value:c[key]?.[i],break_before:result.breaks?.[key]?.[i]})),
        }));
        const legend=`<div class="orbit-chart-legend">${series.map((line,i)=>`<span style="border-color:${line.color}">${escape(line.source)}</span>`).join("")}</div>`;
        return `<section>${legend}<svg data-comparison-chart="${panel.key}" viewBox="0 0 800 230" role="img" aria-label="${escape(panel.label)}">${window.OrbitPlots.chartMarkup(c,{...panel,comparison:true,color:"#237fae"},series)}</svg></section>`;
      }).join(""):'<p class="hint">请勾选至少一项显示曲线。</p>';
      charts=Array.from(target.querySelectorAll("[data-comparison-chart]"));
      charts.forEach(svg=>svg.addEventListener("click",event=>{
        const bounds=svg.getBoundingClientRect();
        const fraction=Math.max(0,Math.min(1,((event.clientX-bounds.left)/bounds.width*800-74)/702));
        update(window.OrbitPlots.nearestIndex(c.elapsed_s,c.elapsed_s[0]+fraction*(c.elapsed_s.at(-1)-c.elapsed_s[0])));
      }));
      update(index);
    };
    const inputs=Array.from(container.querySelectorAll("[data-comparison-quantity]"));
    inputs.forEach(input=>input.addEventListener("change",()=>{
      selected=new Set(inputs.filter(i=>i.checked).map(i=>i.value));draw();
    }));
    container.querySelector("[data-comparison-defaults]").addEventListener("click",()=>{
      selected=new Set(defaults);inputs.forEach(i=>i.checked=selected.has(i.value));draw();
    });
    cursor.addEventListener("input",()=>update(cursor.value));
    container.querySelector("[data-comparison-prev]").addEventListener("click",()=>update(index-1));
    container.querySelector("[data-comparison-next]").addEventListener("click",()=>update(index+1));
    draw();
    return {update,snapshot:()=>({index,selected:[...selected]})};
  }
  window.OrbitComparison={render,panels};
})();
