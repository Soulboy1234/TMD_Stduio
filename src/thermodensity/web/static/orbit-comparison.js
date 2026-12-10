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

  function panels(result) {
    const overlay = [
      ["altitude_m","椭球高度演化","m"],
      ["longitude_deg","卫星经度 · 东经为正","°"],
      ["latitude_deg","卫星纬度 · 北纬为正","°"],
      ["density_kg_m3","各自轨道的密度背景","kg/m³"],
    ].map(([key,label,unit]) => ({
      key,label,unit,log:key==="density_kg_m3",wrap:key==="longitude_deg",
      curves:[[`a_${key}`,"模拟 A"],[`b_${key}`,"模拟 B"],
        ...(result.reference && key!=="density_kg_m3" ? [[`reference_${key}`,referenceKinds[result.reference.kind]]] : [])],
    }));
    const residuals = result.reference ? [
      ["distance_m","相对参考轨道的三维位置距离","m"],
      ["altitude_m","相对参考轨道的椭球高残差","m"],
      ["longitude_deg","相对参考轨道的最短经度残差","°"],
      ["latitude_deg","相对参考轨道的纬度残差","°"],
    ].map(([key,label,unit]) => ({key:`reference_${key}`,label,unit,wrap:key==="longitude_deg",
      curves:[[`a_reference_${key}`,"A − 参考"],[`b_reference_${key}`,"B − 参考"]],
    })) : [];
    return [...overlay,...residuals,...metrics.map(([key,label,unit]) => ({
      key,label,unit,wrap:key==="difference_longitude_deg",curves:[[key,"A − B"]],
    }))];
  }

  function render(container, result) {
    const c = result.columns;
    const referenceMetrics = result.reference ? ["a","b"].flatMap(label => [
      ["distance_m","三维位置距离","m"], ["altitude_m","椭球高残差","m"],
      ["longitude_deg","最短经度残差","°"], ["latitude_deg","纬度残差","°"],
    ].map(([key,title,unit]) => [`${label}_reference_${key}`,`${label.toUpperCase()} − 参考 · ${title}`,unit])) : [];
    const rows = [...referenceMetrics,...metrics].map(([key,title,unit]) => {
      const m = result.metrics[key];
      return `<tr><th scope="row">${escape(title)} (${unit})</th><td>${m.valid_samples}</td><td>${format(m.bias)}</td><td>${format(m.rmse)}</td><td>${format(m.maximum_absolute)}</td><td>${format(m.final)}</td></tr>`;
    }).join("");
    const ref = result.reference;
    const attribution = result.confounding_controls.length ? "控制条件存在差异，请结合下表解释结果。" : result.density_only_controls ? "非环境控制条件一致，可比较所选密度背景对轨道演化的影响。" : "所选记录的密度背景相同，不能据此区分密度模型。";
    const shown = panels(result);
    container.innerHTML = `
      <div class="orbit-comparison-summary">
        ${result.runs.map((run,index) => `<p><strong>模拟 ${index===0?"A":"B"}：${escape(run.name)}</strong> · ${escape(run.model)} · ${escape(run.status)}<br>${escape(run.epoch)} → ${escape(run.actual_end)}</p>`).join("")}
        <p><strong>共同样本 ${result.shared_samples} 个</strong>（A ${result.source_samples[0]} / B ${result.source_samples[1]}${ref?` / 参考 ${ref.samples}`:""} 个原始样本）<br>${escape(result.start_utc)} → ${escape(result.end_utc)}</p>
        <p>${escape(attribution)}</p>
        <ul>${result.warnings.map(warning=>`<li>${escape(warning)}</li>`).join("")}</ul>
        <details><summary>各模拟的科学假设与警告</summary>${result.runs.map((run,index)=>`<p><strong>模拟 ${index===0?"A":"B"}</strong>：${escape((run.warnings||[]).join("；")||"未记录额外警告")}</p>`).join("")}</details>
        ${ref?`<p><strong>${escape(referenceKinds[ref.kind])}</strong>：${escape(ref.source)}<br>${escape(ref.verification)}<br>SHA-256：<code>${escape(ref.sha256)}</code></p><p class="hint">三维位置距离由同一 UTC 的 WGS84 地固坐标计算；参考轨道未提供速度，不计算参考 RTN。残差同时包含初始状态、卫星参数、其他力与参考误差，不能直接认定为密度模型误差。</p>`:""}
        <details><summary>控制条件核对</summary><table><thead><tr><th>条件</th><th>A / B</th></tr></thead><tbody>${Object.entries(controls).map(([key,label])=>`<tr><th>${escape(label)}</th><td>${result.different_controls.includes(key)||result.confounding_controls.includes(key)?"存在差异":"一致"}</td></tr>`).join("")}</tbody></table></details>
        <p class="hint">${escape(result.alignment)}。${escape(result.metric_method)}。距离为非负量，其均值表示平均距离。</p>
        <div class="orbit-metric-table"><table><thead><tr><th>指标</th><th>有效样本</th><th>均值 / 偏差</th><th>RMSE</th><th>最大绝对值</th><th>共同终点值</th></tr></thead><tbody>${rows}</tbody></table></div>
        <p class="hint">${escape(result.display_sampling)}。RTN 以模拟 B 的 GCRS 状态定义；经度跨 ±180° 断线。</p>
      </div>
      <p data-comparison-time class="hint"></p>
      <div class="orbit-charts">${shown.map(panel => {
        const series = panel.curves.map(([key,label]) => ({source:label,product_id:panel.unit,
          points:c.elapsed_s.map((time,index)=>({elapsed_s:time,time_utc:c.time_utc[index],value:c[key]?.[index],break_before:result.breaks?.[key]?.[index]})),
        }));
        const legend = `<div class="orbit-chart-legend">${series.map((line,index)=>`<span style="border-color:${["#237fae","#c06e30","#7962b1"][index]}">${escape(line.source)}</span>`).join("")}</div>`;
        return `<section>${legend}<svg data-comparison-chart="${panel.key}" viewBox="0 0 800 230" role="img" aria-label="${escape(panel.label)}">${window.OrbitPlots.chartMarkup(c,{...panel,comparison:true,color:"#237fae"},series)}</svg></section>`;
      }).join("")}</div>`;
    const charts = Array.from(container.querySelectorAll("[data-comparison-chart]"));
    const update = index => {
      container.querySelector("[data-comparison-time]").textContent = `比较游标 UTC：${c.time_utc[index]} · 点击任一曲线联动所有比较图`;
      charts.forEach((svg,panelIndex) => {
        svg.querySelector("[data-chart-cursor]")?.setAttribute("d",`M${window.OrbitPlots.chartX(c.elapsed_s,index)},30V185`);
        const value = svg.querySelector("[data-cursor-value]");
        if(value) value.textContent = shown[panelIndex].curves.map(([key,label])=>`${label}: ${format(c[key]?.[index])}`).join("；");
      });
    };
    charts.forEach(svg => svg.addEventListener("click",event => {
      const bounds = svg.getBoundingClientRect();
      const fraction = Math.max(0,Math.min(1,((event.clientX-bounds.left)/bounds.width*800-74)/702));
      update(window.OrbitPlots.nearestIndex(c.elapsed_s,c.elapsed_s[0]+fraction*(c.elapsed_s.at(-1)-c.elapsed_s[0])));
    }));
    update(0);
  }
  window.OrbitComparison = {render,panels};
})();
