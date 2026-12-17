/* Shared presentation for density and orbit model selectors. */
"use strict";
// Translate only known registry notes. Keep provider-specific reasons verbatim.
const modelNotes = new Map([
  ["unknown", "未知"],
  ["pending", "待验证"],
  ["experimental: local reference; independent benchmark pending", "已做本地参考对照，独立基准待验证"],
  ["NRL Fortran daily-Ap and storm-time references verified", "已核对 NRL Fortran 日 Ap 和风暴模式参考结果"],
  ["Orekit point and SET grid references checked", "已核对 Orekit 单点和 SET 网格参考结果"],
  ["Version-specific source and license pending", "该版本源码与许可待确认"],
  ["Exact source, driver mapping and independent reference unresolved", "具体源码、驱动映射与独立参考待核实"],
  ["CNES / SWAMI academic non-commercial license; integration pending", "CNES / SWAMI 学术非商业许可，集成待确认"],
  ["Author benchmark exists; local wrapper and regression pending", "已有作者基准，本地封装与回归待完成"],
  ["Install optional backend: uv sync --extra tmd-resnet", "需安装可选推理后端，请运行 uv sync --extra tmd-resnet"],
]);

const policyFields = ["provisional","unknown","interpolated","predicted"];

window.ModelOptions = {
  note(value) {
    if (value?.startsWith("Missing model-local weights: ")) return "缺少本地模型权重，路径见完整模型信息";
    return modelNotes.get(value) ?? value;
  },
  status(value) {
    return ({experimental: "实验性", available: "可用", unavailable: "不可用",
      license_pending: "许可待确认"})[value] || value;
  },
  label(value, help, preferred) {
    const label = help.labels?.[value] || value + (help.suffix || "");
    return label + (value === preferred ? "（默认）" : "");
  },
  // Both panels render the registry schema. Only the DOM namespace and draft differ.
  render(parent, model, prior = {}, prefix) {
    const orbit = prefix === "orbit";
    const id = name => {
      if (orbit && (name === "mode" || name.startsWith("mode-"))) return "orbit-driver-input"+name.slice(4);
      if (orbit && name.startsWith("driver_interpolation")) return "orbit-tmd-driver-interpolation"+name.slice("driver_interpolation".length);
      return prefix + "-" + name;
    };
    const get = name => document.getElementById(id(name));
    const help = model.option_help || {};
    const fields = [{name:"mode", title:"驱动模式", values:model.modes,
      labels:S.bootstrap.modes, preferred:model.default_mode, previous:prior.mode}];
    if (help.driver_interpolation) {
      fields.push({name:"driver_interpolation", ...help.driver_interpolation,
        values:model.driver_interpolations, preferred:model.default_database_interpolation,
        previous:prior.driver_interpolation});
    }
    for (const [name,values] of Object.entries(model.options)) {
      if (!values.length) continue;
      const info = help[name] || {};
      fields.push({name, title:info.title || name, ...info, values,
        preferred:info.default || "", previous:prior.options?.[name]});
    }
    parent.innerHTML = fields.map(field => {
      const {name,title,values,preferred,previous,presets} = field;
      const current = values.includes(previous) ? previous : preferred;
      const custom = presets && !presets.includes(current);
      const key = escapeHtml(id(name));
      const data = name === "mode" ? `data-mode="${escapeHtml(model.id)}"` :
        name === "driver_interpolation" ? `data-driver-interpolation="${escapeHtml(model.id)}"` :
        `data-${orbit ? "orbit-model-option" : "option"}="${escapeHtml(name)}"`;
      const options = (presets || values).map(value => {
        const label = name === "mode" ? field.labels[value] || value : this.label(value,field,preferred);
        return `<option value="${escapeHtml(value)}"${value===current?" selected":""}>${escapeHtml(label)}</option>`;
      });
      if (!preferred) options.unshift('<option value="">模型默认</option>');
      if (presets) options.push(`<option value="custom"${custom?" selected":""}>自定义</option>`);
      return `<div class="model-field" id="${key}-field">
        <div class="field-name"><label for="${key}">${escapeHtml(title)}</label>
          <button type="button" id="${key}-trigger" class="help-trigger" aria-label="${escapeHtml(model.name)} ${escapeHtml(title)}说明" aria-describedby="${key}-help"></button>
        </div>
        <select id="${key}" ${data} aria-label="${escapeHtml(model.name)} ${escapeHtml(title)}" aria-describedby="${key}-help">${options.join("")}</select>
        <p id="${key}-help" hidden></p>
        ${presets ? `<label id="${key}-entry">自定义次数（1–100）<input type="number" id="${key}-custom" data-custom-count min="${values[0]}" max="${values.at(-1)}" step="1" value="${escapeHtml(current)}"></label>
          <small class="hint" id="${key}-warning">单次随机采样，无法评估随机离散程度</small>` : ""}
      </div>`;
    }).join("");
    const mode = get("mode");
    const visible = f => !f.modes || f.modes.includes(mode.value);
    const selected = f => f.presets && get(f.name).value === "custom"
      ? get(f.name+"-custom").value : get(f.name).value;
    function sync() {
      for (const f of fields) {
        const name = f.name, value = selected(f);
        get(name+"-field").hidden = !visible(f);
        if (f.presets) {
          const custom = get(name).value === "custom";
          get(name+"-entry").hidden = !custom;
          get(name+"-custom").disabled = !custom;
          get(name+"-warning").hidden = value !== "1";
        }
        const note = model.mode_notes?.[value];
        const text = name === "mode"
          ? [S.bootstrap.mode_help?.[value],note && "本模型：" + note].filter(Boolean).join("\n")
          : help[name]?.values?.[value] || f.description || "";
        get(name+"-help").textContent = text;
        get(name+"-trigger").hidden = !text;
      }
    }
    for (const f of fields) {
      get(f.name).addEventListener("change",sync);
      if (f.presets) get(f.name+"-custom").addEventListener("input",sync);
    }
    sync();
    return {
      mode,
      read(validate = true) {
        const result = {model:model.id,mode:mode.value,options:{}};
        for (const f of fields.slice(1).filter(visible)) {
          const value = selected(f);
          if (validate && f.presets && !f.values.includes(value)) {
            get(f.name+"-custom").focus();
            throw new Error("随机采样次数必须是 1–100 的整数");
          }
          if (f.name === "driver_interpolation") result.driver_interpolation = value;
          else if (value || f.presets) result.options[f.name] = value;
        }
        return result;
      },
    };
  },
  policy(prefix = "") {
    const checked = id => document.getElementById(prefix + id).checked;
    return {synchronize:checked("sync"),
      quality:Object.fromEntries(policyFields.map(name=>["allow_"+name,checked("q-"+name)]))};
  },
  fillPolicy(prefix, env) {
    const legacy = {allow_provisional:true,allow_unknown:true,
      allow_interpolated:false,allow_predicted:env.scenario==="forecast"};
    document.getElementById(prefix+"sync").checked=env.synchronize ?? false;
    for (const name of policyFields) {
      document.getElementById(prefix+"q-"+name).checked=(env.quality || legacy)["allow_"+name];
    }
  },
};
