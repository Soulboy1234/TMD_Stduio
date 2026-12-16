/* Single-trajectory readouts use only the saved manifest and displayed samples. */
"use strict";
(() => {
  const el = id => document.getElementById(`orbit-${id}`);
  const states = { completed:"已完成", stopped:"提前停止", cancelled:"已取消", failed:"计算失败" };
  const scenarios = { historical:"历史回算", hypothetical:"假设情景", forecast:"预报情景" };
  const reasons = {
    end_time:"到达设定的结束时间", lower_altitude:"达到停止高度下限",
    model_upper_altitude:"达到模型高度上限", user_cancelled:"用户取消",
  };
  const driverLabels = {
    bx:"行星际磁场 X 分量", by:"行星际磁场 Y 分量", bz:"行星际磁场 Z 分量",
    sw_n:"太阳风质子密度", sw_v:"太阳风速度", sw_t:"太阳风质子温度",
  };
  const model = m => m.model_name || (m.model === "synthetic constant" ? "恒定密度" : m.model) || "未记录模型";
  function comparisonModels(runs) {
    const labels = runs.map(model);
    if (labels.length === 2 && labels[0] === labels[1]) return [`${labels[0]} (A)`, `${labels[1]} (B)`];
    return labels;
  }
  const status = m => states[m.status] || m.status || "状态未记录";
  // Keep fractional seconds. Date would silently drop the microseconds in a saved endpoint.
  const utc = value => value ? value.replace("T", " ").replace(/(Z|\+00:00)$/, "") : "未记录";
  const interval = m => `UTC ${utc(m.epoch)} → ${utc(m.actual_end)}`;

  function recordLabel(m, compact = false) {
    const when = compact && m.epoch ? `${m.epoch.slice(0,10)} UTC` : interval(m);
    return [m.name, model(m), compact && m.status === "completed" ? "" : status(m), when].filter(Boolean).join(" · ");
  }
  function list(lines) {
    const ul = document.createElement("ul");
    ul.replaceChildren(...lines.map(line => text("li", line)));
    return ul;
  }
  function text(tag, value, className = "") {
    const node = document.createElement(tag);
    node.className = className;
    node.textContent = value;
    return node;
  }

  // Old and current manifests store warnings as strings. Summarize only known signals,
  // retaining each original entry intact (including semicolons and overlapping UTCs).
  function notes(warnings) {
    const quality = new Map(), other = [], flags = new Set();
    let filled = false, excluded = false;
    for (const line of warnings) {
      const match = line.match(/^(.+?)(：双侧观测线性补缺|：已从1分钟样本剔除| 驱动：)/);
      if (!match) {
        other.push(line);
        continue;
      }
      const [, key, action] = match;
      if (!quality.has(key)) quality.set(key, []);
      quality.get(key).push(line);
      filled ||= action.includes("补缺");
      excluded ||= action.includes("剔除");
      if (action === " 驱动：") {
        for (const flag of line.slice(match[0].length).split("、")) flags.add(flag);
      }
    }
    const alerts = [];
    if (filled) {
      alerts.push("已用插值补齐缺失的环境数据");
      flags.delete("插值");
    }
    if (excluded) alerts.push("已剔除异常点");
    if (flags.size) alerts.push(`驱动标记为${[...flags].join("、")}`);
    if (filled) alerts.push("密度标准差不含补缺误差");
    if (other.some(line => line.includes("可能混叠"))) alerts.push("输出较稀，轨迹和曲线可能混叠");
    if (other.includes("EOP 包含预报值")) alerts.push("地球定向参数含预报值");
    if (other.some(line => line.startsWith("零气动响应"))) alerts.push("初始气动响应为零");
    return {quality, other, alerts};
  }

  function showRun({manifest:m, columns, total, display_sampling}) {
    const warnings = m.warnings || [];
    const {quality, other, alerts} = notes(warnings);
    // Old manifests lack driver_mode. Even uploaded forecasts rely on the user's declaration.
    if (m.scenario === "forecast") alerts.push("未独立核验签发时的驱动可得性");
    const partial = m.partial || ["stopped", "failed", "cancelled"].includes(m.status);
    const reason = m.termination_reason || "";
    const code = reason.split(";")[0];
    const explanation = reasons[code] || reason;
    const shown = columns.elapsed_s.length;
    const count = total ?? m.sample_count;
    const sampling = count > shown ? `游标采样已抽稀（${shown} / ${count} 点）` : `游标可查看 ${shown} 个采样点`;
    if (count > shown) alerts.push(sampling);
    const headline = [
      text("strong", m.name || m.run_id, "orbit-run-name"),
      text("span", [model(m), scenarios[m.scenario] || m.scenario].filter(Boolean).join(" · ")),
      text("span", status(m) + (partial ? " · 部分结果" : ""), "orbit-state"),
      text("span", interval(m), "orbit-interval"),
    ];
    if (reason && code !== "end_time" && code !== "user_cancelled") {
      headline.push(text("span", explanation.length > 120 ? explanation.slice(0,120) + "…（详见运行说明）" : explanation, "orbit-stop-reason"));
    }
    if (alerts.length) headline.push(text("span", alerts.join(" · "), "orbit-quality-note"));
    el("run-info").dataset.state = partial ? "partial" : m.status;
    el("run-info").replaceChildren(...headline);

    const body = [];
    if (reason) body.push(text("p", `结束原因　${explanation}${reason === explanation ? "" : `（${reason}）`}`));
    body.push(text("p", [sampling, display_sampling].filter(Boolean).join(" · ")));
    if (count > shown) body.push(text("p", "显示抽稀不影响逐圈和逐日统计及完整数据导出。", "hint"));
    if (quality.size) {
      body.push(text("h4", "驱动数据处理"));
      if (quality.size > 1) body.push(text("p", "按参数展开查看原始记录。各参数受影响的时刻可能重叠，不能直接相加。", "hint"));
      for (const [key, lines] of quality) {
        const group = document.createElement("details");
        const label = driverLabels[key] ? `${driverLabels[key]}（${key}）` : key;
        group.replaceChildren(text("summary", `${label} · ${lines.length} 条`), list(lines));
        body.push(group);
      }
    }
    if (other.length) body.push(text("h4", "模拟假设与注意事项"), list(other));
    if (m.storage_name) body.push(text("p", `存储名　${m.storage_name}`));
    if (m.run_id) body.push(text("p", `记录 ID　${m.run_id}`));
    el("note-count").textContent = warnings.length ? `（${warnings.length} 条）` : "";
    el("run-content").replaceChildren(...body);
    el("run-content").scrollTop = 0;
  }

  function showPreview(data) {
    if (data.status && data.status !== "completed") {
      el("run-info").replaceChildren(text("span", `${status(data)} · 部分预览`, "orbit-stop-reason"), text("span", data.assumptions));
    } else {
      el("run-info").textContent = data.assumptions;
    }
  }

  function reset() {
    for (const id of ["run-details", "sample-details", "diagnostics-details"]) el(id).open = false;
    for (const id of ["run-info", "note-count", "run-content", "sample-time", "sample",
      "diagnostics-summary", "diagnostics", "error"]) el(id).replaceChildren();
    delete el("run-info").dataset.state;
  }

  function showDiagnostics(d) {
    const stats = [];
    if (Number.isFinite(d.runtime_seconds)) stats.push(`计算耗时 ${d.runtime_seconds.toFixed(2)} 秒`);
    if (d.accepted_steps != null) stats.push(`接受的积分步数 ${d.accepted_steps}`);
    if (d.model_calls != null) stats.push(`模型调用 ${d.model_calls} 次`);
    if (d.orbit_statistics) stats.push(`完整圈数 ${d.orbit_statistics.filter(r => r.complete).length}`);
    el("diagnostics-summary").textContent = stats.join(" · ");
    el("diagnostics").textContent = JSON.stringify(d, null, 2);
  }

  const fields = new Map(window.OrbitPlots.quantities.map(q => [q.key, q]));
  fields.set("area_m2", {label:"迎风面积", unit:"m²"});
  fields.set("cd_area_over_mass_m2_kg", {label:"阻力系数 × 面质比", unit:"m²/kg"});
  const sampleKeys = ["longitude_deg", "latitude_deg", "altitude_m", "density_kg_m3", "density_std_kg_m3",
    "drag_acceleration_m_s2", "semimajor_axis_m", "cumulative_drag_semimajor_drop_m", "relative_speed_m_s",
    "area_m2", "cd_area_over_mass_m2_kg"];

  function showSample(columns, index) {
    el("sample-time").textContent = `UTC ${utc(columns.time_utc[index])}`;
    if (!el("sample-details").open) return;
    const rows = [];
    for (const key of sampleKeys) {
      if (key === "density_std_kg_m3" && !columns[key]) continue;
      const {label, unit} = fields.get(key);
      const value = columns[key]?.[index];
      const row = document.createElement("div");
      row.replaceChildren(text("dt", label), text("dd", Number.isFinite(value) ? `${value} ${unit}` : "不可用"));
      rows.push(row);
    }
    el("sample").replaceChildren(...rows);
  }

  window.OrbitResults = {model, status, comparisonModels, recordLabel, reset, showRun, showPreview, showSample, showDiagnostics};
})();
