/* Saved-sample maps and analysis panels. No model calculations or resampling. */
"use strict";
(() => {
  const quantities = [
    {key:"density_kg_m3", label:"沿轨密度", unit:"kg/m³", log:true, color:"#237fae", checked:true},
    {key:"altitude_m", label:"椭球高", unit:"m", color:"#24866d", checked:true},
    {key:"semimajor_axis_m", label:"半长轴", unit:"m", color:"#7162ae"},
    {key:"drag_acceleration_m_s2", label:"阻力加速度", unit:"m/s²", color:"#b66c28", checked:true},
    {key:"drag_semimajor_change_m", label:"仅阻力累计半长轴变化", unit:"m", color:"#b04f72"},
    {key:"total_semimajor_change_m", label:"总半长轴变化", unit:"m", color:"#496eb7"},
    {key:"cumulative_drag_delta_v_m_s", label:"累计阻力 Δv", unit:"m/s", color:"#268886"},
    {key:"drag_work_j_kg", label:"累计阻力比功", unit:"J/kg", color:"#9c6248"},
    {key:"relative_speed_m_s", label:"相对速度", unit:"m/s", color:"#866397"},
    {key:"period_s", label:"瞬时周期", unit:"s", color:"#586d85"},
  ];
  const escape = value => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const finite = value => typeof value === "number" && Number.isFinite(value);
  const mapPoint = (lon, lat) => [50 + (lon + 180) * 2, 24 + (90 - lat) * 2];
  const longitudeLabel = lon => Math.abs(lon) === 180 || lon === 0 ? `${Math.abs(lon)}°` : `${Math.abs(lon)}°${lon > 0 ? "E" : "W"}`;
  const latitudeLabel = lat => lat === 0 ? "0°" : `${Math.abs(lat)}°${lat > 0 ? "N" : "S"}`;

  function groundMarkup(columns) {
    let grid = "", ticks = "", path = "", previous = null;
    for (let lon = -180; lon <= 180; lon += 30) {
      const [x] = mapPoint(lon, 0);
      grid += `<path d="M${x},24V384"/>`;
      if (lon % 60 === 0) ticks += `<text x="${x}" y="404" text-anchor="middle">${longitudeLabel(lon)}</text>`;
    }
    for (let lat = -90; lat <= 90; lat += 30) {
      const [,y] = mapPoint(0, lat);
      grid += `<path d="M50,${y}H770"/>`;
      ticks += `<text x="43" y="${y + 4}" text-anchor="end">${latitudeLabel(lat)}</text>`;
    }
    columns.longitude_deg.forEach((lon, i) => {
      const lat = columns.latitude_deg[i];
      if (!finite(lon) || !finite(lat)) { previous = null; return; }
      const [x,y] = mapPoint(lon, lat);
      path += `${previous === null || Math.abs(lon - previous) > 180 ? "M" : "L"}${x.toFixed(3)},${y.toFixed(3)} `;
      previous = lon;
    });
    return `<rect x="50" y="24" width="720" height="360" fill="#173b61"/>
      <image href="/static/earth-natural-color-2048.jpg" x="50" y="24" width="720" height="360" preserveAspectRatio="none"/>
      <g fill="none" stroke="white" stroke-opacity=".3" stroke-width=".6">${grid}</g>
      <path d="M410,24V384M50,204H770" fill="none" stroke="white" stroke-opacity=".6" stroke-width=".8"/>
      <g fill="#42516a" font-size="11">${ticks}<text x="410" y="429" text-anchor="middle">经度 · WGS84 / Plate Carrée</text></g>
      <path d="${path}" fill="none" stroke="#092637" stroke-width="3.5"/>
      <path d="${path}" fill="none" stroke="#66edee" stroke-width="1.8"/>
      <circle data-map-cursor r="4.5" fill="#ff8e35" stroke="white" stroke-width="1.5"/>`;
  }

  function createGround(svg, columns, onError) {
    svg.innerHTML = groundMarkup(columns);
    const image = svg.querySelector("image");
    image.addEventListener("error", () => {
      image.remove();
      if (onError) onError();
    }, {once:true});
    const cursor = svg.querySelector("[data-map-cursor]");
    return {update(index) {
      const lon = columns.longitude_deg[index], lat = columns.latitude_deg[index];
      cursor.style.visibility = finite(lon) && finite(lat) ? "visible" : "hidden";
      if (finite(lon) && finite(lat)) {
        const [x,y] = mapPoint(lon, lat);
        cursor.setAttribute("cx", x); cursor.setAttribute("cy", y);
      }
    }};
  }

  function nearestIndex(times, target) {
    let low = 0, high = times.length - 1;
    while (low < high) { const mid = Math.floor((low + high) / 2); if (times[mid] < target) low = mid + 1; else high = mid; }
    return low > 0 && target - times[low - 1] <= times[low] - target ? low - 1 : low;
  }
  function chartX(times, index) {
    return 74 + (times[index] - times[0]) / (times.at(-1) - times[0] || 1) * 702;
  }

  function chartMarkup(columns, quantity) {
    const raw = columns[quantity.key] || columns.elapsed_s.map(() => null);
    const values = raw.map(v => !finite(v) || (quantity.log && v <= 0) ? null : quantity.log ? Math.log10(v) : v);
    const valid = values.filter(v => v !== null);
    const heading = `${quantity.label} (${quantity.unit}${quantity.log ? "，log10" : ""})`;
    let body = `<text x="74" y="20" font-size="13" fill="#273c54">${escape(heading)}</text>`;
    if (!valid.length) return body + '<text x="74" y="110" fill="#67788c">该运行未计算此物理量</text>';
    const low = Math.min(...valid), high = Math.max(...valid);
    const y = v => high === low ? 105 : 182 - (v - low) / (high - low) * 146;
    const ticks = high === low ? [low] : [low, (low + high) / 2, high];
    for (const value of ticks) body += `<path d="M74,${y(value)}H776" stroke="#dce4ec"/><text x="67" y="${y(value) + 4}" text-anchor="end" font-size="10">${value.toPrecision(4)}</text>`;
    let path = "", connected = false;
    values.forEach((value, i) => {
      if (value === null) { connected = false; return; }
      path += `${connected ? "L" : "M"}${chartX(columns.elapsed_s, i).toFixed(3)},${y(value).toFixed(3)} `;
      connected = true;
    });
    body += `<path d="${path}" fill="none" stroke="${quantity.color}" stroke-width="1.8"/>`;
    for (const index of new Set([0, Math.floor((values.length - 1) / 2), values.length - 1])) {
      const label = columns.time_utc[index].slice(11, 19);
      body += `<text x="${chartX(columns.elapsed_s, index)}" y="204" font-size="10" text-anchor="middle">${escape(label)}</text>`;
    }
    return body + '<path data-chart-cursor stroke="#e97928" stroke-dasharray="4 3"/><text data-cursor-value x="776" y="20" font-size="11" text-anchor="end" fill="#50627a"/>';
  }

  function createCharts(container, columns, selected, onSelect) {
    const shown = quantities.filter(q => selected.includes(q.key));
    container.innerHTML = shown.length ? shown.map(q => `<svg data-orbit-chart="${q.key}" viewBox="0 0 800 220" role="img" aria-label="${escape(q.label)}分析曲线">${chartMarkup(columns, q)}</svg>`).join("") : '<p class="hint">请勾选要展示的分析量，可同时选择多个。</p>';
    const charts = Array.from(container.querySelectorAll("[data-orbit-chart]"));
    charts.forEach(svg => svg.addEventListener("click", event => {
      const bounds = svg.getBoundingClientRect();
      const fraction = Math.max(0, Math.min(1, ((event.clientX - bounds.left) / bounds.width * 800 - 74) / 702));
      const times = columns.elapsed_s;
      onSelect(nearestIndex(times, times[0] + fraction * (times.at(-1) - times[0])));
    }));
    return {update(index) {
      charts.forEach(svg => {
        const line = svg.querySelector("[data-chart-cursor]");
        if (!line) return;
        const x = chartX(columns.elapsed_s, index);
        line.setAttribute("d", `M${x},30V185`);
        const q = quantities.find(q => q.key === svg.dataset.orbitChart);
        const raw = columns[q.key]?.[index];
        svg.querySelector("[data-cursor-value]").textContent = finite(raw) ? raw.toPrecision(5) : "不可用";
      });
    }};
  }
  window.OrbitPlots = {quantities, groundMarkup, createGround, chartMarkup, createCharts, nearestIndex, chartX};
})();
