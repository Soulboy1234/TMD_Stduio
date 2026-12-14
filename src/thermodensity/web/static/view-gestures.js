/* Shared, local-only viewport gestures. Scientific coordinates stay unchanged. */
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
    let deactivate = null;
    function outside(event) {
      if (!element.contains(event.target) && !badge.contains(event.target)) setLocked(true);
    }
    function setLocked(locked) {
      if (locked) {
        doc.removeEventListener("pointerdown", outside, true);
        deactivate?.();
        deactivate = null;
        element.classList.add("view-locked");
      } else {
        element.classList.remove("view-locked");
        deactivate = activate(element, options);
        doc.addEventListener("pointerdown", outside, true);
      }
      element.style.touchAction = locked ? "auto" : "none";
      badge.textContent = locked ? "🔒" : "🔓";
      badge.title = locked ? "已锁定，点击解锁拖拽和缩放" : "已解锁，点击锁定并恢复页面滚动";
      badge.setAttribute("aria-label", badge.title);
    }
    function unlock(event) {
      if (deactivate) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      setLocked(false);
    }
    function toggle() { setLocked(Boolean(deactivate)); }
    badge.addEventListener("click", toggle);
    element.addEventListener("click", unlock, true);
    setLocked(true);
    const controller = {dispose() {
      if (bindings.get(element) !== controller) return;
      setLocked(true);
      element.classList.remove("view-locked");
      element.style.touchAction = previousTouch;
      element.removeEventListener("click", unlock, true);
      badge.removeEventListener("click", toggle);
      badge.remove();
      bindings.delete(element);
    }};
    bindings.set(element, controller);
    return controller;
  }

  function activate(element, options) {
    const pointers = new Map(), listeners = [];
    let moved = false, suppressUntil = 0;
    element.classList.add("interactive-view");
    function listen(type, fn, settings) {
      element.addEventListener(type, fn, settings);
      listeners.push([type, fn, settings]);
    }
    function finish(event) {
      if (!pointers.has(event.pointerId)) return;
      pointers.delete(event.pointerId);
      if (moved) suppressUntil = Date.now() + 500;
      if (!pointers.size) {
        element.classList.remove("view-dragging");
        options.onEnd?.({cancelled:event.type !== "pointerup"});
      }
      try {
        if (element.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId);
      } catch (_) { /* The browser may already have released capture. */ }
    }
    listen("pointerdown", event => {
      if (event.pointerType === "mouse" && ![0, 1, 2].includes(event.button)) return;
      if (!pointers.size) moved = false;
      else moved = true;
      pointers.set(event.pointerId, {x:event.clientX, y:event.clientY, startX:event.clientX,
        startY:event.clientY, pan:!options.onRotate || event.button !== 0 || event.shiftKey});
      options.onStart?.();
      element.classList.add("view-dragging");
      try { element.setPointerCapture(event.pointerId); } catch (_) { /* Detached pointer. */ }
      event.preventDefault();
    }, {passive:false});
    listen("pointermove", event => {
      const old = pointers.get(event.pointerId);
      if (!old) return;
      const dx = event.clientX - old.x, dy = event.clientY - old.y;
      if (Math.hypot(event.clientX - old.startX, event.clientY - old.startY) > 4) moved = true;
      const other = [...pointers.entries()].find(([id]) => id !== event.pointerId)?.[1];
      if (other) {
        const before = Math.hypot(old.x - other.x, old.y - other.y);
        const after = Math.hypot(event.clientX - other.x, event.clientY - other.y);
        const center = {x:(event.clientX + other.x)/2, y:(event.clientY + other.y)/2};
        // Translate the midpoint before zooming around its new location.
        options.onPan?.(dx/2, dy/2);
        if (before > 2 && after > 2) options.onZoom?.(after/before, center);
        moved = true;
      } else if (old.pan || event.shiftKey) options.onPan?.(dx, dy);
      else options.onRotate?.(dx, dy);
      old.x = event.clientX; old.y = event.clientY;
      event.preventDefault();
    }, {passive:false});
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) listen(type, finish);
    listen("wheel", event => {
      event.preventDefault();
      options.onStart?.();
      const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? element.clientHeight : 1;
      const factor = Math.exp(clamp(-event.deltaY * unit * .002, -1, 1));
      options.onZoom?.(factor, {x:event.clientX, y:event.clientY});
    }, {passive:false});
    // Safari's trackpad pinch uses GestureEvents; Chromium emits ctrl+wheel.
    let lastGesture = 1;
    listen("gesturestart", event => {event.preventDefault(); lastGesture = 1; options.onStart?.();}, {passive:false});
    listen("gesturechange", event => {
      event.preventDefault();
      if (event.scale > 0) options.onZoom?.(event.scale/lastGesture, {x:event.clientX, y:event.clientY});
      lastGesture = event.scale || 1;
    }, {passive:false});
    listen("gestureend", event => event.preventDefault(), {passive:false});
    listen("contextmenu", event => event.preventDefault());
    listen("dragstart", event => event.preventDefault());
    listen("click", event => {
      if (Date.now() < suppressUntil) {event.preventDefault(); event.stopImmediatePropagation();}
    }, true);
    listen("dblclick", event => {event.preventDefault(); options.onReset?.();});
    return () => {
      for (const [type, fn, settings] of listeners) element.removeEventListener(type, fn, settings);
      for (const pointerId of pointers.keys()) finish({pointerId, type:"pointercancel"});
      element.classList.remove("interactive-view", "view-dragging");
    };
  }

  function svg(svg, initial={}, onChange=()=>{}) {
    let zoom = clamp(Number(initial.zoom) || 1, 1, 64);
    let x = Number.isFinite(initial.x) ? initial.x : (820-820/zoom)/2;
    let y = Number.isFinite(initial.y) ? initial.y : (450-450/zoom)/2;
    function draw() {
      x = clamp(x, 0, 820-820/zoom); y = clamp(y, 0, 450-450/zoom);
      svg.setAttribute("viewBox", `${x} ${y} ${820/zoom} ${450/zoom}`);
      onChange({zoom,x,y});
    }
    function local(anchor) {
      if (anchor && Number.isFinite(anchor.x) && Number.isFinite(anchor.y)) {
        const point = svg.createSVGPoint(); point.x = anchor.x; point.y = anchor.y;
        const matrix = svg.getScreenCTM();
        if (matrix) return point.matrixTransform(matrix.inverse());
      }
      return {x:x+410/zoom, y:y+225/zoom};
    }
    function scale(factor, anchor) {
      const at = local(anchor), old = zoom;
      zoom = clamp(zoom*factor, 1, 64);
      x = at.x-(at.x-x)*old/zoom; y = at.y-(at.y-y)*old/zoom;
      draw();
    }
    function pan(dx, dy) {
      const matrix = svg.getScreenCTM();
      if (!matrix) return;
      const inverse = matrix.inverse();
      x -= inverse.a*dx+inverse.c*dy; y -= inverse.b*dx+inverse.d*dy;
      draw();
    }
    function reset() {zoom=1; x=0; y=0; draw();}
    const gestures = bind(svg, {onZoom:scale, onPan:pan, onReset:reset});
    draw();
    return {zoom:scale, reset, dispose:gestures.dispose, snapshot:()=>({zoom,x,y})};
  }

  function image(image) {
    let zoom = 1, x = 0, y = 0;
    const oldTransform = image.style.transform;
    function draw() {
      const width = image.offsetWidth, height = image.offsetHeight;
      x = clamp(x, -width*(zoom-1), 0); y = clamp(y, -height*(zoom-1), 0);
      image.style.transform = `translate(${x}px, ${y}px) scale(${zoom})`;
    }
    function reset() {zoom=1; x=0; y=0; draw();}
    function scale(factor, anchor) {
      const rect = image.getBoundingClientRect();
      const ax = anchor?.x ?? rect.left+rect.width/2, ay = anchor?.y ?? rect.top+rect.height/2;
      const old = zoom; zoom = clamp(zoom*factor, 1, 16);
      x -= (ax-rect.left)*(zoom/old-1); y -= (ay-rect.top)*(zoom/old-1);
      draw();
    }
    const gestures = bind(image, {onZoom:scale, onPan:(dx,dy)=>{x+=dx; y+=dy; draw();}, onReset:reset});
    image.addEventListener("load", reset);
    const observer = new ResizeObserver(draw); observer.observe(image);
    draw();
    return {reset, zoom:scale, dispose() {gestures.dispose(); observer.disconnect(); image.removeEventListener("load", reset); image.style.transform=oldTransform;}};
  }

  // Pan by a fraction of the viewport; projection and geographic labels use
  // the same camera, without translating any Earth or orbit coordinates.
  function cameraPan(camera, stage, x, y) {
    const width = Math.max(1, stage.clientWidth), height = Math.max(1, stage.clientHeight);
    camera.setViewOffset(width, height, -x*width, -y*height, width, height);
  }
  global.ViewGestures = {bind, svg, image, cameraPan, clamp};
})(window);
