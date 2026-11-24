/* ThermoDensity Studio local console. No external assets: the browser talks to 127.0.0.1. */
"use strict";

const $ = (id) => document.getElementById(id);
const S = {
  bootstrap: null,
  results: null,
  job: null,
  page: "simulation",
  map: { scale: "log10", projection: "plate_carree", limits: null, view: "", meta: null },
  compare: { scale: "log10", projection: "plate_carree", view: "" },
  seriesScale: "log",
  manual: null,
  historyRuns: [],
  historySelection: new Set(),
  syncJobs: [],
  syncTable: null,
  syncSelection: null,
  browseResult: null,
  toastTimer: null,
  pollTimer: null,
};

/* ------------------------------------------------------------------ helpers */

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[ch]);
}

async function api(path, body) {
  const options = body === undefined
    ? {}
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const response = await fetch(path, options);
  let data = null;
  try { data = await response.json(); } catch (_) { data = null; }
  if (!response.ok) {
    throw new Error((data && data.error) || `HTTP ${response.status}`);
  }
  return data;
}

function toast(message, isError = false) {
  const box = $("toast");
  box.textContent = message;
  box.classList.toggle("error", isError);
  box.hidden = false;
  clearTimeout(S.toastTimer);
  S.toastTimer = setTimeout(() => { box.hidden = true; }, isError ? 9000 : 5000);
}

function status(message) { $("status").textContent = message; }

function numberOrNull(value) {
  const text = String(value ?? "").trim();
  if (!text) return null;
  const parsed = Number(text);
  return Number.isFinite(parsed) ? parsed : null;
}

function setOptions(select, items, placeholder) {
  const before = select.value;
  select.innerHTML = "";
  if (placeholder) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = placeholder;
    select.appendChild(option);
  }
  for (const item of items) {
    const option = document.createElement("option");
    option.value = item.value;
    option.textContent = item.label;
    select.appendChild(option);
  }
  if ([...select.options].some((option) => option.value === before)) select.value = before;
}

function fillTable(table, columns, rows) {
  const head = columns.map((name) => `<th>${escapeHtml(name)}</th>`).join("");
  const body = rows.map((row) => `<tr>${row.map((cell) => {
    const text = cell === null || cell === undefined ? "" : String(cell);
    return `<td>${escapeHtml(text)}</td>`;
  }).join("")}</tr>`).join("");
  table.innerHTML = `<thead><tr>${head}</tr></thead><tbody>${body}</tbody>`;
}

/* --------------------------------------------------------------------- boot */

async function boot() {
  try {
    const data = await api("/api/bootstrap");
    applyBootstrap(data);
    status("工作区已就绪，可运行模拟或查询历史");
    await resumeJob();
    await refreshResults();
  } catch (error) {
    status("无法连接本地服务");
    toast(`启动失败：${error.message}`, true);
  }
}

function applyBootstrap(data) {
  S.bootstrap = data;
  $("version").textContent = `v${data.version}`;
  $("data-root").textContent = data.data_root;
  $("data-root").title = data.data_root;
  $("log-dir").textContent = data.log_dir;
  $("log-dir").title = data.log_dir;
  $("change-root").disabled = data.pinned;
  $("change-root").title = data.pinned ? "此会话由 THERMODENSITY_DATA_ROOT 指定数据根" : "切换数据根";
  const defaults = data.defaults;
  if (!$("time").value) $("time").value = defaults.time;
  if (!$("series-end").value) $("series-end").value = defaults.series_end;
  if (!$("altitude").value) $("altitude").value = defaults.altitude_km;
  if (!$("series-step").value) $("series-step").value = defaults.series_step_hours;
  if (!$("latitude").value) $("latitude").value = defaults.latitude;
  if (!$("longitude").value) $("longitude").value = defaults.longitude;
  renderModelRows();
  renderModelList();
  fillProducts();
  fillBrowseParameters();
  fillHistoryModels();
  const product = $("sync-product").value;
  fillSyncProducts();
  if (product && [...$("sync-product").options].some((option) => option.value === product)) {
    $("sync-product").value = product;
    syncProductChanged();
  }
  $("sync-auto").checked = data.auto_sync;
  if (!$("browse-start").value) {
    const now = new Date();
    const day = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
    const previous = new Date(day.getTime() - 86400000);
    $("browse-start").value = previous.toISOString().replace(".000Z", "Z");
    $("browse-end").value = day.toISOString().replace(".000Z", "Z");
  }
  if (!$("sync-start").value) {
    $("sync-start").value = $("browse-start").value;
    $("sync-end").value = $("browse-end").value;
  }
  updateOutputVisibility();
  updateBusy();
}

/* ------------------------------------------------------------------- models */

function renderModelRows() {
  const container = $("model-rows");
  const previous = readSimulationModels();
  container.innerHTML = "";
  const models = S.bootstrap.models.filter((model) => model.runnable && model.enabled);
  if (!models.length) {
    container.innerHTML = '<p class="hint">在模型管理中启用一个可运行模型</p>';
    return;
  }
  models.forEach((model, index) => {
    const prior = previous.find((item) => item.model === model.id);
    const row = document.createElement("div");
    row.className = "model-row";
    const altitude = model.altitude
      ? `${model.altitude[0]}–${model.altitude[1]} km`
      : "高度未声明";
    row.innerHTML = `
      <div class="head">
        <input type="checkbox" data-model="${escapeHtml(model.id)}"
          ${prior ? (prior.checked ? "checked" : "") : index === 0 ? "checked" : ""}>
        <strong>${escapeHtml(model.name)}</strong>
        <span class="meta">${escapeHtml(model.status)} · ${escapeHtml(altitude)}</span>
      </div>
      <div class="mode">
        <span class="meta">驱动</span>
        <select data-mode="${escapeHtml(model.id)}"></select>
      </div>
      <div class="options" data-options="${escapeHtml(model.id)}"></div>`;
    container.appendChild(row);
    const select = row.querySelector(`[data-mode="${model.id}"]`);
    for (const mode of model.modes) {
      const option = document.createElement("option");
      option.value = mode;
      option.textContent = S.bootstrap.modes[mode] || mode;
      select.appendChild(option);
    }
    if (prior && model.modes.includes(prior.mode)) select.value = prior.mode;
    const optionBox = row.querySelector(`[data-options="${model.id}"]`);
    for (const [name, values] of Object.entries(model.options || {})) {
      const label = document.createElement("label");
      label.textContent = name === "geomagnetic_activity" ? "地磁活动" : name;
      const combo = document.createElement("select");
      combo.dataset.option = name;
      combo.innerHTML = '<option value="">模型默认</option>' +
        values.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
      label.appendChild(combo);
      optionBox.appendChild(label);
    }
    row.querySelector("[data-model]").addEventListener("change", updateManualVisibility);
    select.addEventListener("change", updateManualVisibility);
  });
}

function readSimulationModels() {
  const rows = [...document.querySelectorAll("#model-rows .model-row")];
  return rows.map((row) => {
    const check = row.querySelector("[data-model]");
    const mode = row.querySelector("[data-mode]");
    const options = {};
    for (const combo of row.querySelectorAll("[data-option]")) {
      if (combo.value) options[combo.dataset.option] = combo.value;
    }
    return {
      model: check.dataset.model,
      checked: check.checked,
      mode: mode.value,
      options,
    };
  });
}

function renderModelList() {
  const list = $("model-list");
  list.innerHTML = "";
  for (const model of S.bootstrap.models) {
    const item = document.createElement("li");
    item.dataset.model = model.id;
    item.className = model.runnable ? "" : "disabled";
    item.innerHTML = `
      <input type="checkbox" ${model.enabled ? "checked" : ""} ${model.runnable ? "" : "disabled"}>
      <span>${escapeHtml(model.name)}</span>
      <span class="badge">${escapeHtml(model.status)}</span>`;
    item.addEventListener("click", (event) => {
      if (event.target.tagName !== "INPUT") showModelDetails(model.id);
    });
    item.querySelector("input").addEventListener("change", async (event) => {
      await toggleModel(model.id, event.target.checked);
    });
    list.appendChild(item);
  }
  const first = S.bootstrap.models[0];
  if (first) showModelDetails(first.id);
}

function showModelDetails(id) {
  for (const item of document.querySelectorAll("#model-list li")) {
    item.classList.toggle("selected", item.dataset.model === id);
  }
  const model = S.bootstrap.models.find((item) => item.id === id);
  if (!model) return;
  $("model-details").textContent = JSON.stringify({
    模型: model.name,
    版本: model.version,
    包: model.package_name,
    包版本: model.package_version,
    "几何高度 km": model.altitude,
    状态: model.status,
    许可: model.license_status,
    验证: model.validation_status,
    代码: model.source_code,
    引用: model.reference,
    驱动提供方: model.driver_provider,
    "原生 Automatic": model.native_automatic,
    模式: model.modes,
    选项: model.options,
    必需驱动: model.required_drivers.map((item) => [item.name, item.unit, item.description]),
    可选驱动: model.optional_drivers.map((item) => [item.name, item.unit, item.description]),
  }, null, 2);
}

async function toggleModel(id, enabled) {
  try {
    applyBootstrap(await api("/api/settings", { model: id, enabled }));
    toast(`${enabled ? "已启用" : "已停用"}模型 ${id}`);
  } catch (error) {
    toast(error.message, true);
  }
}

/* ---------------------------------------------------------------- simulation */

function updateOutputVisibility() {
  const series = $("output").value === "time_series";
  for (const node of document.querySelectorAll(".grid-only")) node.hidden = series;
  for (const node of document.querySelectorAll(".series-only")) node.hidden = !series;
  $("time-label").textContent = series ? "开始时刻 (UTC)" : "模拟时刻 (UTC)";
  $("start").textContent = series ? "计算时间序列" : "开始计算";
  updateManualVisibility();
}

function updateManualVisibility() {
  const manual = readSimulationModels().some((item) => item.checked && item.mode === "manual");
  $("manual-box").hidden = !manual;
}

function simulationPayload() {
  const output = $("output").value;
  const payload = {
    output,
    time: $("time").value.trim(),
    altitude_km: Number($("altitude").value),
    resolution_deg: Number($("resolution").value),
    models: readSimulationModels().filter((item) => item.checked)
      .map((item) => ({ model: item.model, mode: item.mode, options: item.options })),
    synchronize: $("sync").checked,
    quality: {
      allow_provisional: $("q-provisional").checked,
      allow_unknown: $("q-unknown").checked,
      allow_interpolated: $("q-interpolated").checked,
      allow_predicted: $("q-predicted").checked,
    },
    manual: S.manual ? { filename: S.manual.name, content: S.manual.content } : null,
  };
  if (output === "time_series") {
    payload.series = {
      end: $("series-end").value.trim(),
      step_hours: Number($("series-step").value),
      latitude: Number($("latitude").value),
      longitude: Number($("longitude").value),
    };
  }
  return payload;
}

async function startSimulation() {
  try {
    const payload = simulationPayload();
    if (!payload.models.length) throw new Error("请选择一至两个模型");
    if (!payload.time) throw new Error("请填写 UTC 时刻");
    const job = await api("/api/simulation", payload);
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
    status(`失败 · ${error.message}`);
  }
}

function updateBusy() {
  const running = Boolean(S.job && S.job.status === "running");
  for (const id of ["start", "export", "history-open", "history-rerun", "history-details",
    "browse-query", "browse-export", "sync-check", "sync-backfill", "sync-update",
    "sync-retry", "overview-refresh", "change-root"]) {
    const node = $(id);
    if (!node) continue;
    if (id === "change-root") {
      node.disabled = running || Boolean(S.bootstrap && S.bootstrap.pinned);
    } else if (id === "browse-export") {
      node.disabled = running || !S.browseResult;
    } else if (id === "export") {
      node.disabled = running || !S.results || S.results.kind !== "grid";
    } else {
      node.disabled = running;
    }
  }
  $("cancel").disabled = !running;
  $("cancel").textContent = running ? "取消当前任务" : "取消当前任务";
}

function renderJob(job) {
  const percent = job.total > 0 ? Math.min(100, Math.round((job.completed / job.total) * 100)) : null;
  const bar = $("progress-bar");
  if (job.status === "running") {
    if (percent === null) {
      bar.classList.add("indeterminate");
      bar.style.width = "";
    } else {
      bar.classList.remove("indeterminate");
      bar.style.width = `${percent}%`;
    }
    status(`${job.message}${percent === null ? "" : ` · ${percent}%`}`);
  } else {
    bar.classList.remove("indeterminate");
    bar.style.width = job.status === "completed" ? "100%" : "0";
    status(job.status === "completed" ? `${job.message} · ${job.elapsed_seconds}s` : job.message);
  }
  if (job.log && job.log.length) {
    const log = $("log");
    log.textContent = job.log.join("\n");
    log.scrollTop = log.scrollHeight;
  }
  updateBusy();
}

async function trackJob(job) {
  S.job = job;
  renderJob(job);
  schedulePoll(job.id);
}

function schedulePoll(id) {
  clearTimeout(S.pollTimer);
  S.pollTimer = setTimeout(() => pollJob(id), 300);
}

async function pollJob(id) {
  try {
    const data = await api(`/api/job?id=${encodeURIComponent(id)}`);
    if (!data.job) { toast("找不到任务状态", true); return; }
    S.job = data.job;
    renderJob(data.job);
    if (data.job.status === "running") { schedulePoll(id); return; }
    await afterJob(data.job);
  } catch (error) {
    toast(error.message, true);
    updateBusy();
  }
}

async function afterJob(job) {
  if (job.status === "failed") {
    toast(job.error || "任务失败", true);
    return;
  }
  if (job.status === "cancelled") return;
  const kind = job.kind;
  if (["grid", "series", "open", "rerun"].includes(kind)) {
    await refreshResults(kind === "series" ? "series" : "grid");
  } else if (kind === "export") {
    const result = job.result || {};
    $("export-status").textContent = `导出位置 ${result.path} · ${result.count || 0} 个文件`;
    toast(`已导出至 ${result.path}`);
  } else if (kind === "browse") {
    renderBrowse(job.result);
  } else if (kind === "browse_export") {
    toast(`已导出 ${job.result.path}`);
    $("browse-message").textContent = `CSV 已导出：${job.result.path}`;
  } else if (kind === "sync") {
    renderSync(job.result);
    await loadSyncJobs();
  }
}

async function resumeJob() {
  try {
    const data = await api("/api/job");
    if (!data.job) return;
    S.job = data.job;
    renderJob(data.job);
    if (data.job.status === "running") schedulePoll(data.job.id);
  } catch (_) { /* first paint can ignore */ }
}

async function refreshResults(page = "simulation") {
  try {
    S.results = await api(`/api/results?page=${encodeURIComponent(page)}`);
    renderSimulation();
  } catch (error) {
    toast(error.message, true);
  }
}

function renderSimulation() {
  const result = S.results;
  const grid = result && result.kind === "grid";
  const series = result && result.kind === "series";
  $("map-toolbar").hidden = !grid;
  $("series-toolbar").hidden = !series;
  $("view-bar").hidden = !grid;
  $("sample-area").hidden = !grid;
  $("export").hidden = !grid;
  $("map-image").hidden = !grid;
  $("series-image").hidden = !series;
  $("empty-figure").hidden = Boolean(grid || series);
  $("export-status").textContent = "";
  if (grid) {
    fillViewSelect($("view-select"), result.views, S.map.view);
    S.map.view = $("view-select").value;
    $("provenance").hidden = false;
    $("provenance-text").textContent = JSON.stringify((result.records || []).map((record) => ({
      model_name: record.model_name,
      driver_mode: record.driver_mode,
      provider_id: record.provider_id,
      status: record.status,
      cached_from_run_id: record.cached_from_run_id,
      calculation_metadata: record.calculation_metadata,
      inputs: record.inputs,
    })), null, 2);
    loadMap("simulation");
  } else if (series) {
    $("provenance").hidden = false;
    $("provenance-text").textContent = JSON.stringify(result.records || [], null, 2);
    loadSeries();
  } else {
    $("map-diagnostics").textContent = "运行全球模拟或从历史打开结果";
    $("provenance").hidden = true;
    $("provenance-text").textContent = "";
    $("map-image").src = "";
    $("series-image").src = "";
  }
  updateBusy();
}

function fillViewSelect(select, views, preferred) {
  const list = views || [];
  select.innerHTML = list.map((view) =>
    `<option value="${escapeHtml(view.key)}">${escapeHtml(view.label)}</option>`).join("");
  if (preferred && list.some((view) => view.key === preferred)) select.value = preferred;
}

async function loadMap(page) {
  const isComparison = page === "comparison";
  const config = isComparison ? S.compare : S.map;
  const select = isComparison ? $("comparison-view") : $("view-select");
  if (select.value) config.view = select.value;
  const params = new URLSearchParams({
    page,
    view: config.view || "",
    scale: config.scale,
    projection: config.projection,
  });
  if (config.limits) {
    params.set("min", String(config.limits[0]));
    params.set("max", String(config.limits[1]));
  }
  try {
    const data = await api(`/api/map?${params.toString()}`);
    if (isComparison) {
      $("comparison-image").src = data.image;
      $("comparison-image").hidden = false;
      $("comparison-empty").hidden = true;
      $("comparison-diagnostics").textContent = data.diagnostics.join("\n");
      S.compare.meta = data;
    } else {
      $("map-image").src = data.image;
      $("map-image").hidden = false;
      $("empty-figure").hidden = true;
      $("map-diagnostics").textContent = data.diagnostics.join("\n");
      S.map.meta = data;
      if (data.axes && data.axes.length && !$("sample-latitude").value) {
        const box = data.axes[0].bbox;
        const center = sampleCenter(box, data);
        if (center) {
          $("sample-latitude").value = center[0].toFixed(4);
          $("sample-longitude").value = center[1].toFixed(4);
        }
      }
    }
  } catch (error) {
    if (isComparison) {
      $("comparison-image").hidden = true;
      $("comparison-empty").hidden = false;
      $("comparison-diagnostics").textContent = error.message;
    } else {
      $("map-image").hidden = true;
      $("empty-figure").hidden = false;
      $("map-diagnostics").textContent = error.message;
    }
  }
}

function sampleCenter(box, meta) {
  if (!box) return null;
  const x = box[0] + box[2] / 2;
  const y = box[1] + box[3] / 2;
  const lon = -180 + ((x - box[0]) / box[2]) * 360;
  const lat = -90 + ((y - box[1]) / box[3]) * 180;
  if (!Number.isFinite(lon) || !Number.isFinite(lat)) return null;
  return [lat, lon];
}

async function loadSeries() {
  try {
    const data = await api(`/api/series?scale=${encodeURIComponent(S.seriesScale)}`);
    $("series-image").src = data.image;
    $("series-image").hidden = false;
    $("empty-figure").hidden = true;
    $("map-diagnostics").textContent = data.diagnostics.join("\n");
  } catch (error) {
    $("series-image").hidden = true;
    $("empty-figure").hidden = false;
    $("map-diagnostics").textContent = error.message;
  }
}

async function samplePoint(latitude, longitude, page) {
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
    toast("请输入有效纬度和经度", true);
    return;
  }
  try {
    const data = await api("/api/sample", { latitude, longitude });
    const isComparison = page === "comparison";
    const message = isComparison ? $("comparison-sample-message") : $("sample-message");
    const table = isComparison ? $("comparison-table") : $("sample-table");
    message.textContent = data.message;
    table.querySelector("tbody").innerHTML = data.rows.map((row) =>
      `<tr>${row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("");
    table.hidden = false;
  } catch (error) {
    toast(error.message, true);
  }
}

function mapClick(event, page) {
  const isComparison = page === "comparison";
  const image = isComparison ? $("comparison-image") : $("map-image");
  const meta = isComparison ? S.compare.meta : S.map.meta;
  if (!meta || !meta.pick || !meta.axes || !meta.axes.length) {
    toast("当前投影不支持点击采样，请使用经纬度输入", true);
    return;
  }
  const rect = image.getBoundingClientRect();
  const x = ((event.clientX - rect.left) / rect.width) * meta.width;
  const yTop = ((event.clientY - rect.top) / rect.height) * meta.height;
  const y = meta.height - yTop;
  const box = meta.axes.find((axis) =>
    x >= axis.bbox[0] && x <= axis.bbox[0] + axis.bbox[2] &&
    y >= axis.bbox[1] && y <= axis.bbox[1] + axis.bbox[3]);
  if (!box) return;
  const longitude = Math.max(-180, Math.min(180, -180 + ((x - box.bbox[0]) / box.bbox[2]) * 360));
  const latitude = Math.max(-90, Math.min(90, -90 + ((y - box.bbox[1]) / box.bbox[3]) * 180));
  if (isComparison) {
    $("comparison-latitude").value = latitude.toFixed(4);
    $("comparison-longitude").value = longitude.toFixed(4);
  } else {
    $("sample-latitude").value = latitude.toFixed(4);
    $("sample-longitude").value = longitude.toFixed(4);
  }
  samplePoint(latitude, longitude, page);
}

async function exportResults() {
  try {
    const limits = S.map.limits;
    const job = await api("/api/export", {
      scale: S.map.scale,
      projection: S.map.projection,
      limits,
    });
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
  }
}

/* ------------------------------------------------------------------ history */

function fillHistoryModels() {
  const select = $("history-model");
  select.innerHTML = '<option value="">全部模型</option>' +
    S.bootstrap.models.map((model) =>
      `<option value="${escapeHtml(model.id)}">${escapeHtml(model.name)}</option>`).join("");
}

async function loadHistory() {
  try {
    const params = new URLSearchParams();
    if ($("history-model").value) params.set("model", $("history-model").value);
    if ($("history-task").value.trim()) params.set("task", $("history-task").value.trim());
    const data = await api(`/api/history?${params.toString()}`);
    S.historyRuns = data.runs;
    S.historySelection.clear();
    const body = $("history-table").querySelector("tbody");
    body.innerHTML = data.runs.map((run, index) => `
      <tr data-index="${index}">
        <td class="pick"><input type="checkbox" data-run="${escapeHtml(run.run_id)}"></td>
        <td>${escapeHtml(run.model_name)}</td>
        <td>${escapeHtml(run.time_utc)}</td>
        <td>${escapeHtml(run.altitude_km)}</td>
        <td>${escapeHtml(run.driver_mode)}</td>
        <td>${escapeHtml(run.status)}</td>
        <td>${escapeHtml(run.task_id || "")}</td>
        <td>${escapeHtml(run.run_id)}</td>
      </tr>`).join("");
    body.querySelectorAll("input[data-run]").forEach((box) => {
      box.addEventListener("change", () => selectHistory(box));
    });
    if (!data.runs.length) {
      body.innerHTML = '<tr><td colspan="8">没有符合条件的运行记录</td></tr>';
    }
  } catch (error) {
    toast(error.message, true);
  }
}

function selectHistory(box) {
  const run = S.historyRuns.find((item) => item.run_id === box.dataset.run);
  if (box.checked) {
    if (S.historySelection.size >= 2) {
      box.checked = false;
      toast("最多选择两条运行记录", true);
      return;
    }
    const first = [...S.historySelection][0];
    if (first && first.task_id !== run.task_id) {
      box.checked = false;
      toast("请选择同一任务下的两个模型或一条运行", true);
      return;
    }
    S.historySelection.add(run);
  } else {
    S.historySelection.delete(run);
  }
  for (const row of $("history-table").querySelectorAll("tbody tr")) {
    const input = row.querySelector("input[data-run]");
    row.classList.toggle("selected", Boolean(input && input.checked));
  }
}

function selectedRunIds() {
  return [...S.historySelection].map((run) => run.run_id);
}

async function historyAction(kind) {
  const ids = selectedRunIds();
  if (!ids.length) { toast("请选择一至两个运行记录", true); return; }
  try {
    if (kind === "details") {
      const data = await api("/api/history/details", { run_ids: ids });
      $("history-details-text").textContent = JSON.stringify(data.details, null, 2);
      return;
    }
    const job = await api(kind === "open" ? "/api/history/open" : "/api/history/rerun", { run_ids: ids });
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
  }
}

/* ----------------------------------------------------------------- overview */

async function loadOverview() {
  try {
    const data = await api("/api/overview");
    $("overview-message").textContent = data.message;
    fillTable($("overview-stored"), data.stored.columns, data.stored.rows);
    fillTable($("overview-coverage"), data.coverage.columns, data.coverage.rows);
    $("overview-models").textContent = data.models.join("\n");
    $("overview-recent").textContent = data.recent.join("\n");
  } catch (error) {
    toast(error.message, true);
  }
}

/* -------------------------------------------------------------------- browse */

function fillProducts() {
  const products = S.bootstrap.products;
  const sources = [...new Set(products.map((product) => product.source))].sort();
  setOptions($("browse-source"), sources.map((source) => ({ value: source, label: source })), "全部来源");
  refreshBrowseProducts();
  const cadences = [...new Set(products.map((product) => product.cadence_seconds))].sort((a, b) => a - b);
  setOptions($("browse-cadence"),
    cadences.map((value) => ({ value: String(value), label: `${value} s` })), "全部分辨率");
}

function refreshBrowseProducts() {
  const source = $("browse-source").value;
  const products = S.bootstrap.products.filter((product) => !source || product.source === source);
  setOptions($("browse-product"),
    products.map((product) => ({ value: product.product_id, label: product.product_id })), "全部产品");
}

function fillBrowseParameters() {
  const select = $("browse-parameters");
  select.innerHTML = S.bootstrap.fields.map((field) =>
    `<option value="${escapeHtml(field.name)}">${escapeHtml(field.name)} · ${escapeHtml(field.unit)}</option>`)
    .join("");
}

async function startBrowse() {
  try {
    const payload = {
      start: $("browse-start").value.trim(),
      end: $("browse-end").value.trim(),
      source: $("browse-source").value || null,
      product_id: $("browse-product").value || null,
      cadence_seconds: $("browse-cadence").value || null,
      parameters: [...$("browse-parameters").selectedOptions].map((option) => option.value),
    };
    const job = await api("/api/browse", payload);
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
  }
}

function renderBrowse(result) {
  S.browseResult = result;
  $("browse-message").textContent = result.message;
  if (result.image) {
    $("browse-image").src = result.image;
    $("browse-image").hidden = false;
  } else {
    $("browse-image").hidden = true;
  }
  fillTable($("browse-table"), result.columns, result.rows);
  updateBusy();
}

async function exportBrowse() {
  if (!S.browseResult) { toast("请先查询本地记录", true); return; }
  try {
    trackJob(await api("/api/browse/export", {}));
  } catch (error) {
    toast(error.message, true);
  }
}

/* ---------------------------------------------------------------------- sync */

function fillSyncProducts() {
  const select = $("sync-product");
  select.innerHTML = S.bootstrap.products.map((product) =>
    `<option value="${escapeHtml(product.source)}|${escapeHtml(product.product_id)}">` +
    `${escapeHtml(product.source)} / ${escapeHtml(product.product_id)}</option>`).join("");
  syncProductChanged();
}

function currentSyncProduct() {
  const value = $("sync-product").value;
  const [source, productId] = value.split("|");
  return S.bootstrap.products.find((product) =>
    product.source === source && product.product_id === productId);
}

function syncProductChanged() {
  const product = currentSyncProduct();
  if (!product) return;
  $("sync-detail").textContent =
    `原始分辨率 ${product.cadence_seconds} 秒 · 参数 ${product.parameters.join(", ")}`;
  $("sync-source-enabled").checked = !S.bootstrap.disabled_sources.includes(product.source);
}

async function toggleSource(enabled) {
  const product = currentSyncProduct();
  if (!product) return;
  try {
    applyBootstrap(await api("/api/settings", { source: product.source, enabled }));
    syncProductChanged();
  } catch (error) {
    toast(error.message, true);
  }
}

async function startSync(mode) {
  const product = currentSyncProduct();
  if (!product) { toast("请选择数据产品", true); return; }
  try {
    const job = await api("/api/sync", {
      source: product.source,
      product_id: product.product_id,
      start: $("sync-start").value.trim(),
      end: $("sync-end").value.trim(),
      mode,
    });
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
    $("sync-result").textContent = error.message;
  }
}

function renderSync(result) {
  $("sync-result").textContent = (result.lines || []).join("\n");
  if (result.image) {
    $("sync-image").src = result.image;
    $("sync-image").hidden = false;
  } else {
    $("sync-image").hidden = true;
  }
  if (result.jobs) {
    S.syncTable = result.jobs;
    buildSyncStatusFilter(result.jobs);
    fillSyncJobs();
  }
  if (result.failed && result.failed.length) {
    toast(`${result.failed.length} 个下载任务失败 · ${result.failed[0]}`, true);
  } else if (result.complete === false) {
    status("仍有缺口 · 见覆盖详情");
  }
}

function buildSyncStatusFilter(table) {
  const select = $("sync-status");
  if (select.options.length > 1) return;
  const index = table.columns.indexOf("状态");
  const statuses = [...new Set(table.rows.map((row) => row[index]).filter(Boolean))];
  select.innerHTML = '<option value="">全部</option>' +
    statuses.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
}

function fillSyncJobs() {
  const table = S.syncTable;
  if (!table) return;
  const status = $("sync-status").value;
  const statusIndex = table.columns.indexOf("状态");
  const rows = table.rows
    .map((cells) => {
      const record = {};
      table.columns.forEach((column, index) => { record[column] = cells[index]; });
      return { cells, record };
    })
    .filter((item) => !status || item.record["状态"] === status);
  const head = table.columns.map((name) => `<th>${escapeHtml(name)}</th>`).join("");
  const body = rows.map((item, index) =>
    `<tr data-index="${index}">${item.cells.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("");
  $("sync-jobs").innerHTML = `<thead><tr>${head}</tr></thead><tbody>${body}</tbody>`;
  for (const tr of $("sync-jobs").querySelectorAll("tbody tr")) {
    tr.addEventListener("click", () => {
      S.syncSelection = rows[Number(tr.dataset.index)].record;
      $("sync-job-details").textContent = JSON.stringify(S.syncSelection, null, 2);
      for (const other of $("sync-jobs").querySelectorAll("tbody tr")) {
        other.classList.toggle("selected", other === tr);
      }
    });
  }
  if (statusIndex < 0) return;
}

async function loadSyncJobs() {
  try {
    const table = await api("/api/sync/jobs");
    S.syncTable = table;
    buildSyncStatusFilter(table);
    fillSyncJobs();
  } catch (error) {
    toast(error.message, true);
  }
}

async function retrySelectedJob() {
  const record = S.syncSelection;
  if (!record) { toast("请先选择失败、取消或中断的下载记录", true); return; }
  const status = record["状态"];
  if (!["failed", "cancelled", "interrupted"].includes(status)) {
    toast("所选记录不是可重试状态", true);
    return;
  }
  try {
    const job = await api("/api/sync", {
      source: record["来源"],
      product_id: record["产品"],
      start: record["开始 UTC"],
      end: record["结束 UTC"],
      mode: "manual",
    });
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
  }
}

async function prepareSetWindows() {
  try {
    const data = await api("/api/sync/windows", { time: $("time").value.trim() });
    const target = data.windows.find((item) =>
      item.source === "jb2008" && item.product_id === "SOLFSMY.TXT");
    if (!target) throw new Error("找不到 JB2008 的 SET 产品窗口");
    showPage("sync");
    const option = [...$("sync-product").options].find((item) =>
      item.value === "jb2008|SOLFSMY.TXT");
    if (option) { $("sync-product").value = option.value; syncProductChanged(); }
    $("sync-start").value = target.start;
    $("sync-end").value = target.end;
    $("sync-result").textContent =
      "分别选择 SOLFSMY.TXT 和 DTCFILE.TXT，点击补齐缺口。各产品的 UTC 区间按当前模拟时刻和模型驱动规则预填。";
    toast("已切换到 SET 数据准备，请依次补齐两种产品");
  } catch (error) {
    toast(error.message, true);
  }
}

/* ---------------------------------------------------------------- navigation */

function showPage(page) {
  S.page = page;
  for (const button of document.querySelectorAll("#nav button")) {
    button.classList.toggle("active", button.dataset.page === page);
  }
  for (const section of document.querySelectorAll(".page")) {
    section.classList.toggle("active", section.id === `page-${page}`);
  }
  if (page === "history") loadHistory();
  if (page === "overview") loadOverview();
  if (page === "sync") loadSyncJobs();
  if (page === "comparison") loadComparison();
  if (page === "simulation") {
    if (S.results && S.results.kind === "grid") loadMap("simulation");
    if (S.results && S.results.kind === "series") loadSeries();
  }
}

async function loadComparison() {
  try {
    const data = await api("/api/results?page=comparison");
    S.comparison = data;
    fillViewSelect($("comparison-view"), data.views, S.compare.view);
    if (!data.views || !data.views.length) {
      $("comparison-image").hidden = true;
      $("comparison-empty").hidden = false;
      $("comparison-diagnostics").textContent = data.kind === "grid"
        ? "比较需要同一网格、时刻和高度下的两份可对齐结果"
        : "运行两个模型的全球模拟，或从历史打开同一任务的两条运行";
      return;
    }
    S.compare.view = $("comparison-view").value;
    $("comparison-image").hidden = false;
    $("comparison-empty").hidden = true;
    await loadMap("comparison");
  } catch (error) {
    $("comparison-diagnostics").textContent = error.message;
  }
}

/* ------------------------------------------------------------------ actions */

function bindEvents() {
  for (const button of document.querySelectorAll("#nav button")) {
    button.addEventListener("click", () => showPage(button.dataset.page));
  }
  $("output").addEventListener("change", () => {
    updateOutputVisibility();
    if (S.results) renderSimulation();
  });
  $("start").addEventListener("click", startSimulation);
  $("cancel").addEventListener("click", async () => {
    if (!S.job || S.job.status !== "running") return;
    try { renderJob(await api("/api/job/cancel", { id: S.job.id })); } catch (error) { toast(error.message, true); }
  });
  $("manual-file").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) { S.manual = null; $("manual-name").textContent = "未选择驱动文件"; return; }
    S.manual = { name: file.name, content: await file.text() };
    $("manual-name").textContent = `${file.name} · ${(file.size / 1024).toFixed(1)} KiB`;
    $("manual-preview-text").hidden = true;
  });
  $("manual-preview").addEventListener("click", async () => {
    if (!S.manual) { toast("请先选择驱动 JSON", true); return; }
    try {
      const payload = simulationPayload();
      const data = await api("/api/manual/preview", payload);
      $("manual-preview-text").textContent = data.preview;
      $("manual-preview-text").hidden = false;
      status("Manual 驱动校验通过");
    } catch (error) {
      $("manual-preview-text").textContent = error.message;
      $("manual-preview-text").hidden = false;
      toast(error.message, true);
    }
  });
  $("set-link").addEventListener("click", prepareSetWindows);

  $("map-scale").addEventListener("change", () => { S.map.scale = $("map-scale").value; });
  $("map-projection").addEventListener("change", () => { S.map.projection = $("map-projection").value; });
  $("series-scale").addEventListener("change", () => { S.seriesScale = $("series-scale").value; loadSeries(); });
  $("manual-limits").addEventListener("change", () => {
    $("limit-min").disabled = !$("manual-limits").checked;
    $("limit-max").disabled = !$("manual-limits").checked;
  });
  $("apply-style").addEventListener("click", () => {
    S.map.scale = $("map-scale").value;
    S.map.projection = $("map-projection").value;
    if ($("manual-limits").checked) {
      S.map.limits = [numberOrNull($("limit-min").value), numberOrNull($("limit-max").value)];
      if (S.map.limits[0] === null || S.map.limits[1] === null) {
        toast("手动色标需填写上下限", true);
        S.map.limits = null;
        return;
      }
    } else {
      S.map.limits = null;
    }
    loadMap("simulation");
  });
  $("view-select").addEventListener("change", () => {
    S.map.view = $("view-select").value;
    loadMap("simulation");
  });
  $("sample-query").addEventListener("click", () => samplePoint(
    Number($("sample-latitude").value), Number($("sample-longitude").value), "simulation"));
  $("map-image").addEventListener("click", (event) => mapClick(event, "simulation"));
  $("export").addEventListener("click", exportResults);

  $("comparison-view").addEventListener("change", () => {
    S.compare.view = $("comparison-view").value;
    loadMap("comparison");
  });
  $("comparison-apply").addEventListener("click", () => {
    S.compare.scale = $("comparison-scale").value;
    S.compare.projection = $("comparison-projection").value;
    loadMap("comparison");
  });
  $("comparison-sample").addEventListener("click", () => samplePoint(
    Number($("comparison-latitude").value), Number($("comparison-longitude").value), "comparison"));
  $("comparison-image").addEventListener("click", (event) => mapClick(event, "comparison"));

  $("history-refresh").addEventListener("click", loadHistory);
  $("history-details").addEventListener("click", () => historyAction("details"));
  $("history-open").addEventListener("click", () => historyAction("open"));
  $("history-rerun").addEventListener("click", () => historyAction("rerun"));
  $("history-model").addEventListener("change", loadHistory);
  $("history-task").addEventListener("keydown", (event) => { if (event.key === "Enter") loadHistory(); });

  $("overview-refresh").addEventListener("click", loadOverview);

  $("browse-source").addEventListener("change", refreshBrowseProducts);
  $("browse-query").addEventListener("click", startBrowse);
  $("browse-export").addEventListener("click", exportBrowse);

  $("sync-product").addEventListener("change", syncProductChanged);
  $("sync-source-enabled").addEventListener("change", () => toggleSource($("sync-source-enabled").checked));
  $("sync-auto").addEventListener("change", async () => {
    try {
      applyBootstrap(await api("/api/settings", { auto_sync: $("sync-auto").checked }));
    } catch (error) { toast(error.message, true); }
  });
  $("sync-check").addEventListener("click", () => startSync("offline"));
  $("sync-backfill").addEventListener("click", () => startSync("online"));
  $("sync-update").addEventListener("click", () => startSync("manual"));
  $("sync-retry").addEventListener("click", retrySelectedJob);
  $("sync-refresh").addEventListener("click", loadSyncJobs);
  $("sync-status").addEventListener("change", fillSyncJobs);

  $("toggle-log").addEventListener("click", () => {
    $("log").hidden = !$("log").hidden;
  });
  $("change-root").addEventListener("click", async () => {
    const current = S.bootstrap ? S.bootstrap.data_root : "";
    const value = window.prompt("输入新的数据根绝对路径", current);
    if (!value || value.trim() === current) return;
    try {
      applyBootstrap(await api("/api/workspace", { data_root: value.trim() }));
      S.results = null;
      renderSimulation();
      toast("已切换数据根");
    } catch (error) {
      toast(error.message, true);
    }
  });
  $("quit").addEventListener("click", async () => {
    if (!window.confirm("退出后本地服务会停止，页面需重新启动应用才能使用。确认退出？")) return;
    try { await api("/api/shutdown", {}); } catch (_) { /* server may close first */ }
    document.body.innerHTML =
      '<main style="padding:48px;font-family:system-ui"><h1>本地服务已停止</h1>' +
      '<p>可以关闭此页面。重新双击启动快捷方式即可再次打开控制台。</p></main>';
  });
}

bindEvents();
boot();
