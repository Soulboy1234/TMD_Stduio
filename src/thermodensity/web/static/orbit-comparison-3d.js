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
    let index=0,range=options.view?.spaceRange==="all"?"all":"recent",hidden=new Set(options.view?.hiddenSpaceTracks||[]),raw=null;
    let initialFocus=!Number.isFinite(options.view?.spaceYaw);
    const view={
      yaw:Number.isFinite(options.view?.spaceYaw)?options.view.spaceYaw:.8,
      pitch:Number.isFinite(options.view?.spacePitch)?options.view.spacePitch:.5,
      zoom:Math.max(.5,Math.min(8,Number(options.view?.spaceZoom)||1)),
      panX:Number.isFinite(options.view?.spacePanX)?options.view.spacePanX:0,
      panY:Number.isFinite(options.view?.spacePanY)?options.view.spacePanY:0,
    };
    let g=null,active=false,closed=false,token=0,pending=false;
    const status=message=>options.onStatus?.(message);
    function release() {
      if(!g)return;
      const old=g;g=null;
      old.gestures?.dispose();cancelAnimationFrame(old.frame);old.surface?.dispose();old.geography?.dispose();
      old.scene.traverse(obj=>{obj.geometry?.dispose();if(obj.material)obj.material.dispose();});
      old.renderer.dispose();old.renderer.forceContextLoss();stage.replaceChildren();
    }
    function refresh() {
      if(!g)return;
      g.dirty=true;
      const T=window.Globe3D.three,key=`${range}:${raw?.start_index}:${raw?.stop_index}`;
      for(const line of lines){
        const objects=g.tracks[line.key];
        if(g.pathKey!==key){
          const positions=raw?.columns[`${line.key}_position_itrs_m`]||[];
          const data=segments(positions,raw?.columns.elapsed_s,result.track_max_gap_s?.[line.key]??Infinity);
          for(const [object,values] of [[objects.path,data.vertices],[objects.samples,data.points]]){
            object.geometry.dispose();object.geometry=new T.BufferGeometry();object.geometry.setAttribute("position",new T.Float32BufferAttribute(values,3));
          }
          if(objects.path.material.isLineDashedMaterial)objects.path.computeLineDistances();
        }
        objects.path.visible=objects.samples.visible=!hidden.has(line.key);
        const p=c[`${line.key}_position_itrs_m`]?.[index];
        objects.cursor.visible=!hidden.has(line.key)&&valid(p);
        if(valid(p))objects.cursor.position.set(...p.map(v=>v/RADIUS));
      }
      if(g.pathKey!==key)g.pathKey=key;
      const current=lines.filter(line=>g.tracks[line.key].cursor.visible).map(line=>g.tracks[line.key].cursor.position);
      // With a visible reference, each simulation is compared to the reference.
      const base=g.tracks.reference?.cursor.visible?g.tracks.reference.cursor.position:current[0];
      const links=current.filter(p=>p!==base).flatMap(p=>[...base.toArray(),...p.toArray()]);
      g.links.geometry.dispose();g.links.geometry=new T.BufferGeometry();g.links.geometry.setAttribute("position",new T.Float32BufferAttribute(links,3));
    }
    function focus(magnify=false){
      if(!g)return;
      const selected=lines.find(line=>g.tracks[line.key].cursor.visible);
      if(!selected)return;
      g.gestures.focus(g.tracks[selected.key].cursor.position.toArray());
      if(magnify||view.zoom>1){
        g.camera.updateMatrixWorld();
        // Keep other visible cursors inside the crop when the tracks are already far apart.
        let zoom=magnify?8:view.zoom;
        for(const {cursor} of Object.values(g.tracks)){
          if(!cursor.visible)continue;
          const p=cursor.position.clone().project(g.camera);
          zoom=Math.min(zoom,.8*view.zoom/Math.max(Math.abs(p.x),Math.abs(p.y)));
        }
        g.gestures.zoom(zoom/view.zoom);
      }
    }
    async function start() {
      if(closed||!active||g||pending)return;
      const generation=++token;pending=true;status("正在加载离线三维视图…");
      try{
        const [,coastlines]=await Promise.all([options.ensureRuntime(),window.OrbitEarth.loadCoastlines().catch(()=>null)]);
        if(closed||!active||generation!==token)return;
        const T=window.Globe3D.three,renderer=new T.WebGLRenderer({antialias:true});
        const scene=new T.Scene(),camera=new T.PerspectiveCamera(40,1,.01,100);camera.up.set(0,0,1);
        g={renderer,scene,camera,frame:0,dirty:true,tracks:{},pathKey:null};
        stage.replaceChildren(renderer.domElement);renderer.setPixelRatio(Math.min(devicePixelRatio,2));
        const earth=new T.Group();scene.add(earth);
        g.surface=window.OrbitEarth.createSurface(T,{anisotropy:renderer.capabilities.getMaxAnisotropy(),onError:()=>status("自然色底图不可用，保留地球、海岸线和经纬网。")});earth.add(g.surface.mesh);
        g.geography=window.OrbitEarth.create(T,earth,stage,coastlines);
        let radius=1.1;
        for(const [i,line] of lines.entries()){
          const color=line.key==="a"?0x47c9ff:line.key==="b"?0xffa757:0xc5a3ff;
          // Keep Earth's depth buffer and layer concentric markers at the true coordinates.
          const style={color,depthWrite:false};
          const path=new T.LineSegments(new T.BufferGeometry(),i===0?new T.LineBasicMaterial(style):
            new T.LineDashedMaterial({...style,dashSize:line.key==="b"?0.036:0.012,gapSize:0.024}));
          const samples=new T.Points(new T.BufferGeometry(),new T.PointsMaterial({...style,size:3-i*.75,sizeAttenuation:false}));
          const {dot,halo,ring,ringWidth}=window.OrbitPlots.comparisonMarker(i);
          const shape=ring?new T.RingGeometry(ring-ringWidth/2,ring+ringWidth/2,48):new T.CircleGeometry(dot,32);
          const cursor=new T.Mesh(shape,new T.MeshBasicMaterial(style));
          const border=new T.Mesh(new T.CircleGeometry(halo,32),new T.MeshBasicMaterial({...style,color:0xffffff}));
          border.name=`${line.key}-halo`;cursor.add(border);
          samples.renderOrder=1+i;path.renderOrder=5+i;border.renderOrder=10;cursor.renderOrder=11+i;
          if(ring){
            const center=new T.Mesh(new T.CircleGeometry(dot,32),new T.MeshBasicMaterial(style));
            center.name=`${line.key}-center`;center.renderOrder=cursor.renderOrder;
            cursor.add(center);
          }
          path.name=`${line.key}-trajectory`;samples.name=`${line.key}-samples`;cursor.name=`${line.key}-cursor`;
          scene.add(path,samples,cursor);g.tracks[line.key]={path,samples,cursor};
          for(const p of result.spatial_tracks?.[line.key]?.position_itrs_m||[])if(valid(p))radius=Math.max(radius,Math.hypot(...p)/RADIUS);
        }
        g.links=new T.LineSegments(new T.BufferGeometry(),new T.LineBasicMaterial({color:0xfff3ad,depthWrite:false}));
        g.links.name="comparison-links";g.links.renderOrder=9;scene.add(g.links);
        const current=g;
        current.gestures=window.Globe3D.navigation(renderer,camera,stage,view,{radius,invalidate(){current.dirty=true;}});
        refresh();
        if(initialFocus){focus();initialFocus=false;}
        const projected=new T.Vector3();
        function tick(){
          if(g!==current)return;
          const map=current.surface.mesh.material.map;
          if(current.dirty||current.map!==map){
            current.dirty=false;current.map=map;
            // One unit of marker geometry is one CSS pixel at the cursor's depth.
            camera.updateMatrixWorld();
            for(const {cursor} of Object.values(current.tracks)){
              const depth=-projected.copy(cursor.position).applyMatrix4(camera.matrixWorldInverse).z;
              cursor.scale.setScalar(2*depth/(Math.max(1,stage.clientHeight)*camera.projectionMatrix.elements[5]));
              cursor.quaternion.copy(camera.quaternion);
            }
            renderer.render(scene,camera);current.geography.updateLabels(camera);
          }
          current.frame=requestAnimationFrame(tick);
        }
        tick();status(coastlines?"地固 ITRS · WGS84 · 真实高度与等比例位置；亮色连线连接同 UTC 的轨道位置。":"海岸线不可用，保留自然色底图和经纬网；地固 ITRS，位置等比例。 ");
      }catch(error){if(generation===token&&!closed){release();status(`三维视图未能加载：${error.message}；可点击重试，其他比较图仍可使用。`);}}
      finally{if(generation===token)pending=false;}
    }
    return {
      focus,
      update(next,nextRange,hiddenKeys,rawWindow=null){index=next;range=nextRange;hidden=new Set(hiddenKeys);raw=rawWindow;refresh();},
      setActive(value){active=Boolean(value);if(!active){token++;pending=false;release();}else void start();},
      zoom(factor){
        if(g)g.gestures.zoom(factor);
        else if(factor)view.zoom=Math.max(.5,Math.min(8,view.zoom*factor));
        else Object.assign(view,{zoom:1,yaw:.8,pitch:.5,panX:0,panY:0});
      },
      snapshot:()=>({spaceYaw:view.yaw,spacePitch:view.pitch,spaceZoom:view.zoom,spacePanX:view.panX,spacePanY:view.panY}),
      dispose(){closed=true;active=false;token++;pending=false;release();},
    };
  }
  window.OrbitComparison3D={create,segments};
})();
