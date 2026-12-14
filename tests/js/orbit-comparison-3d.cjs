/* Bundled Three.js with fake GPU/image I/O. Synthetic, offline positions only. */
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const root=path.resolve(__dirname,"../.."),T=require(path.join(root,"src/thermodensity/web/static/vendor/three.min.js"));
const {ViewElement}=require("./view-fixtures.cjs");
const renderers=[],frames=new Map();let frame=0,surfacesDisposed=0,geographiesDisposed=0,disconnected=0;
class Renderer {
  constructor(){this.domElement=new ViewElement();this.capabilities={getMaxAnisotropy:()=>1};renderers.push(this);}
  setPixelRatio(){}setSize(){}render(scene,camera){this.scene=scene;this.camera=camera;}
  dispose(){this.disposed=true;}forceContextLoss(){this.lost=true;}
}
const context={window:{THREE:{...T,WebGLRenderer:Renderer},OrbitEarth:{
  loadCoastlines:async()=>[],
  createSurface:()=>({mesh:new T.Mesh(new T.SphereGeometry(1),new T.MeshBasicMaterial()),dispose(){surfacesDisposed++;}}),
  create:()=>({updateLabels(){},dispose(){geographiesDisposed++;}}),
}},ResizeObserver:class{observe(){}disconnect(){disconnected++;}},devicePixelRatio:1,
requestAnimationFrame:fn=>{frames.set(++frame,fn);return frame;},cancelAnimationFrame:id=>frames.delete(id)};
for(const file of ["view-gestures.js","orbit-plots.js","orbit-comparison-3d.js"])vm.runInNewContext(fs.readFileSync(path.join(root,"src/thermodensity/web/static",file),"utf8"),context);
const api=context.window.OrbitComparison3D,R=6378137;
const vertices=[[R,0,0],[R+1000,0,0],null,[R+2000,0,0],[R+3000,0,0]];
assert.equal(api.segments(vertices,[0,1,2,3,100],10).vertices.length,6,"missing/sparse samples never get spurious chords");
assert.equal(api.segments([[R,0,0]]).points[0],1,"ITRS metres use the same physical Earth radius");
const c={elapsed_s:Array.from({length:250},(_,i)=>i)};
for(const key of ["a","b","reference"])c[`${key}_position_itrs_m`]=c.elapsed_s.map(i=>[R*1.1*Math.cos(i/100),R*1.1*Math.sin(i/100),key==="b"?1000:0]);
const result={columns:c,track_max_gap_s:{a:10,b:10,reference:10},spatial_tracks:Object.fromEntries(["a","b","reference"].map(key=>[key,{position_itrs_m:c[`${key}_position_itrs_m`]}]))};
const rawWindow=index=>{
  const stop=Math.min(250,Math.max(100,index+1)),start=Math.max(0,stop-100);
  return {start_index:start,stop_index:stop,columns:Object.fromEntries(Object.entries(c).map(([key,values])=>[key,values.slice(start,stop)]))};
};
const stage={clientWidth:800,clientHeight:440,replaceChildren(...nodes){this.nodes=nodes;}};
const lines=["a","b","reference"].map(key=>({key})),statuses=[];
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
  const view=api.create(stage,result,{lines,ensureRuntime:async()=>{},onStatus:s=>statuses.push(s)});
  view.update(0,"all",[]);view.setActive(true);await flush();
  assert.equal(renderers.length,1);assert.equal(frames.size,1);
  let scene=renderers[0].scene;
  assert.equal(scene.getObjectByName("a-samples").geometry.attributes.position.count,250);
  const firstGeometry=scene.getObjectByName("a-trajectory").geometry;
  view.update(1,"all",[]);assert.equal(scene.getObjectByName("a-trajectory").geometry,firstGeometry,"cursor motion reuses the all-track buffers");
  view.update(0,"recent",[],rawWindow(0));assert.equal(scene.getObjectByName("a-samples").geometry.attributes.position.count,100);
  view.update(150,"recent",[],rawWindow(150));let attribute=scene.getObjectByName("a-samples").geometry.attributes.position;
  assert.equal(attribute.count,100);assert.ok(Math.abs(attribute.getX(0)-c.a_position_itrs_m[51][0]/R)<1e-6);
  view.update(249,"recent",["b"],rawWindow(249));attribute=scene.getObjectByName("a-samples").geometry.attributes.position;
  assert.ok(Math.abs(attribute.getX(0)-c.a_position_itrs_m[150][0]/R)<1e-6);
  assert.equal(scene.getObjectByName("b-trajectory").visible,false);assert.equal(scene.getObjectByName("b-cursor").visible,false);
  assert.ok(scene.getObjectByName("a-cursor").position.distanceTo(new T.Vector3(...c.a_position_itrs_m[249].map(v=>v/R)))<1e-12);
  // A sparse scalar cursor must still render all 99 edges of 100 raw neighbours.
  c.elapsed_s=[0,249];for(const key of ["a","b","reference"])c[`${key}_position_itrs_m`]=[c[`${key}_position_itrs_m`][0],c[`${key}_position_itrs_m`][249]];
  const dense={start_index:150,stop_index:250,columns:{elapsed_s:Array.from({length:100},(_,i)=>150+i)}};
  for(const key of ["a","b","reference"])dense.columns[`${key}_position_itrs_m`]=result.spatial_tracks[key].position_itrs_m.slice(150,250);
  view.update(1,"recent",[],dense);
  assert.equal(scene.getObjectByName("a-trajectory").geometry.attributes.position.count,198,"99 continuous edges despite the sparse scalar cursor");
  view.zoom(1.5);assert.equal(view.snapshot().spaceZoom,1.5);
  const canvas=renderers[0].domElement,positionBefore=scene.getObjectByName("a-cursor").position.clone();
  canvas.fire("click");canvas.fire("wheel",{deltaY:-100});assert.ok(view.snapshot().spaceZoom>1.5);
  canvas.fire("pointerdown",{button:2,clientX:100,clientY:100});
  canvas.fire("pointermove",{clientX:120,clientY:110});canvas.fire("pointerup");
  assert.ok(view.snapshot().spacePanX>0&&view.snapshot().spacePanY>0);
  assert.ok(scene.getObjectByName("a-cursor").position.equals(positionBefore),"camera pan never translates scientific positions");
  const pose=view.snapshot();

  view.setActive(false);assert.equal(frames.size,0);assert.ok(renderers[0].disposed&&renderers[0].lost);
  const finalZoom=view.snapshot().spaceZoom;canvas.fire("wheel",{deltaY:100});assert.equal(view.snapshot().spaceZoom,finalZoom,"disposed canvas has no live gesture handlers");
  assert.equal(surfacesDisposed,1);assert.equal(geographiesDisposed,1);assert.equal(disconnected,1);
  view.setActive(true);await flush();assert.equal(renderers.length,2);assert.equal(view.snapshot().spacePanX,pose.spacePanX);assert.equal(view.snapshot().spaceZoom,pose.spaceZoom);view.dispose();view.dispose();assert.equal(frames.size,0);
  let resolveRuntime;
  const late=api.create(stage,result,{lines,ensureRuntime:()=>new Promise(resolve=>resolveRuntime=resolve)});
  late.setActive(true);late.dispose();resolveRuntime();await flush();assert.equal(renderers.length,2,"late runtime resolution never resurrects a disposed scene");
  const failing=api.create(stage,result,{lines,ensureRuntime:async()=>{throw new Error("offline runtime fixture");},onStatus:s=>statuses.push(s)});
  failing.setActive(true);await flush();assert.ok(statuses.at(-1).includes("重试"));failing.dispose();
  console.log("8 check groups passed: physical ITRS scale; missing/sparse edges; all-buffer reuse; exact 100 samples/start/middle/end; marker/visibility; camera state; hide/resume/dispose resources; late load and runtime failure");
})().catch(error=>{console.error(error);process.exitCode=1;});
