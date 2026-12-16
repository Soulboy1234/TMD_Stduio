/* Saved-sample maps and analysis panels. No model calculations or resampling. */
"use strict";
(() => {
  const residuals = [
    {key:"reference_distance_m", label:"参考三维位置误差", unit:"m", color:"#337ea4"},
    {key:"reference_radial_m", label:"参考径向残差 R", unit:"m", color:"#7075b2"},
    {key:"reference_along_m", label:"参考沿轨残差 T", unit:"m", color:"#ba703d"},
    {key:"reference_normal_m", label:"参考法向残差 N", unit:"m", color:"#427e60"},
    {key:"reference_height_difference_m", label:"参考椭球高差", unit:"m", color:"#896cad"},
    {key:"reference_semimajor_difference_m", label:"参考半长轴差", unit:"m", color:"#317886"},
  ];
  // One order for the three time scales. A point loss is relative to the run
  // epoch, while an interval loss compares two adjacent complete means.
  const physical = [
    {key:"semimajor_axis_m", label:"半长轴", unit:"m", color:"#7162ae"},
    {key:"altitude_m", label:"高度", unit:"m", color:"#24866d", checked:true},
    {key:"semimajor_drop_m", label:"半长轴损失", unit:"m", color:"#496eb7", loss:true},
    {key:"altitude_drop_m", label:"高度损失", unit:"m", color:"#24866d", loss:true},
    {key:"drag_semimajor_drop_m", label:"半长轴损失", unit:"m", color:"#b04f72", loss:true, drag:true},
    {key:"drag_reference_height_drop_m", label:"高度损失（参考高度）", referenceHeight:true, unit:"m", color:"#9c6248", loss:true, drag:true},
    {key:"longitude_deg", label:"卫星经度", unit:"°", color:"#b66c28", wrap:true},
    {key:"latitude_deg", label:"卫星纬度", unit:"°", color:"#7162ae"},
    {key:"density_kg_m3", label:"沿轨密度", unit:"kg/m³", log:true, color:"#237fae", checked:true},
    {key:"density_std_kg_m3", label:"ResNet 密度标准差", unit:"kg/m³", color:"#7162ae"},
    {key:"drag_acceleration_m_s2", label:"阻力加速度", unit:"m/s²", color:"#b66c28", checked:true},
    {key:"cumulative_drag_delta_v_m_s", label:"累计阻力 Δv", unit:"m/s", color:"#268886"},
    {key:"drag_work_j_kg", label:"累计阻力比功", unit:"J/kg", color:"#9c6248"},
    {key:"relative_speed_m_s", label:"相对大气速度", unit:"m/s", color:"#866397"},
    {key:"period_s", label:"瞬时周期", unit:"s", color:"#586d85"},
  ];
  const pointQuantities = physical.filter(q=>q.key!=="drag_reference_height_drop_m").map(q=>({
    ...q, key:q.loss?"cumulative_"+q.key:q.key,
    label:q.loss?(q.drag?"仅阻力":"")+"累计"+q.label:q.key==="altitude_m"?"WGS84 椭球高":q.label,
    short:q.key==="altitude_m"?"高度（WGS84 椭球高）":undefined,
  }));
  function meanQuantities(daily) {
    const prefix=daily?"逐日":"逐圈";
    return physical.map(q=>{
      const field="mean_"+q.key;
      const name=(q.drag?"仅阻力":"")+"平均"+(q.key==="density_std_kg_m3"?" ":"")+q.label;
      return {...q,field,key:daily?"daily_"+field:field,short:name,label:prefix+name,
        unit:q.loss?(daily?"m/day":"m/orbit"):q.unit,average:true,daily,checked:false};
    });
  }
  const drivers = [
    ["F10.7","sfu"], ["F10.7_81d","sfu","F10.7 · 81 日均值"], ["Ap","index"], ["ap_history","index","ap 历史"],
    ["S10.7","sfu"], ["S10.7_81d","sfu","S10.7 · 81 日均值"], ["M10.7","sfu"], ["M10.7_81d","sfu","M10.7 · 81 日均值"],
    ["Y10.7","sfu"], ["Y10.7_81d","sfu","Y10.7 · 81 日均值"], ["dTc","K"],
    ["f107","sfu","TMD F10.7"], ["f107a","sfu","TMD F10.7 · 81 日均值"],
    ["symh","nT","TMD SYM-H"], ["ae","nT","TMD AE"],
    ["bx","nT","TMD IMF Bx"], ["by","nT","TMD IMF By"], ["bz","nT","TMD IMF Bz"],
    ["sw_n","cm⁻³","TMD 太阳风质子密度"], ["sw_v","km/s","TMD 太阳风速度"], ["sw_t","K","TMD 太阳风质子温度"],
  ].map(([driver,unit,short=driver])=>({key:"driver_"+driver,short,label:short+" · 实际驱动",unit,driver,color:"#237fae"}));
  const observations = [
    {key:"environment_ae", label:"AE · 环境观测", unit:"nT", color:"#ba6836", context:"AE"},
    {key:"environment_sym_h", label:"SYM-H · 环境观测", unit:"nT", color:"#785ab0", context:"SYM-H"},
    {key:"environment_f107", label:"F10.7 · 环境观测", unit:"sfu", color:"#2b8a71", context:"F10.7"},
  ];
  const groups = [
    ["point","逐点模拟结果",pointQuantities],
    ["orbit","逐圈平均结果",meanQuantities(false)],
    ["day","逐日平均结果",meanQuantities(true)],
    ["drivers","实际模型驱动",drivers],
    ["context","环境观测对照",observations],
  ];
  const quantities = groups.flatMap(([, ,items])=>items);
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
  // Up to ten original segments ending at this exact UTC, even for a decimated cursor.
  function trailWindow(track,elapsed) {
    if(!track)return [0,0];
    const at=nearestIndex(track.elapsed_s,elapsed);
    return track.elapsed_s[at]===elapsed?[Math.max(0,at-10),at+1]:[0,0];
  }
  // Coalesce rapid cursor changes; a late response never draws an older window.
  function createRecentWindowLoader(load,onChange) {
    const cache=new Map(),errors=new Map();let wanted=null,busy=false,closed=false;
    const settled=index=>cache.has(index)||errors.has(index);
    async function pump(at=wanted){
      if(closed||busy||at===null||settled(at))return;
      busy=true;
      try{
        const value=await load(at);if(closed)return;
        cache.set(at,value);if(cache.size>8)cache.delete(cache.keys().next().value);
      }catch(error){if(!closed){errors.set(at,error.message||String(error));if(errors.size>8)errors.delete(errors.keys().next().value);}}
      finally{busy=false;if(!closed){if(at===wanted)onChange();else void pump();}}
    }
    return {
      get:index=>cache.get(index),error:index=>errors.get(index),
      request(index){wanted=index;void pump();},
      // Playback can warm one frame without superseding the visible window or a manual seek.
      prepare(index){
        if(settled(index))return true;
        void pump(index);
        return false;
      },
      dispose(){closed=true;wanted=null;cache.clear();errors.clear();},
    };
  }

  // A display column is safe to slice only when it contains every original sample.
  // Both projections share the same loader, but choose their ranges independently.
  function createTrackWindows({columns,total,loadRecent,loadPage,shared=false},onChange) {
    const recent=createRecentWindowLoader(loadRecent,onChange);
    const label=shared?"原始共同样本":"原始样本";
    let full=columns.elapsed_s.length===total?columns:null, loading=false, closed=false, error="";
    let local=null;
    async function fetchAll(){
      loading=true;
      try{
        const points={};
        for(let offset=0;offset<total;){
          const page=await loadPage(offset);
          if(closed)return;
          const count=page.columns.elapsed_s.length;
          if(page.offset!==offset||page.total!==total||!count||offset+count>total)throw new Error("轨迹分页与当前结果不一致");
          for(const [key,values] of Object.entries(page.columns)){
            const dest=points[key] ??= [];
            if(dest.length!==offset||values.length!==count)throw new Error("轨迹列长度不一致");
            dest.push(...values);
          }
          offset+=count;
        }
        if(Object.values(points).some(values=>values.length!==total))throw new Error("轨迹列不完整");
        full=points;
      }catch(e){error=e.message||String(e);}
      finally{loading=false;if(!closed)onChange();}
    }
    function read(range,index){
      if(range==="satellite")return {raw:null,status:""};
      const all=range==="all";
      let raw,problem;
      if(full){
        const at=full===columns?index:nearestIndex(full.elapsed_s,columns.elapsed_s[index]);
        if(full.elapsed_s[at]!==columns.elapsed_s[index])return {raw:null,status:"轨迹缺少当前 UTC 样本。"};
        const [start,stop]=displayWindow(total,at,range);
        if(all)raw={start_index:0,stop_index:total,total,columns:full};
        else{
          if(local?.start_index!==start){
            const data={};
            for(const [key,values] of Object.entries(full)){
              if(key==="elapsed_s"||/^(?:(?:a|b|reference)_)?(?:longitude_deg|latitude_deg|position_(?:gcrs|itrs)_m)$/.test(key)){
                data[key]=values.slice(start,stop);
              }
            }
            local={start_index:start,stop_index:stop,total,columns:data};
          }
          raw=local;
        }
      }else if(all){
        if(!loading&&!error)void fetchAll();
        problem=error;
      }else{
        recent.request(index);
        raw=recent.get(index);problem=recent.error(index);
      }
      const title=(all?"全部":"连续")+label;
      const status=raw?`${title} ${raw.start_index+1}–${raw.stop_index} / ${total}，共 ${raw.stop_index-raw.start_index} 点。`:
        problem?`${title}读取失败：${problem}`:`正在读取${title}…`;
      return {raw,status};
    }
    return {read,prepareRecent:index=>Boolean(full)||recent.prepare(index),dispose(){closed=true;recent.dispose();full=local=null;}};
  }
  // Each result owns its clock. Only explicit seeks rebase it, never a redraw or a late read.
  function createPlayback({times,cursor,button,speed,wait,render,prepareFrame}) {
    const last=times.length-1;
    let timer=null,playTime=null;
    button.disabled=last<1;
    function show(index) {
      cursor.value=index;
      render(index);
    }
    function pause() {
      if(timer!==null)clearInterval(timer);
      timer=null;
      button.textContent="播放";
      wait.hidden=true;
    }
    function seek(index) {
      const resume=timer!==null;
      pause();
      playTime=null;
      const next=Math.max(0,Math.min(last,Number(index)||0));
      show(next);
      if(resume && next<last)play();
    }
    function play() {
      if(last<1)return;
      if(Number(cursor.value)===last)seek(0);
      const bySample=speed.value==="samples", rate=Number(speed.value);
      const began=performance.now(), start=playTime??times[Number(cursor.value)];
      let pending=null, countdown=null;
      button.textContent="暂停";
      if(bySample)prepareFrame(Number(cursor.value)+1);
      timer=setInterval(()=>{
        const next=Number(cursor.value)+1;
        if(bySample)pending=next;
        else if(pending===null) {
          // Numeric rates follow elapsed simulation seconds, including uneven sample gaps.
          playTime=start+(performance.now()-began)*rate/1000;
          const seconds=Math.ceil((times[next]-playTime)/rate);
          wait.hidden=seconds<=0;
          if(seconds>0) {
            if(seconds!==countdown)wait.textContent=`距下一点 ${seconds} 秒`;
            countdown=seconds;
            return;
          }
          pending=next;
          while(pending<last && times[pending+1]<=playTime)pending++;
        }
        // Hold the requested index until its raw window is ready, even on slow reads.
        if(!prepareFrame(pending))return;
        if(bySample)playTime=null;
        show(pending);
        if(pending===last)pause();
        else if(bySample)prepareFrame(pending+1);
        pending=null;
      },bySample?200:100);
    }
    return {
      pause,seek,
      toggle(){timer===null?play():pause();},
      changeSpeed(){if(timer!==null){pause();play();}},
    };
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
      <path data-ground-trail fill="none" stroke="#ff8e35" stroke-width="2.5" vector-effect="non-scaling-stroke"/>
      <circle data-map-cursor r="4.5" fill="#ff8e35" stroke="white" stroke-width="1.5" vector-effect="non-scaling-stroke"/>`;
  }

  // CSS pixels in both projections. Nested centers keep each color visible at coincidence.
  function comparisonMarker(i) {
    const dot=5-i;
    return {dot,halo:dot+1.5,ring:i?4+i*5:0,ringWidth:1.25};
  }
  function groundViewport(svg,cursors,radius,initial={}) {
    let previousZoom;
    function resizeMarkers(){
      const scale=820/(svg.clientWidth||820)/previousZoom;
      cursors.forEach((cursor,i)=>cursor.setAttribute("r",(Array.isArray(radius)?radius[i]:radius)*scale));
    }
    const viewport=window.ViewGestures.svg(svg,initial,({zoom})=>{
      if(previousZoom===zoom)return;
      previousZoom=zoom;
      resizeMarkers();
    });
    const observer=typeof ResizeObserver!=="undefined"?new ResizeObserver(resizeMarkers):null;
    observer?.observe(svg);
    return {...viewport,dispose(){observer?.disconnect();viewport.dispose();}};
  }

  // A tiny nonzero circle keeps the marker drawable. Its stroke defines the
  // visible diameter in screen pixels without resizing every sample on zoom.
  const sampleMarker='r=".001" stroke-width="3" vector-effect="non-scaling-stroke"';

  function groundDots(track) {
    if(!track)return "";
    return track.longitude_deg.map((lon,i)=>{
      const lat=track.latitude_deg[i];if(!finite(lon)||!finite(lat))return "";
      const [x,y]=mapPoint(lon,lat);
      return `M${x.toFixed(3)},${y.toFixed(3)}h.001 `;
    }).join("");
  }

  function createGround(svg, columns, onError, maxGap=Infinity) {
    svg.innerHTML = groundMarkup(columns,"");
    const image = svg.querySelector("image");
    image.addEventListener("error", () => {
      image.remove();
      if (onError) onError();
    }, {once:true});
    const cursor = svg.querySelector("[data-map-cursor]");
    const trail = svg.querySelector("[data-ground-trail]");
    const paths=svg.querySelectorAll("[data-ground-path]"),samples=svg.querySelector("[data-ground-samples]");
    const viewport = groundViewport(svg,[cursor],4.5);
    let windowKey=null;
    return {dispose:viewport.dispose, update(index,range,rawWindow) {
      const track=rawWindow?.columns,key=`${range}:${rawWindow?.start_index}:${rawWindow?.stop_index}`;
      if(key!==windowKey){
        const path=track?groundPath(track,0,track.longitude_deg.length,maxGap):"";
        paths.forEach(node=>node.setAttribute("d",path));
        // Batch the full set of dots in one path, including isolated samples.
        samples.innerHTML=!track?"":range==="all"?`<path d="${groundDots(track)}" fill="none" stroke="#66edee" stroke-width="3" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`:track.longitude_deg.map((lon,j)=>{
          const lat=track.latitude_deg[j];if(!finite(lon)||!finite(lat))return "";
          const [x,y]=mapPoint(lon,lat);return `<circle cx="${x}" cy="${y}" ${sampleMarker} stroke="#66edee"/>`;
        }).join("");
        windowKey=key;
      }
      const [start,stop]=trailWindow(track,columns.elapsed_s[index]);
      trail.setAttribute("d",track?groundPath(track,start,stop,maxGap):"");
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
  const tmdWindows=["当前","0–3 h","3–6 h","6–9 h","9–12 h","12–33 h","33–57 h"];
  function driverLines(columns, q) {
    const rows=(columns.drivers_json||[]).map(raw=>{try{return JSON.parse(raw)[q.driver];}catch(_){return null;}});
    const width=rows.reduce((n,r)=>Math.max(n,r?Array.isArray(r.value)?r.value.length:1:0),0);
    return Array.from({length:width},(_,component)=>({
      source:"运行冻结输入",product_id:q.driver+(width>1?`[${component}]`:"")+(width===7?" · "+tmdWindows[component]:""),
      points:columns.elapsed_s.map((time,index)=>({elapsed_s:time,time_utc:columns.time_utc[index],value:rows[index]?(Array.isArray(rows[index].value)?rows[index].value[component]:rows[index].value):null,quality:driverQuality(rows[index],component)})),
    }));
  }
  function displayLines(columns,q,series) {
    if(series)return Array.isArray(series)?series:[series];
    if(q.driver)return driverLines(columns,q);
    if(q.average||q.comparison||q.context)return [];
    return [{points:columns.elapsed_s.map((time,index)=>({elapsed_s:time,value:columns[q.key]?.[index],time_utc:columns.time_utc[index]}))}];
  }
  function lineLabel(line,index) {return line.source?`${line.source}/${line.product_id}${line.cadence_seconds?` · ${line.cadence_seconds} s`:""}`:`曲线 ${index+1}`;}
  const chartHeading=q=>escape(`${q.label} (${q.unit}${q.log?"，log10":""})`);
  function chartMarkup(columns, quantity, series=null) {
    const lines=displayLines(columns,quantity,series);
    const transform=v=>!finite(v)||(quantity.log&&v<=0)?null:quantity.log?Math.log10(v):v;
    const values=lines.flatMap(line=>line.points.map(p=>transform(p.value))).filter(v=>v!==null);
    let body=`<text data-chart-heading x="74" y="20" font-size="13" fill="#273c54">${chartHeading(quantity)}</text>`;
    if(!values.length){
      const period=quantity.daily?"完整 UTC 日":"完整圈";
      const missing=quantity.average?(quantity.loss?`损失需要两个相邻的${period}及有效均值`:`需要至少一个${period}及有效样本`):
        quantity.context?"此时段暂无有效本地观测，请读取或同步数据":"该运行未计算此物理量";
      return body+`<text x="74" y="110" fill="#67788c">${missing}</text>`;
    }
    const low=values.reduce((a,b)=>Math.min(a,b),Infinity),high=values.reduce((a,b)=>Math.max(a,b),-Infinity);
    const y=v=>high===low?105:182-(v-low)/(high-low)*146;
    const ticks=high===low?[low]:[low,(low+high)/2,high];
    // Preserve metre-level differences even on a multi-million-metre semimajor axis.
    let precision=4;
    while(precision<10&&new Set(ticks.map(v=>v.toPrecision(precision))).size<ticks.length)precision++;
    for(const value of ticks)body+=`<path d="M74,${y(value)}H776" stroke="#dce4ec" vector-effect="non-scaling-stroke"/><text x="67" y="${y(value)+4}" text-anchor="end" font-size="10">${value.toPrecision(precision)}</text>`;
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

  function meanSeries(q, averages) {
    const rows=(q.daily?averages?.daily:averages)?.rows||[];
    return [{points:rows.filter(r=>r.complete).map((r,index,full)=>({
      elapsed_s:r.elapsed_s,time_utc:r.time_utc,start_s:r.start_s,end_s:r.end_s,value:r[q.field],
      break_before:index>0&&Math.abs(r.start_s-full[index-1].end_s)>1e-6,
      interval:`${q.daily?"UTC 自然日":"第 "+r.orbit+" 圈"} · ${r.start_utc} → ${r.end_utc}`,
    }))}];
  }
  function createCharts(container, columns, selected, onSelect, context=null, averages=null, saved={}) {
    const shown=[...quantities,...residuals.filter(q=>columns[q.key])].filter(q=>selected.includes(q.key));
    const panels=shown.map(q=>{
      const series=q.average?meanSeries(q,averages):q.context?(context?.series||[]).filter(s=>s.parameter===q.context):null;
      return {q,lines:displayLines(columns,q,series)};
    });
    container.innerHTML=shown.length?panels.map(({q,lines})=>{
      const legend=(q.context||q.driver)&&lines.length?`<div class="orbit-chart-legend">${lines.map((line,index)=>`<span style="border-color:${lines.length>1?colors[index%colors.length]:q.color}">${escape(lineLabel(line,index))}${line.original_count?` · 有效 ${line.valid_count}/${line.original_count}`:""}</span>`).join("")}</div>`:"";
      const note=q.referenceHeight?'<p class="hint">仅阻力参考高度按 a−R 计算，损失与仅阻力半长轴损失相同。</p>':"";
      return chartPanel(legend+note,columns,q,lines);
    }).join(""):'<p class="hint">请勾选要展示的分析量，可同时选择多个。</p>';
    const charts=Array.from(container.querySelectorAll("[data-orbit-chart]"));
    const views=bindChartViews(charts,columns.elapsed_s,onSelect,saved);
    const prepared=panels.map(({lines})=>lines.map(line=>({...line,times:line.points.map(p=>p.elapsed_s)})));
    return {...views,update(index){
      views.update(index,panelIndex=>{
        const q=panels[panelIndex].q;
        if(q.average){
          const time=columns.elapsed_s[index],points=prepared[panelIndex][0].points;
          const point=points.find(p=>p.start_s<=time&&(time<p.end_s||time===p.end_s&&time===columns.elapsed_s.at(-1)));
          const period=q.daily?"完整 UTC 日":"完整圈";
          return point&&finite(point.value)?`${point.value.toPrecision(9)} · 所在${period}${q.loss?"损失":"均值"}`:`此时刻无可用${period}数据`;
        }else if(q.context||q.driver){
          const time=columns.elapsed_s[index];
          const labels=prepared[panelIndex].map((line,lineIndex)=>{
            const at=nearestIndex(line.times,time),point=line.points[at];
            return point&&Math.abs(point.elapsed_s-time)<1e-6&&finite(point.value)?`${lineLabel(line,lineIndex)}: ${point.value.toPrecision(5)} · ${point.quality||""}`:null;
          }).filter(Boolean);
          return labels.join("；")||(q.context?"此 UTC 无原始观测":"不可用");
        }else{
          const raw=columns[q.key]?.[index];
          return finite(raw)?raw.toPrecision(["semimajor_axis_m","altitude_m"].includes(q.key)?9:5):"不可用";
        }
      });
    }};
  }
  window.OrbitPlots = {groups,quantities,residuals, displayWindow, trailWindow, createRecentWindowLoader, createTrackWindows, createPlayback, mapPoint, groundPath, groundDots, groundBackground, groundMarkup, comparisonMarker, groundViewport, createGround, chartMarkup, chartPanel, createCharts, bindChartViews, nearestIndex, chartX};
})();
