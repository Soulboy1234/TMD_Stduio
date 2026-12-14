/* Minimal DOM geometry/event fixture; no browser, network, or science inputs. */
"use strict";
class ViewElement {
  constructor() {
    this.style={};this.events=new Map();this.classes=new Set();this.capture=new Set();
    this.classList={add:(...names)=>names.forEach(n=>this.classes.add(n)),remove:(...names)=>names.forEach(n=>this.classes.delete(n))};
    this.clientWidth=this.offsetWidth=820;this.clientHeight=this.offsetHeight=450;
  }
  get ownerDocument(){
    if(!this.doc){this.doc=new ViewElement();this.doc.createElement=()=>new ViewElement();}
    return this.doc;
  }
  after(node){this.badge=node;}
  contains(node){return node===this;}
  remove(){this.removed=true;}
  addEventListener(type,fn,settings){const list=this.events.get(type)||[];list.push({fn,settings});this.events.set(type,list);}
  removeEventListener(type,fn){this.events.set(type,(this.events.get(type)||[]).filter(item=>item.fn!==fn));}
  fire(type,values={}) {
    const event={type,button:0,pointerId:1,pointerType:"mouse",clientX:410,clientY:225,deltaY:0,deltaMode:0,
      preventDefault(){this.defaultPrevented=true;},stopImmediatePropagation(){this.stopped=true;},...values};
    const list=[...(this.events.get(type)||[])].sort((a,b)=>Number(b.settings===true)-Number(a.settings===true));
    for(const {fn} of list){fn(event);if(event.stopped)break;}return event;
  }
  setPointerCapture(id){this.capture.add(id);}hasPointerCapture(id){return this.capture.has(id);}releasePointerCapture(id){this.capture.delete(id);}
  setAttribute(name,value){this[name]=String(value);}
  getBoundingClientRect(){return {left:0,top:0,width:this.clientWidth,height:this.clientHeight};}
  createSVGPoint(){return {x:0,y:0,matrixTransform(m){return {x:this.x*m.a+this.y*m.c+m.e,y:this.x*m.b+this.y*m.d+m.f};}};}
  getScreenCTM(){
    const [x,y,w]=String(this.viewBox||"0 0 820 450").split(" ").map(Number),factor=w/this.clientWidth;
    return {inverse:()=>({a:factor,b:0,c:0,d:factor,e:x,f:y})};
  }
}
module.exports={ViewElement};
