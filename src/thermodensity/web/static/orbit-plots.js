/* Saved-sample maps and analysis panels. No model calculations or resampling. */
"use strict";
(() => {
  const quantities = [
    {key:"mean_altitude_m",label:"逐圈平均高度",unit:"m",color:"#24866d",average:true},
    {key:"mean_altitude_drop_m",label:"逐圈平均高度下降值",unit:"m",color:"#7162ae",average:true},
    {key:"mean_density_kg_m3",label:"逐圈平均密度",unit:"kg/m³",color:"#237fae",log:true,average:true},
    {key:"density_kg_m3", label:"沿轨密度", unit:"kg/m³", log:true, color:"#237fae", checked:true},
    {key:"density_std_kg_m3", label:"ResNet 密度标准差", unit:"kg/m³", color:"#7162ae"},
    {key:"altitude_m", label:"椭球高", unit:"m", color:"#24866d", checked:true},
    {key:"longitude_deg", label:"卫星经度 · 东经为正", unit:"°", color:"#b66c28", wrap:true},
    {key:"latitude_deg", label:"卫星纬度 · 北纬为正", unit:"°", color:"#7162ae"},
    {key:"semimajor_axis_m", label:"半长轴", unit:"m", color:"#7162ae"},
    {key:"drag_acceleration_m_s2", label:"阻力加速度", unit:"m/s²", color:"#b66c28", checked:true},
    {key:"drag_semimajor_change_m", label:"仅阻力累计半长轴变化", unit:"m", color:"#b04f72"},
    {key:"total_semimajor_change_m", label:"总半长轴变化", unit:"m", color:"#496eb7"},
    {key:"cumulative_drag_delta_v_m_s", label:"累计阻力 Δv", unit:"m/s", color:"#268886"},
    {key:"drag_work_j_kg", label:"累计阻力比功", unit:"J/kg", color:"#9c6248"},
    {key:"relative_speed_m_s", label:"相对速度", unit:"m/s", color:"#866397"},
    {key:"period_s", label:"瞬时周期", unit:"s", color:"#586d85"},
    {key:"environment_ae", label:"AE · 环境观测", unit:"nT", color:"#ba6836", context:"AE"},
    {key:"environment_sym_h", label:"SYM-H · 环境观测", unit:"nT", color:"#785ab0", context:"SYM-H"},
    {key:"environment_f107", label:"F10.7 · 环境观测", unit:"sfu", color:"#2b8a71", context:"F10.7"},
  ];
  [ ["F10.7","sfu"], ["F10.7_81d","sfu"], ["Ap","index"], ["ap_history","index"],
    ["S10.7","sfu"], ["S10.7_81d","sfu"], ["M10.7","sfu"], ["M10.7_81d","sfu"],
    ["Y10.7","sfu"], ["Y10.7_81d","sfu"], ["dTc","K"] ].forEach(([driver,unit])=>quantities.push({key:`driver_${driver}`,label:`${driver} · 实际驱动`,unit,driver,color:"#237fae"}));
  const escape = value => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const finite = value => typeof value === "number" && Number.isFinite(value);
  const mapPoint = (lon, lat) => [50 + (lon + 180) * 2, 24 + (90 - lat) * 2];
  const longitudeLabel = lon => Math.abs(lon) === 180 || lon === 0 ? `${Math.abs(lon)}°` : `${Math.abs(lon)}°${lon > 0 ? "E" : "W"}`;
  const latitudeLabel = lat => lat === 0 ? "0°" : `${Math.abs(lat)}°${lat > 0 ? "N" : "S"}`;

  // A trailing window, filled forward at the beginning so the first frame has a path.
  function displayWindow(count, index, range) {
    if(range!=="recent")return [0,range==="satellite"?0:count];
    const stop=Math.min(count,Math.max(100,index+1));
    return [Math.max(0,stop-100),stop];
  }
  // Coalesce rapid cursor changes; a late response never draws an older window.
  function createRecentWindowLoader(load,onChange) {
    const cache=new Map(),errors=new Map();let wanted=null,busy=false,closed=false;
    async function pump(){
      if(closed||busy||wanted===null||cache.has(wanted)||errors.has(wanted))return;
      const at=wanted;busy=true;
      try{
        const value=await load(at);if(closed)return;
        cache.set(at,value);if(cache.size>8)cache.delete(cache.keys().next().value);
      }catch(error){if(!closed){errors.set(at,error.message||String(error));if(errors.size>8)errors.delete(errors.keys().next().value);}}
      finally{busy=false;if(!closed){if(at===wanted)onChange();else void pump();}}
    }
    return {get:index=>cache.get(index),error:index=>errors.get(index),request(index){wanted=index;void pump();},dispose(){closed=true;wanted=null;cache.clear();errors.clear();}};
  }
  function groundPath(columns, start=0, stop=columns.longitude_deg.length, maxGap=Infinity) {
    let path="",previous=null;
    for(let i=start;i<stop;i++) {
      const lon=columns.longitude_deg[i],lat=columns.latitude_deg[i],time=columns.elapsed_s?.[i];
      if(!finite(lon)||!finite(lat)){previous=null;continue;}
      const [x,y]=mapPoint(lon,lat);
      const split=previous===null||Math.abs(lon-previous.lon)>180||
        (Math.abs(lon-previous.lon)>30&&Math.max(Math.abs(lat),Math.abs(previous.lat))>=80)||
        (finite(time)&&finite(previous.time)&&(time<=previous.time||time-previous.time>maxGap+1e-6));
      path+=`${split?"M":"L"}${x.toFixed(3)},${y.toFixed(3)} `;
      previous={lon,lat,time};
    }
    return path;
  }
  function groundBackground() {
    let grid = "", ticks = "";
    for (let lon = -180; lon <= 180; lon += 30) {
      const [x] = mapPoint(lon, 0);
      grid += `<path d="M${x},24V384" vector-effect="non-scaling-stroke"/>`;
      if (lon % 60 === 0) ticks += `<text x="${x}" y="404" text-anchor="middle">${longitudeLabel(lon)}</text>`;
    }
    for (let lat = -90; lat <= 90; lat += 30) {
      const [,y] = mapPoint(0, lat);
      grid += `<path d="M50,${y}H770" vector-effect="non-scaling-stroke"/>`;
      ticks += `<text x="43" y="${y + 4}" text-anchor="end">${latitudeLabel(lat)}</text>`;
    }
    return `<rect x="50" y="24" width="720" height="360" fill="#173b61"/>
      <image href="/static/earth-natural-color-2048.jpg" x="50" y="24" width="720" height="360" preserveAspectRatio="none"/>
      <g fill="none" stroke="white" stroke-opacity=".3" stroke-width=".6">${grid}</g>
      <path d="M410,24V384M50,204H770" fill="none" stroke="white" stroke-opacity=".6" stroke-width=".8" vector-effect="non-scaling-stroke"/>
      <g fill="#42516a" font-size="11">${ticks}<text x="410" y="429" text-anchor="middle">经度 · WGS84 / Plate Carrée</text></g>`;
  }
  function groundMarkup(columns, path=groundPath(columns)) {
    return groundBackground()+`
      <path data-ground-path d="${path}" fill="none" stroke="#092637" stroke-width="3.5" vector-effect="non-scaling-stroke"/>
      <path data-ground-path d="${path}" fill="none" stroke="#66edee" stroke-width="1.8" vector-effect="non-scaling-stroke"/>
      <g data-ground-samples fill="#66edee"/>
      <circle data-map-cursor r="4.5" fill="#ff8e35" stroke="white" stroke-width="1.5" vector-effect="non-scaling-stroke"/>`;
  }

  function groundViewport(svg,cursors,radius,initial={}) {
    let previousZoom;
    return window.ViewGestures.svg(svg,initial,({zoom})=>{
      if(previousZoom===zoom)return;
      previousZoom=zoom;
      cursors.forEach(cursor=>cursor.setAttribute("r",radius/zoom));
    });
  }

  // A tiny nonzero circle keeps the marker drawable. Its stroke defines the
  // visible diameter in screen pixels without resizing every sample on zoom.
  const sampleMarker='r=".001" stroke-width="3" vector-effect="non-scaling-stroke"';

  function createGround(svg, columns, onError, track=null, maxGap=Infinity) {
    const fullPath=groundPath(track||columns);
    svg.innerHTML = groundMarkup(track||columns,fullPath);
    const image = svg.querySelector("image");
    image.addEventListener("error", () => {
      image.remove();
      if (onError) onError();
    }, {once:true});
    const cursor = svg.querySelector("[data-map-cursor]");
    const paths=svg.querySelectorAll("[data-ground-path]"),samples=svg.querySelector("[data-ground-samples]");
    const viewport = groundViewport(svg,[cursor],4.5);
    let windowKey="all";
    return {dispose:viewport.dispose, update(index,range="all",rawWindow=null) {
      const recent=rawWindow?.columns,key=range==="all"?"all":`recent:${rawWindow?.start_index}:${rawWindow?.stop_index}`;
      if(key!==windowKey){
        const path=range==="all"?fullPath:recent?groundPath(recent,0,recent.longitude_deg.length,maxGap):"";
        paths.forEach(node=>node.setAttribute("d",path));
        samples.innerHTML=range==="recent"&&recent?recent.longitude_deg.map((lon,j)=>{
          const lat=recent.latitude_deg[j];if(!finite(lon)||!finite(lat))return "";
          const [x,y]=mapPoint(lon,lat);return `<circle cx="${x}" cy="${y}" ${sampleMarker} stroke="#66edee"/>`;
        }).join(""):"";
        windowKey=key;
      }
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
    return timeX(times,times[index]);
  }
  function timeX(domain, time) {return 74+(time-domain[0])/(domain.at(-1)-domain[0]||1)*702;}
  function timeTicks(columns) {
    const times=columns.elapsed_s, start=Date.parse(columns.time_utc[0]);
    return [...new Set([times[0],(times[0]+times.at(-1))/2,times.at(-1)])].map(time=>{
      const stamp=new Date(start+(time-times[0])*1000).toISOString(),x=timeX(times,time);
      return `<text x="${x}" y="204" font-size="9" text-anchor="${x===776?"end":"middle"}"><tspan x="${x}">${stamp.slice(0,10)}</tspan><tspan x="${x}" dy="11">${stamp.slice(11,19)} UTC</tspan></text>`;
    }).join("");
  }

  const colors=["#237fae","#c06e30","#7962b1","#278a68","#ba4b79","#526d94"];
  function driverQuality(row, component) {
    const flags = row?.quality?.join(", ");
    if (!flags) return flags;
    if (row.quality_scope === "point") {
      if (!Array.isArray(row.value)) return flags;
      return row.component_quality?.[component]?.join(", ") ?? `参数汇总 · ${flags}`;
    }
    const scope = row.quality_scope === "window" ? "整窗" : "范围未记录";
    return `${scope} · ${flags}`;
  }
  function driverLines(columns, q) {
    const rows=(columns.drivers_json||[]).map(raw=>{try{return JSON.parse(raw)[q.driver];}catch(_){return null;}});
    const width=rows.reduce((n,r)=>Math.max(n,r?Array.isArray(r.value)?r.value.length:1:0),0);
    return Array.from({length:width},(_,component)=>({
      source:"运行冻结输入",product_id:q.driver+(width>1?`[${component}]`:""),
      points:columns.elapsed_s.map((time,index)=>({elapsed_s:time,time_utc:columns.time_utc[index],value:rows[index]?(Array.isArray(rows[index].value)?rows[index].value[component]:rows[index].value):null,quality:driverQuality(rows[index],component)})),
    }));
  }
  function displayLines(columns,q,series) {
    if(q.driver)return driverLines(columns,q);
    if(q.average||q.comparison)return series||[];
    if(q.context)return (Array.isArray(series)?series:series?[series]:[]).filter(Boolean);
    return [{points:columns.elapsed_s.map((time,index)=>({elapsed_s:time,value:columns[q.key]?.[index],time_utc:columns.time_utc[index]}))}];
  }
  function lineLabel(line,index) {return line.source?`${line.source}/${line.product_id}${line.cadence_seconds?` · ${line.cadence_seconds} s`:""}`:`曲线 ${index+1}`;}
  const chartHeading=q=>escape(`${q.label} (${q.unit}${q.log?"，log10":""})`);
  function chartMarkup(columns, quantity, series=null) {
    const lines=displayLines(columns,quantity,series);
    const transform=v=>!finite(v)||(quantity.log&&v<=0)?null:quantity.log?Math.log10(v):v;
    const values=lines.flatMap(line=>line.points.map(p=>transform(p.value))).filter(v=>v!==null);
    let body=`<text data-chart-heading x="74" y="20" font-size="13" fill="#273c54">${chartHeading(quantity)}</text>`;
    if(!values.length)return body+`<text x="74" y="110" fill="#67788c">${quantity.average?"请读取逐圈平均；仅显示完整圈，缺测值不可用":quantity.context?"此时段暂无有效本地观测；请读取/刷新或在数据源管理中同步":"该运行未计算此物理量"}</text>`;
    const low=values.reduce((a,b)=>Math.min(a,b),Infinity),high=values.reduce((a,b)=>Math.max(a,b),-Infinity);
    const y=v=>high===low?105:182-(v-low)/(high-low)*146;
    for(const value of high===low?[low]:[low,(low+high)/2,high])body+=`<path d="M74,${y(value)}H776" stroke="#dce4ec" vector-effect="non-scaling-stroke"/><text x="67" y="${y(value)+4}" text-anchor="end" font-size="10">${value.toPrecision(4)}</text>`;
    lines.forEach((line,lineIndex)=>{
      const color=(quantity.comparison&&line.color)||(lines.length>1?colors[lineIndex%colors.length]:quantity.color);
      let path="",connected=false,previous=null;
      line.points.forEach(point=>{
        const value=transform(point.value);
        if(value===null){connected=false;previous=null;return;}
        if(point.break_before||(quantity.wrap&&previous!==null&&Math.abs(point.value-previous)>180))connected=false;
        const x=timeX(columns.elapsed_s,point.elapsed_s),py=y(value);
        path+=`${connected?"L":"M"}${x.toFixed(3)},${py.toFixed(3)} `;connected=true;previous=point.value;
        if(quantity.context||quantity.average||quantity.comparison)body+=`<circle cx="${x.toFixed(3)}" cy="${py.toFixed(3)}" ${sampleMarker} stroke="${color}" fill="${color}"><title>${escape(`${lineLabel(line,lineIndex)} · ${point.time_utc||point.elapsed_s+" s"} · ${point.value} ${quantity.unit} · ${point.interval||point.quality||""}`)}</title></circle>`;
      });
      body+=`<path d="${path}" fill="none" stroke="${color}" stroke-width="1.8" vector-effect="non-scaling-stroke" ${lineIndex>=colors.length?'stroke-dasharray="5 3"':""}/>`;
    });
    body+=timeTicks(columns);
    return body+'<path data-chart-cursor stroke="#e97928" stroke-dasharray="4 3" vector-effect="non-scaling-stroke"/><text data-cursor-value x="776" y="34" font-size="10" text-anchor="end" fill="#50627a"/>';
  }

  function chartPanel(legend,columns,q,series) {
    const attribute=q.comparison?"data-comparison-chart":"data-orbit-chart";
    return `<section>${legend}<div class="ground-viewport orbit-chart-viewport">
      <div class="orbit-chart-info"><strong class="orbit-chart-heading">${chartHeading(q)}</strong><span class="orbit-chart-value"></span></div>
      <svg ${attribute}="${escape(q.key)}" viewBox="0 0 800 230" role="img" aria-label="${escape(q.label)}${q.comparison?"":"分析曲线"}">${chartMarkup(columns,q,series)}</svg>
    </div></section>`;
  }

  function bindChartViews(charts,times,onSelect,saved={}) {
    const views=charts.map((svg,panelIndex)=>{
      const cursor=svg.querySelector("[data-chart-cursor]");
      if(!cursor)return null;
      const key=svg.dataset.orbitChart||svg.dataset.comparisonChart;
      const view=window.ViewGestures.svg(svg,{
        ...saved[key],width:800,height:230,pickOnUnlock:true,
        onPick(event) {
          const point=view.local({x:event.clientX,y:event.clientY});
          const fraction=window.ViewGestures.clamp((point.x-74)/702,0,1);
          onSelect(nearestIndex(times,times[0]+fraction*(times.at(-1)-times[0])));
        },
      });
      const value=svg.querySelector("[data-cursor-value]");
      const readout=svg.parentElement.querySelector(".orbit-chart-value");
      return {key,view,cursor,value,readout,panelIndex};
    }).filter(Boolean);
    return {
      update(index,formatValue) {
        const path=`M${chartX(times,index)},30V185`;
        for(const {cursor,value,readout,panelIndex} of views) {
          cursor.setAttribute("d",path);
          const text=formatValue(panelIndex);
          if(readout.textContent!==text)readout.textContent=value.textContent=text;
        }
      },
      snapshot:()=>Object.fromEntries(views.map(({key,view})=>[key,view.snapshot()])),
      dispose:()=>views.forEach(({view})=>view.dispose()),
    };
  }

  function createCharts(container, columns, selected, onSelect, context=null, averages=null, saved={}) {
    const shown=quantities.filter(q=>selected.includes(q.key));
    const panels=shown.map(q=>({q,series:q.average?[{points:(averages?.rows||[]).filter(r=>r.complete).map((r,index,rows)=>({elapsed_s:r.elapsed_s,time_utc:r.time_utc,start_s:r.start_s,end_s:r.end_s,value:r[q.key],break_before:index>0&&Math.abs(r.start_s-rows[index-1].end_s)>1e-6,interval:`第 ${r.orbit} 圈 · ${r.start_utc} → ${r.end_utc}`}))}]:q.context?(context?.series||[]).filter(s=>s.parameter===q.context):null}));
    container.innerHTML=shown.length?panels.map(({q,series})=>{
      const lines=displayLines(columns,q,series);
      const legend=(q.context||q.driver)&&lines.length?`<div class="orbit-chart-legend">${lines.map((line,index)=>`<span style="border-color:${lines.length>1?colors[index%colors.length]:q.color}">${escape(lineLabel(line,index))}${line.original_count?` · 有效 ${line.valid_count}/${line.original_count}`:""}</span>`).join("")}</div>`:"";
      return chartPanel(legend,columns,q,series);
    }).join(""):'<p class="hint">请勾选要展示的分析量，可同时选择多个。</p>';
    const charts=Array.from(container.querySelectorAll("[data-orbit-chart]"));
    const views=bindChartViews(charts,columns.elapsed_s,onSelect,saved);
    const prepared=panels.map(({q,series})=>displayLines(columns,q,series).map(line=>({...line,times:line.points.map(p=>p.elapsed_s)})));
    return {...views,update(index){
      views.update(index,panelIndex=>{
        const q=panels[panelIndex].q;
        if(q.average){
          const time=columns.elapsed_s[index],point=prepared[panelIndex][0]?.points.find(p=>p.start_s<=time&&time<=p.end_s);
          return point&&finite(point.value)?`${point.value.toPrecision(6)} · 所在完整圈均值`:"此时刻无可用完整圈均值";
        }else if(q.context||q.driver){
          const time=columns.elapsed_s[index];
          const labels=prepared[panelIndex].map((line,lineIndex)=>{
            const at=nearestIndex(line.times,time),point=line.points[at];
            return point&&Math.abs(point.elapsed_s-time)<1e-6&&finite(point.value)?`${lineLabel(line,lineIndex)}: ${point.value.toPrecision(5)} · ${point.quality||""}`:null;
          }).filter(Boolean);
          return labels.join("；")||(q.context?"此 UTC 无原始观测":"不可用");
        }else{
          const raw=columns[q.key]?.[index];
          return finite(raw)?raw.toPrecision(5):"不可用";
        }
      });
    }};
  }
  window.OrbitPlots = {quantities, displayWindow, createRecentWindowLoader, mapPoint, groundPath, groundBackground, groundMarkup, groundViewport, createGround, chartMarkup, chartPanel, createCharts, bindChartViews, nearestIndex, chartX};
})();
