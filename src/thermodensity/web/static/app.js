/* ThermoDensity Studio local console. No external assets: the browser talks to 127.0.0.1. */
"use strict";

const $ = (id) => document.getElementById(id);
const obsoleteWorkspace = "已忽略原工作区的响应";
const S = {
  bootstrap: null,
  results: null,
  job: null,
  cancelRequestedId: null,
  page: "simulation",
  settingsTab: "overview",
  map: { scale: "log10", projection: "plate_carree", limits: null, view: "", meta: null, sampleInitialized: false },
  globe: { panels: {}, runtime: null },
  compare: {
    scale: "log10",
    projection: "plate_carree",
    view: "",
    kind: "grid",
    a: "",
    b: "",
    series: [],
    section: [],
    seriesA: "",
    seriesB: "",
    sectionA: "",
    sectionB: "",
    seriesQuantity: "density",
    sectionQuantity: "density",
    seriesScale: "log",
    sectionScale: "log10",
    seriesView: "overlay",
    sectionView: "panels",
    meta: null,
  },
  seriesScale: "log",
  sectionScale: "log10",
  manual: null,
  syncTable: null,
  syncSelection: null,
  syncOverview: null,
  coverageSeq: 0,
  browseResult: null,
  browseRevision: 0,
  browseView: null,
  browseProbeSeq: 0,
  perturb: null,
  perturbView: null,
  perturbHover: null,
  toastTimer: null,
  pollTimer: null,
  pollFailures: 0,
  pollingId: null,
};

/* ------------------------------------------------------------------ helpers */

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[ch]);
}

async function api(path, body, signal) {
  const options = body === undefined
    ? { cache: "no-store" }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const workspace = S.bootstrap?.workspace_id;
  if (workspace) options.headers = {...options.headers, "X-Workspace-Id": workspace};
  if (signal) options.signal = signal;
  const response = await fetch(path, options);
  let data = null;
  try { data = await response.json(); } catch (_) { data = null; }
  if (workspace && workspace !== S.bootstrap?.workspace_id) {
    throw new DOMException(obsoleteWorkspace, "AbortError");
  }
  if (!response.ok) {
    const error = new Error((data && data.error) || `HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return data;
}

function toast(message, isError = false) {
  if (message === obsoleteWorkspace) return;
  const box = $("toast");
  box.textContent = message;
  box.classList.toggle("error", isError);
  box.hidden = false;
  clearTimeout(S.toastTimer);
  S.toastTimer = setTimeout(() => { box.hidden = true; }, isError ? 9000 : 5000);
}

function status(message, state = S.job?.status || "ready") {
  const label = $("status");
  label.textContent = message;
  label.dataset.state = state;
}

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

/* Per-point arrays are summarized on the server; this cap is a second guard so
   an oversized text node can never stall layout again (a 41 MB payload used to
   freeze the tab). 超出上限时明确写出截断，不静默丢内容。 */
const MAX_CODE_CHARS = 200000;

function setCodeText(node, text) {
  if (!node) return;
  const value = String(text ?? "");
  if (value.length <= MAX_CODE_CHARS) {
    node.textContent = value;
    return;
  }
  node.textContent = `${value.slice(0, MAX_CODE_CHARS)}\n\n…（已截断，仅显示前 ` +
    `${MAX_CODE_CHARS.toLocaleString("zh-CN")} 个字符；完整记录见运行历史或导出文件）`;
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
    status("无法连接本地服务", "offline");
    toast(`启动失败：${error.message}`, true);
  }
}

function applyBootstrap(data) {
  const firstLoad = !S.bootstrap;
  if(S.bootstrap && S.bootstrap.workspace_id!==data.workspace_id){
    densityDrivers.reset(true);
    clearLegacyManual();
  }
  S.bootstrap = data;
  window.OrbitUI?.workspace(data);
  window.ResultControls?.refresh();
  $("version").textContent = `v${data.version}`;
  $("data-root").textContent = data.data_root;
  $("data-root").title = data.data_root;
  $("log-dir").textContent = data.log_dir;
  $("log-dir").title = data.log_dir;
  $("change-root").disabled = data.pinned;
  $("change-root").title = data.pinned ? "此会话由 THERMODENSITY_DATA_ROOT 指定数据根" : "切换数据根";
  const defaults = data.defaults;
  for (const id of ["time", "browse-start", "sync-window-start"]) {
    if (!$(id).value) $(id).value = defaults.time;
  }
  for (const id of ["series-end", "browse-end", "sync-window-end"]) {
    if (!$(id).value) $(id).value = defaults.series_end;
  }
  if (!$("altitude").value) $("altitude").value = defaults.altitude_km;
  if (!$("series-step").value) $("series-step").value = defaults.series_step_hours;
  if (firstLoad) {
    for (const axis of ["latitude", "longitude"]) {
      for (const input of [$(axis), $("section-" + axis)]) {
        if (!input.validity.badInput && !input.value) input.value = defaults[axis];
      }
    }
  }
  renderModelRows();
  renderModelList();
  fillProducts();
  fillBrowseParameters();
  fillHistoryModels();
  fillSyncSources();
  $("sync-auto").checked = data.auto_sync;
  if (S.syncOverview) {
    for (const item of S.syncOverview.sources) {
      item.enabled = !data.disabled_sources.includes(item.source);
    }
    renderSyncOverview(S.syncOverview);
  } else {
    syncSourceChanged();
  }
  updateOutputVisibility();
  updateBusy();
  if (S.page === "sync") loadSyncOverview();
}

/* ------------------------------------------------------------------- models */

// Keep the label and its help button separate so help never changes the selection.
function modelSelect(parent, modelIndex, modelName, title) {
  const field = document.createElement("div");
  field.className = "model-field";
  const id = `model-select-${modelIndex}-${parent.childElementCount}`;
  field.innerHTML = `
    <div class="field-name">
      <label for="${id}">${escapeHtml(title)}</label>
      <button type="button" class="help-trigger" aria-label="${escapeHtml(modelName)} ${escapeHtml(title)}说明" aria-describedby="${id}-help"></button>
    </div>
    <select id="${id}" aria-describedby="${id}-help"></select>
    <p id="${id}-help" hidden></p>`;
  parent.appendChild(field);
  const trigger = field.querySelector("button");
  const help = field.querySelector("p");
  return {
    field,
    select: field.querySelector("select"),
    setHelp(text) {
      help.textContent = text;
      trigger.hidden = !text;
    },
  };
}

function renderModelRows() {
  const container = $("model-rows");
  const previous = readSimulationModels();
  container.innerHTML = "";
  const models = S.bootstrap.models.filter((model) => model.runnable && model.enabled);
  if (!models.length) {
    container.innerHTML = '<p class="hint">在模型管理中启用一个可运行模型</p>';
  }
  models.forEach((model, index) => {
    const prior = previous.find((item) => item.model === model.id);
    const tmd = model.id === "tmd_resnet";
    const status = window.ModelOptions.status(model.status);
    const checked = prior ? prior.checked : index === 0;
    const altitude = model.altitude
      ? `${model.altitude[0]}–${model.altitude[1]} km`
      : "高度未声明";
    const row = document.createElement("div");
    row.className = "model-row";
    row.innerHTML = `
      <label class="model-head">
        <input type="checkbox" data-model="${escapeHtml(model.id)}" ${checked ? "checked" : ""}>
        <span class="model-name">${escapeHtml(model.name)}</span>
        <span class="meta">${escapeHtml(status)} · ${escapeHtml(altitude)}</span>
      </label>
      <div class="model-body"></div>`;
    container.appendChild(row);
    const body = row.querySelector(".model-body");
    const modeField = modelSelect(body, index, model.name, "驱动模式");
    const select = modeField.select;
    select.dataset.mode = model.id;
    select.setAttribute("aria-label", `${model.name} 驱动模式`);
    for (const mode of model.modes) {
      const option = document.createElement("option");
      option.value = mode;
      const label = tmd && window.ModelOptions.tmdModes[mode];
      option.textContent = label || S.bootstrap.modes[mode] || mode;
      select.appendChild(option);
    }
    if (prior && model.modes.includes(prior.mode)) select.value = prior.mode;
    else if (model.modes.includes(model.default_mode)) select.value = model.default_mode;
    const databaseFields = [];
    const syncModeHelp = () => {
      for (const field of databaseFields) field.hidden = select.value !== "database";
      const text = (S.bootstrap.mode_help || {})[select.value] || "";
      const note = (model.mode_notes || {})[select.value] || "";
      modeField.setHelp(tmd ? note : [text, note && `本模型：${note}`].filter(Boolean).join("\n"));
    };
    const choices = { ...model.options };
    if (tmd && model.driver_interpolations?.includes("minute_linear")) {
      choices.driver_interpolation = model.driver_interpolations;
    }
    const names = Object.keys(choices);
    if (tmd) {
      const order = window.ModelOptions.tmdOrder;
      const rank = name => order.includes(name) ? order.indexOf(name) : order.length;
      names.sort((a, b) => rank(a) - rank(b));
    }
    for (const name of names) {
      const values = choices[name];
      if (!values?.length) continue;
      const helpData = model.option_help?.[name] || {};
      const title = helpData.title || ({
        latitude_convention: "内核纬度", geomagnetic_activity: "地磁活动", time_sampling: "模型时间取样",
      })[name] || name;
      const optionField = modelSelect(body, index, model.name, title);
      const combo = optionField.select;
      const sampling = name === "driver_interpolation";
      if (sampling) combo.dataset.driverInterpolation = model.id;
      else combo.dataset.option = name;
      if (tmd && (sampling || name === "current_gap")) databaseFields.push(optionField.field);
      const labels = helpData.labels || ({
        latitude_convention: {geodetic: "大地纬度", geocentric: "地心纬度（敏感性分析）"},
        time_sampling: {strict: "严格整秒", previous_second: "使用当前整秒（时间差小于 1 秒）"},
      })[name] || {};
      const preferred = sampling ? model.default_database_interpolation : (tmd ? helpData.default : "");
      if (!preferred) combo.add(new Option(helpData.default_label || "模型默认", ""));
      for (const value of values) {
        const label = window.ModelOptions.label(value, { ...helpData, labels }, preferred);
        combo.add(new Option(label, value));
      }
      const previousValue = sampling ? prior?.driver_interpolation : prior?.options[name];
      combo.value = values.includes(previousValue) ? previousValue : preferred || "";
      const syncOptionHelp = () => {
        const texts = helpData.values || {};
        let text = "";
        if (combo.value) {
          text = texts[combo.value] || helpData.description || "";
        } else if (helpData.default_text) {
          text = helpData.default_text;
        } else if (helpData.default && texts[helpData.default]) {
          text = `模型默认 = ${helpData.default}。${texts[helpData.default]}`;
        }
        optionField.setHelp(text);
      };
      combo.addEventListener("change", syncOptionHelp);
      syncOptionHelp();
    }
    const check = row.querySelector("[data-model]");
    const showConfig = () => {
      row.classList.toggle("selected", check.checked);
      body.hidden = !check.checked;
    };
    check.addEventListener("change", () => {
      showConfig();
      updateManualVisibility();
    });
    select.addEventListener("change", () => {
      syncModeHelp();
      updateManualVisibility();
    });
    syncModeHelp();
    showConfig();
  });
  updateManualVisibility();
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
      driver_interpolation: row.querySelector("[data-driver-interpolation]")?.value,
      options,
    };
  });
}

function renderModelList() {
  const list = $("model-list");
  const selected = list.querySelector(".selected")?.dataset.model;
  list.replaceChildren();
  for (const model of S.bootstrap.models) {
    const item = document.createElement("li");
    item.dataset.model = model.id;
    item.className = model.runnable ? "" : "disabled";
    item.innerHTML = `
      <input type="checkbox" aria-label="启用 ${escapeHtml(model.name)}"
        ${model.enabled ? "checked" : ""} ${model.runnable ? "" : "disabled"}>
      <button type="button" aria-controls="model-summary">
        <span>${escapeHtml(model.name)}</span>
        <span class="badge">${escapeHtml(window.ModelOptions.status(model.status))}</span>
      </button>`;
    item.querySelector("button").addEventListener("click", () => showModelDetails(model.id));
    item.querySelector("input").addEventListener("change", async (event) => {
      await toggleModel(model.id, event.target.checked);
    });
    list.appendChild(item);
  }
  const first = S.bootstrap.models.find(model => model.id === selected) || S.bootstrap.models[0];
  if (first) showModelDetails(first.id);
}

function showModelDetails(id) {
  for (const item of document.querySelectorAll("#model-list li")) {
    item.classList.toggle("selected", item.dataset.model === id);
    item.querySelector("button").setAttribute("aria-pressed", String(item.dataset.model === id));
  }
  const model = S.bootstrap.models.find((item) => item.id === id);
  if (!model) return;
  const metrics = [
    ["版本", model.version],
    ["适用高度", model.altitude ? model.altitude.join("–") + " km" : "未声明"],
    ["驱动模式", model.modes.join(" · ")],
    ["软件包", [model.package_name, model.package_version].filter(Boolean).join(" ")],
    ["验证状态", window.ModelOptions.note(model.validation_status)],
    ["使用许可", window.ModelOptions.note(model.license_status)],
    ["参考文献", model.reference],
  ];
  const drivers = [
    ["必需驱动", model.required_drivers],
    ["可选驱动", model.optional_drivers],
  ];
  const statusText = [window.ModelOptions.status(model.status)];
  if (model.runnable) statusText.push(model.enabled ? "已启用" : "已停用");
  $("model-summary").innerHTML = `
    <h3>${escapeHtml(model.name)}</h3>
    <p class="hint">${escapeHtml(statusText.join(" · "))}</p>
    <dl>${metrics.map(([label, value]) =>
      `<dt>${label}</dt><dd>${escapeHtml(value || "未声明")}</dd>`).join("")}
    ${drivers.map(([label, fields]) => `<dt>${label}</dt><dd>${fields.map(field =>
      `<span class="driver-unit" title="${escapeHtml(field.description)}">${escapeHtml(field.name)} ${escapeHtml(field.unit)}</span>`
    ).join(" ") || "无"}</dd>`).join("")}</dl>`;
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
    window.OrbitUI?.modelsChanged();
    toast(`${enabled ? "已启用" : "已停用"}模型 ${id}`);
  } catch (error) {
    renderModelList();
    toast(error.message, true);
  }
}

/* ---------------------------------------------------------------- simulation */

function setFieldActive(node, active) {
  node.classList.toggle("inactive", !active);
  for (const field of node.querySelectorAll("input, select, textarea")) field.disabled = !active;
}

function updateOutputVisibility() {
  const output = $("output").value;
  const grid = output === "global_grid";
  const series = output === "time_series";
  const latitudeTime = output === "latitude_time";
  const longitudeTime = output === "longitude_time";
  const section = latitudeTime || longitudeTime;
  const timeRange = series || section;
  for (const node of document.querySelectorAll(".grid-only")) setFieldActive(node, grid);
  for (const node of document.querySelectorAll(".point-only")) setFieldActive(node, series);
  for (const node of document.querySelectorAll(".time-range-only")) setFieldActive(node, timeRange);
  for (const node of document.querySelectorAll(".section-only")) setFieldActive(node, section);
  for (const node of document.querySelectorAll(".latitude-time-only")) setFieldActive(node, latitudeTime);
  for (const node of document.querySelectorAll(".longitude-time-only")) setFieldActive(node, longitudeTime);
  $("time-label").textContent = timeRange ? "起始时间 (UTC)" : "模拟时刻 (UTC)";
  const timing = timeRange
    ? "起止时刻都参与采样，时间差须能被步长整除，单次最多 10,000 个时刻。"
    : "在指定的 UTC 时刻计算全球网格。";
  $("time-hint").textContent = timing + "当天观测可能不全。如需完整观测，请选更早的日期。";
  if (series) {
    $("space-hint").textContent = "用 WGS84 地理纬度、经度和几何高度指定固定位置。纬度或经度留空时，该项取 0°。";
  } else if (latitudeTime) {
    $("space-hint").textContent = "每个时刻沿固定经度计算一条纬度剖面，格点按所选分辨率覆盖 −90° 至 +90°。";
  } else if (longitudeTime) {
    $("space-hint").textContent = "每个时刻沿固定纬度计算一条经度剖面，格点按所选分辨率覆盖 −180° 至 +180°。";
  } else {
    $("space-hint").textContent = "在同一几何高度按所选经纬度间隔计算全球网格。角度越小，格点越密，计算量越大。";
  }
  $("start").textContent = series ? "计算时间序列" : section ? "计算时变剖面" : "开始计算";
  updateManualVisibility();
}

let densityDrivers;
const manualControls = [
  "altitude", "resolution", "latitude", "longitude", "section-longitude", "section-latitude",
  "section-resolution", "q-provisional", "q-unknown", "q-interpolated", "q-predicted",
];

function densityTime() {
  const output = $("output").value;
  const data = {output, time: $("time").value.trim()};
  if (output !== "global_grid") {
    data[output === "time_series" ? "series" : "section"] = {
      end: $("series-end").value.trim(), step_hours: Number($("series-step").value),
    };
  }
  return data;
}

function clearLegacyManual() {
  S.manual = null;
  $("manual-file").value = "";
  $("manual-name").textContent = "未选择驱动文件";
  $("manual-preview-text").hidden = true;
  $("manual-clear").hidden = true;
  $("manual-legacy").open = false;
}

function updateManualVisibility() {
  const selected = readSimulationModels().filter(item => item.checked && item.mode === "manual");
  $("manual-box").hidden = !selected.length;
  const models = S.manual ? [] : selected.map(({model, options}) => {
    if (model === "tmd_resnet") delete options.current_gap;
    return {model, options};
  });
  const controls = manualControls.map(id => $(id).type === "checkbox" ? $(id).checked : $(id).value);
  densityDrivers.update(models, [densityTime(), ...controls]);
  $("manual-clear").hidden = !S.manual;
}

function coordinateError(input) {
  const axis = input.id.endsWith("latitude") ? "纬度" : "经度";
  const label = input.id.startsWith("section-") ? "固定" + axis : axis;
  return `请输入有效的${label}（${input.min}° 至 ${input.max}°）`;
}

function coordinateValue(id) {
  const input = $(id);
  // A partial exponent (35e) has value "" even while the user can see it.
  // The spinner step is not a precision limit on a valid decimal coordinate.
  const { badInput, rangeUnderflow, rangeOverflow } = input.validity;
  if (!badInput && !input.required && input.value === "") return 0;
  const value = input.valueAsNumber;
  if (!badInput && Number.isFinite(value) && !rangeUnderflow && !rangeOverflow) return value;
  input.setAttribute("aria-invalid", "true");
  input.focus();
  throw new Error(coordinateError(input));
}

function simulationPayload() {
  const output = $("output").value;
  const selected = readSimulationModels().filter(item => item.checked);
  const payload = {
    output,
    time: $("time").value.trim(),
    altitude_km: Number($("altitude").value),
    resolution_deg: Number($("resolution").value),
    models: selected.map(({ model, mode, options, driver_interpolation }) => {
        const entry = { model, mode, options };
        if (mode === "database" && driver_interpolation) {
          entry.driver_interpolation = driver_interpolation;
        }
        if (mode === "manual" && model === "tmd_resnet") delete options.current_gap;
        return entry;
      }),
    synchronize: $("sync").checked,
    quality: {
      allow_provisional: $("q-provisional").checked,
      allow_unknown: $("q-unknown").checked,
      allow_interpolated: $("q-interpolated").checked,
      allow_predicted: $("q-predicted").checked,
    },
    manual: S.manual && selected.some(m => m.mode === "manual")
      ? {filename: S.manual.name, content: S.manual.content} : null,
  };
  if (output === "time_series") {
    payload.series = {
      end: $("series-end").value.trim(),
      step_hours: Number($("series-step").value),
      latitude: coordinateValue("latitude"),
      longitude: coordinateValue("longitude"),
    };
  } else if (output === "latitude_time" || output === "longitude_time") {
    const fixed = coordinateValue(output === "latitude_time" ? "section-longitude" : "section-latitude");
    payload.section = {
      end: $("series-end").value.trim(),
      step_hours: Number($("series-step").value),
      fixed,
      resolution_deg: Number($("section-resolution").value),
    };
  }
  return payload;
}

async function startSimulation() {
  try {
    const payload = simulationPayload();
    if (!payload.models.length) throw new Error("请选择至少一个模型");
    if (!payload.time) throw new Error("请填写 UTC 时刻");
    if (!payload.manual && payload.models.some(m=>m.mode==="manual")) {
      updateManualVisibility();
      payload.manual_files = await densityDrivers.ready();
    }
    const job = await api("/api/simulation", payload);
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
    status(`失败 · ${error.message}`, "failed");
  }
}

function updateBusy() {
  const running = Boolean(S.job && S.job.status === "running");
  for (const id of ["start", "export", "history-open", "history-rerun", "history-details",
    "browse-query", "browse-export", "sync-source-full", "sync-source-fill", "sync-all-full",
    "sync-all-fill", "sync-check", "sync-retry", "sync-overview-refresh", "overview-refresh",
    "change-root"]) {
    const node = $(id);
    if (!node) continue;
    if (id === "change-root") {
      node.disabled = running || Boolean(S.bootstrap && S.bootstrap.pinned);
    } else if (id === "sync-retry") {
      node.disabled = running || !["failed","cancelled","interrupted"].includes(S.syncSelection?.["状态"]);
    } else if (id === "browse-export") {
      node.disabled = running || !S.browseResult?.count;
    } else if (id === "export") {
      node.disabled = running || !S.results || S.results.kind !== "grid" ||
        !S.map.rendered || S.map.rendered.result_id !== S.densityId;
    } else {
      node.disabled = running;
    }
  }
  $("output").disabled = running;
  updateDensityButtons();
  const committing = running && S.job.stage === "committing";
  const cancelling = running && S.cancelRequestedId === S.job.id;
  $("cancel").disabled = !running || committing || cancelling;
  $("cancel").textContent = committing ? "正在提交，无法取消" : cancelling ? "正在取消…" : "取消当前任务";
  for (const button of document.querySelectorAll("#perturb-forms button")) {
    button.disabled = running;
  }
  $("browse-query").textContent =
    running && S.job && S.job.kind === "browse" ? "正在查询…" : "查询记录";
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
  window.OrbitUI?.jobProgress(job);
  updateBusy();
}

async function cancelCurrentJob() {
  const job = S.job;
  if (job?.status !== "running" || job.stage === "committing" || S.cancelRequestedId === job.id) return;
  S.cancelRequestedId = job.id;
  updateBusy();
  try {
    const response = await api("/api/job/cancel", { id: job.id });
    // Polling owns terminal states. Never replace a newer poll or a different job.
    if (S.job !== job || S.pollFailures || response.status !== "running") return;
    S.job = response;
    renderJob(response);
  } catch (error) {
    if (S.job?.id !== job.id || S.job.status !== "running") return;
    S.cancelRequestedId = null;
    updateBusy();
    toast(error.message, true);
  }
}

const pollRetryMs = [500, 1000, 2000, 4000, 8000];

// A second page may have changed the selection before either the 202 response
// or the terminal job arrives. Only the requesting panel may publish the result.
async function submitPanelJob(path, payload, current) {
  try {
    const job = await api(path, payload);
    if (current()) trackJob(job, current);
  } catch (error) {
    if (current()) throw error;
  }
}

function trackJob(job, current = null) {
  clearTimeout(S.pollTimer);
  S.jobPanelCurrent = current;
  S.pollFailures = 0;
  S.pollingId = null;
  S.cancelRequestedId = null;
  $("job-recheck").hidden = true;
  if (job.kind === "export") $("export-status").textContent = "";
  S.job = job;
  renderJob(job);
  if (job.status === "running") schedulePoll(job.id);
  // Let the submitting view associate its pending operation with this id first.
  else S.pollTimer = setTimeout(() => finishJob(job), 0);
}

function schedulePoll(id, delay = 300) {
  clearTimeout(S.pollTimer);
  S.pollTimer = setTimeout(() => pollJob(id), delay);
}

function recheckJob() {
  if ($("job-recheck").hidden || S.job?.status !== "running") return;
  $("job-recheck").hidden = true;
  S.pollFailures = 0;
  status("正在重新查询原任务…", "running");
  return pollJob(S.job.id);
}

async function pollJob(id) {
  if (S.job?.id !== id || S.job.status !== "running" || S.pollingId === id) return;
  S.pollingId = id;
  let job;
  try {
    const signal = globalThis.AbortSignal?.timeout?.(15000);
    ({job} = await api(`/api/job?id=${encodeURIComponent(id)}`, undefined, signal));
    if (job !== null && (job?.id !== id ||
        !["running","completed","failed","cancelled"].includes(job.status))) {
      throw new Error("任务状态响应无效");
    }
  } catch (error) {
    if (S.job?.id !== id) return;
    const delay = pollRetryMs[S.pollFailures++];
    if (delay) {
      status(`任务状态查询中断，${delay/1000} 秒后重试（${S.pollFailures}/${pollRetryMs.length}）`, "running");
      schedulePoll(id, delay);
    } else {
      // Keep the last known running job locked until the original id is resolved.
      $("progress-bar").classList.remove("indeterminate");
      $("job-recheck").hidden = false;
      status(`任务状态未知，请重新查询或检查运行记录（${error.message}）`, "offline");
    }
    return;
  } finally {
    if (S.pollingId === id) S.pollingId = null;
  }
  if (S.job?.id !== id) return;
  S.pollFailures = 0;
  if (!job) {
    // A different tab may have replaced this job before our final poll.
    const lost = S.job;
    const exporting = lost.kind === "export";
    const message = exporting
      ? "无法确认原导出任务的状态，请检查导出目录"
      : "无法确认原任务的状态，请检查运行记录";
    if (exporting) $("export-status").textContent = message;
    S.job = null;
    S.cancelRequestedId = null;
    $("progress-bar").classList.remove("indeterminate");
    $("progress-bar").style.width = "0";
    updateBusy();
    status(message, "failed");
    toast(message, true);
    const unknown = {...lost, status:"unknown", error:message, result:null};
    window.OrbitUI?.jobProgress(unknown);
    if (lost.kind.startsWith("orbit_")) await window.OrbitUI?.afterJob(unknown);
    return;
  }
  S.job = job;
  renderJob(job);
  if (job.status === "running") schedulePoll(id);
  else await finishJob(job);
}

async function finishJob(job) {
  if (S.job !== job) return;
  try {
    await afterJob(job);
    if (S.job === job) await window.OrbitUI?.resumeAnalysis();
  } catch (error) {
    // A UI or download failure must not re-run terminal effects.
    if (S.job === job) toast(error.message, true);
  }
}

async function afterJob(job) {
  if (S.cancelRequestedId === job.id) S.cancelRequestedId = null;
  if (S.jobPanelCurrent && !S.jobPanelCurrent()) return;
  if (job.kind === "export" && job.status !== "completed") {
    $("export-status").textContent = job.status === "cancelled" ? "导出已取消" : "导出失败";
  }
  window.ResultControls?.refresh();
  if (job.kind.startsWith("orbit_")) {
    await window.OrbitUI?.afterJob(job);
    return;
  }
  if (job.kind === "perturbation") {
    for (const status of document.querySelectorAll(".perturb-form-status")) status.textContent = "";
  }
  if (job.kind === "sync") {
    // A failed or cancelled batch can still have written earlier products, so
    // always re-read the local coverage instead of keeping the previous chart.
    if (job.status === "failed") toast(job.error || "同步任务失败", true);
    else if (job.status === "cancelled") toast("同步任务已取消");
    await renderSync(job.result || {});
    await loadSyncJobs();
    if (S.page === "settings" && S.settingsTab === "overview") await loadOverview();
    return;
  }
  if (job.status === "failed") {
    if (job.kind === "browse_export") $("browse-export-status").textContent = "";
    toast(job.error || "任务失败", true);
    return;
  }
  if (job.status === "cancelled") return;
  const kind = job.kind;
  if (kind === "result_purge") { await window.ResultControls.afterPurge(job); return; }
  if (kind === "result_download") { window.ResultControls.downloadURL(job.result.download_url,"simulation-results.zip"); return; }
  if (["grid", "series", "section", "open", "rerun"].includes(kind)) {
    // A different tab can activate another group before the final poll.
    await refreshResults({completed: job.result ?? {}});
    if (kind === "open" && S.page === "settings") showPage("simulation");
  } else if (kind === "perturbation") {
    const result = job.result;
    if (matchesDensitySelection(result) &&
        S.perturb?.models.some(model => model.run_id === result.run_id)) {
      S.perturb.result = result;
      renderPerturbResult(result);
    }
  } else if (kind === "export") {
    const result = job.result || {};
    $("export-status").textContent = `导出位置 ${result.path} · ${result.count || 0} 个文件`;
    toast(`已导出至 ${result.path}`);
  } else if (kind === "browse") {
    renderBrowse(job.result);
  } else if (kind === "browse_export") {
    const path = job.result && job.result.path ? job.result.path : "";
    $("browse-export-status").textContent = path ? `已导出：${path}` : "已导出 CSV";
    toast(path ? `已导出 ${path}` : "已导出 CSV");
  }
}

async function resumeJob() {
  try {
    const data = await api("/api/job");
    if (!data.job || S.job) return;
    if (data.job.status === "running") {
      // A newly opened page can monitor another tab's job without receiving
      // its table or starting an unsolicited local download.
      const external = ["browse", "browse_export", "result_download"].includes(data.job.kind);
      trackJob(data.job, external ? () => false : null);
    }
    else {
      S.job = data.job;
      renderJob(data.job);
    }
  } catch (_) { /* first paint can ignore */ }
}

const densitySelections = new Map();
let densityRevision = 0;
let selectingDensity = false;
let pendingSelection = Promise.resolve();

function updateDensityButtons() {
  const picker = $("density-group");
  const blocked = selectingDensity || S.job?.status === "running" || !picker.options.length;
  picker.disabled = blocked;
  $("density-switch").disabled = blocked || !picker.value || picker.value === S.densityId;
  $("density-delete").disabled = blocked || !picker.value || picker.value !== S.densityId;
}

function densityOutput(result) {
  if (result.kind === "section") return result.axis + "_time";
  return result.kind === "series" ? "time_series" : "global_grid";
}

async function refreshResults({requestedId = "", completed = null} = {}) {
  const revision = ++densityRevision;
  const picker = $("density-group");
  selectingDensity = true;
  S.results = null;
  S.densityId = "";
  picker.replaceChildren();
  const opening = completed || requestedId || densitySelections.has($("output").value);
  renderSimulation(opening ? "loading" : "ready");
  try {
    if (completed) {
      if (!["grid", "series", "section"].includes(completed.kind) || !completed.result_id) {
        throw new Error("任务结果组已失效，请重新选择");
      }
      if (completed.workspace_id !== S.bootstrap.workspace_id) {
        throw new Error("工作区已变更，请刷新页面并重新选择结果组");
      }
      $("output").value = densityOutput(completed);
      updateOutputVisibility();
    }
    const output = $("output").value;
    $("density-title").textContent = $("output").options[$("output").selectedIndex].textContent;
    const kind = output === "global_grid" ? "grid" : output === "time_series" ? "series" : "section";
    const library = await api(`/api/library?kind=${kind}`);
    if (revision !== densityRevision) return;
    if (library.workspace_id !== S.bootstrap.workspace_id) {
      throw new Error("工作区已变更，请刷新页面并重新选择结果组");
    }
    const groups = library.results.filter(group => densityOutput(group) === output);
    const preferred = completed?.result_id || requestedId || densitySelections.get(output);
    const group = groups.find(item => item.id === preferred);
    if (!group) {
      densitySelections.delete(output);
      if (groups.length) picker.add(new Option("请选择已有结果组", ""));
    }
    for (const item of groups) {
      picker.add(new Option(`${item.label} · ${item.id.slice(-8)}`, item.id));
    }
    if (!group && (requestedId || completed)) throw new Error("所选结果组已失效，请重新选择");
    if (group) {
      picker.value = group.id;
      let result = completed;
      if (!result) {
        // Serialize changes to the server's active group even when output changes rapidly.
        await pendingSelection;
        if (revision !== densityRevision) return;
        const request = api("/api/results/select", {
          workspace_id: library.workspace_id, result_id: group.id,
          run_ids: group.models.map(model => model.run_id).join(","),
        });
        pendingSelection = request.catch(() => {});
        result = await request;
      }
      if (revision !== densityRevision) return;
      if (result.workspace_id !== library.workspace_id || result.result_id !== group.id ||
          result.kind !== kind || densityOutput(result) !== output ||
          !result.fields?.length || result.fields.length !== group.models.length ||
          result.fields.some((field, i) => field.run_id !== group.models[i].run_id)) {
        throw new Error("所选结果组与源运行不匹配，请重新选择");
      }
      S.results = result;
      S.densityId = group.id;
      densitySelections.set(output, group.id);
    }
    renderSimulation("ready");
  } catch (error) {
    if (revision === densityRevision) {
      renderSimulation("failed");
      toast(error.message, true);
    }
  } finally {
    if (revision === densityRevision) {
      selectingDensity = false;
      updateDensityButtons();
    }
  }
}

function driverFillNote(records) {
  const parameters = new Set();
  const times = new Set();
  for (const record of records || []) {
    const stats = record.calculation_metadata?.minute_screening || {};
    for (const [name, summary] of Object.entries(stats)) {
      for (const utc of summary.interpolated_model_times_utc || []) {
        parameters.add(name);
        times.add(utc);
      }
    }
  }
  if (!times.size) return "";
  const preview = [...times].sort().slice(0, 3).map(t => t.replace("+00:00", "Z"));
  const suffix = times.size > 3 ? ` 等 ${times.size} 个时刻` : "";
  return `TMD 分钟缺测补齐 · ${[...parameters].join("、")} · 模拟 UTC ${preview.join("、")}${suffix}。各参数完整时刻见下方驱动与质量记录。`;
}

function renderSimulation(phase = "loading") {
  const result = S.results;
  setGridMeta(false, null);
  $("sample-table").hidden = true;
  $("sample-message").textContent = "";
  $("map-diagnostics").textContent = "";
  $("density-picker").hidden = !$("density-group").options.length;
  $("density-switch").textContent = result ? "切换结果" : "打开结果";
  $("density-delete").hidden = !result;
  $("density-welcome").hidden = Boolean(result) || phase !== "ready";
  $("empty-figure").textContent = result ? "无法显示图表，请查看诊断信息。" :
    phase === "failed" ? "结果读取失败，请检查运行记录。" : "正在读取结果…";
  const fillNote = $("driver-fill-note");
  fillNote.textContent = driverFillNote(result?.records);
  fillNote.hidden = !fillNote.textContent;
  const grid = result && result.kind === "grid";
  const series = result && result.kind === "series";
  const section = result && result.kind === "section";
  $("map-toolbar").hidden = !grid;
  $("series-toolbar").hidden = !series;
  $("section-toolbar").hidden = !section;
  $("view-bar").hidden = !grid;
  $("sample-area").hidden = !grid;
  $("export").hidden = !grid;
  $("map-image").hidden = !grid;
  $("series-image").hidden = !series;
  $("section-image").hidden = !section;
  $("empty-figure").hidden = Boolean(grid || series || section);
  if (!grid) {
    if (S.page === "simulation") mapToken += 1;
    hideGlobe("simulation");
  }
  $("export-status").textContent = "";
  const timeSeries = Boolean(series || section);
  $("perturbation").hidden = !timeSeries;
  $("perturb-result").hidden = true;
  $("perturb-forms").replaceChildren();
  hidePerturbHover();
  $("perturb-canvas").hidden = true;
  $("perturb-window").textContent = "";
  $("perturb-legend").replaceChildren();
  $("perturb-note").textContent = "";
  S.perturb = null;
  S.perturbView = null;
  if (timeSeries) loadPerturbation();
  if (grid) {
    fillViewSelect($("view-select"), result.views, S.map.view);
    S.map.view = $("view-select").value;
    $("provenance").hidden = false;
    setCodeText($("provenance-text"), JSON.stringify((result.records || []).map((record) => ({
      model_name: record.model_name,
      driver_mode: record.driver_mode,
      provider_id: record.provider_id,
      status: record.status,
      cached_from_run_id: record.cached_from_run_id,
      calculation_metadata: record.calculation_metadata,
      request: record.request,
      inputs: record.inputs,
    })), null, 2));

    // 切到其它页面时不要抢占主显示区的令牌；回到「密度模拟」会重新加载。
    if (S.page === "simulation") loadMap("simulation");
  } else if (series) {
    $("provenance").hidden = false;
    setCodeText($("provenance-text"), JSON.stringify(result.records || [], null, 2));
    if (S.page === "simulation") loadSeries();
  } else if (section) {
    $("provenance").hidden = false;
    setCodeText($("provenance-text"), JSON.stringify(result.records || [], null, 2));
    if (S.page === "simulation") loadSection();
  } else {
    $("provenance").hidden = true;
    $("provenance-text").textContent = "";
    for (const id of ["map-image", "series-image", "section-image"]) $(id).removeAttribute("src");
  }
  updateBusy();
}

function fillViewSelect(select, views, preferred) {
  const list = views || [];
  select.innerHTML = list.map((view) =>
    `<option value="${escapeHtml(view.key)}">${escapeHtml(view.label)}</option>`).join("");
  if (preferred && list.some((view) => view.key === preferred)) select.value = preferred;
}

async function loadMap(page, draft = null) {
  const isComparison = page === "comparison";
  const config = isComparison ? S.compare : S.map;
  const select = isComparison ? $("comparison-view") : $("view-select");
  if (select.value) config.view = select.value;
  const token = ++mapToken;
  // Only an explicit restyle of this very map may retain its previous frame.
  const keepFrame = draft && !isComparison && config.rendered?.result_id === S.densityId &&
    config.projection !== "globe" && !$("map-image").hidden;
  if (!keepFrame) clearGridView(isComparison);
  const style = {
    scale: draft ? draft.scale : config.scale, limits: draft ? draft.limits : config.limits,
    projection: config.projection,
  };
  const requested = {...config, ...style};
  const empty = isComparison ? $("comparison-empty") : $("empty-figure");
  empty.hidden = true;
  const diagnostics = isComparison ? $("comparison-diagnostics") : $("map-diagnostics");
  if (isComparison && !config.a) {
    hideGlobe(page);
    empty.hidden = false;
    diagnostics.textContent = "请先选择结果 A";
    return;
  }
  if (config.projection === "globe") {
    diagnostics.textContent =
      "拖动可旋转球面，经纬网标注为地方平太阳时。请通过经纬度输入采样，导出前请切回平面投影。";
    const panel = globePanel(page);
    panel.root.hidden = false;
    await loadGlobe(panel, token, requested);
    return;
  }
  hideGlobe(page);
  const params = gridViewParams(page, requested);
  params.set("projection", style.projection);
  const resultId = S.densityId;
  try {
    const data = await api(`/api/map?${params.toString()}`);
    if (token !== mapToken) return;
    const image = isComparison ? $("comparison-image") : $("map-image");
    // Decode away from the live image. A late or unreadable response must
    // never replace the pixels without also replacing their export parameters.
    const frame = keepFrame ? new Image() : image;
    frame.src = data.image;
    await frame.decode?.();
    if (token !== mapToken || (!isComparison && resultId !== S.densityId)) return;
    if (keepFrame) {
      clearGridView(false);
      image.src = frame.src;
    }
    image.hidden = false;
    diagnostics.textContent = data.diagnostics.join("\n");
    if (!isComparison) {
      Object.assign(config, style);
      config.rendered = {result_id: resultId, ...style};
      $("export").disabled = S.job?.status === "running" || !resultId;
    }
    setGridMeta(isComparison, data);
    // Repainting a map must not replace a partially typed coordinate with its centre.
    if (!isComparison && data.axes?.length && !S.map.sampleInitialized) {
      S.map.sampleInitialized = true;
      const center = sampleCenter(data.axes[0].bbox, data);
      if (center && [$("sample-latitude"), $("sample-longitude")].every(input =>
        !input.validity.badInput && !input.value)) {
        $("sample-latitude").value = center[0].toFixed(4);
        $("sample-longitude").value = center[1].toFixed(4);
      }
    }
  } catch (error) {
    if (token !== mapToken) return;
    empty.hidden = Boolean(keepFrame);
    diagnostics.textContent = keepFrame ? "应用失败，仍显示并导出上次成功的地图。" + error.message : error.message;
  }
}

// A preview can still be decoding. Only enable lookup for the currently displayed run IDs.
function setGridMeta(isComparison, data) {
  const config = isComparison ? S.compare : S.map;
  config.meta = data;
  if (!isComparison && !data) {
    config.rendered = null;
    $("export").disabled = true;
  }
  $(isComparison ? "comparison-sample" : "sample-query").disabled = !data?.sample_run_ids?.length;
}

function clearGridView(isComparison) {
  setGridMeta(isComparison, null);
  const config = isComparison ? S.compare : S.map;
  config.sampleToken = 0;
  $(isComparison ? "comparison-image" : "map-image").hidden = true;
  $(isComparison ? "comparison-table" : "sample-table").hidden = true;
  $(isComparison ? "comparison-sample-message" : "sample-message").textContent = "";
}

// Identical selection for /map and /globe, including a non-default A/B order.
function gridViewParams(page, config) {
  const params = new URLSearchParams({ page, view: config.view || "", scale: config.scale });
  if (page === "comparison") {
    if (config.a) params.set("a", config.a);
    if (config.b) params.set("b", config.b);
  } else if (S.densityId) {
    params.set("result_id", S.densityId);
  }
  if (config.limits) {
    params.set("min", String(config.limits[0]));
    params.set("max", String(config.limits[1]));
  }
  return params;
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

// A new scale, view or model pair can replace a request without changing result IDs.
const chartRequests = new WeakMap();

function startChartRequest(image, empty) {
  const request = Symbol();
  chartRequests.set(image, request);
  image.hidden = true;
  empty.hidden = false;
  empty.textContent = "正在绘制图表…";
  return () => chartRequests.get(image) === request;
}

function loadSeries() {
  return loadTimeImage("series", S.seriesScale,
    "要比较保留的时间序列结果，请到「多模型比较」选择结果类型「定点时间序列」。");
}

function loadSection() {
  return loadTimeImage("section", S.sectionScale,
    "要并排比较保留的剖面结果，请到「多模型比较」选择结果类型「时变剖面」。");
}

function matchesDensitySelection(source) {
  return Boolean(S.densityId && source?.result_id === S.densityId &&
    source.workspace_id === S.bootstrap.workspace_id && source.kind === S.results?.kind);
}

function timeSelection() {
  if (!matchesDensitySelection(S.results)) throw new Error("请重新选择时序或剖面结果组");
  return {
    workspace_id: S.results.workspace_id, result_id: S.densityId,
    run_ids: S.results.fields.map(field => field.run_id).join(","),
  };
}

function clearExpiredTimeSelection(message) {
  ++densityRevision;
  densitySelections.delete($("output").value);
  S.results = null;
  S.densityId = "";
  $("density-group").value = "";
  renderSimulation("failed");
  toast(message, true);
}

async function loadTimeImage(kind, scale, note) {
  const image = $(`${kind}-image`), empty = $("empty-figure");
  const revision = densityRevision;
  const current = startChartRequest(image, empty);
  const stale = () => !current() || revision !== densityRevision;
  try {
    const params = new URLSearchParams({ ...timeSelection(), scale });
    const data = await api(`/api/${kind}?${params}`);
    if (stale()) return;
    if (image.src !== data.image) image.src = data.image;
    await image.decode?.();
    if (stale()) return;
    image.hidden = false;
    empty.hidden = true;
    $("map-diagnostics").textContent = [...(data.diagnostics || []), note].join("\n");
  } catch (error) {
    if (stale()) return;
    if (error.status === 409) return clearExpiredTimeSelection(error.message);
    empty.textContent = "无法显示图表，请查看诊断信息。";
    $("map-diagnostics").textContent = error.message;
  }
}

/** 主显示区每切换一次视图就自增，用于丢弃迟到的图片或纹理响应。 */
let mapToken = 0;

function loadScriptOnce(src) {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`无法加载 ${src}`));
    document.head.appendChild(script);
  });
}

let threeLoadFailures = 0;
function ensureGlobeRuntime() {
  if (!S.globe.runtime) {
    // Retry a failed module fetch under a fresh URL. Successful imports stay shared.
    const retry = threeLoadFailures ? "?retry=" + threeLoadFailures : "";
    S.globe.runtime = import("/static/vendor/three.module.min.mjs" + retry)
      .catch(error => { ++threeLoadFailures; throw error; })
      .then(async three => {
        if (!window.createGlobe3D) await loadScriptOnce("/static/globe3d.js");
        window.Globe3D = window.createGlobe3D(three);
        return window.Globe3D;
      })
      .catch((error) => {
        S.globe.runtime = null;
        throw error;
      });
  }
  return S.globe.runtime;
}

/* The same sphere block serves the simulation and the comparison page, so each
   page gets its own panel: one canvas per result, created on demand and disposed
   as soon as a view needs fewer spheres. */
const GLOBE_ROOTS = { simulation: "globe-view", comparison: "comparison-globe-view" };

function globePanel(name) {
  if (S.globe.panels[name]) return S.globe.panels[name];
  const root = $(GLOBE_ROOTS[name]);
  if (!root) return null;
  const stages = [...root.querySelectorAll("[data-globe-stage]")];
  const panel = {
    name,
    root,
    stages,
    canvases: stages.map((stage) => stage.querySelector("[data-globe-canvas]")),
    captions: stages.map((stage) => stage.querySelector("[data-globe-caption]")),
    controllers: stages.map(() => null),
    loading: root.querySelector("[data-globe-loading]"),
    note: root.querySelector("[data-globe-note]"),
    legendBar: root.querySelector("[data-globe-legend-bar]"),
    legendTicks: root.querySelector("[data-globe-legend-ticks]"),
    legendLabel: root.querySelector("[data-globe-legend-label]"),
    reset: root.querySelector("[data-globe-reset]"),
  };
  if (panel.reset) {
    panel.reset.addEventListener("click", () => {
      for (const controller of panel.controllers) if (controller) controller.reset();
    });
  }
  S.globe.panels[name] = panel;
  return panel;
}

function showGlobeStages(panel, count) {
  panel.root.classList.toggle("globe-view--pair", count > 1);
  panel.stages.forEach((stage, index) => { stage.hidden = index >= count; });
  panel.captions.forEach((caption, index) => {
    if (index >= count) caption.textContent = "";
  });
  for (let index = count; index < panel.controllers.length; index += 1) {
    if (panel.controllers[index]) {
      panel.controllers[index].dispose();
      panel.controllers[index] = null;
    }
  }
}

function renderGlobeMeta(panel, data) {
  panel.downloadLegend = { colors: [...data.colors], ticks: [...data.ticks], label: data.label };
  panel.legendBar.style.background = `linear-gradient(90deg, ${data.colors.join(", ")})`;
  panel.legendTicks.innerHTML = data.ticks
    .map((tick) => `<span>${escapeHtml(tick)}</span>`).join("");
  panel.legendLabel.textContent = data.label;
  const textures = data.textures || [];
  const lines = data.captions ? [...data.captions] : [
    `${textures.map((item) => item.model).join(" · ")} · 几何高度 ${data.altitude_km} km · ${data.time_utc}`,
  ];
  if (data.difference) lines.push(`屏蔽 ${data.difference.masked_count} 点`);
  if (data.meridian_step_deg) {
    lines.push(`经纬网每 ${data.meridian_step_deg}° · ${data.local_time_note}`);
  }
  if (textures.length > 1) {
    lines.push("两个球面各自独立旋转，共用同一色标。地方平太阳时按各自的 UTC 计算。");
  }
  if (data.warnings && data.warnings.length) lines.push(...data.warnings);
  panel.note.textContent = lines.join("\n");
}

/** Sphere textures come from the same grid result; each sphere gets its own canvas. */
async function loadGlobe(panel, token, requested) {
  if (!panel) return;
  const isComparison = panel.name === "comparison";
  panel.loading.hidden = false;
  panel.loading.textContent = "正在生成球面纹理…";
  panel.note.textContent = "";
  try {
    const params = gridViewParams(panel.name, requested);
    const data = await api(`/api/globe?${params.toString()}`);
    if (token !== mapToken) return;
    const textures = (data.textures && data.textures.length)
      ? data.textures
      : [{ texture: data.texture, model: data.model }];
    showGlobeStages(panel, textures.length);
    renderGlobeMeta(panel, data);
    const Globe3D = await ensureGlobeRuntime();
    if (token !== mapToken) return;
    let ready = 0;
    textures.forEach((item, index) => {
      if (panel.captions[index]) {
        const caption = data.captions?.[index] || item.model || "";
        panel.captions[index].textContent = caption;
        if (isComparison) panel.canvases[index].setAttribute("aria-label", `${caption} 球面，拖动或方向键旋转`);
      }
      if (!panel.controllers[index]) {
        try {
          panel.controllers[index] = Globe3D.create(panel.canvases[index], { initialLongitude: 0 });
        } catch (error) {
          throw new Error(`当前浏览器无法创建 WebGL 场景：${error.message}`);
        }
      }
      const controller = panel.controllers[index];
      controller.setAnnotations(item.annotations || data);
      controller.setTexture(
        item.texture,
        () => {
          ready += 1;
          if (token === mapToken && ready === textures.length) {
            panel.loading.hidden = true;
            if (!isComparison) {
              S.map.scale = requested.scale;
              S.map.limits = requested.limits;
            }
            setGridMeta(isComparison, data);
          }
        },
        () => {
          if (token === mapToken) {
            panel.loading.hidden = false;
            panel.loading.textContent = "纹理加载失败，请重试";
          }
        },
      );
    });
  } catch (error) {
    if (token !== mapToken) return;
    panel.loading.hidden = false;
    panel.loading.textContent = error.message;
    panel.note.textContent = error.message;
  }
}

function hideGlobe(name) {
  const panel = S.globe.panels[name] || globePanel(name);
  if (!panel) return;
  panel.root.hidden = true;
  panel.loading.hidden = true;
  panel.note.textContent = "";
}

function sampleCoordinates(page) {
  const prefix = page === "comparison" ? "comparison" : "sample";
  try {
    samplePoint(coordinateValue(prefix + "-latitude"), coordinateValue(prefix + "-longitude"), page);
  } catch (error) {
    toast(error.message, true);
  }
}

async function samplePoint(latitude, longitude, page) {
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
    toast("请输入有效纬度和经度", true);
    return;
  }
  const isComparison = page === "comparison";
  const config = isComparison ? S.compare : S.map;
  const shown = config.meta;
  if (!shown?.sample_run_ids?.length) {
    toast("请先加载要取样的视图", true);
    return;
  }
  const token = ++config.sampleToken;
  const current = () => config.meta === shown && token === config.sampleToken;
  const table = isComparison ? $("comparison-table") : $("sample-table");
  const message = isComparison ? $("comparison-sample-message") : $("sample-message");
  table.hidden = true;
  message.textContent = "";
  try {
    const data = await api("/api/sample", {
      latitude, longitude, page, sample_run_ids: shown.sample_run_ids,
    });
    if (!current()) return;
    message.textContent = data.message;
    table.querySelector("tbody").innerHTML = data.rows.map((row) =>
      `<tr>${row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("");
    table.hidden = false;
  } catch (error) {
    if (current()) toast(error.message, true);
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
  const prefix = isComparison ? "comparison" : "sample";
  for (const [axis, value] of [["latitude", latitude], ["longitude", longitude]]) {
    const input = $(prefix + "-" + axis);
    input.value = value.toFixed(4);
    input.ariaInvalid = null;
  }
  samplePoint(latitude, longitude, page);
}

async function exportResults() {
  if (S.map.projection === "globe") {
    toast("球面视图不支持导出，请切换到 Plate Carrée 或 Robinson 后再导出", true);
    return;
  }
  const rendered = S.map.rendered;
  if (!rendered || rendered.result_id !== S.densityId || $("map-image").hidden) {
    toast("请等待当前结果的地图成功绘制后再导出", true);
    return;
  }
  try {
    const job = await api("/api/export", rendered);
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
  }
}

/* ------------------------------------------------------------------ history */

// A single bulk change updates dependent controls and plots once per list.
function resultSelectionBar(container, onChange, limit = Infinity) {
  const bar = document.createElement("div");
  bar.className = "toolbar wrap result-selection";
  const count = document.createElement("span");
  count.className = "hint";
  count.setAttribute("aria-live", "polite");
  const boxes = () => [...container.querySelectorAll('input[type="checkbox"]')];
  function action(label, checked) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "secondary";
    button.textContent = label;
    button.onclick = () => {
      const inputs = boxes();
      let remaining = limit - inputs.filter(input => input.checked).length;
      for (const input of inputs) {
        if (!checked) input.checked = false;
        else if (!input.checked && remaining > 0) {
          input.checked = true;
          remaining--;
        }
      }
      onChange();
      update();
    };
    bar.append(button);
    return button;
  }
  const all = action("全选", true);
  const clear = action("取消全选", false);
  bar.append(count);
  function update() {
    const inputs = boxes();
    const total = inputs.length;
    const n = inputs.filter(input => input.checked).length;
    count.textContent = `已选 ${n} / ${total}` + (total > limit ? `（最多 ${limit} 组）` : "");
    all.disabled = n >= Math.min(total, limit);
    clear.disabled = !n;
  }
  container.onchange = update;
  update();
  return { bar, update };
}

let historyBar;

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
    const root = S.bootstrap.workspace_id;
    const data = await api(`/api/history?${params.toString()}`);
    if (root !== S.bootstrap.workspace_id) return;

    const body = $("history-table").querySelector("tbody");
    body.innerHTML = data.runs.map((run, index) => `
      <tr data-index="${index}">
        <td class="pick"><input type="checkbox" aria-label="选择 ${escapeHtml(run.model_name)} ${escapeHtml(run.time_utc)}" data-kind="model" value="${escapeHtml(run.run_id)}" data-run="${escapeHtml(run.run_id)}"></td>
        <td>${escapeHtml(run.model_name)}</td>
        <td>${escapeHtml(run.time_utc)}</td>
        <td>${escapeHtml(run.altitude_km)}</td>
        <td>${escapeHtml(run.driver_mode)}</td>
        <td>${escapeHtml(run.status)}</td>
        <td>${escapeHtml(run.task_id || "")}</td>
        <td>${escapeHtml(run.run_id)}</td>
      </tr>`).join("");
    historyBar.update();
    if (!data.runs.length) {
      body.innerHTML = '<tr><td colspan="8">没有符合条件的运行记录</td></tr>';
    }
  } catch (error) {
    toast(error.message, true);
  }
}

function syncHistorySelection() {
  for (const input of $("history-table").querySelectorAll("input[data-run]")) {
    input.closest("tr").classList.toggle("selected", input.checked);
  }
}

function selectedRunIds() {
  return [...$("history-table").querySelectorAll("input[data-run]:checked")].map(box => box.value);
}

async function historyAction(kind) {
  const ids = selectedRunIds();
  if (!ids.length || ids.length > 2) { toast("此操作请选择一至两条运行记录", true); return; }
  try {
    if (kind === "details") {
      const data = await api("/api/history/details", { run_ids: ids });
      setCodeText($("history-details-text"), JSON.stringify(data.details, null, 2));
      return;
    }
    const job = await api(kind === "open" ? "/api/history/open" : "/api/history/rerun", { run_ids: ids });
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
  }
}

/* ----------------------------------------------------------------- overview */

function syncing() {
  return S.job?.kind === "sync" && S.job.status === "running";
}

async function loadOverview() {
  if (syncing()) {
    $("overview-message").textContent = "正在同步数据，完成后自动刷新总览";
    return;
  }
  try {
    const data = await api("/api/overview");
    $("overview-message").textContent = data.message;
    fillTable($("overview-stored"), data.stored.columns, data.stored.rows);
    fillTable($("overview-coverage"), data.coverage.columns, data.coverage.rows);
    const {status, note} = window.ModelOptions;
    $("overview-models").textContent = S.bootstrap.models.map(model =>
      `${model.name} · ${status(model.status)} · 验证 ${note(model.validation_status)}\n许可 ${note(model.license_status)}`
    ).join("\n");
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

/* Parameters are a checkbox group; an empty selection queries every parameter. */
function browseParameterInputs() {
  return [...document.querySelectorAll("#browse-parameters input[type=checkbox]")];
}

function readBrowseParameters() {
  return browseParameterInputs().filter((input) => input.checked).map((input) => input.value);
}

function updateBrowseParameterCount() {
  const total = browseParameterInputs().length;
  const selected = readBrowseParameters().length;
  $("browse-param-count").textContent = selected
    ? `已选 ${selected} / ${total}`
    : `全部 ${total} 个参数`;
}

function filterBrowseParameters() {
  const query = $("browse-param-search").value.trim().toLowerCase();
  let visible = 0;
  for (const item of document.querySelectorAll("#browse-parameters .param-item")) {
    const haystack = `${item.dataset.name} ${item.dataset.unit}`.toLowerCase();
    const matches = !query || haystack.includes(query);
    item.hidden = !matches;
    if (matches) visible += 1;
  }
  $("browse-param-empty").hidden = visible > 0;
}

function setBrowseParameters(checked) {
  for (const input of browseParameterInputs()) {
    const item = input.closest(".param-item");
    if (item && !item.hidden) input.checked = checked;
  }
  updateBrowseParameterCount();
}

function sortedBrowseFields() {
  const fields = S.bootstrap ? S.bootstrap.fields : [];
  const saved = S.bootstrap && Array.isArray(S.bootstrap.parameter_order)
    ? S.bootstrap.parameter_order
    : [];
  const rank = new Map(saved.map((name, index) => [name, index]));
  return fields
    .map((field, index) => ({ field, index }))
    .sort((a, b) => {
      const left = rank.has(a.field.name) ? rank.get(a.field.name) : Number.MAX_SAFE_INTEGER;
      const right = rank.has(b.field.name) ? rank.get(b.field.name) : Number.MAX_SAFE_INTEGER;
      return left === right ? a.index - b.index : left - right;
    })
    .map((entry) => entry.field);
}

function fillBrowseParameters() {
  cleanupParameterDrag();
  const previous = new Set(readBrowseParameters());
  $("browse-parameters").innerHTML = sortedBrowseFields().map((field) => `
    <div class="param-item" data-name="${escapeHtml(field.name)}" data-unit="${escapeHtml(field.unit)}">
      <label class="param-choice">
        <input type="checkbox" value="${escapeHtml(field.name)}" data-parameter${previous.has(field.name) ? " checked" : ""}>
        <span class="param-name">${escapeHtml(field.name)}</span>
        <span class="param-unit">${escapeHtml(field.unit)}</span>
      </label>
      <span class="param-grip" role="button" tabindex="0" title="拖动排序"
        aria-label="拖动排序 ${escapeHtml(field.name)}，也可用上下方向键调整">
        <svg viewBox="0 0 8 16" aria-hidden="true"><g fill="currentColor">
          <circle cx="2.4" cy="3" r="1.25"></circle><circle cx="5.6" cy="3" r="1.25"></circle>
          <circle cx="2.4" cy="8" r="1.25"></circle><circle cx="5.6" cy="8" r="1.25"></circle>
          <circle cx="2.4" cy="13" r="1.25"></circle><circle cx="5.6" cy="13" r="1.25"></circle>
        </g></svg>
      </span>
    </div>`).join("");
  for (const item of document.querySelectorAll("#browse-parameters .param-item")) {
    item.classList.toggle("checked", item.querySelector("input").checked);
  }
  updateBrowseParameterCount();
  filterBrowseParameters();
}

function readBrowseOrder() {
  return [...document.querySelectorAll("#browse-parameters .param-item")]
    .map((item) => item.dataset.name);
}

/* Saves are chained so a second drop cannot overwrite a newer order. */
let parameterOrderSave = Promise.resolve();

function persistBrowseOrder() {
  const order = readBrowseOrder();
  if (S.bootstrap) S.bootstrap.parameter_order = order;
  parameterOrderSave = parameterOrderSave
    .then(() => api("/api/settings", { parameter_order: order }))
    .then((data) => {
      if (S.bootstrap && data && Array.isArray(data.parameter_order)) {
        S.bootstrap.parameter_order = data.parameter_order;
      }
    })
    .catch((error) => toast(`参数顺序未保存：${error.message}`, true));
}

let parameterDrag = null;

function startParameterDrag(event, grip) {
  if (parameterDrag) return;
  if (event.pointerType === "mouse" && event.button !== 0) return;
  const item = grip.closest(".param-item");
  const list = $("browse-parameters");
  if (!item || !list || item.hidden) return;
  event.preventDefault();
  grip.focus({ preventScroll: true });
  const rect = item.getBoundingClientRect();
  const ghost = item.cloneNode(true);
  ghost.classList.add("param-ghost");
  ghost.style.width = `${rect.width}px`;
  ghost.style.height = `${rect.height}px`;
  ghost.style.left = `${rect.left}px`;
  ghost.style.top = `${rect.top}px`;
  document.body.appendChild(ghost);
  const line = document.createElement("div");
  line.className = "param-drop-line";
  line.hidden = true;
  list.appendChild(line);
  item.classList.add("dragging");
  document.body.classList.add("param-dragging");
  parameterDrag = {
    item, list, ghost, line,
    offsetY: event.clientY - rect.top,
    startY: event.clientY,
    pointerY: event.clientY,
    reference: null,
    hasTarget: false,
    moved: false,
    frame: 0,
  };
  window.addEventListener("pointermove", moveParameterDrag);
  window.addEventListener("pointerup", endParameterDrag);
  window.addEventListener("pointercancel", cancelParameterDrag);
  window.addEventListener("keydown", parameterDragKey);
  window.addEventListener("blur", cancelParameterDrag);
  updateParameterDropTarget(event.clientY);
  parameterDrag.frame = requestAnimationFrame(autoScrollParameters);
}

function moveParameterDrag(event) {
  if (!parameterDrag) return;
  event.preventDefault();
  parameterDrag.pointerY = event.clientY;
  if (Math.abs(event.clientY - parameterDrag.startY) > 4) parameterDrag.moved = true;
  parameterDrag.ghost.style.top = `${event.clientY - parameterDrag.offsetY}px`;
  updateParameterDropTarget(event.clientY);
}

function updateParameterDropTarget(pointerY) {
  if (!parameterDrag) return;
  const { list, item, line } = parameterDrag;
  const candidates = [...list.querySelectorAll(".param-item")]
    .filter((node) => node !== item && !node.hidden);
  let reference = null;
  for (const node of candidates) {
    const rect = node.getBoundingClientRect();
    if (pointerY < rect.top + rect.height / 2) { reference = node; break; }
  }
  parameterDrag.reference = reference;
  parameterDrag.hasTarget = candidates.length > 0;
  line.hidden = candidates.length === 0;
  if (reference) {
    line.style.top = `${reference.offsetTop - 2}px`;
  } else if (candidates.length) {
    const last = candidates[candidates.length - 1];
    line.style.top = `${last.offsetTop + last.offsetHeight + 1}px`;
  }
}

function autoScrollParameters() {
  if (!parameterDrag) return;
  const { list, pointerY } = parameterDrag;
  const rect = list.getBoundingClientRect();
  const edge = 26;
  let delta = 0;
  if (pointerY < rect.top + edge) {
    delta = -Math.min(12, Math.ceil((rect.top + edge - pointerY) / 2));
  } else if (pointerY > rect.bottom - edge) {
    delta = Math.min(12, Math.ceil((pointerY - (rect.bottom - edge)) / 2));
  }
  if (delta) {
    const before = list.scrollTop;
    list.scrollTop = before + delta;
    if (list.scrollTop !== before) updateParameterDropTarget(pointerY);
  }
  parameterDrag.frame = requestAnimationFrame(autoScrollParameters);
}

function cleanupParameterDrag() {
  const drag = parameterDrag;
  if (!drag) return;
  parameterDrag = null;
  cancelAnimationFrame(drag.frame);
  drag.ghost.remove();
  drag.line.remove();
  drag.item.classList.remove("dragging");
  document.body.classList.remove("param-dragging");
  window.removeEventListener("pointermove", moveParameterDrag);
  window.removeEventListener("pointerup", endParameterDrag);
  window.removeEventListener("pointercancel", cancelParameterDrag);
  window.removeEventListener("keydown", parameterDragKey);
  window.removeEventListener("blur", cancelParameterDrag);
}

function endParameterDrag() {
  if (!parameterDrag) return;
  const drag = parameterDrag;
  const moved = drag.moved;
  const reference = drag.reference;
  const hasTarget = drag.hasTarget;
  cleanupParameterDrag();
  if (!moved || !hasTarget) return;
  drag.list.insertBefore(drag.item, reference);
  persistBrowseOrder();
}

function cancelParameterDrag() {
  cleanupParameterDrag();
}

function parameterDragKey(event) {
  if (event.key !== "Escape" || !parameterDrag) return;
  event.preventDefault();
  cleanupParameterDrag();
}

function moveParameterByKeyboard(item, direction) {
  const list = $("browse-parameters");
  if (!list || !item) return;
  const items = [...list.querySelectorAll(".param-item")].filter((node) => !node.hidden);
  const index = items.indexOf(item);
  const target = items[index + direction];
  if (!target) return;
  if (direction < 0) list.insertBefore(item, target);
  else list.insertBefore(item, target.nextElementSibling);
  persistBrowseOrder();
  const grip = item.querySelector(".param-grip");
  if (grip) grip.focus();
}

function browseStamp(date) {
  return date.toISOString().replace(".000Z", "Z");
}

function applyBrowseRange(hours) {
  const end = new Date();
  end.setUTCMinutes(0, 0, 0);
  $("browse-start").value = browseStamp(new Date(end.getTime() - hours * 3600000));
  $("browse-end").value = browseStamp(end);
}

async function startBrowse() {
  const revision = ++S.browseRevision;
  try {
    const payload = {
      workspace_id: S.bootstrap.workspace_id,
      start: $("browse-start").value.trim(),
      end: $("browse-end").value.trim(),
      source: $("browse-source").value || null,
      product_id: $("browse-product").value || null,
      cadence_seconds: $("browse-cadence").value || null,
      parameters: readBrowseParameters(),
    };
    await submitPanelJob("/api/browse", payload, () =>
      revision === S.browseRevision && payload.workspace_id === S.bootstrap.workspace_id);
  } catch (error) {
    toast(error.message, true);
  }
}

function renderBrowse(result) {
  if (!result?.query_id || result.workspace_id !== S.bootstrap.workspace_id) return;
  S.browseResult = result;
  $("browse-export-status").textContent = "";
  const rows = Array.isArray(result.rows) ? result.rows : [];
  const hasImage = Boolean(result.image);
  $("browse-message").textContent = result.message;
  if (hasImage) $("browse-image").src = result.image;
  else $("browse-image").removeAttribute("src");
  $("browse-chart-layer").hidden = !hasImage;
  $("browse-chart-empty").hidden = hasImage;
  S.browseView = hasImage && result.window && Array.isArray(result.axes)
    ? {
      start: Date.parse(result.window.start),
      end: Date.parse(result.window.end),
      axes: result.axes,
    }
    : null;
  hideBrowseHover();
  $("browse-table-count").textContent = `${Number(result.count || 0).toLocaleString("zh-CN")} 条`;
  $("browse-table-scroll").hidden = rows.length === 0;
  $("browse-table-empty").hidden = rows.length > 0;
  if (rows.length) fillTable($("browse-table"), result.columns, rows);
  else $("browse-table").innerHTML = "";
  updateBusy();
}

function browseSelection(result) {
  if (!result?.query_id || result.workspace_id !== S.bootstrap.workspace_id) {
    throw new Error("环境查询已失效，请重新查询本地记录");
  }
  return {workspace_id: result.workspace_id, query_id: result.query_id};
}

async function exportBrowse() {
  if (!S.browseResult) { toast("请先查询本地记录", true); return; }
  $("browse-export-status").textContent = "正在导出 CSV…";
  try {
    const result = S.browseResult;
    await submitPanelJob("/api/browse/export", browseSelection(result), () =>
      S.browseResult === result && result.workspace_id === S.bootstrap.workspace_id);
  } catch (error) {
    $("browse-export-status").textContent = "";
    toast(error.message, true);
  }
}

function resetBrowse() {
  S.browseRevision += 1;
  S.browseResult = null;
  S.browseView = null;
  $("browse-chart-layer").hidden = true;
  $("browse-image").removeAttribute("src");
  $("browse-chart-empty").hidden = false;
  hideBrowseHover();
  $("browse-message").textContent = "选择 UTC 区间与参数后查询本地记录";
  $("browse-table").innerHTML = "";
  $("browse-table-scroll").hidden = true;
  $("browse-table-empty").hidden = false;
  $("browse-table-count").textContent = "0 条";
  $("browse-export-status").textContent = "";
  updateBusy();
}

/* Hover crosshair: map image pixels back to the requested UTC window. */
let browseProbeTimer = null;
let browseHoverPoint = null;

function hideBrowseHover() {
  if (!browseHoverPoint) return;
  clearTimeout(browseProbeTimer);
  S.browseProbeSeq += 1;
  $("browse-crosshair").hidden = true;
  $("browse-tooltip").hidden = true;
  browseHoverPoint = null;
}

function showBrowseCrosshair(x) {
  const line = $("browse-crosshair");
  line.style.left = `${x}px`;
  line.hidden = false;
}

function browseHover(event) {
  const view = S.browseView;
  const image = $("browse-image");
  if (!view || !image.naturalWidth || event.buttons) return hideBrowseHover();
  const rect = image.getBoundingClientRect();
  if (!rect.width || !rect.height) return hideBrowseHover();
  const scaleX = image.naturalWidth / rect.width;
  const scaleY = image.naturalHeight / rect.height;
  const px = (event.clientX - rect.left) * scaleX;
  const py = (event.clientY - rect.top) * scaleY;
  const row = view.axes.find((axis) => {
    const [x, y, width, height] = axis.bbox;
    return px >= x && px <= x + width && py >= y && py <= y + height;
  });
  if (!row) { hideBrowseHover(); return; }
  const fraction = (px - row.bbox[0]) / row.bbox[2];
  if (fraction < 0 || fraction > 1) { hideBrowseHover(); return; }
  const moment = view.start + fraction * (view.end - view.start);
  // Hit testing uses the transformed image. The overlays belong to the fixed viewport.
  const frame = image.parentElement.getBoundingClientRect();
  browseHoverPoint = {
    x: event.clientX - frame.left, y: event.clientY - frame.top,
    offsetX: rect.left - frame.left, scaleX,
  };
  showBrowseCrosshair(browseHoverPoint.x);
  $("browse-tooltip").hidden = true;
  clearTimeout(browseProbeTimer);
  const token = ++S.browseProbeSeq;
  const result = S.browseResult;
  browseProbeTimer = setTimeout(async () => {
    try {
      const params = new URLSearchParams({
        ...browseSelection(result), parameter: row.parameter, time: new Date(moment).toISOString(),
      });
      const data = await api(`/api/browse/probe?${params}`);
      if (token !== S.browseProbeSeq || result !== S.browseResult) return;
      showBrowseProbe(data);
    } catch (error) {
      if (token !== S.browseProbeSeq || result !== S.browseResult) return;
      hideBrowseHover();
      if (error.status === 409) resetBrowse();
      toast(error.message, true);
    }
  }, 40);
}

function showBrowseProbe(data) {
  const view = S.browseView;
  const point = browseHoverPoint;
  if (!view || !point) return;
  const row = view.axes.find((axis) => axis.parameter === data.parameter);
  if (data.time && row && view.end > view.start) {
    const fraction = (Date.parse(data.time) - view.start) / (view.end - view.start);
    showBrowseCrosshair(point.offsetX + (row.bbox[0] + fraction * row.bbox[2]) / point.scaleX);
  }
  const unit = data.unit ? ` <span class="tt-unit">${escapeHtml(data.unit)}</span>` : "";
  const samples = (data.samples || []).map((sample) => {
    const clock = sample.time && sample.time !== data.time
      ? ` <span class="tt-at">${formatSampleClock(sample.time, data.time)}</span>`
      : "";
    return `<div class="tt-row"><span class="tt-label">${escapeHtml(sample.label)}</span>` +
      `<span class="tt-value">${formatBrowseValue(sample.value)}${clock}</span></div>`;
  });
  $("browse-tooltip").innerHTML =
    `<div class="tt-title">${escapeHtml(data.parameter || "")}${unit}</div>` +
    (data.time ? `<div class="tt-time">${formatUtcMoment(data.time)}</div>` : "") +
    (samples.length ? samples.join("") : '<div class="tt-empty">该时刻没有可用观测</div>');
  positionChartTooltip($("browse-tooltip"), $("browse-chart-layer"), point);
}

function positionChartTooltip(tip, layer, point) {
  tip.hidden = false;
  let left = point.x + 14;
  if (left + tip.offsetWidth > layer.clientWidth - 4) left = point.x - tip.offsetWidth - 14;
  let top = point.y + 14;
  if (top + tip.offsetHeight > layer.clientHeight - 4) {
    top = point.y - tip.offsetHeight - 14;
  }
  tip.style.left = `${Math.max(4, left)}px`;
  tip.style.top = `${Math.max(4, top)}px`;
}

function formatUtcMoment(iso) {
  const moment = new Date(iso);
  if (Number.isNaN(moment.getTime())) return iso;
  const pad = (value) => String(value).padStart(2, "0");
  const stamp =
    `${moment.getUTCFullYear()}-${pad(moment.getUTCMonth() + 1)}-${pad(moment.getUTCDate())} ` +
    `${pad(moment.getUTCHours())}:${pad(moment.getUTCMinutes())}`;
  const seconds = moment.getUTCSeconds();
  return `${stamp}${seconds ? `:${pad(seconds)}` : ""} UTC`;
}

function formatSampleClock(iso, headerIso) {
  const moment = new Date(iso);
  const header = new Date(headerIso);
  if (Number.isNaN(moment.getTime()) || Number.isNaN(header.getTime())) return "";
  const pad = (value) => String(value).padStart(2, "0");
  const clock = `${pad(moment.getUTCHours())}:${pad(moment.getUTCMinutes())}`;
  const seconds = moment.getUTCSeconds();
  const sameDay =
    moment.getUTCFullYear() === header.getUTCFullYear() &&
    moment.getUTCMonth() === header.getUTCMonth() &&
    moment.getUTCDate() === header.getUTCDate();
  const stamp = `${clock}${seconds ? `:${pad(seconds)}` : ""}`;
  return sameDay
    ? stamp
    : `${pad(moment.getUTCMonth() + 1)}-${pad(moment.getUTCDate())} ${stamp}`;
}

function formatBrowseValue(value) {
  if (value == null || value === "") return "—";
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  if (number === 0) return "0";
  if (Math.abs(number) < .001) return number.toExponential(3);
  const digits = Math.max(0, Math.min(6, 3 - Math.floor(Math.log10(Math.abs(number)))));
  const text = number.toFixed(digits);
  return text.includes(".") ? text.replace(/0+$/, "").replace(/\.$/, "") : text;
}

/* ------------------------------------------------------------- perturbation */

const PERTURB_COLORS = ["#1f5f8b", "#a63a33", "#226b5c", "#8a6417", "#5b4b8a", "#0f6d8c"];
const PERTURB_INK = "#1b2430";
const PERTURB_MUTED = "#5f6b7a";
const PERTURB_LINE = "#bfc4c6";
const PERTURB_GRID = "#d9dcdd";

function perturbColor(index) {
  return PERTURB_COLORS[index % PERTURB_COLORS.length];
}

//: 颜色区分模型，线型区分分量；6 个 ap 历史分量各有独立样式。
const PERTURB_DASHES = ["", "7 4", "2 3", "9 3 2 3", "14 4", "9 3 2 3 2 3"];

function perturbDash(component) {
  return PERTURB_DASHES[(component - 1) % PERTURB_DASHES.length];
}

function perturbDashSvg(component) {
  const dash = perturbDash(component);
  const pattern = dash ? ` stroke-dasharray="${dash}"` : "";
  return `<svg class="line" width="24" height="8" viewBox="0 0 24 8" aria-hidden="true">` +
    `<line x1="1" y1="4" x2="23" y2="4" stroke="currentColor" stroke-width="2"${pattern}></line></svg>`;
}

async function loadPerturbation() {
  const revision = densityRevision;
  try {
    const selection = timeSelection();
    const data = await api(`/api/perturbation/inputs?${new URLSearchParams(selection)}`);
    if (revision !== densityRevision) return;
    if (!matchesDensitySelection(data) || data.models.map(model => model.run_id).join(",") !== selection.run_ids) {
      return clearExpiredTimeSelection("扰动输入与所选结果不匹配，请重新选择结果组");
    }
    S.perturb = data;
    renderPerturbation(data);
  } catch (error) {
    if (revision !== densityRevision) return;
    if (error.status === 409) return clearExpiredTimeSelection(error.message);
    S.perturb = null;
    S.perturbView = null;
    $("perturb-legend").innerHTML = "";
    $("perturb-forms").innerHTML = "";
    $("perturb-result").hidden = true;
    $("perturb-window").textContent = "";
    $("perturb-note").textContent = "";
    $("perturb-canvas").hidden = true;
    $("perturb-empty").hidden = false;
    $("perturb-empty").textContent = error.message;
  }
}

function renderPerturbation(data) {
  perturbViewport.lock();
  perturbViewport.reset();
  const start = Date.parse(data.window.start);
  const end = Date.parse(data.window.end);
  const samples = Number(data.window.samples).toLocaleString("zh-CN");
  const span = Number.isFinite(start) && Number.isFinite(end)
    ? (start === end
      ? `${formatPerturbTime(start)} · `
      : `${formatPerturbTime(start)} → ${formatPerturbTime(end)} · `)
    : "";
  $("perturb-window").textContent = `${span}${samples} 个 UTC 采样点`;
  const notes = [];
  if (data.truncated) notes.push("曲线点数超出上限，已等步长抽稀");
  if (data.models.some(model => model.curves.some(curve => curve.spatial))) {
    notes.push("同一时刻有空间差异的驱动按分量绘制空间中位数，悬停可查看该时刻的范围。计算保留各位置原值");
  }
  const vectors = data.models.flatMap((model) =>
    model.curves.filter((curve) => curve.components > 1));
  if (vectors.length) {
    notes.push("向量驱动按分量各画一条曲线，线型区分分量；参考值对全部分量取同一常数");
  }
  $("perturb-note").textContent = notes.join("；");

  const maxComponents = Math.max(
    1,
    ...data.models.flatMap((model) => model.curves.map((curve) => Number(curve.components) || 1)),
  );
  const modelLegend = data.models.map((model, index) => `
    <span class="item"><span class="swatch" style="color:${perturbColor(index)}"></span>
    ${escapeHtml(model.model_name)}</span>`).join("");
  const styleLegend = maxComponents > 1
    ? `<span class="perturb-legend-gap" aria-hidden="true"></span>` +
      Array.from({ length: maxComponents }, (_unused, part) => `
        <span class="item"><span class="style">${perturbDashSvg(part + 1)}</span>
        分量 ${part + 1}</span>`).join("")
    : "";
  $("perturb-legend").innerHTML = modelLegend + styleLegend;

  const rows = [];
  data.models.forEach((model, index) => {
    for (const curve of model.curves) {
      let row = rows.find((item) => item.name === curve.name);
      if (!row) {
        row = { name: curve.name, unit: curve.unit, components: 1, series: [] };
        rows.push(row);
      }
      row.components = Math.max(row.components, Number(curve.components) || 1);
      const parts = Array.isArray(curve.component_values)
        ? curve.component_values
        : [curve.values];
      parts.forEach((values, part) => {
        row.series.push({
          model: model.model_id,
          label: model.model_name,
          color: perturbColor(index),
          component: part + 1,
          dash: perturbDash(part + 1),
          times: curve.times,
          values,
          minimum: curve.spatial?.minimum[part],
          maximum: curve.spatial?.maximum[part],
        });
      });
    }
  });
  S.perturbView = rows.length && Number.isFinite(start) && Number.isFinite(end)
    ? { start, end, rows }
    : null;
  renderPerturbForms(data);
  $("perturb-empty").hidden = Boolean(S.perturbView);
  $("perturb-canvas").hidden = !S.perturbView;
  drawPerturbChart();
  renderPerturbResult(data.result);
}

function renderPerturbForms(data) {
  const container = $("perturb-forms");
  container.innerHTML = "";
  data.models.forEach((model, index) => {
    const card = document.createElement("div");
    card.className = "perturb-form";
    card.dataset.model = model.model_id;
    const editable = model.reference.filter((item) => !item.derived_from);
    const derived = model.reference.filter((item) => item.derived_from);
    const inputs = editable.map((item) => `
      <label title="${escapeHtml(item.description)}">
        ${escapeHtml(item.name)} <span class="unit">${escapeHtml(item.unit)}</span>
        <input type="number" step="any" min="${item.minimum}" max="${item.maximum}"
          value="${Number(item.value)}" data-driver="${escapeHtml(item.name)}">
      </label>`).join("");
    const spatialNotes = model.curves.filter(curve => curve.spatial).map(curve => {
      const { positions, window_minimum, window_maximum } = curve.spatial;
      const range = `${formatPerturbValue(window_minimum)} 至 ${formatPerturbValue(window_maximum)}`;
      return `${escapeHtml(curve.name)} 在 ${positions} 个位置有空间差异，窗口范围 ${range} ${escapeHtml(curve.unit)}`;
    });
    if (spatialNotes.length) {
      spatialNotes.push("窗口中位数按全部时刻、位置和分量的原值计算");
      if (editable.some(item => item.name === "dTc")) spatialNotes.push("dTc 默认取 0");
    }
    const notes = [
      ...spatialNotes,
      ...editable.filter((item) => Number(item.width) > 1).map((item) =>
        `${escapeHtml(item.name)} 含 ${item.width} 个分量，该常数填入全部分量`),
      ...derived.map((item) => {
        const width = Number(item.width) || 1;
        return width > 1
          ? `${escapeHtml(item.name)} 含 ${width} 个分量，不再单独输入，全部取 ${escapeHtml(item.derived_from)} 常数`
          : `${escapeHtml(item.name)} 不再单独输入，取 ${escapeHtml(item.derived_from)} 常数`;
      }),
    ];
    const vectorNote = notes.length
      ? `<p class="hint perturb-vector-note">${notes.join("；")}。</p>`
      : "";
    const derivedCount = derived.length ? ` · ${derived.length} 项随源驱动` : "";
    card.innerHTML = `
      <div class="perturb-form-head">
        <span class="swatch" style="background:${perturbColor(index)}"></span>
        <strong>${escapeHtml(model.model_name)}</strong>
        <span class="hint">${escapeHtml(model.driver_mode)} · ${editable.length} 个输入${derivedCount}</span>
      </div>
      <div class="perturb-inputs">${inputs}</div>
      ${vectorNote}
      <div class="perturb-form-actions">
        <span class="perturb-form-status" data-status></span>
        <button type="button" class="secondary" data-fill>窗口中位数</button>
        <button type="button" class="primary" data-compute>计算</button>
      </div>`;
    card.querySelector("[data-fill]").addEventListener("click", () => {
      for (const input of card.querySelectorAll("[data-driver]")) {
        const item = model.reference.find((entry) => entry.name === input.dataset.driver);
        if (item) input.value = String(Number(item.value));
      }
      card.querySelector("[data-status]").textContent = "已填入窗口中位数";
    });
    card.querySelector("[data-compute]").addEventListener("click", () => computePerturbation(model));
    container.appendChild(card);
  });
}

async function computePerturbation(model) {
  const panel = S.perturb;
  if (!matchesDensitySelection(panel) || !panel.models.includes(model)) {
    return toast("扰动输入已失效，请重新选择结果组", true);
  }
  const card = [...document.querySelectorAll(".perturb-form")]
    .find((item) => item.dataset.model === model.model_id);
  if (!card) return;
  const reference = {};
  for (const input of card.querySelectorAll("[data-driver]")) {
    const value = Number(input.value);
    if (!input.value.trim() || !Number.isFinite(value)) {
      toast(`${input.dataset.driver} 需要填写数值`, true);
      input.focus();
      return;
    }
    reference[input.dataset.driver] = value;
  }
  const status = card.querySelector("[data-status]");
  status.textContent = "已提交…";
  try {
    trackJob(await api("/api/perturbation", {
      workspace_id: panel.workspace_id, result_id: panel.result_id, run_id: model.run_id,
      model: model.model_id, reference,
    }));
  } catch (error) {
    status.textContent = "";
    toast(error.message, true);
  }
}

function renderPerturbResult(result) {
  if (!result || !result.image) {
    $("perturb-result").hidden = true;
    $("perturb-image").removeAttribute("src");
    return;
  }
  $("perturb-image").src = result.image;
  $("perturb-result").hidden = false;
  $("perturb-result-note").textContent = `${result.rows.length} 个模型 · Δρ 单位 kg/m³`;
  $("perturb-diagnostics").textContent = (result.diagnostics || []).join("\n");
  fillTable($("perturb-table"), result.columns, result.rows);
}

function perturbRowHeight(row) {
  if (row.components <= 1) return 62;
  return Math.min(124, 62 + (row.components - 1) * 10);
}

function perturbLayout() {
  const view = S.perturbView;
  const box = $("perturb-chart-box");
  if (!view || !box.clientWidth) return null;
  const width = Math.max(320, box.clientWidth - 12);
  const gap = 14;
  const top = 6;
  const bottom = 24;
  const left = 62;
  const right = 14;
  const heights = view.rows.map(perturbRowHeight);
  const height = top + heights.reduce((sum, value) => sum + value, 0)
    + gap * Math.max(0, heights.length - 1) + bottom;
  return { width, height, gap, top, bottom, left, right, heights };
}

function perturbRowTop(layout, index) {
  let top = layout.top;
  for (let position = 0; position < index; position += 1) {
    top += layout.heights[position] + layout.gap;
  }
  return top;
}

function perturbX(layout, time) {
  const view = S.perturbView;
  const span = view.end - view.start || 1;
  return layout.left + ((time - view.start) / span) * (layout.width - layout.left - layout.right);
}

function perturbRange(row) {
  let lower = Infinity;
  let upper = -Infinity;
  for (const series of row.series) {
    for (const value of series.values) {
      if (!Number.isFinite(value)) continue;
      lower = Math.min(lower, value);
      upper = Math.max(upper, value);
    }
  }
  if (!Number.isFinite(lower) || !Number.isFinite(upper)) return [0, 1];
  return upper >= lower ? [lower, upper] : [upper, lower];
}

// Round tick values instead of the padded bounds: an ap axis must never read -0.52.
function perturbTicks(lower, upper) {
  if (!Number.isFinite(lower) || !Number.isFinite(upper)) return [0, 1];
  const nonNegative = lower >= 0;
  if (upper === lower) {
    const padding = Math.max(Math.abs(upper) * 0.05, 0.5);
    lower -= padding;
    upper += padding;
  }
  const magnitude = 10 ** Math.floor(Math.log10((upper - lower) / 3));
  const residual = (upper - lower) / 3 / magnitude;
  let step = (residual <= 1 ? 1 : residual <= 2 ? 2 : residual <= 5 ? 5 : 10) * magnitude;
  let first = Math.floor(lower / step) * step;
  let last = Math.ceil(upper / step) * step;
  while ((last - first) / step > 3) {
    step *= 2;
    first = Math.floor(lower / step) * step;
    last = Math.ceil(upper / step) * step;
  }
  if (nonNegative && first < 0) first = 0;
  const ticks = [];
  for (let value = first; value <= last + step * 1e-9; value += step) {
    ticks.push(Number(value.toPrecision(12)));
  }
  return ticks;
}

function perturbY(layout, rowTop, rowHeight, domain, value) {
  const plotTop = rowTop + 16;
  const plotHeight = rowHeight - 16;
  const span = domain[1] - domain[0] || 1;
  return plotTop + plotHeight - ((value - domain[0]) / span) * plotHeight;
}

function drawPerturbChart() {
  hidePerturbHover();
  const view = S.perturbView;
  const layout = perturbLayout();
  const canvas = $("perturb-canvas");
  if (!view || !layout) return;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(layout.width * dpr);
  canvas.height = Math.round(layout.height * dpr);
  canvas.style.height = `${layout.height}px`;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, layout.width, layout.height);
  ctx.font = "11px " + getComputedStyle(document.body).fontFamily;

  view.rows.forEach((row, index) => {
    const rowTop = perturbRowTop(layout, index);
    const rowHeight = layout.heights[index];
    const [lower, upper] = perturbRange(row);
    const ticks = perturbTicks(lower, upper);
    const domain = [ticks[0], ticks[ticks.length - 1]];
    row.domain = domain;
    ctx.fillStyle = PERTURB_INK;
    ctx.font = "600 11px " + getComputedStyle(document.body).fontFamily;
    ctx.textAlign = "left";
    ctx.textBaseline = "alphabetic";
    const width = row.components > 1 ? ` · ${row.components} 个分量` : "";
    const spatial = row.series.some(series => series.minimum) ? " · 空间中位数" : "";
    ctx.fillText(`${row.name} · ${row.unit}${width}${spatial}`, layout.left, rowTop + 9);
    ctx.font = "10px " + getComputedStyle(document.body).fontFamily;
    ctx.fillStyle = PERTURB_MUTED;
    ctx.textAlign = "right";
    ticks.forEach((tick, position) => {
      const y = perturbY(layout, rowTop, rowHeight, domain, tick);
      ctx.fillText(formatPerturbValue(tick), layout.left - 6, y + 3);
      ctx.strokeStyle = position === 0 || position === ticks.length - 1
        ? PERTURB_LINE
        : PERTURB_GRID;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(layout.left, y);
      ctx.lineTo(layout.width - layout.right, y);
      ctx.stroke();
    });
    for (const series of row.series) {
      ctx.strokeStyle = series.color;
      ctx.lineWidth = row.components > 1 ? 1.4 : 1.7;
      ctx.setLineDash(series.dash ? series.dash.split(" ").map(Number) : []);
      ctx.beginPath();
      series.times.forEach((time, point) => {
        if (!Number.isFinite(series.values[point])) return;
        const x = perturbX(layout, time);
        const y = perturbY(layout, rowTop, rowHeight, domain, series.values[point]);
        if (Number.isFinite(series.values[point-1])) ctx.lineTo(x, y);
        else if (Number.isFinite(series.values[point+1])) ctx.moveTo(x, y);
        else {
          ctx.moveTo(x+2, y);
          ctx.arc(x, y, 2, 0, 2*Math.PI);
        }
      });
      ctx.stroke();
      ctx.setLineDash([]);
    }
  });

  const axisY = layout.height - layout.bottom + 4;
  ctx.strokeStyle = PERTURB_LINE;
  ctx.beginPath();
  ctx.moveTo(layout.left, axisY);
  ctx.lineTo(layout.width - layout.right, axisY);
  ctx.stroke();
  ctx.fillStyle = PERTURB_MUTED;
  ctx.font = "10px " + getComputedStyle(document.body).fontFamily;
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  const ticks = 4;
  for (let tick = 0; tick <= ticks; tick += 1) {
    const time = view.start + ((view.end - view.start) * tick) / ticks;
    const x = perturbX(layout, time);
    ctx.beginPath();
    ctx.moveTo(x, axisY);
    ctx.lineTo(x, axisY + 4);
    ctx.stroke();
    const label = perturbTickLabel(time, view.end - view.start);
    ctx.textAlign = tick === 0 ? "left" : tick === ticks ? "right" : "center";
    ctx.fillText(label, x, axisY + 6);
  }
}

function perturbTickLabel(time, span) {
  const moment = new Date(time);
  const pad = (value) => String(value).padStart(2, "0");
  const clock = `${pad(moment.getUTCHours())}:${pad(moment.getUTCMinutes())}`;
  const day = `${pad(moment.getUTCMonth() + 1)}-${pad(moment.getUTCDate())}`;
  return span >= 2 * 86400000 ? day : `${day} ${clock}`;
}

function formatPerturbValue(value) {
  if (value == null || value === "") return "—";
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  if (number === 0) return "0";
  const magnitude = Math.abs(number);
  if (magnitude >= 1000 || magnitude < 0.01) return number.toExponential(2);
  return String(Number(number.toPrecision(4)));
}

function formatPerturbTime(ms) {
  const moment = new Date(ms);
  const pad = (value) => String(value).padStart(2, "0");
  return `${moment.getUTCFullYear()}-${pad(moment.getUTCMonth() + 1)}-${pad(moment.getUTCDate())} ` +
    `${pad(moment.getUTCHours())}:${pad(moment.getUTCMinutes())} UTC`;
}

function nearestIndex(times, target) {
  let low = 0;
  let high = times.length - 1;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (times[middle] < target) low = middle + 1;
    else high = middle;
  }
  if (low > 0 && Math.abs(times[low - 1] - target) <= Math.abs(times[low] - target)) return low - 1;
  return low;
}

function perturbHover(event) {
  const view = S.perturbView;
  const layout = perturbLayout();
  if (!view || !layout || event.buttons) return hidePerturbHover();
  const canvas = $("perturb-canvas");
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return hidePerturbHover();
  const scaleX = rect.width / layout.width, scaleY = rect.height / layout.height;
  const x = (event.clientX - rect.left) / scaleX;
  const y = (event.clientY - rect.top) / scaleY;
  const index = view.rows.findIndex((_row, position) => {
    const top = perturbRowTop(layout, position);
    return y >= top && y <= top + layout.heights[position];
  });
  if (index < 0 || x < layout.left || x > layout.width - layout.right) {
    hidePerturbHover();
    return;
  }
  const row = view.rows[index];
  const fraction = (x - layout.left) / (layout.width - layout.left - layout.right);
  const time = view.start + fraction * (view.end - view.start);
  // Each model's constant runs are compressed independently, so the nearest displayed
  // timestamp may not belong to the first series in the row.
  let sample = Infinity;
  for (const { times } of row.series) {
    const stamp = times[nearestIndex(times, time)];
    if (Math.abs(stamp - time) < Math.abs(sample - time)) sample = stamp;
  }
  if (!Number.isFinite(sample) || !row.domain) return hidePerturbHover();
  // Keep the full-resolution bitmap untouched while the pointer moves.
  if (S.perturbHover?.row !== index || S.perturbHover.time !== sample) {
    S.perturbHover = { row: index, time: sample };
    const frame = canvas.parentElement.getBoundingClientRect();
    const screenX = stamp => rect.left - frame.left + perturbX(layout, stamp) * scaleX;
    const rowTop = perturbRowTop(layout, index);
    const line = $("perturb-crosshair");
    line.style.left = `${screenX(sample)}px`;
    line.hidden = false;
    const markers = $("perturb-markers");
    markers.innerHTML = row.series.map(series => {
      const pos = nearestIndex(series.times, sample);
      if (!Number.isFinite(series.values[pos])) return "";
      const y = perturbY(layout, rowTop, layout.heights[index], row.domain, series.values[pos]);
      const left = screenX(series.times[pos]), top = rect.top - frame.top + y * scaleY;
      return `<span style="left:${left}px;top:${top}px;background:${series.color}"></span>`;
    }).join("");
    markers.hidden = false;
    showPerturbTooltip(row, sample);
  }
  const box = $("perturb-chart-box");
  const bounds = box.getBoundingClientRect();
  positionChartTooltip($("perturb-tooltip"), box, {
    x: event.clientX - bounds.left, y: event.clientY - bounds.top,
  });
}

function hidePerturbHover() {
  if (!S.perturbHover) return;
  S.perturbHover = null;
  $("perturb-crosshair").hidden = true;
  $("perturb-markers").hidden = true;
  $("perturb-tooltip").hidden = true;
}

function showPerturbTooltip(row, time) {
  const groups = [];
  for (const series of row.series) {
    if (!series.times.length) continue;
    const point = nearestIndex(series.times, time);
    let group = groups.find((item) => item.model === series.model);
    if (!group) {
      group = { model: series.model, label: series.label, color: series.color, time: series.times[point], parts: [] };
      groups.push(group);
    }
    const value = formatPerturbValue(series.values[point]);
    const text = series.minimum
      ? `空间中位数 ${value}（${formatPerturbValue(series.minimum[point])} 至 ${formatPerturbValue(series.maximum[point])}）`
      : value;
    group.parts.push({ component: series.component, text });
  }
  const lines = groups.map((group) => {
    const parts = [...group.parts].sort((left, right) => left.component - right.component);
    const text = row.components > 1
      ? parts.map((part) => `#${part.component} ${part.text}`).join(" · ")
      : parts[0].text;
    const wide = row.components > 1 ? " vector" : "";
    const clock = group.time === time ? "" : ` <span class="tt-at">${formatSampleClock(group.time, time)}</span>`;
    return `<div class="tt-row"><span class="tt-label">` +
      `<span class="swatch" style="display:inline-block;width:8px;height:8px;border-radius:2px;` +
      `margin-right:5px;background:${group.color}"></span>${escapeHtml(group.label)}</span>` +
      `<span class="tt-value${wide}">${text}${clock}</span></div>`;
  });
  const tooltip = $("perturb-tooltip");
  tooltip.innerHTML =
    `<div class="tt-title">${escapeHtml(row.name)} <span class="tt-unit">${escapeHtml(row.unit)}</span></div>` +
    `<div class="tt-time">${formatUtcMoment(time)}</div>` + lines.join("");
}

/* ---------------------------------------------------------------------- sync */

const SYNC_MODE_LABELS = { full: "全量下载", missing: "补全缺失", check: "仅检查覆盖" };

function syncSources() {
  return [...new Set(S.bootstrap.products.map((product) => product.source))].sort();
}

function syncSourceProducts(source) {
  return S.bootstrap.products.filter((product) => product.source === source);
}

function syncSourceDisabled(source) {
  return (S.bootstrap.disabled_sources || []).includes(source);
}

function syncEnabledSources() {
  return syncSources().filter((source) => !syncSourceDisabled(source));
}

function shownStamp(text) {
  const value = String(text || "").trim();
  return value || "未填写";
}

function shortUtc(value) {
  const text = String(value || "").trim();
  const match = text.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/);
  return match ? `${match[1]} ${match[2]}Z` : shownStamp(text);
}

/* The sync page keeps a single download window shared by every mode and scope. */
function syncWindow() {
  return {
    start: $("sync-window-start").value.trim(),
    end: $("sync-window-end").value.trim(),
  };
}

function fillSyncSources() {
  const select = $("sync-source");
  const previous = select.value;
  select.innerHTML = syncSources().map((source) => {
    const count = syncSourceProducts(source).length;
    return `<option value="${escapeHtml(source)}">${escapeHtml(source)}` +
      `${syncSourceDisabled(source) ? "（已停用）" : ""} · ${count} 个产品</option>`;
  }).join("");
  if (previous && [...select.options].some((option) => option.value === previous)) {
    select.value = previous;
  }
}

function syncSourceRows(source) {
  const card = S.syncOverview && S.syncOverview.sources.find((item) => item.source === source);
  return card ? card.rows : null;
}

function syncSourceChanged() {
  const source = $("sync-source").value;
  const products = syncSourceProducts(source);
  $("sync-source-enabled").checked = Boolean(source) && !syncSourceDisabled(source);
  const card = S.syncOverview && S.syncOverview.sources.find((item) => item.source === source);
  $("sync-use-coverage").disabled = !(card && card.rows > 0 && card.first_utc && card.end_utc);
  if (!products.length) {
    $("sync-source-detail").textContent = "没有可用的数据产品";
    updateSyncScopes();
    return;
  }
  const parameters = [...new Set(products.flatMap((product) => product.parameters))];
  const cadences = [...new Set(products.map((product) => product.cadence_seconds))]
    .sort((a, b) => a - b).map((value) => `${value} s`).join(" / ");
  const rows = syncSourceRows(source);
  $("sync-source-detail").textContent =
    `${products.length} 个产品 · ${products.map((product) => product.product_id).join("、")}` +
    ` · 参数 ${parameters.join("、")} · 原始分辨率 ${cadences}` +
    (rows === null ? "" : ` · 本地 ${Number(rows).toLocaleString("zh-CN")} 条记录`);
  updateSyncScopes();
}

function updateSyncScopes() {
  if (!S.bootstrap) return;
  const source = $("sync-source").value;
  const sourceProducts = syncSourceProducts(source);
  const enabled = syncEnabledSources();
  const enabledProducts = S.bootstrap.products.filter(
    (product) => enabled.includes(product.source));
  const span = syncWindow();
  const range = `${shownStamp(span.start)} →\n${shownStamp(span.end)}`;
  const sourceLabel = source || "未选择数据源";
  $("sync-source-full-scope").textContent =
    `${sourceLabel} · ${sourceProducts.length} 个产品\n${range}`;
  $("sync-source-fill-scope").textContent =
    `${sourceLabel} · ${sourceProducts.length} 个产品\n${range}`;
  const allLabel = `全部数据源 ${enabled.length}/${syncSources().length} 个已启用`;
  $("sync-all-full-scope").textContent =
    `${allLabel} · ${enabledProducts.length} 个产品\n${range}`;
  $("sync-all-fill-scope").textContent =
    `${allLabel} · ${enabledProducts.length} 个产品\n${range}`;
  $("sync-action-hint").textContent =
    "全量下载会覆盖同键记录，开始前需确认。" +
    (syncSourceDisabled(source) ? ` 当前数据源 ${source} 已停用，需先启用才能下载。` : "");
}

function renderSyncOverview(data) {
  S.syncOverview = data;
  const cards = data.sources.map((source) => {
    const range = source.rows
      ? `${escapeHtml(shortUtc(source.first_utc))} → ${escapeHtml(shortUtc(source.last_utc))}`
      : "本地暂无记录";
    const shown = source.parameters.slice(0, 6);
    const more = source.parameters.length - shown.length;
    const chips = shown.map((name) => `<span>${escapeHtml(name)}</span>`).join("") +
      (more > 0 ? `<span>+${more}</span>` : "");
    return `<div class="source-card${source.rows ? "" : " empty"}">
      <div class="head">${escapeHtml(source.source)}
        <span class="tag${source.enabled ? "" : " off"}">${source.enabled ? "已启用" : "已停用"}</span>
      </div>
      <div class="range">${range}</div>
      <div class="meta">${source.products.length} 个产品 · `
      + `${Number(source.rows).toLocaleString("zh-CN")} 条记录</div>
      <div class="params">${chips}</div>
    </div>`;
  }).join("");
  $("sync-source-cards").innerHTML = cards || '<p class="empty">尚未注册数据源</p>';

  const rows = [];
  for (const source of data.sources) {
    for (const product of source.products) {
      for (const period of product.periods) {
        rows.push([source.source, product.product_id, period.label,
          period.parameters.join("、"), period.rows]);
      }
    }
  }
  if (rows.length) {
    fillTable($("sync-periods"), ["数据源", "产品", "时段", "物理量", "记录数"], rows);
    $("sync-overview-message").textContent =
      `已有 ${rows.length} 个产品时段 · 更新于 ${data.generated_at}`;
  } else {
    $("sync-periods").innerHTML =
      '<thead><tr><th>数据源</th><th>产品</th><th>时段</th><th>物理量</th><th>记录数</th></tr></thead>' +
      '<tbody><tr><td colspan="5">本地库还没有观测记录。选择时间段后用全量下载获取历史数据。</td></tr></tbody>';
    $("sync-overview-message").textContent = "本地库还没有观测记录";
  }
  syncSourceChanged();
}

async function loadSyncOverview() {
  if (!S.bootstrap) return;
  if (syncing()) {
    $("sync-overview-message").textContent = "正在同步数据，完成后自动刷新覆盖时段";
    return;
  }
  try {
    renderSyncOverview(await api("/api/sync/overview"));
  } catch (error) {
    if (error.name === "AbortError") return;
    $("sync-overview-message").textContent = `读取本地覆盖失败：${error.message}`;
    toast(error.message, true);
  }
}

/* ------------------------------------------------------- coverage calendar */

const COVERAGE_CELL_STEP = 14; // 11px cell + 3px gap, keep in sync with app.css
const COVERAGE_WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"];

function coverageDay(text) {
  const [year, month, day] = String(text).split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day));
}

function coverageStamp(date) {
  return date.toISOString().slice(0, 10);
}

async function loadSyncCoverage() {
  if (!S.bootstrap) return;
  const token = ++S.coverageSeq;
  if (syncing()) {
    $("sync-coverage-body").hidden = $("sync-coverage-empty").hidden = true;
    $("sync-coverage-message").textContent = "正在同步数据，完成后自动刷新覆盖图";
    return;
  }
  const source = $("sync-source").value;
  $("sync-coverage-refresh").disabled = true;
  $("sync-coverage-message").textContent = "正在读取本地覆盖…";
  try {
    const query = source ? `?source=${encodeURIComponent(source)}` : "";
    const data = await api(`/api/sync/coverage${query}`);
    if (token !== S.coverageSeq) return; // a newer request already answered
    renderCoverage(data);
  } catch (error) {
    if (token !== S.coverageSeq) return;
    renderCoverageFailure(source, error);
  } finally {
    if (token === S.coverageSeq) $("sync-coverage-refresh").disabled = false;
  }
}

function renderCoverage(data) {
  const days = (data && data.days) || [];
  const scope = data && data.source ? `数据源 ${data.source}` : "全部数据源";
  $("sync-coverage-weeks").innerHTML = "";
  $("sync-coverage-months").innerHTML = "";
  if (!days.length) {
    $("sync-coverage-body").hidden = true;
    $("sync-coverage-empty").hidden = false;
    $("sync-coverage-empty").textContent = data && data.source
      ? `数据源 ${data.source} 本地还没有观测记录。选择下载时间段后开始下载。`
      : "本地还没有观测记录。选择下载时间段后开始下载。";
    $("sync-coverage-message").textContent = `${scope} · 暂无本地记录`;
    return;
  }
  const byDate = new Map(days.map((day) => [day.date, day]));
  const first = coverageDay(days[0].date);
  const last = coverageDay(days[days.length - 1].date);
  const start = new Date(first);
  start.setUTCDate(start.getUTCDate() - ((start.getUTCDay() + 6) % 7)); // Monday
  const end = new Date(last);
  end.setUTCDate(end.getUTCDate() + (6 - ((end.getUTCDay() + 6) % 7))); // Sunday

  const weeks = $("sync-coverage-weeks");
  const months = $("sync-coverage-months");
  let cursor = new Date(start);
  let column = 0;
  let labelled = "";
  let labelledColumn = -99;
  while (cursor <= end) {
    const week = document.createElement("div");
    week.className = "coverage-week";
    for (let row = 0; row < 7; row += 1) {
      const stamp = coverageStamp(cursor);
      const entry = byDate.get(stamp);
      const cell = document.createElement("span");
      if (cursor < first || cursor > last) {
        cell.className = "cell outside";
      } else if (entry) {
        const ratio = entry.expected ? Math.round((entry.samples / entry.expected) * 100) : 0;
        cell.className = `cell level-${entry.level}`;
        cell.title = `${stamp} ${COVERAGE_WEEKDAYS[row]} · ` +
          `${Number(entry.samples).toLocaleString("zh-CN")}/` +
          `${Number(entry.expected).toLocaleString("zh-CN")} 个已存时间标签（${ratio}%；含缺测填充值）· ` +
          `${entry.products} 个产品`;
      } else {
        cell.className = "cell level-0";
        cell.title = `${stamp} ${COVERAGE_WEEKDAYS[row]} · 无记录`;
      }
      week.appendChild(cell);
      cursor.setUTCDate(cursor.getUTCDate() + 1);
    }
    weeks.appendChild(week);
    // Label the week that contains the 1st of a month, using its Thursday.
    const thursday = new Date(cursor);
    thursday.setUTCDate(thursday.getUTCDate() - 4);
    const month = thursday.getUTCMonth();
    const monthKey = `${thursday.getUTCFullYear()}-${month}`;
    if (monthKey !== labelled && column > labelledColumn + 2) {
      const label = document.createElement("span");
      label.textContent = month === 0 ? `${thursday.getUTCFullYear()}年` : `${month + 1}月`;
      label.style.left = `${column * COVERAGE_CELL_STEP}px`;
      months.appendChild(label);
      labelled = monthKey;
      labelledColumn = column;
    }
    column += 1;
  }
  months.style.width = `${column * COVERAGE_CELL_STEP}px`;
  const products = data.products || [];
  const covered = products.filter((item) => item.samples > 0).length;
  const partial = covered < products.length ? "（密度按已有记录的产品计算）" : "";
  $("sync-coverage-summary").textContent =
    `${scope} · 已覆盖 ${covered}/${products.length} 个产品 · ` +
    `${days.length.toLocaleString("zh-CN")} 天有记录 · ` +
    `${Number(data.total_samples || 0).toLocaleString("zh-CN")} 个采样点 · ` +
    `${data.first_day} → ${data.last_day} · 每格一天（UTC），颜色越深当日已存时间标签越多${partial}。` +
    "包含源缺测填充值；不代表各参数均有效，也不代表某一分辨率的模型驱动完整。";
  $("sync-coverage-body").hidden = false;
  // Measure after revealing the calendar. Reopening the page also reloads it.
  const scroll = $("sync-coverage-scroll");
  scroll.scrollLeft = scroll.scrollWidth - scroll.clientWidth;
  $("sync-coverage-empty").hidden = true;
  $("sync-coverage-message").textContent = `${scope} · 更新于 ${shortUtc(data.generated_at)}`;
}

function renderCoverageFailure(source, error) {
  $("sync-coverage-weeks").innerHTML = "";
  $("sync-coverage-months").innerHTML = "";
  $("sync-coverage-body").hidden = true;
  $("sync-coverage-empty").hidden = false;
  $("sync-coverage-empty").textContent =
    `读取覆盖失败：${error.message}。本地库可能正被占用，可稍后点击“刷新覆盖图”重试。`;
  $("sync-coverage-message").textContent =
    `${source ? `数据源 ${source}` : "全部数据源"} · 读取失败`;
}

function fillSyncWindowsFromCoverage() {
  const source = $("sync-source").value;
  const card = S.syncOverview && S.syncOverview.sources.find((item) => item.source === source);
  if (!card || !card.first_utc || !card.end_utc || !card.rows) {
    toast("所选数据源没有本地记录，无法填充覆盖区间", true);
    return;
  }
  $("sync-window-start").value = card.first_utc;
  $("sync-window-end").value = card.end_utc;
  updateSyncScopes();
  toast(`已用 ${source} 的本地覆盖 ${shortUtc(card.first_utc)} → ${shortUtc(card.end_utc)} 填充下载时间段`);
}

async function toggleSource(enabled) {
  const source = $("sync-source").value;
  if (!source) { toast("请先选择数据源", true); return; }
  try {
    applyBootstrap(await api("/api/settings", { source, enabled }));
    toast(`${enabled ? "已启用" : "已停用"}数据源 ${source} 的历史下载`);
  } catch (error) {
    toast(error.message, true);
  }
}

async function startBatchSync(mode, scope) {
  const source = $("sync-source").value;
  if (scope === "source" && !source) { toast("请选择数据源", true); return; }
  const span = syncWindow();
  if (!span.start || !span.end) {
    toast("请填写下载时间段的开始和结束 UTC", true);
    return;
  }
  const products = scope === "source"
    ? syncSourceProducts(source)
    : S.bootstrap.products.filter((product) => !syncSourceDisabled(product.source));
  if (!products.length) { toast("没有可下载的数据产品", true); return; }
  const scopeLabel = scope === "source"
    ? `数据源 ${source}`
    : `全部 ${syncEnabledSources().length} 个已启用数据源`;
  const label = SYNC_MODE_LABELS[mode];
  if (mode === "full") {
    const confirmed = window.confirm(
      `${label}：${scopeLabel}，共 ${products.length} 个产品。\n` +
      `时间段 ${span.start} → ${span.end}（UTC）。\n\n` +
      "全量下载会重新请求整段区间并覆盖同键记录，数据量大时耗时较长。确认开始？");
    if (!confirmed) return;
  }
  try {
    const job = await api("/api/sync/batch", {
      scope,
      source: scope === "source" ? source : null,
      mode,
      start: span.start,
      end: span.end,
    });
    $("sync-run-note").textContent =
      `${label} · ${scopeLabel} · ${span.start} → ${span.end} · 共 ${products.length} 个产品`;
    $("sync-result").textContent = "";
    $("sync-targets-box").hidden = true;
    trackJob(job);
  } catch (error) {
    toast(error.message, true);
    $("sync-result").textContent = error.message;
  }
}

async function renderSync(result) {
  $("sync-result").textContent = (result.lines || []).join("\n");
  if (result.targets) {
    fillTable($("sync-targets"), result.targets.columns, result.targets.rows);
    $("sync-targets-box").hidden = false;
  } else {
    $("sync-targets-box").hidden = true;
  }
  if (result.jobs) {
    S.syncTable = result.jobs;
    buildSyncStatusFilter(result.jobs);
    fillSyncJobs();
  }
  if (result.summary) {
    const summary = result.summary;
    $("sync-run-note").textContent =
      `${result.mode_label || "同步"}完成 · ${summary.products} 个产品 · ` +
      `写入 ${Number(summary.rows).toLocaleString("zh-CN")} 条 · 下载 ${summary.downloaded} 个 · ` +
      (summary.empty ? `未返回观测 ${summary.empty} 个 · ` : "") +
      `失败 ${summary.failed} 个 · 跳过 ${summary.skipped} 个`;
  }
  if (result.failed && result.failed.length) {
    toast(`${result.failed.length} 个产品失败 · ${result.failed[0]}`, true);
  } else if (result.summary?.empty) {
    toast(`${result.summary.empty} 个产品未返回观测，请核对可用时段`, true);
  } else if (result.summary) {
    toast(`${result.mode_label || "同步"}完成 · 写入 ` +
      `${Number(result.summary.rows).toLocaleString("zh-CN")} 条`);
  } else if (result.complete === false) {
    status("仍有缺口 · 见覆盖详情", "incomplete");
  }
  await Promise.all([loadSyncOverview(), loadSyncCoverage()]);
}

function buildSyncStatusFilter(table) {
  const select = $("sync-status");
  const index = table.columns.indexOf("状态");
  const statuses = [...new Set(table.rows.map((row) => row[index]).filter(Boolean))];
  const previous = select.value;
  select.innerHTML = '<option value="">全部</option>' +
    statuses.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
  if (statuses.includes(previous)) select.value = previous;
}

function fillSyncJobs() {
  const table = S.syncTable;
  S.syncSelection = null;
  $("sync-retry").disabled = true;
  $("sync-job-details").textContent = "";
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
      updateBusy();
      $("sync-job-details").textContent = JSON.stringify(S.syncSelection, null, 2);
      for (const other of $("sync-jobs").querySelectorAll("tbody tr")) {
        other.classList.toggle("selected", other === tr);
      }
    });
  }
  if (statusIndex < 0) return;
}

async function loadSyncJobs() {
  if (syncing()) return;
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

/* ---------------------------------------------------------------- navigation */

// The highlight follows the actual button bounds, including wrapped tabs and resized windows.
// Scroll offsets stay in the group's coordinate system. No per-frame JS or chart reflow.
function bindSelectionTrack(group) {
  const buttons = [...group.querySelectorAll("button")];
  function position() {
    const active = group.querySelector('[aria-current="page"], [aria-selected="true"], [aria-pressed="true"]');
    if (!active?.offsetWidth) return;
    group.style.setProperty("--marker-x", `${active.offsetLeft}px`);
    group.style.setProperty("--marker-y", `${active.offsetTop}px`);
    group.style.setProperty("--marker-w", `${active.offsetWidth}px`);
    group.style.setProperty("--marker-h", `${active.offsetHeight}px`);
    group.classList.add("tracked");
  }
  const changes = new MutationObserver(position);
  changes.observe(group, {
    subtree: true,
    attributes: true,
    attributeFilter: ["aria-current", "aria-selected", "aria-pressed"],
  });
  const sizes = new ResizeObserver(position);
  sizes.observe(group);
  for (const button of buttons) sizes.observe(button);
  position();
}

function resetWorkspace(next) {
  clearTimeout(S.pollTimer);
  Object.assign(S, {
    job: null, pollingId: null, pollFailures: 0, cancelRequestedId: null, jobPanelCurrent: null,
    syncSelection: null, syncTable: null, syncOverview: null, results: null, densityId: "",
  });
  ++S.coverageSeq;
  for (const id of ["sync-job-details", "sync-jobs", "sync-run-note", "sync-result", "sync-targets",
    "sync-coverage-weeks", "sync-coverage-months", "sync-coverage-summary", "sync-coverage-message",
    "sync-overview-message", "sync-source-cards", "sync-periods", "history-details-text", "overview-message",
    "overview-coverage", "overview-stored", "overview-recent", "overview-models", "log"]) {
    $(id).replaceChildren();
  }
  $("sync-status").replaceChildren(new Option("全部", ""));
  $("sync-coverage-refresh").disabled = false;
  $("sync-targets-box").hidden = $("sync-coverage-body").hidden = $("job-recheck").hidden = true;
  $("progress-bar").classList.remove("indeterminate");
  $("progress-bar").style.width = "0";
  $("history-table").querySelector("tbody").replaceChildren();
  $("history-task").value = $("history-model").value = "";
  historyBar.update();
  densitySelections.clear();
  resetBrowse();
  resetComparison();
  applyBootstrap(next);
  if (S.page === "settings") showSettingsTab(S.settingsTab);
  if (S.page === "sync") { loadSyncJobs(); loadSyncCoverage(); }
  status("工作区已就绪", "ready");
}

function bindWorkspace() {
  const nav = $("nav");
  nav.setAttribute("aria-label", "主要功能");
  for (const button of nav.querySelectorAll("button")) {
    button.title = button.textContent;
    button.setAttribute("aria-controls", `page-${button.dataset.page}`);
    button.insertAdjacentHTML("afterbegin",
      `<svg class="icon" aria-hidden="true"><use href="/static/icons.svg#${button.dataset.page}"/></svg>`);
  }
  if (typeof ResizeObserver !== "undefined") {
    for (const group of document.querySelectorAll('#nav, [role="tablist"], .orbit-compare-modes')) {
      bindSelectionTrack(group);
    }
  }
  for (const link of document.querySelectorAll(".pane-links a")) {
    link.addEventListener("click", event => {
      event.preventDefault();
      const pane = document.querySelector(link.hash);
      pane.focus({ preventScroll: true });
      const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
      pane.scrollIntoView({ block: "start", behavior: reduce ? "instant" : "smooth" });
    });
  }
  const toggle = $("toggle-sidebar");
  toggle.addEventListener("click", () => {
    const compact = nav.classList.toggle("compact");
    toggle.setAttribute("aria-expanded", String(!compact));
    toggle.title = compact ? "展开侧栏" : "收起侧栏";
    toggle.setAttribute("aria-label", toggle.title);
  });
  $("open-history").addEventListener("click", () => {
    S.settingsTab = "history";
    showPage("settings");
    $("settings-tab-history").focus({ preventScroll: true });
  });
}

function showPage(page) {
  if (S.page !== page) {
    mapToken += 1;
    $("workspace").scrollTop = 0;
    $(`page-${page}`).classList.add("entered");
  }
  S.page = page;
  window.ResultControls?.refresh();
  window.OrbitUI?.show(page);
  for (const button of document.querySelectorAll("#nav button")) {
    const current = button.dataset.page === page;
    button.classList.toggle("active", current);
    if (current) {
      button.setAttribute("aria-current", "page");
      button.scrollIntoView({ block: "nearest", inline: "nearest" });
    } else {
      button.removeAttribute("aria-current");
    }
  }
  for (const section of document.querySelectorAll(".page")) {
    section.classList.toggle("active", section.id === `page-${page}`);
  }
  if (page === "settings") showSettingsTab(S.settingsTab);
  if (page === "sync") { loadSyncJobs(); loadSyncOverview(); loadSyncCoverage(); }
  if (page === "comparison") loadComparison();
  if (page === "simulation") {
    if (S.results && S.results.kind === "grid") loadMap("simulation");
    if (S.results && S.results.kind === "series") loadSeries();
    if (S.results && S.results.kind === "section") loadSection();
  }
}

/* 「总览」与「运行历史」是 Studio 设置页内的两个分区，共用同一个一级入口。 */
function showSettingsTab(tab) {
  const target = tab === "history" ? "history" : "overview";
  S.settingsTab = target;
  for (const button of document.querySelectorAll(".settings-tab")) {
    const active = button.dataset.settingsTab === target;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", active ? "true" : "false");
    button.tabIndex = active ? 0 : -1;
  }
  for (const pane of document.querySelectorAll(".settings-pane")) {
    pane.classList.toggle("active", pane.dataset.settingsPane === target);
  }
  if (target === "history") loadHistory();
  else loadOverview();
}

/* 比较对象只来自本页的选择。结果库更新时保留仍然有效的引用。 */

function resetComparison() {
  // Clear the old workspace synchronously, even if the next library request fails.
  mapToken += 1;
  S.comparison = null;
  S.compare.a = S.compare.b = "";
  clearGridView(true);
  hideGlobe("comparison");
  renderComparisonAnalysis(null);
  fillResultSelect($("comparison-a"), [], "");
  fillResultSelect($("comparison-b"), [], "");
  fillViewSelect($("comparison-view"), []);
  $("comparison-empty").hidden = false;
  $("comparison-diagnostics").textContent = "";
  $("comparison-retention").textContent = "";
  for (const kind of ["series", "section"]) {
    S.compare[kind] = [];
    S.compare[`${kind}Entries`] = [];
    renderResultPicker($(`comparison-${kind}-picker`), []);
  }
  onSeriesSelectionChange();
  onSectionSelectionChange();
}

async function loadComparison() {
  const kind = S.compare.kind;
  if (kind !== "grid") mapToken += 1;
  $("comparison-grid-pane").hidden = kind !== "grid";
  $("comparison-series-pane").hidden = kind !== "series";
  $("comparison-section-pane").hidden = kind !== "section";
  try {
    if (kind === "series") await loadComparisonSeries();
    else if (kind === "section") await loadComparisonSection();
    else await loadComparisonGrid();
  } catch (error) {
    toast(error.message, true);
  }
}

function fillResultSelect(select, entries, value) {
  fillModelSelect(select, entries, value, entries.length ? "请选择结果组和模型" : "暂无全球网格结果");
}

/* A/B 模型下拉框的数据源与网格比较相同：按结果组分组，值为「结果组:模型」。
   空值保留为「未指定」，由服务端给出默认配对。 */
function fillModelSelect(select, entries, value, placeholder) {
  select.replaceChildren();
  const fallback = document.createElement("option");
  fallback.value = "";
  fallback.textContent = placeholder;
  select.disabled = !entries.length;
  select.appendChild(fallback);
  for (const entry of entries) {
    const group = document.createElement("optgroup");
    group.label = entry.label;
    for (const model of entry.models || []) {
      const option = document.createElement("option");
      option.value = `${entry.id}:${model.model_id}`;
      option.textContent = model.model_name || model.model_id;
      group.appendChild(option);
    }
    select.appendChild(group);
  }
  const known = [...select.options].some((option) => option.value === value);
  select.value = value && known ? value : "";
}

// A/B choices belong to the checked groups. Keep valid references when the list changes.
function fillComparisonModels(kind) {
  const entries = S.compare[`${kind}Entries`];
  const selected = S.compare[kind].map(id => entries.find(entry => entry.id === id)).filter(Boolean);
  const references = new Set(selected.flatMap(entry =>
    entry.models.map(model => `${entry.id}:${model.model_id}`)));
  for (const side of ["a", "b"]) {
    const key = kind + side.toUpperCase();
    if (!references.has(S.compare[key])) S.compare[key] = "";
    const label = side === "a" ? "自动选择模型" : "自动配对";
    fillModelSelect($(`comparison-${kind}-${side}`), selected, S.compare[key],
      selected.length ? label : "请先选择结果组");
  }
}

function renderResultPicker(container, entries, state, limit, onChange) {
  container.replaceChildren();
  const previous = container.previousElementSibling;
  if (previous?.classList.contains("result-selection")) previous.remove();
  if (!entries.length) {
    const note = document.createElement("p");
    note.className = "empty";
    note.textContent = "当前数据根还没有可用结果，请先运行对应的模拟。";
    container.appendChild(note);
    return;
  }
  function syncPicker() {
    const inputs = [...container.querySelectorAll("input")];
    const selected = inputs.filter(input => input.checked).map(input => input.value);
    // Keep the user's A/B ordering when adding the rest of the available groups.
    const ids = [...new Set([...state.filter(id => selected.includes(id)), ...selected])];
    state.splice(0, state.length, ...ids);
    for (const input of inputs) {
      input.disabled = !input.checked && state.length >= limit;
      input.closest("label").classList.toggle("selected", input.checked);
    }
    onChange();
  }
  for (const entry of entries) {
    const row = document.createElement("label");
    row.className = "result-row";
    const selected = state.includes(entry.id);
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = entry.id;
    box.checked = selected;
    box.disabled = !selected && state.length >= limit;
    row.classList.toggle("selected", selected);
    box.addEventListener("change", syncPicker);
    const title = document.createElement("b");
    title.textContent = entry.label;
    const models = document.createElement("span");
    models.className = "result-models";
    models.textContent = (entry.models || [])
      .map((model) => model.model_name || model.model_id).join(" · ");
    row.append(box, title, models);
    container.appendChild(row);
  }
  container.before(resultSelectionBar(container, syncPicker, limit).bar);
}

function formatDeviation(value, { percent = false, signed = false } = {}) {
  if (value === null || value === undefined) return "—";
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  const text = percent ? number.toFixed(2) : number.toExponential(3);
  return signed && number > 0 ? `+${text}` : text;
}

/* The reference is result B, so every row reads "model − B"; B itself is the
   zero row. Metrics come from the same masks as the difference maps, and an
   undefined formula arrives as null, never as a fabricated zero. */
function renderComparisonAnalysis(analysis) {
  renderDeviationAnalysis("comparison", analysis);
}

function renderDeviationAnalysis(prefix, analysis) {
  const box = $(`${prefix}-analysis`);
  const table = $(`${prefix}-analysis-table`);
  if (!box || !table) return;
  if (!analysis || !analysis.aligned || !(analysis.rows || []).length) {
    box.hidden = true;
    table.innerHTML = "";
    $(`${prefix}-analysis-note`).textContent = "";
    $(`${prefix}-analysis-footer`).textContent = "";
    return;
  }
  box.hidden = false;
  const reference = analysis.reference || {};
  const quantity = analysis.quantity === "perturbation" ? " · 比较量 Δρ" : "";
  $(`${prefix}-analysis-note`).textContent =
    `参照模型 · ${reference.label || reference.model_name || reference.model_id || "—"} · ${analysis.rows.length} 行统计${quantity}`;
  const head = `
    <thead>
      <tr>
        <th rowspan="2">模型</th>
        <th rowspan="2">有效点 / 总点</th>
        <th colspan="4">绝对偏差 kg/m³</th>
        <th colspan="3">相对偏差 %</th>
      </tr>
      <tr>
        <th>平均偏差</th><th>平均绝对</th><th>RMS</th><th>最大绝对</th>
        <th>平均</th><th>平均绝对</th><th>最大绝对</th>
      </tr>
    </thead>`;
  const body = analysis.rows.map((row) => {
    const absolute = row.absolute || {};
    const relative = row.relative_percent || {};
    const suffix = row.is_reference ? "（参照）" : "";
    const name = `${row.label || row.model_name || row.model_id}${suffix}`;
    return `<tr${row.is_reference ? ' class="reference"' : ""}>
      <td>${escapeHtml(name)}</td>
      <td>${Number(row.absolute_points).toLocaleString("zh-CN")} / ${Number(row.total_points).toLocaleString("zh-CN")}</td>
      <td>${formatDeviation(absolute.mean, { signed: true })}</td>
      <td>${formatDeviation(absolute.mean_absolute)}</td>
      <td>${formatDeviation(absolute.rms)}</td>
      <td>${formatDeviation(absolute.maximum_absolute)}</td>
      <td>${formatDeviation(relative.mean, { percent: true, signed: true })}</td>
      <td>${formatDeviation(relative.mean_absolute, { percent: true })}</td>
      <td>${formatDeviation(relative.maximum_absolute, { percent: true })}</td>
    </tr>`;
  }).join("");
  table.innerHTML = head + `<tbody>${body}</tbody>`;
  $(`${prefix}-analysis-footer`).textContent = (analysis.messages || []).join("\n");
}

async function loadComparisonGrid() {
  const token = ++mapToken;
  // Until the selection resolves, fold view/scale changes into this request.
  S.comparison = null;
  clearGridView(true);
  hideGlobe("comparison");
  renderComparisonAnalysis(null);
  const library = await api("/api/library?kind=grid");
  if (token !== mapToken) return;
  const entries = library.results || [];
  const references = new Set(
    entries.flatMap((entry) => (entry.models || []).map((model) => `${entry.id}:${model.model_id}`)),
  );
  $("comparison-retention").textContent = library.note;
  // Never turn a stale pair into an implicit request for the newest group.
  const expired = ["a", "b"].filter(key => S.compare[key] && !references.has(S.compare[key]));
  for (const key of expired) S.compare[key] = "";
  fillResultSelect($("comparison-a"), entries, S.compare.a);
  fillResultSelect($("comparison-b"), entries, S.compare.b);
  $("comparison-swap").disabled = !S.compare.a || !S.compare.b;
  if (expired.length || !S.compare.a) {
    fillViewSelect($("comparison-view"), []);
    $("comparison-empty").hidden = false;
    $("comparison-empty").textContent = entries.length
      ? "选择结果 A 查看地图，再选择结果 B 进行比较。"
      : "请先计算全球网格或从运行历史打开结果。";
    $("comparison-diagnostics").textContent = expired.length
      ? `结果 ${expired.join("、").toUpperCase()} 已失效，请重新选择` : "";
    return;
  }

  $("comparison-empty").textContent = "暂无比较结果";
  const params = new URLSearchParams({ page: "comparison", a: S.compare.a });
  if (S.compare.b) params.set("b", S.compare.b);
  try {
    const data = await api(`/api/results?${params.toString()}`);
    if (token !== mapToken) return;
    S.comparison = data;
    S.compare.a = (data.selection && data.selection.a) || "";
    S.compare.b = (data.selection && data.selection.b) || "";
    fillViewSelect($("comparison-view"), data.views, S.compare.view);
    S.compare.view = $("comparison-view").value;
    $("comparison-diagnostics").textContent = (data.messages || []).join("\n")
      || "选择两个结果组以查看并列图与差值";
    renderComparisonAnalysis(data.analysis);
    if (!data.views || !data.views.length) {
      mapToken += 1;
      hideGlobe("comparison");
      $("comparison-image").hidden = true;
      $("comparison-empty").hidden = false;
      return;
    }
    $("comparison-empty").hidden = true;
    await loadMap("comparison");
  } catch (error) {
    if (token !== mapToken) return;
    $("comparison-diagnostics").textContent = error.message;
    renderComparisonAnalysis(null);
    mapToken += 1;
    hideGlobe("comparison");
    $("comparison-image").hidden = true;
    $("comparison-empty").hidden = false;
  }
}

async function loadComparisonSeries() {
  const token = mapToken;
  const library = await api("/api/library?kind=series");
  if (token !== mapToken) return;
  const entries = library.results || [];
  const known = new Set(entries.map((entry) => entry.id));
  S.compare.series = S.compare.series.filter((id) => known.has(id));
  $("comparison-retention").textContent = library.note;
  S.compare.groupLimits = library.limits || null;
  const limit = (library.limits && library.limits.max_series_groups) || 4;
  S.compare.seriesEntries = entries;
  renderResultPicker(
    $("comparison-series-picker"), entries, S.compare.series, limit, onSeriesSelectionChange,
  );
  await onSeriesSelectionChange();
}

function updateSeriesNote() {
  const count = S.compare.series.length;
  const limit = S.compare.groupLimits?.max_series_groups || 4;
  if (!count) {
    $("comparison-series-note").textContent = "";
    return;
  }
  const detail = S.compare.seriesQuantity === "perturbation"
    ? "当前量为扰动值 Δρ：叠加已保存的扰动曲线；所选两个模型都有记录时可切到 Δρ 的绝对差、相对差或对数比，未计算的模型不绘制。"
    : "差值图与偏差统计使用选定的两个模型。";
  $("comparison-series-note").textContent =
    `已选 ${count} 组结果（上限 ${limit} 组）；颜色区分模型，线型区分结果组。${detail}`;
}

function onSeriesSelectionChange() {
  fillComparisonModels("series");
  updateSeriesNote();
  return loadComparisonSeriesImage();
}

function syncSeriesPairSelects() {
  for (const [id, ref] of [
    ["comparison-series-a", S.compare.seriesA],
    ["comparison-series-b", S.compare.seriesB],
  ]) {
    const select = $(id);
    const known = [...select.options].some((option) => option.value === ref);
    select.value = ref && known ? ref : "";
  }
}

function fillQuantitySelect(select, quantities, preferred) {
  select.replaceChildren();
  for (const item of quantities || []) {
    const option = document.createElement("option");
    option.value = item.key;
    option.textContent = item.available === false
      ? `${item.label}（所选结果没有已保存的值）`
      : item.label;
    option.disabled = item.available === false;
    select.appendChild(option);
  }
  const usable = [...select.options].filter((option) => !option.disabled).map((option) => option.value);
  select.value = usable.includes(preferred) ? preferred : (usable[0] || "density");
  return select.value;
}

async function loadComparisonSeriesImage() {
  const image = $("comparison-series-image");
  const empty = $("comparison-series-empty");
  if (!S.compare.series.length) {
    $("comparison-series-view").replaceChildren();
    image.hidden = true;
    empty.hidden = false;
    empty.textContent = "选择至少一组保留的时间序列结果";
    $("comparison-series-diagnostics").textContent = "";
    renderDeviationAnalysis("comparison-series", null);
    return;
  }
  await loadSeriesOrSectionImage({
    kind: "series",
    image,
    empty,
    diagnostics: $("comparison-series-diagnostics"),
    select: $("comparison-series-view"),
    scale: S.compare.seriesScale,
    ids: S.compare.series,
    view: () => S.compare.seriesView,
    setView: (value) => { S.compare.seriesView = value; },
    fallback: "overlay",
    emptyText: "选择至少一组保留的时间序列结果",
    params: () => ({
      a: S.compare.seriesA,
      b: S.compare.seriesB,
      quantity: S.compare.seriesQuantity,
    }),
    onData: (data) => {
      const selection = data.selection || {};
      S.compare.seriesA = selection.a || "";
      S.compare.seriesB = selection.b || "";
      syncSeriesPairSelects();
      S.compare.seriesQuantity = fillQuantitySelect(
        $("comparison-series-quantity"), data.quantities, selection.quantity || S.compare.seriesQuantity,
      );
      updateSeriesNote();
      renderDeviationAnalysis("comparison-series", data.analysis);
    },
  });
}

/* 差值视图只在两组同轴结果时可切换；若选择变化使当前视图失效，退回叠加/分面
   视图重试一次，而不是把整块面板留在报错状态。 */
async function loadSeriesOrSectionImage(config) {
  const selection = config.ids.join(",");
  const current = startChartRequest(config.image, config.empty);
  config.diagnostics.textContent = "";
  renderDeviationAnalysis(`comparison-${config.kind}`, null);
  const stale = () => !current() || S.compare[config.kind].join(",") !== selection;
  const params = new URLSearchParams({ scale: config.scale, results: selection });
  if (config.params) {
    for (const [key, value] of Object.entries(config.params())) {
      if (value) params.set(key, value);
    }
  }
  const requested = config.view();
  if (requested) params.set("view", requested);
  try {
    const data = await api(`/api/${config.kind}?${params.toString()}`);
    if (stale()) return;
    if (config.image.src !== data.image) config.image.src = data.image;
    await config.image.decode?.();
    if (stale()) return;
    fillViewSelect(config.select, data.views, data.view || requested);
    config.setView(config.select.value || config.fallback);
    config.image.hidden = false;
    config.empty.hidden = true;
    config.diagnostics.textContent = (data.diagnostics || []).join("\n");
    if (config.onData) config.onData(data);
  } catch (error) {
    if (stale()) return;
    if (requested && requested !== config.fallback) {
      config.setView(config.fallback);
      await loadSeriesOrSectionImage(config);
      return;
    }
    config.image.hidden = true;
    config.empty.hidden = false;
    config.empty.textContent = config.emptyText;
    config.diagnostics.textContent = error.message;
    config.select.innerHTML = "";
  }
}

async function loadComparisonSection() {
  const token = mapToken;
  const library = await api("/api/library?kind=section");
  if (token !== mapToken) return;
  const entries = library.results || [];
  const known = new Set(entries.map((entry) => entry.id));
  S.compare.section = S.compare.section.filter((id) => known.has(id));
  $("comparison-retention").textContent = library.note;
  S.compare.groupLimits = library.limits || null;
  const limit = (library.limits && library.limits.max_compare_groups) || 2;
  S.compare.sectionEntries = entries;
  renderResultPicker(
    $("comparison-section-picker"), entries, S.compare.section, limit, onSectionSelectionChange,
  );
  await onSectionSelectionChange();
}

function updateSectionNote() {
  const count = S.compare.section.length;
  const limit = S.compare.groupLimits?.max_compare_groups || 2;
  if (!count) {
    $("comparison-section-note").textContent = "";
    return;
  }
  $("comparison-section-note").textContent =
    `已选 ${count} 组结果（上限 ${limit} 组）；每组一个分面。${
      S.compare.sectionQuantity === "perturbation"
        ? "当前量为扰动值 Δρ：并列已保存的扰动剖面；所选两个模型都有记录时可切到 Δρ 的绝对差、相对差或对数比，未计算的模型不绘制。"
        : "差值图与偏差统计使用选定的两个模型。"
    }`;
}

function onSectionSelectionChange() {
  fillComparisonModels("section");
  updateSectionNote();
  return loadComparisonSectionImage();
}

function syncSectionPairSelects() {
  for (const [id, ref] of [
    ["comparison-section-a", S.compare.sectionA],
    ["comparison-section-b", S.compare.sectionB],
  ]) {
    const select = $(id);
    const known = [...select.options].some((option) => option.value === ref);
    select.value = ref && known ? ref : "";
  }
}

async function loadComparisonSectionImage() {
  const image = $("comparison-section-image");
  const empty = $("comparison-section-empty");
  const axes = new Set((S.compare.sectionEntries || [])
    .filter(entry => S.compare.section.includes(entry.id)).map(entry => entry.axis));
  if (!S.compare.section.length || axes.size > 1) {
    $("comparison-section-view").replaceChildren();
    image.hidden = true;
    empty.hidden = false;
    empty.textContent = axes.size > 1
      ? "所选剖面方向不同，请选择同为纬度剖面或同为经度剖面的结果。"
      : "选择至少一组保留的剖面结果";
    $("comparison-section-diagnostics").textContent = "";
    renderDeviationAnalysis("comparison-section", null);
    return;
  }
  await loadSeriesOrSectionImage({
    kind: "section",
    image,
    empty,
    diagnostics: $("comparison-section-diagnostics"),
    select: $("comparison-section-view"),
    scale: S.compare.sectionScale,
    ids: S.compare.section,
    view: () => S.compare.sectionView,
    setView: (value) => { S.compare.sectionView = value; },
    fallback: "panels",
    emptyText: "选择至少一组保留的剖面结果",
    params: () => ({
      a: S.compare.sectionA,
      b: S.compare.sectionB,
      quantity: S.compare.sectionQuantity,
    }),
    onData: (data) => {
      const selection = data.selection || {};
      S.compare.sectionA = selection.a || "";
      S.compare.sectionB = selection.b || "";
      syncSectionPairSelects();
      S.compare.sectionQuantity = fillQuantitySelect(
        $("comparison-section-quantity"), data.quantities,
        selection.quantity || S.compare.sectionQuantity,
      );
      updateSectionNote();
      renderDeviationAnalysis("comparison-section", data.analysis);
    },
  });
}

/* ------------------------------------------------------------------ actions */

let perturbViewport;

function bindChartViews() {
  for (const [id, page] of [["map-image", "simulation"], ["comparison-image", "comparison"]]) {
    const view = ViewGestures.image($(id), { onPick: event => mapClick(event, page) });
    document.querySelector(`[data-map-reset="${id}"]`).addEventListener("click", view.reset);
  }
  for (const id of ["series-image", "section-image", "comparison-series-image",
    "comparison-section-image", "perturb-image"]) {
    ViewGestures.image($(id));
  }
  ViewGestures.image($("browse-image"), { onChange: hideBrowseHover });
  perturbViewport = ViewGestures.image($("perturb-canvas"), { onChange: hidePerturbHover });
}

function bindEvents() {
  for (const input of document.querySelectorAll('input[id$="latitude"], input[id$="longitude"]')) {
    input.addEventListener("input", () => {
      if (!input.hasAttribute("aria-invalid")) return;
      input.removeAttribute("aria-invalid");
      // On narrow screens a stale error can cover the submit button.
      if ($("toast").textContent === coordinateError(input)) $("toast").hidden = true;
    });
  }
  for (const button of document.querySelectorAll("#nav button")) {
    button.addEventListener("click", () => showPage(button.dataset.page));
  }
  const settingsTabs = [...document.querySelectorAll(".settings-tab")];
  for (const button of settingsTabs) {
    button.addEventListener("click", () => showSettingsTab(button.dataset.settingsTab));
    button.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      const step = event.key === "ArrowRight" ? 1 : -1;
      const next = settingsTabs[(settingsTabs.indexOf(button) + step + settingsTabs.length) % settingsTabs.length];
      next.focus();
      showSettingsTab(next.dataset.settingsTab);
    });
  }
  $("output").addEventListener("change", () => {
    updateOutputVisibility();
    refreshResults();
  });
  $("density-group").addEventListener("change", updateDensityButtons);
  $("density-switch").addEventListener("click", () => refreshResults({requestedId: $("density-group").value}));
  densityDrivers = window.ManualDrivers.create($("density-manual-drivers"), {
    context: templates => templates ? densityTime() : simulationPayload(),
  });
  $("manual-clear").onclick = () => { clearLegacyManual(); updateManualVisibility(); };
  document.addEventListener("change", event => {
    if (event.target.matches("#model-rows [data-option]") ||
        ["time", "series-end", "series-step", ...manualControls].includes(event.target.id)) {
      updateManualVisibility();
    }
  });
  $("start").addEventListener("click", startSimulation);
  $("cancel").addEventListener("click", cancelCurrentJob);
  $("job-recheck").addEventListener("click", recheckJob);
  $("manual-file").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if(!file){clearLegacyManual();updateManualVisibility();return;}
    const workspace=S.bootstrap.workspace_id, content=await file.text();
    if(workspace!==S.bootstrap.workspace_id||event.target.files[0]!==file)return;
    S.manual = { name:file.name,content };
    $("manual-legacy").open=true;updateManualVisibility();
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
      status("Manual 驱动校验通过", "ready");
    } catch (error) {
      $("manual-preview-text").textContent = error.message;
      $("manual-preview-text").hidden = false;
      toast(error.message, true);
    }
  });
  $("map-projection").addEventListener("change", () => {
    S.map.projection = $("map-projection").value;
    // 投影决定主显示区的内容，选中即切换；色标与手动上下限仍由「应用地图设置」提交。
    if (S.results && S.results.kind === "grid") loadMap("simulation");
  });
  $("series-scale").addEventListener("change", () => { S.seriesScale = $("series-scale").value; loadSeries(); });
  $("section-scale").addEventListener("change", () => { S.sectionScale = $("section-scale").value; loadSection(); });
  $("manual-limits").addEventListener("change", () => {
    $("limit-min").disabled = !$("manual-limits").checked;
    $("limit-max").disabled = !$("manual-limits").checked;
  });
  $("apply-style").addEventListener("click", () => {
    const limits = $("manual-limits").checked
      ? [numberOrNull($("limit-min").value), numberOrNull($("limit-max").value)] : null;
    if (limits && (limits.includes(null) || limits[0] >= limits[1])) {
      toast("手动色标需填写有限上下限，且下限小于上限", true);
      return;
    }
    loadMap("simulation", {scale: $("map-scale").value, limits});
  });
  $("view-select").addEventListener("change", () => {
    S.map.view = $("view-select").value;
    loadMap("simulation");
  });
  $("sample-query").addEventListener("click", () => sampleCoordinates("simulation"));
  bindChartViews();
  /* 球面的「复位视角」由各球面面板自己绑定，两个球一起回到初始朝向。 */
  $("export").addEventListener("click", exportResults);

  $("comparison-kind").addEventListener("change", () => {
    S.compare.kind = $("comparison-kind").value;
    $("comparison-help").setAttribute("aria-describedby", `comparison-${S.compare.kind}-help`);
    loadComparison();
  });
  $("comparison-a").addEventListener("change", () => {
    S.compare.a = $("comparison-a").value;
    loadComparison();
  });
  $("comparison-b").addEventListener("change", () => {
    S.compare.b = $("comparison-b").value;
    loadComparison();
  });
  $("comparison-swap").addEventListener("click", () => {
    if (!S.compare.a || !S.compare.b) {
      toast("交换需要同时选定 A、B 两个模型", true);
      return;
    }
    [S.compare.a, S.compare.b] = [S.compare.b, S.compare.a];
    $("comparison-a").value = S.compare.a;
    $("comparison-b").value = S.compare.b;
    loadComparison();
  });
  $("comparison-view").addEventListener("change", () => {
    S.compare.view = $("comparison-view").value;
    if (S.comparison?.views?.length) loadMap("comparison");
  });
  $("comparison-apply").addEventListener("click", () => {
    S.compare.scale = $("comparison-scale").value;
    S.compare.projection = $("comparison-projection").value;
    if (S.comparison?.views?.length) loadMap("comparison");
  });
  $("comparison-series-scale").addEventListener("change", () => {
    S.compare.seriesScale = $("comparison-series-scale").value;
    loadComparisonSeriesImage();
  });
  $("comparison-series-a").addEventListener("change", () => {
    S.compare.seriesA = $("comparison-series-a").value;
    loadComparisonSeriesImage();
  });
  $("comparison-series-b").addEventListener("change", () => {
    S.compare.seriesB = $("comparison-series-b").value;
    loadComparisonSeriesImage();
  });
  $("comparison-series-swap").addEventListener("click", () => {
    if (!S.compare.seriesA || !S.compare.seriesB) {
      toast("交换需要同时选定 A、B 两个模型", true);
      return;
    }
    [S.compare.seriesA, S.compare.seriesB] = [S.compare.seriesB, S.compare.seriesA];
    syncSeriesPairSelects();
    loadComparisonSeriesImage();
  });
  $("comparison-series-quantity").addEventListener("change", () => {
    S.compare.seriesQuantity = $("comparison-series-quantity").value;
    loadComparisonSeriesImage();
  });
  $("comparison-series-view").addEventListener("change", () => {
    S.compare.seriesView = $("comparison-series-view").value;
    loadComparisonSeriesImage();
  });
  $("comparison-section-scale").addEventListener("change", () => {
    S.compare.sectionScale = $("comparison-section-scale").value;
    loadComparisonSectionImage();
  });
  $("comparison-section-a").addEventListener("change", () => {
    S.compare.sectionA = $("comparison-section-a").value;
    loadComparisonSectionImage();
  });
  $("comparison-section-b").addEventListener("change", () => {
    S.compare.sectionB = $("comparison-section-b").value;
    loadComparisonSectionImage();
  });
  $("comparison-section-swap").addEventListener("click", () => {
    if (!S.compare.sectionA || !S.compare.sectionB) {
      toast("交换需要同时选定 A、B 两个模型", true);
      return;
    }
    [S.compare.sectionA, S.compare.sectionB] = [S.compare.sectionB, S.compare.sectionA];
    syncSectionPairSelects();
    loadComparisonSectionImage();
  });
  $("comparison-section-quantity").addEventListener("change", () => {
    S.compare.sectionQuantity = $("comparison-section-quantity").value;
    loadComparisonSectionImage();
  });
  $("comparison-section-view").addEventListener("change", () => {
    S.compare.sectionView = $("comparison-section-view").value;
    loadComparisonSectionImage();
  });
  $("comparison-sample").addEventListener("click", () => sampleCoordinates("comparison"));

  const historyTable = $("history-table");
  historyBar = resultSelectionBar(historyTable, syncHistorySelection);
  historyTable.addEventListener("change", syncHistorySelection);
  historyTable.closest(".table-scroll").before(historyBar.bar);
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
  $("browse-image").addEventListener("mousemove", browseHover);
  $("browse-image").addEventListener("mouseleave", hideBrowseHover);
  $("perturb-canvas").addEventListener("mousemove", perturbHover);
  $("perturb-canvas").addEventListener("mouseleave", hidePerturbHover);
  // 只在宽度变化时重绘：设置画布高度也会触发尺寸观察，按宽度比较可避免自激循环。
  let perturbWidth = 0;
  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver((entries) => {
      const width = entries[0].contentRect.width;
      if (Math.abs(width - perturbWidth) < 1) return;
      perturbWidth = width;
      if (S.perturbView) window.requestAnimationFrame(drawPerturbChart);
    }).observe($("perturb-chart-box"));
  }
  $("browse-param-search").addEventListener("input", filterBrowseParameters);
  $("browse-param-search").addEventListener("keydown", (event) => {
    if (event.key === "Enter") startBrowse();
  });
  $("browse-param-all").addEventListener("click", () => setBrowseParameters(true));
  $("browse-param-none").addEventListener("click", () => setBrowseParameters(false));
  $("browse-parameters").addEventListener("change", (event) => {
    const item = event.target.closest(".param-item");
    if (item) item.classList.toggle("checked", event.target.checked);
    updateBrowseParameterCount();
  });
  $("browse-parameters").addEventListener("pointerdown", (event) => {
    const grip = event.target.closest(".param-grip");
    if (grip) startParameterDrag(event, grip);
  });
  $("browse-parameters").addEventListener("keydown", (event) => {
    if (parameterDrag) return;
    const grip = event.target.closest(".param-grip");
    if (!grip) return;
    if (event.key === "ArrowUp" || event.key === "ArrowDown") {
      event.preventDefault();
      moveParameterByKeyboard(grip.closest(".param-item"), event.key === "ArrowUp" ? -1 : 1);
    }
  });
  for (const button of document.querySelectorAll("[data-browse-range]")) {
    button.addEventListener("click", () => applyBrowseRange(Number(button.dataset.browseRange)));
  }
  for (const id of ["browse-start", "browse-end"]) {
    $(id).addEventListener("keydown", (event) => {
      if (event.key === "Enter") startBrowse();
    });
  }

  $("sync-source").addEventListener("change", syncSourceChanged);
  $("sync-source").addEventListener("change", loadSyncCoverage);
  $("sync-coverage-refresh").addEventListener("click", loadSyncCoverage);
  for (const id of ["sync-window-start", "sync-window-end"]) {
    $(id).addEventListener("input", updateSyncScopes);
    $(id).addEventListener("change", updateSyncScopes);
  }
  $("sync-source-enabled").addEventListener("change", () => toggleSource($("sync-source-enabled").checked));
  $("sync-use-coverage").addEventListener("click", fillSyncWindowsFromCoverage);
  $("sync-auto").addEventListener("change", async () => {
    try {
      applyBootstrap(await api("/api/settings", { auto_sync: $("sync-auto").checked }));
    } catch (error) { toast(error.message, true); }
  });
  $("sync-source-full").addEventListener("click", () => startBatchSync("full", "source"));
  $("sync-source-fill").addEventListener("click", () => startBatchSync("missing", "source"));
  $("sync-all-full").addEventListener("click", () => startBatchSync("full", "all"));
  $("sync-all-fill").addEventListener("click", () => startBatchSync("missing", "all"));
  $("sync-check").addEventListener("click", () => startBatchSync("check", "source"));
  $("sync-overview-refresh").addEventListener("click", loadSyncOverview);
  $("sync-retry").addEventListener("click", retrySelectedJob);
  $("sync-refresh").addEventListener("click", loadSyncJobs);
  $("sync-status").addEventListener("change", fillSyncJobs);

  $("toggle-log").addEventListener("click", () => {
    const log = $("log");
    log.hidden = !log.hidden;
    $("toggle-log").setAttribute("aria-expanded", String(!log.hidden));
    if (!log.hidden) log.scrollTop = log.scrollHeight;
  });
  $("change-root").addEventListener("click", async () => {
    const current = S.bootstrap ? S.bootstrap.data_root : "";
    const value = window.prompt("输入相对当前项目或绝对数据根路径", current);
    if (!value || value.trim() === current) return;
    try {
      const next = await api("/api/workspace", { data_root: value.trim() });
      resetWorkspace(next);
      await refreshResults();
      toast("已切换数据根");
    } catch (error) {
      toast(error.message, true);
    }
  });
  $("quit").addEventListener("click", async () => {
    if (!window.confirm("退出后本地服务会停止，页面需重新启动应用才能使用。确认退出？")) return;
    $("quit").disabled = true;
    status("正在确认本地服务是否已停止…", "running");
    let accepted = false;
    try {
      const reply = await api("/api/shutdown", {}, globalThis.AbortSignal?.timeout?.(4000));
      accepted = reply?.ok === true;
    } catch (_) { /* The request or its acknowledgement may have been lost. */ }

    // The server acknowledges first and shuts down asynchronously. A lost POST
    // alone cannot distinguish an offline browser from a stopped server.
    let misses = 0;
    for (const delay of [300, 350, 500]) {
      await new Promise(resolve => setTimeout(resolve, delay));
      try {
        await api("/api/bootstrap", undefined, globalThis.AbortSignal?.timeout?.(1500));
        misses = 0;
      } catch (error) {
        if (error.name === "TimeoutError" || error.name === "AbortError") {
          // A busy server or a superseded request is not evidence of shutdown.
          misses = 1;
          break;
        }
        misses = error.status ? 0 : misses + 1;
      }
      if (misses >= 2) break;
    }
    if (accepted && misses >= 2) {
      clearTimeout(S.pollTimer);
      S.job = null;
      document.body.innerHTML =
        '<main style="padding:48px;font-family:system-ui"><h1>本地服务已停止</h1>' +
        '<p>可以关闭此页面。重新双击启动快捷方式即可再次打开控制台。</p></main>';
      return;
    }
    $("quit").disabled = false;
    const message = misses
      ? "无法确认本地服务是否已停止，请检查连接后重试或使用停止脚本。"
      : "本地服务仍在运行，请重试退出或使用停止脚本。";
    status(message, misses ? "offline" : "failed");
    toast(message, true);
  });
}

bindWorkspace();
bindEvents();
boot();
