/* Shared viewport gestures. Input positions and deltas are always in client CSS pixels. */
"use strict";
((global) => {
  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  const bindings = new WeakMap();

  function bind(element, options) {
    bindings.get(element)?.dispose();
    const doc = element.ownerDocument;
    const badge = doc.createElement("button");
    badge.type = "button";
    badge.className = "view-lock";
    element.after(badge);
    const previousTouch = element.style.touchAction;
    let deactivate = null, pendingPick = null, percentage = "";
    function cancelPick() {
      if (pendingPick !== null) global.clearTimeout(pendingPick);
      pendingPick = null;
    }
    function pick(event) {
      if (!options.onPick) return;
      cancelPick();
      // A double click sends a first click before the reset. Don't sample that point.
      if (!event.detail) options.onPick(event);
      else if (event.detail === 1) {
        const rect = element.getBoundingClientRect();
        const u = (event.clientX-rect.left)/rect.width;
        const v = (event.clientY-rect.top)/rect.height;
        pendingPick = global.setTimeout(() => {
          pendingPick = null;
          // The page may have scrolled or resized during the double-click interval.
          const current = element.getBoundingClientRect();
          if (current.width && current.height) options.onPick({
            clientX:current.left + u*current.width, clientY:current.top + v*current.height,
          });
        }, 260);
      }
    }
    function outside(event) {
      if (!element.contains(event.target) && !badge.contains(event.target)) lock();
    }
    function lock() { if (deactivate) setLocked(true); }
    function keydown(event) {
      if (event.key === "Escape") { lock(); return; }
      if (event.target !== badge || event.ctrlKey || event.metaKey || event.altKey) return;
      cancelPick();
      if (event.key === "0") options.onReset?.();
      else if (["+", "=", "-"].includes(event.key)) {
        const factor = event.key === "-" ? 1/1.5 : 1.5;
        if (options.onTransform) options.onTransform(factor, null, 0, 0);
        else options.onZoom?.(factor);
      } else return;
      event.preventDefault();
    }
    function setZoom(zoom) {
      const value = Math.round(zoom*100) + "%";
      if (value === percentage) return;
      percentage = value;
      badge.setAttribute("data-zoom", value);
      badge.setAttribute("aria-label", badge.title + "，当前缩放 " + value);
    }
    function setLocked(locked) {
      if (locked) {
        cancelPick();
        doc.removeEventListener("pointerdown", outside, true);
        doc.removeEventListener("keydown", keydown);
        global.removeEventListener?.("blur", lock);
        if (deactivate) {
          deactivate();
          options.onLock?.();
        }
        deactivate = null;
        element.classList.add("view-locked");
      } else {
        element.classList.remove("view-locked");
        deactivate = activate(element, options, pick, cancelPick);
        doc.addEventListener("pointerdown", outside, true);
        doc.addEventListener("keydown", keydown);
        global.addEventListener?.("blur", lock);
      }
      element.style.touchAction = locked ? "auto" : "none";
      badge.textContent = locked ? "🔒" : "🔓";
      badge.title = locked ? "点击解锁拖动和缩放" : "点击或按 Esc 锁定 · 滚轮或双指缩放 · 双击复位";
      badge.setAttribute("aria-label", badge.title + (percentage ? "，当前缩放 " + percentage : ""));
    }
    function unlock(event) {
      if (deactivate) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      setLocked(false);
      if (options.pickOnUnlock) pick(event);
    }
    function toggle() { setLocked(Boolean(deactivate)); }
    badge.addEventListener("click", toggle);
    element.addEventListener("click", unlock, true);
    setLocked(true);
    const controller = {lock, setZoom, dispose() {
      if (bindings.get(element) !== controller) return;
      lock();
      element.classList.remove("view-locked");
      element.style.touchAction = previousTouch;
      element.removeEventListener("click", unlock, true);
      badge.removeEventListener("click", toggle);
      badge.remove();
      options.onDispose?.();
      bindings.delete(element);
    }};
    bindings.set(element, controller);
    return controller;
  }

  function activate(element, options, pick, cancelPick) {
    const pointers = new Map(), listeners = [];
    let moved = false, suppressClick = false;
    element.classList.add("interactive-view");
    function listen(type, fn, settings) {
      element.addEventListener(type, fn, settings);
      listeners.push([type, fn, settings]);
    }
    function finish(event) {
      if (!pointers.delete(event.pointerId)) return;
      const cancelled = event.type !== "pointerup";
      suppressClick = moved || cancelled;
      if (!pointers.size) {
        element.classList.remove("view-dragging");
        options.onEnd?.({cancelled, event});
      }
      try {
        if (element.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId);
      } catch (_) { /* The browser may already have released capture. */ }
    }
    function transform(factor, center, dx=0, dy=0) {
      if (options.onTransform) options.onTransform(factor, center, dx, dy);
      else {
        if (dx || dy) options.onPan?.(dx, dy);
        options.onZoom?.(factor, center);
      }
    }
    listen("pointerdown", event => {
      if (pointers.size >= 2 || (event.pointerType === "mouse" && ![0,1,2].includes(event.button))) return;
      cancelPick();
      suppressClick = false;
      moved = pointers.size > 0;
      pointers.set(event.pointerId, {x:event.clientX, y:event.clientY,
        pan:!(options.onRotate || options.onRotateAt) || event.button !== 0 || event.shiftKey});
      options.onStart?.(event);
      try { element.setPointerCapture(event.pointerId); } catch (_) { /* Detached pointer. */ }
      event.preventDefault();
    }, {passive:false});
    listen("pointermove", event => {
      const old = pointers.get(event.pointerId);
      if (!old) return;
      const dx = event.clientX - old.x, dy = event.clientY - old.y;
      // Don't pan a few pixels and then also pick. Keep the whole first drag delta.
      if (!moved && options.onPick && Math.hypot(dx, dy) <= 3) return;
      if (!dx && !dy) return;
      moved = true;
      element.classList.add("view-dragging");
      if (pointers.size === 2) {
        const [first, second] = pointers.values();
        const other = old === first ? second : first;
        const before = Math.hypot(old.x - other.x, old.y - other.y);
        const after = Math.hypot(event.clientX - other.x, event.clientY - other.y);
        const center = {x:(event.clientX + other.x)/2, y:(event.clientY + other.y)/2};
        // Apply midpoint motion and scale together, before any viewport bounds.
        transform(before > 2 && after > 2 ? after/before : 1, center, dx/2, dy/2);
      } else if (old.pan || event.shiftKey) options.onPan?.(dx, dy);
      else if (options.onRotateAt) options.onRotateAt(dx, dy, {x:event.clientX,y:event.clientY}, event);
      else options.onRotate(dx, dy);
      old.x = event.clientX; old.y = event.clientY;
      event.preventDefault();
    }, {passive:false});
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) listen(type, finish);
    listen("wheel", event => {
      event.preventDefault();
      if (pointers.size > 1) return;
      cancelPick();
      options.onStart?.(event);
      const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? element.clientHeight : 1;
      // Chromium converts trackpad pinch scale to a logarithmic ctrl+wheel delta.
      const sensitivity = event.ctrlKey && !event.deltaMode ? .01 : .002;
      transform(Math.exp(clamp(-event.deltaY * unit * sensitivity, -1, 1)), {x:event.clientX, y:event.clientY});
    }, {passive:false});
    // Safari trackpads emit GestureEvents. Touchscreens may also emit PointerEvents.
    let gesture = null;
    listen("gesturestart", event => {
      event.preventDefault();
      cancelPick();
      gesture = pointers.size > 1 ? null : {scale:1, x:event.clientX, y:event.clientY};
      if (gesture) options.onStart?.(event);
    }, {passive:false});
    listen("gesturechange", event => {
      event.preventDefault();
      if (pointers.size > 1) gesture = null;
      if (!gesture || !(event.scale > 0)) return;
      const {clientX:x, clientY:y, scale} = event;
      transform(scale/gesture.scale, {x,y}, x-gesture.x || 0, y-gesture.y || 0);
      gesture = {x,y,scale};
    }, {passive:false});
    listen("gestureend", event => {event.preventDefault(); gesture=null;}, {passive:false});
    listen("contextmenu", event => event.preventDefault());
    listen("dragstart", event => event.preventDefault());
    listen("click", event => {
      if (suppressClick) {
        event.preventDefault();
        event.stopImmediatePropagation();
      } else pick(event);
    }, true);
    listen("dblclick", event => {event.preventDefault(); cancelPick(); options.onReset?.();});
    return () => {
      for (const [type, fn, settings] of listeners) element.removeEventListener(type, fn, settings);
      for (const pointerId of pointers.keys()) finish({pointerId, type:"pointercancel"});
      element.classList.remove("interactive-view", "view-dragging");
    };
  }

  function svg(svg, initial={}, onChange=()=>{}) {
    const {width=820, height=450, onPick, pickOnUnlock} = initial;
    let zoom = clamp(Number(initial.zoom) || 1, 1, 64);
    let x = Number.isFinite(initial.x) ? initial.x : (width-width/zoom)/2;
    let y = Number.isFinite(initial.y) ? initial.y : (height-height/zoom)/2;
    function draw() {
      x = clamp(x, 0, width-width/zoom); y = clamp(y, 0, height-height/zoom);
      svg.setAttribute("viewBox", `${x} ${y} ${width/zoom} ${height/zoom}`);
      gestures.setZoom(zoom);
      onChange({zoom,x,y});
    }
    function local(anchor, inverse=svg.getScreenCTM()?.inverse()) {
      if (inverse && Number.isFinite(anchor?.x) && Number.isFinite(anchor?.y)) {
        const point = svg.createSVGPoint(); point.x = anchor.x; point.y = anchor.y;
        return point.matrixTransform(inverse);
      }
      return {x:x+width/(2*zoom), y:y+height/(2*zoom)};
    }
    function transform(factor, anchor, dx=0, dy=0) {
      const inverse = svg.getScreenCTM()?.inverse();
      if (!inverse) return;
      const old = zoom;
      zoom = clamp(old*factor, 1, 64);
      if (zoom !== old) {
        const at = anchor ? local(anchor, inverse) : {x:x+width/(2*old), y:y+height/(2*old)};
        x += (at.x-x)*(1-old/zoom);
        y += (at.y-y)*(1-old/zoom);
      }
      if (dx || dy) {
        x -= inverse.a*dx + inverse.c*dy;
        y -= inverse.b*dx + inverse.d*dy;
      }
      draw();
    }
    function fit(points, magnify=true) {
      if(!points.length)return;
      const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
      const left=Math.min(...xs),right=Math.max(...xs),top=Math.min(...ys),bottom=Math.max(...ys);
      zoom=clamp(.65*Math.min(width/(right-left),height/(bottom-top)),1,magnify?64:zoom);
      x=(left+right-width/zoom)/2;
      y=(top+bottom-height/zoom)/2;
      draw();
    }
    function reset() {zoom=1; x=0; y=0; draw();}
    const gestures = bind(svg, {
      onTransform:transform, onPan:(dx,dy)=>transform(1,null,dx,dy), onReset:reset, onPick, pickOnUnlock,
    });
    draw();
    return {zoom:transform, reset, fit, local, dispose:gestures.dispose, snapshot:()=>({zoom,x,y})};
  }

  function image(image, {onChange, onPick}={}) {
    bindings.get(image)?.dispose();
    let zoom = 1, x = 0, y = 0, width = 0, height = 0;
    const oldTransform = image.style.transform;
    function draw() {
      x = clamp(x, -width*(zoom-1), 0); y = clamp(y, -height*(zoom-1), 0);
      image.style.transform = `translate(${x}px, ${y}px) scale(${zoom})`;
      gestures.setZoom(zoom);
      onChange?.();
    }
    function reset() {zoom=1; x=0; y=0; draw();}
    function resize(w, h) {
      if (!w || !h) return gestures.lock();
      if (w === width && h === height) return;
      // Keep the same relative crop through a sidebar toggle or window resize.
      if (width && height) {x *= w/width; y *= h/height;}
      width = w; height = h;
      draw();
    }
    function transform(factor, anchor, dx=0, dy=0) {
      const rect = image.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      width = rect.width/zoom; height = rect.height/zoom;
      const ax = Number.isFinite(anchor?.x) ? anchor.x-rect.left : width/2-x;
      const ay = Number.isFinite(anchor?.y) ? anchor.y-rect.top : height/2-y;
      const old = zoom;
      zoom = clamp(old*factor, 1, 16);
      // The point under the previous midpoint (ax-dx, ay-dy) follows the new one.
      x += ax - (ax-dx)*zoom/old;
      y += ay - (ay-dy)*zoom/old;
      draw();
    }
    const gestures = bind(image, {
      onTransform:transform, onPan:(dx,dy)=>{x+=dx; y+=dy; draw();}, onReset:reset, onPick,
      onDispose() {
        observer.disconnect();
        image.removeEventListener("load", load);
        image.style.transform = oldTransform;
      },
    });
    function load() {gestures.lock(); reset();}
    image.addEventListener("load", load);
    const observer = new ResizeObserver(entries => {
      const box = entries[0].contentRect;
      resize(box.width, box.height);
    });
    observer.observe(image);
    draw();
    return {reset, lock:gestures.lock, zoom:transform, dispose:gestures.dispose};
  }

  // Only the projection changes. The globe and orbit positions remain in scientific coordinates.
  function cameraPan(camera, stage, x, y) {
    const width = Math.max(1, stage.clientWidth), height = Math.max(1, stage.clientHeight);
    camera.setViewOffset(width, height, -x*width, -y*height, width, height);
  }
  global.ViewGestures = {bind, svg, image, cameraPan, clamp};
})(window);
