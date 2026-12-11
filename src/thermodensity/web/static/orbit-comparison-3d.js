/* Equal-scale ITRS comparison of stored WGS84 positions. No propagation. */
"use strict";
(() => {
  const RADIUS=6378137;
  const valid=point=>Array.isArray(point)&&point.length===3&&point.every(v=>typeof v==="number"&&Number.isFinite(v));
  function segments(positions,times=null,maxGap=Infinity,start=0,stop=positions.length) {
    const vertices=[],points=[];let previous=null;
    for(let i=start;i<stop;i++){
      const p=positions[i];if(!valid(p)){previous=null;continue;}
      points.push(...p.map(v=>v/RADIUS));
      if(previous!==null&&(!times||(times[i]>times[previous]&&times[i]-times[previous]<=maxGap+1e-6)))vertices.push(...positions[previous].map(v=>v/RADIUS),...p.map(v=>v/RADIUS));
      previous=i;
    }
    return {vertices,points};
  }

  function create(stage,result,options) {
    const c=result.columns,lines=options.lines;
    let index=0,range=options.view?.spaceRange==="recent"?"recent":"all",hidden=new Set(options.view?.hiddenSpaceTracks||[]),recent=null;
    let yaw=Number.isFinite(options.view?.spaceYaw)?options.view.spaceYaw:.8,pitch=Number.isFinite(options.view?.spacePitch)?options.view.spacePitch:.5;
    let zoom=Math.max(.5,Math.min(8,Number(options.view?.spaceZoom)||1)),g=null,active=false,closed=false,token=0,pending=false;
    let panX=Math.max(-2,Math.min(2,Number(options.view?.spacePanX)||0)),panY=Math.max(-2,Math.min(2,Number(options.view?.spacePanY)||0));
    function reset(){zoom=1;yaw=.8;pitch=.5;panX=panY=0;}
    const status=message=>options.onStatus?.(message);
    function release() {
      if(!g)return;
      const old=g;g=null;
      old.gestures?.dispose();cancelAnimationFrame(old.frame);old.observer?.disconnect();old.surface?.dispose();old.geography?.dispose();
      old.scene.traverse(obj=>{obj.geometry?.dispose();if(obj.material)obj.material.dispose();});
      old.renderer.dispose();old.renderer.forceContextLoss();stage.replaceChildren();
    }
    function refresh() {
      if(!g)return;
      const T=window.THREE,key=range==="all"?"all":`recent:${recent?.start_index}:${recent?.stop_index}`;
      for(const line of lines){
        const objects=g.tracks[line.key];
        if(g.pathKey!==key){
          const positions=range==="all"?result.spatial_tracks?.[line.key]?.position_itrs_m||[]:recent?.columns[`${line.key}_position_itrs_m`]||[];
          const data=range==="all"?segments(positions):segments(positions,recent?.columns.elapsed_s,result.track_max_gap_s?.[line.key]??Infinity);
          for(const [object,values] of [[objects.path,data.vertices],[objects.samples,data.points]]){
            object.geometry.dispose();object.geometry=new T.BufferGeometry();object.geometry.setAttribute("position",new T.Float32BufferAttribute(values,3));
          }
        }
        objects.path.visible=objects.samples.visible=!hidden.has(line.key);
        const p=c[`${line.key}_position_itrs_m`]?.[index];
        objects.cursor.visible=!hidden.has(line.key)&&valid(p);
        if(valid(p))objects.cursor.position.set(...p.map(v=>v/RADIUS));
      }
      if(g.pathKey!==key)g.pathKey=key;
      const current=lines.filter(line=>g.tracks[line.key].cursor.visible).map(line=>g.tracks[line.key].cursor.position);
      const links=current.slice(1).flatMap(p=>[...current[0].toArray(),...p.toArray()]);
      g.links.geometry.dispose();g.links.geometry=new T.BufferGeometry();g.links.geometry.setAttribute("position",new T.Float32BufferAttribute(links,3));
    }
    async function start() {
      if(closed||!active||g||pending)return;
      const generation=++token;pending=true;status("正在加载离线三维视图…");
      try{
        const [,coastlines]=await Promise.all([options.ensureRuntime(),window.OrbitEarth.loadCoastlines().catch(()=>null)]);
        if(closed||!active||generation!==token)return;
        const T=window.THREE,renderer=new T.WebGLRenderer({antialias:true});
        const scene=new T.Scene(),camera=new T.PerspectiveCamera(40,1,.01,100);camera.up.set(0,0,1);
        g={renderer,scene,camera,frame:0,observer:null,tracks:{},pathKey:null};
        stage.replaceChildren(renderer.domElement);renderer.setPixelRatio(Math.min(devicePixelRatio,2));
        const earth=new T.Group();scene.add(earth);
        g.surface=window.OrbitEarth.createSurface(T,{anisotropy:renderer.capabilities.getMaxAnisotropy(),onError:()=>status("自然色底图不可用，保留地球、海岸线和经纬网。")});earth.add(g.surface.mesh);
        g.geography=window.OrbitEarth.create(T,earth,stage,coastlines);
        let radius=1.1;
        for(const line of lines){
          const color=line.key==="a"?0x47c9ff:line.key==="b"?0xffa757:0xc5a3ff;
          const path=new T.LineSegments(new T.BufferGeometry(),new T.LineBasicMaterial({color}));
          const samples=new T.Points(new T.BufferGeometry(),new T.PointsMaterial({color,size:2,sizeAttenuation:false}));
          const cursor=new T.Mesh(new T.SphereGeometry(.014,12,8),new T.MeshBasicMaterial({color}));
          path.name=`${line.key}-trajectory`;samples.name=`${line.key}-samples`;cursor.name=`${line.key}-cursor`;
          scene.add(path,samples,cursor);g.tracks[line.key]={path,samples,cursor};
          for(const p of result.spatial_tracks?.[line.key]?.position_itrs_m||[])if(valid(p))radius=Math.max(radius,Math.hypot(...p)/RADIUS);
        }
        g.links=new T.LineSegments(new T.BufferGeometry(),new T.LineBasicMaterial({color:0xfff3ad}));scene.add(g.links);
        const current=g;
        function resize(){
          if(g!==current)return;
          const width=Math.max(1,stage.clientWidth),height=Math.max(1,stage.clientHeight);
          renderer.setSize(width,height,false);camera.aspect=width/height;
          const vertical=camera.fov*Math.PI/360,horizontal=Math.atan(Math.tan(vertical)*camera.aspect);
          current.distance=radius*1.12/Math.sin(Math.min(vertical,horizontal));camera.far=Math.max(100,current.distance*8);camera.updateProjectionMatrix();
        }
        current.gestures=window.ViewGestures.bind(renderer.domElement,{
          onRotate(dx,dy){yaw-=dx*.008;pitch=Math.max(-1.4,Math.min(1.4,pitch+dy*.008));},
          onZoom(factor){zoom=Math.max(.5,Math.min(8,zoom*factor));},
          onPan(dx,dy){panX=window.ViewGestures.clamp(panX+dx/Math.max(1,stage.clientWidth),-2,2);panY=window.ViewGestures.clamp(panY+dy/Math.max(1,stage.clientHeight),-2,2);},
          onReset:reset,
        });
        renderer.domElement.tabIndex=0;renderer.domElement.setAttribute("aria-label","三维轨迹：滚轮或双指缩放，拖动旋转，右键或 Shift 拖动平移，双击复位");
        renderer.domElement.onkeydown=e=>{if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key))return;e.preventDefault();yaw+=e.key==="ArrowLeft"?.1:e.key==="ArrowRight"?-.1:0;pitch=Math.max(-1.4,Math.min(1.4,pitch+(e.key==="ArrowUp"?.1:e.key==="ArrowDown"?-.1:0)));};
        current.observer=new ResizeObserver(resize);current.observer.observe(stage);resize();refresh();
        function tick(){
          if(g!==current)return;
          const distance=Math.max(1.03,current.distance/zoom);
          camera.position.set(distance*Math.cos(pitch)*Math.cos(yaw),distance*Math.cos(pitch)*Math.sin(yaw),distance*Math.sin(pitch));camera.lookAt(0,0,0);
          window.ViewGestures.cameraPan(camera,stage,panX,panY);
          renderer.render(scene,camera);current.geography.updateLabels(camera);current.frame=requestAnimationFrame(tick);
        }
        tick();status(coastlines?"地固 ITRS · WGS84 · 真实高度与等比例位置；亮色连线连接同 UTC 的轨道位置。":"海岸线不可用，保留自然色底图和经纬网；地固 ITRS，位置等比例。 ");
      }catch(error){if(generation===token&&!closed){release();status(`三维视图未能加载：${error.message}；可点击重试，其他比较图仍可使用。`);}}
      finally{if(generation===token)pending=false;}
    }
    return {
      update(next,nextRange,hiddenKeys,rawWindow=null){index=next;range=nextRange;hidden=new Set(hiddenKeys);recent=rawWindow;refresh();},
      setActive(value){active=Boolean(value);if(!active){token++;pending=false;release();}else void start();},
      zoom(factor){zoom=factor?Math.max(.5,Math.min(8,zoom*factor)):1;if(!factor)reset();},
      snapshot:()=>({spaceYaw:yaw,spacePitch:pitch,spaceZoom:zoom,spacePanX:panX,spacePanY:panY}),
      dispose(){closed=true;active=false;token++;pending=false;release();},
    };
  }
  window.OrbitComparison3D={create,segments};
})();
