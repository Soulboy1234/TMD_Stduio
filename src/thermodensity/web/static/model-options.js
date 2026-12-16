/* Shared presentation for density and orbit model selectors. */
"use strict";
window.ModelOptions = {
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
