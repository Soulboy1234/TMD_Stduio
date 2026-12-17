/* Bundled Three.js with fake GPU/image I/O. Synthetic, offline positions only. */
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const root=path.resolve(__dirname,"../..");
import("../../src/thermodensity/web/static/vendor/three.module.min.mjs").then(async T => {
assert.equal(T.REVISION, "155");
const {ViewElement}=require("./view-fixtures.cjs");
const renderers=[],frames=new Map();let frame=0,surfacesDisposed=0,geographiesDisposed=0,disconnected=0;
class Renderer {
  constructor({canvas}={}){this.domElement=canvas||new ViewElement();this.capabilities={getMaxAnisotropy:()=>1};this.resizes=0;renderers.push(this);}
  setPixelRatio(){}setClearColor(){}setSize(width,height){this.resizes++;Object.assign(this.domElement,{clientWidth:width,clientHeight:height});}
  render(scene,camera){this.renders=(this.renders||0)+1;this.scene=scene;this.camera=camera;scene.updateMatrixWorld();camera.updateMatrixWorld();}
  dispose(){this.disposed=true;}forceContextLoss(){this.lost=true;}
}
const context={window:{OrbitEarth:{
  loadCoastlines:async()=>[],
  createSurface:()=>({mesh:new T.Mesh(new T.SphereGeometry(1),new T.MeshBasicMaterial()),dispose(){surfacesDisposed++;}}),
  create:()=>({updateLabels(){},dispose(){geographiesDisposed++;}}),
}},ResizeObserver:class{observe(){}disconnect(){disconnected++;}},devicePixelRatio:1,
requestAnimationFrame:fn=>{frames.set(++frame,fn);return frame;},cancelAnimationFrame:id=>frames.delete(id)};
Object.assign(context.window,{requestAnimationFrame:context.requestAnimationFrame,cancelAnimationFrame:context.cancelAnimationFrame});
for(const file of ["view-gestures.js","globe3d.js","orbit-plots.js","orbit-comparison-3d.js"])vm.runInNewContext(fs.readFileSync(path.join(root,"src/thermodensity/web/static",file),"utf8"),context);
context.window.Globe3D=context.window.createGlobe3D({...T,WebGLRenderer:Renderer});
context.ViewGestures=context.window.ViewGestures;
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
function step(time=16){
  for(const [id,callback] of [...frames]){frames.delete(id);callback(time);}
}
// Compute both the picked point and the projected CSS pixels with the real Three.js
// matrices. A change in a yaw/zoom field alone cannot prove that dragging tracks.
function checkMotion(renderer,globe=null){
  const {camera,domElement:canvas,resizes}=renderer;
  const {clientWidth:w,clientHeight:h}=canvas,left=37,top=91;
  canvas.getBoundingClientRect=()=>({left,top,width:w,height:h});
  const x=w/2+122,y=h/2-43;
  const ray=new T.Raycaster();
  ray.setFromCamera({x:x*2/w-1,y:1-y*2/h},camera);
  const point=ray.ray.intersectSphere(new T.Sphere(new T.Vector3(),1),new T.Vector3());
  assert.ok(point);
  if(globe)globe.worldToLocal(point);
  function check(dx,dy,label){
    step();
    const p=point.clone();
    if(globe)globe.localToWorld(p);
    p.project(camera);
    const error=Math.hypot((1+p.x)*w/2-x-dx,(1-p.y)*h/2-y-dy);
    assert.ok(error<1e-6,`${label} moved off target by ${error} CSS px`);
  }
  const at=(dx,dy)=>({clientX:left+x+dx,clientY:top+y+dy});
  canvas.fire("click");
  for(let i=1;i<=3;i++){
    canvas.fire("wheel",{...at(0,0),deltaY:-Math.log(2)/.002});
    check(0,0,`off-center ${2**i}× zoom`);
    assert.equal(camera.zoom,2**i);
    assert.equal(canvas.badge["data-zoom"],(2**i)*100+"%");
  }
  canvas.fire("wheel",{...at(30,-10),deltaY:-250});
  check(0,0,"zoom limit");
  canvas.fire("pointerdown",{...at(0,0),button:2});
  canvas.fire("pointermove",at(-32,22));canvas.fire("pointerup",at(-32,22));
  check(-32,22,"pan at 8×");
  canvas.fire("pointerdown",{...at(-32,22),timeStamp:100});
  canvas.fire("pointermove",{...at(-8,41),timeStamp:116});
  check(-8,41,"surface rotation at 8×");
  canvas.fire("pointerup",{...at(-8,41),timeStamp:416});
  step(450);step(500);
  check(-8,41,"stationary release");
  canvas.fire("dblclick");
  check(0,0,"reset");
  const touch=(action,id,dx)=>canvas.fire(action,{pointerId:id,pointerType:"touch",...at(dx,0)});
  touch("pointerdown",1,-48);touch("pointerdown",2,48);
  touch("pointermove",2,144);
  check(48,0,"pinch with moving midpoint");
  assert.equal(camera.zoom,2);
  touch("pointerup",2,144);touch("pointerup",1,-48);
  canvas.fire("keydown",{key:"Home"});
  check(0,0,"keyboard reset");
  canvas.fire("keydown",{key:"+"});
  check((x-w/2)/2,(y-h/2)/2,"centered keyboard zoom");
  canvas.fire("keydown",{key:"0"});
  check(0,0,"keyboard reset");
  const count=renderer.renders;
  step();step();
  assert.equal(renderer.renders,count,"an idle view need not redraw the scene and labels");
  assert.equal(renderer.resizes,resizes,"no GPU canvas reallocation during pan, rotation, zoom or reset");
}
function checkInertia(canvas,globe) {
  function release(type,timeStamp) {
    globe.reset();
    canvas.fire("pointerdown",{clientX:437,clientY:311,timeStamp});
    canvas.fire("pointermove",{clientX:458,clientY:311,timeStamp:timeStamp+16});
    canvas.fire(type,{clientX:458,clientY:311,timeStamp:timeStamp+20});
    return globe.rotation.yaw;
  }
  let yaw=release("pointerup",1000);
  step(1040);
  assert.ok(globe.rotation.yaw>yaw,"a moving release carries controlled momentum");
  step(1800);yaw=globe.rotation.yaw;step(1900);
  assert.equal(globe.rotation.yaw,yaw,"inertia stops");
  yaw=release("pointercancel",2000);step(2100);
  assert.equal(globe.rotation.yaw,yaw,"a cancelled drag has no momentum");
  context.window.matchMedia=()=>({matches:true});
  yaw=release("pointerup",3000);step(3100);
  assert.equal(globe.rotation.yaw,yaw,"respect reduced motion");
  delete context.window.matchMedia;
  yaw=release("pointerup",4000);canvas.ownerDocument.fire("keydown",{key:"Escape"});step(4100);
  assert.equal(globe.rotation.yaw,yaw,"locking the globe stops inertia immediately");
  canvas.fire("click");
  for(let i=0;i<30;i++)canvas.fire("keydown",{key:"ArrowUp"});
  assert.ok(Math.abs(globe.rotation.pitch-78*Math.PI/180)<1e-8,"pole limit");
}
  const view=api.create(stage,result,{lines,ensureRuntime:async()=>{},onStatus:s=>statuses.push(s)});
  const all={start_index:0,stop_index:250,columns:c};
  view.update(0,"all",[],all);view.setActive(true);await flush();
  assert.equal(renderers.length,1);assert.equal(frames.size,1);
  let scene=renderers[0].scene;
  assert.equal(scene.getObjectByName("a-samples").geometry.attributes.position.count,250);
  const aMarker=scene.getObjectByName("a-cursor"),bMarker=scene.getObjectByName("b-cursor");
  assert.ok(aMarker.geometry.isBufferGeometry&&bMarker.geometry.type==="RingGeometry");
  assert.ok(bMarker.geometry.parameters.innerRadius>aMarker.geometry.parameters.radius,"the outer marker leaves the inner one visible");
  assert.equal(aMarker.geometry.parameters.radius,5);
  for(const [key,radius] of [["a",5],["b",4],["reference",3]]){
    const halo=scene.getObjectByName(`${key}-halo`);
    assert.equal(halo.parent,scene.getObjectByName(`${key}-cursor`));
    assert.equal(halo.geometry.parameters.radius,radius+1.5);
    assert.equal(halo.material.color.getHex(),0xffffff);
    assert.ok(halo.renderOrder<aMarker.renderOrder,"a white border cannot erase another satellite");
    assert.equal(halo.material.depthWrite,false);
  }
  for(const [key,radius] of [["b",4],["reference",3]]){
    const ring=scene.getObjectByName(`${key}-cursor`),dot=ring.getObjectByName(`${key}-center`);
    const {outerRadius,innerRadius}=ring.geometry.parameters;
    assert.equal(outerRadius-innerRadius,1.25);
    assert.equal(dot.geometry.type,"CircleGeometry");
    assert.equal(dot.geometry.parameters.radius,radius);
    assert.ok(dot.material.color.equals(ring.material.color));
    assert.equal(dot.parent,ring,"dot inherits visibility, scale and camera orientation");
    assert.equal(dot.position.length(),0,"dot and ring share the same ITRS position");
  }
  for(const name of ["a-trajectory","b-trajectory","a-samples","b-samples","a-cursor","b-cursor","b-center","reference-center"]){
    const {material}=scene.getObjectByName(name);
    assert.equal(material.depthWrite,false,"overlapping tracks must not mask one another");
    assert.equal(material.depthTest,true,"Earth still occludes the far side");
  }
  assert.ok(scene.getObjectByName("b-trajectory").material.isLineDashedMaterial);
  assert.equal(scene.getObjectByName("b-trajectory").geometry.attributes.lineDistance.count,498);
  assert.equal(scene.getObjectByName("comparison-links").geometry.attributes.position.count,4);
  const firstGeometry=scene.getObjectByName("a-trajectory").geometry;
  view.update(1,"all",[],all);assert.equal(scene.getObjectByName("a-trajectory").geometry,firstGeometry,"cursor motion reuses the all-track buffers");
  view.update(249,"all",[],all);
  view.focus();step();
  const projected=aMarker.position.clone().project(renderers[0].camera);
  assert.ok(Math.hypot(projected.x,projected.y)<1e-6,"focus brings the current position to the front");
  const markerScale=aMarker.scale.x;
  view.zoom(2);step();assert.ok(Math.abs(aMarker.scale.x*2-markerScale)<1e-10,"zoom does not inflate cursor symbols");
  view.focus(true);step();
  assert.equal(view.snapshot().spaceZoom,8);
  assert.ok(aMarker.position.distanceTo(bMarker.position)>0);
  assert.ok(aMarker.position.equals(scene.getObjectByName("reference-cursor").position),"identical positions must remain identical");
  view.zoom(0);step();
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
  checkMotion(renderers[0]);
  renderers[0].domElement.fire("keydown",{key:"ArrowUp"});
  assert.ok(view.snapshot().spacePitch>.5);
  renderers[0].domElement.fire("keydown",{key:"Home"});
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
  const densityCanvas=new ViewElement(),labels={parentElement:stage,replaceChildren(){}};
  densityCanvas.parentElement={...stage,querySelector:()=>labels};
  const density=context.window.Globe3D.create(densityCanvas);
  step();
  const densityRenderer=renderers.at(-1);
  checkMotion(densityRenderer,densityRenderer.scene.children[0]);
  checkInertia(densityCanvas,density);
  density.dispose();assert.equal(frames.size,0);
  console.log("11 check groups passed: physical ITRS scale; missing/sparse edges; all-buffer reuse; exact 100 samples/start/middle/end; marker/visibility; camera state; hide/resume/dispose resources; late load and runtime failure; orbit and density off-center zoom, pinch, pan, rotation and reset; inertia, cancellation and motion preferences");
}).catch(error=>{console.error(error);process.exitCode=1;});
