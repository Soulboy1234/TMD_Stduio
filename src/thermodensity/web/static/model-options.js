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

window.ModelOptions = {
  note(value) {
    if (value?.startsWith("Missing model-local weights: ")) return "缺少本地模型权重，路径见完整模型信息";
    return modelNotes.get(value) ?? value;
  },
  tmdModes: {database: "本地历史库", manual: "手工驱动文件"},
  tmdOrder: ["driver_interpolation", "current_gap", "mc_samples", "mc_seed", "batch_rows"],
  status(value) {
    return ({experimental: "实验性", available: "可用", unavailable: "不可用",
      license_pending: "许可待确认"})[value] || value;
  },
  label(value, help, preferred) {
    const label = help.labels?.[value] || value + (help.suffix || "");
    return label + (value === preferred ? "（默认）" : "");
  },
};
