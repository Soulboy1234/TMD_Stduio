/* Interactive globe: drag to rotate, view-space lighting stays put while it spins.
   A graticule is drawn on the surface and its labels are projected into the DOM,
   so longitude marks carry the local mean solar time of the current grid moment.
   The console supplies its shared, offline Three.js module. */

"use strict";

window.createGlobe3D = function (THREE) {
  const global = window;
  const VERTEX = [
    "varying vec3 vGeo;",
    "varying vec3 vView;",
    "void main() {",
    "  vGeo = normalize(position);",
    "  vView = normalize(normalMatrix * normal);",
    "  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);",
    "}",
  ].join("\n");

  /* The texture is sampled from the sphere's own normal, not its UVs: the
     geography therefore stays fixed to the surface no matter how the mesh is
     rotated, and there is no mirrored-UV surprise. Lighting is evaluated in
     view space, so the highlight stays where the eye expects it while the
     globe turns. */
  const FRAGMENT = [
    "uniform sampler2D uMap;",
    "varying vec3 vGeo;",
    "varying vec3 vView;",
    "const float PI = 3.141592653589793;",
    "void main() {",
    "  vec3 g = normalize(vGeo);",
    "  float lat = asin(clamp(g.y, -1.0, 1.0));",
    "  float lon = atan(-g.z, g.x);",
    "  vec2 uv = vec2(lon / (2.0 * PI) + 0.5, lat / PI + 0.5);",
    "  vec3 base = texture2D(uMap, uv).rgb;",
    "  vec3 n = normalize(vView);",
    "  vec3 light = normalize(vec3(-0.38, 0.42, 0.82));",
    "  float lambert = max(dot(n, light), 0.0);",
    "  float shade = 0.70 + 0.30 * lambert;",
    "  float rim = pow(1.0 - clamp(n.z, 0.0, 1.0), 2.8);",
    "  vec3 color = base * shade + vec3(0.36, 0.58, 0.92) * rim * 0.30;",
    // A sub-LSB dither keeps the smooth terminator from banding in 8-bit output.
    "  float noise = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453);",
    "  color += (noise - 0.5) / 255.0;",
    "  gl_FragColor = vec4(color, 1.0);",
    "}",
  ].join("\n");

  const PITCH_LIMIT = (78 * Math.PI) / 180;

  const DEG = Math.PI / 180;
  /* The graticule sits just above the surface so the sphere still occludes the
     far side through the depth buffer, without z-fighting on the near side. */
  const GRATICULE_RADIUS = 1.002;
  /* A label fades in as its anchor turns towards the viewer. The start is the
     sphere's own horizon for the current camera distance, so a label is only
     drawn where the surface is actually visible, and the crowded limb does not
     pile up invisible labels. */
  const LABEL_FADE_WIDTH = 0.18;
  /* Meridians are labelled on the equator; parallels sit on the left flank so
     the two label groups never share a row. */
  const PARALLEL_LABEL_SHIFT_DEG = -40;
  const PARALLEL_LABEL_LIFT_PX = 9;

  function spherePoint(longitudeDeg, latitudeDeg, radius) {
    const lon = longitudeDeg * DEG;
    const lat = latitudeDeg * DEG;
    return new THREE.Vector3(
      Math.cos(lat) * Math.cos(lon) * radius,
      Math.sin(lat) * radius,
      -Math.cos(lat) * Math.sin(lon) * radius,
    );
  }

  function meridianPoints(longitudeDeg, radius) {
    const points = [];
    for (let lat = -90; lat <= 90; lat += 2) {
      points.push(spherePoint(longitudeDeg, lat, radius));
    }
    return points;
  }

  function parallelPoints(latitudeDeg, radius) {
    const points = [];
    for (let lon = -180; lon <= 180; lon += 2) {
      points.push(spherePoint(lon, latitudeDeg, radius));
    }
    return points;
  }

  function homeRotation(longitudeDeg) {
    return {
      yaw: -Math.PI / 2 - (longitudeDeg * Math.PI) / 180,
      pitch: 0.12,
    };
  }

  // Camera-space intersection of a pointer ray with the visible unit sphere.
  // f is the focal length in CSS pixels and d is the fixed eye distance.
  function surfacePoint(x, y, f, d) {
    x /= f;
    y /= f;
    const r2 = x*x + y*y;
    const discriminant = 1 - (d*d - 1)*r2;
    if (discriminant < 0) return null;
    const depth = (d - Math.sqrt(discriminant)) / (1 + r2);
    return {x:x*depth, y:y*depth, z:d-depth};
  }

  function surfaceDrag(x, y, dx, dy, f, d, pitch) {
    const a = surfacePoint(x-dx, y+dy, f, d);
    const b = surfacePoint(x, y, f, d);
    const c = Math.cos(pitch), s = Math.sin(pitch);
    const scale = (d - 1) / f;
    // Undo pitch. A horizontal turn preserves the height of the grabbed
    // parallel, so solve for the new pitch at b, then match the longitudes.
    if (a && b) {
      const height = a.y*c + a.z*s, z = a.z*c - a.y*s;
      const ratio = height / Math.hypot(b.y, b.z);
      if (Math.abs(ratio) <= 1 && Math.abs(z) > .02) {
        const angle = Math.asin(ratio);
        const next = (z > 0 ? angle : Math.PI-angle) - Math.atan2(b.y, b.z);
        const nextZ = b.z*Math.cos(next) - b.y*Math.sin(next);
        const turn = Math.atan2(b.x, nextZ) - Math.atan2(a.x, z);
        const yaw = Math.atan2(Math.sin(turn), Math.cos(turn));
        const tilt = Math.atan2(Math.sin(next-pitch), Math.cos(next-pitch));
        // A near-pole drag can imply a discontinuous flip around the axis.
        if (Math.hypot(yaw, tilt) < .05 + 6*scale*Math.hypot(dx, dy)) return [yaw, tilt];
      }
    }
    // Beyond the limb or at a pole, keep the angular speed of a center drag.
    return [dx*scale/c, dy*scale];
  }

  // Orbit views move a Z-up camera. Density views turn the sphere itself.
  // Both use the same screen projection and normalized center displacement.
  function navigation(renderer, camera, stage, view, {radius=1, minDistance=0, densityHome, invalidate}) {
    const canvas = renderer.domElement;
    const {clamp} = global.ViewGestures;
    const home = densityHome || {yaw:.8, pitch:.5};
    const direction = densityHome ? 1 : -1;
    const limit = densityHome ? PITCH_LIMIT : 1.4;
    const halfFov = camera.fov*Math.PI/360;
    let width, height, distance, focal;
    let spin = false, velocityX = 0, velocityY = 0, lastTime = 0;
    function orient() {
      if (!width) return;
      if (!densityHome) {
        const horizontal = distance*Math.cos(view.pitch);
        camera.position.set(horizontal*Math.cos(view.yaw), horizontal*Math.sin(view.yaw), distance*Math.sin(view.pitch));
        camera.lookAt(0, 0, 0);
      }
      invalidate();
    }
    function project() {
      if (!width) return;
      camera.zoom = view.zoom;
      focal = height*view.zoom/(2*Math.tan(halfFov));
      // Keep some of the projected globe/track visible, including on diagonal
      // pans. A fixed offset limit would break edge anchoring at high zoom.
      const extent = Math.max(0, focal*radius/Math.sqrt(distance*distance - radius*radius) - 16);
      const x = Math.max(0, Math.abs(view.panX)-.5)*width;
      const y = Math.max(0, Math.abs(view.panY)-.5)*height;
      const overflow = Math.hypot(x, y);
      if (overflow > extent) {
        const excess = 1 - extent/overflow;
        view.panX -= Math.sign(view.panX)*x*excess/width;
        view.panY -= Math.sign(view.panY)*y*excess/height;
      }
      global.ViewGestures.cameraPan(camera, stage, view.panX, view.panY);
      invalidate();
    }
    function resize() {
      const w = stage.clientWidth, h = stage.clientHeight;
      if (!w || !h) return gestures.lock();
      if (w === width && h === height) return;
      width = w; height = h;
      renderer.setSize(w, h, false);
      const halfAngle = Math.min(halfFov, Math.atan(Math.tan(halfFov)*w/h));
      distance = Math.max(minDistance, (densityHome ? 1.06 : 1.12)*radius/Math.sin(halfAngle));
      camera.far = Math.max(100, distance*8);
      if (densityHome) camera.position.set(0, 0, distance);
      project();
      orient();
    }
    function stop() {
      spin = false;
      velocityX = velocityY = 0;
    }
    function transform(factor, anchor, dx=0, dy=0) {
      stop();
      const rect = canvas.getBoundingClientRect();
      if (!rect.width || !rect.height || !width) return;
      const x = Number.isFinite(anchor?.x) ? (anchor.x-rect.left)/rect.width - .5 : 0;
      const y = Number.isFinite(anchor?.y) ? (anchor.y-rect.top)/rect.height - .5 : 0;
      const zoom = clamp(view.zoom*factor, .5, 8);
      const ratio = zoom/view.zoom;
      view.panX = x + (view.panX + dx/rect.width - x)*ratio;
      view.panY = y + (view.panY + dy/rect.height - y)*ratio;
      if (view.zoom !== zoom) gestures.setZoom(zoom);
      view.zoom = zoom;
      project();
    }
    function reset() {
      stop();
      Object.assign(view, home, {zoom:1, panX:0, panY:0});
      gestures.setZoom(1);
      project();
      orient();
    }
    function focus(position) {
      if (!position || densityHome) return;
      const [x, y, z] = position;
      stop();
      view.yaw = Math.atan2(y, x);
      view.pitch = clamp(Math.atan2(z, Math.hypot(x, y)), -limit, limit);
      view.panX = view.panY = 0;
      project();
      orient();
    }
    function rotate(yaw, pitch) {
      view.yaw += direction*yaw;
      view.pitch = clamp(view.pitch + pitch, -limit, limit);
      orient();
    }
    const gestures = global.ViewGestures.bind(canvas, {
      onLock: stop,
      onStart(event) { stop(); lastTime = event.timeStamp; },
      onPan(dx, dy) { transform(1, null, dx, dy); },
      onTransform: transform,
      onRotateAt(dx, dy, anchor, event) {
        const rect = canvas.getBoundingClientRect();
        if (!rect.width || !rect.height || !width) return;
        const x = ((anchor.x-rect.left)/rect.width - .5 - view.panX)*width;
        const y = (.5 + view.panY - (anchor.y-rect.top)/rect.height)*height;
        const [yaw, pitch] = surfaceDrag(x, y, dx*width/rect.width, dy*height/rect.height, focal, distance, view.pitch);
        rotate(yaw, pitch);
        if (!densityHome) return;
        const ms = Math.max(1, event.timeStamp-lastTime);
        const blend = 1 - Math.exp(-ms/24);
        velocityX += blend*(yaw/ms-velocityX);
        velocityY += blend*(pitch/ms-velocityY);
        lastTime = event.timeStamp;
      },
      onEnd({cancelled, event}) {
        if (!densityHome || cancelled || event.timeStamp-lastTime > 75 ||
            global.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return stop();
        // Bound momentum by projected speed, independently of the event rate.
        const speed = Math.hypot(velocityX, velocityY)*focal/(distance-1);
        if (!(speed > .015)) return stop();
        const gain = Math.min(.75, .8/speed);
        velocityX *= gain;
        velocityY *= gain;
        spin = true;
        lastTime = event.timeStamp;
      },
      onReset: reset,
    });
    function advance(now) {
      if (!spin) return;
      const decay = Math.exp(-Math.max(0, now-lastTime)/140);
      lastTime = now;
      rotate(velocityX*140*(1-decay), velocityY*140*(1-decay));
      velocityX *= decay;
      velocityY *= decay;
      if (Math.hypot(velocityX, velocityY)*focal/(distance-1) < .015) stop();
    }
    function keydown(event) {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const step = .09/view.zoom;
      if (event.key === "ArrowLeft") rotate(-step, 0);
      else if (event.key === "ArrowRight") rotate(step, 0);
      else if (event.key === "ArrowUp") rotate(0, step);
      else if (event.key === "ArrowDown") rotate(0, -step);
      else if (event.key === "Home" || event.key === "0") reset();
      else if (event.key === "+" || event.key === "=") transform(1.5);
      else if (event.key === "-") transform(1/1.5);
      else return;
      stop();
      event.preventDefault();
    }
    canvas.tabIndex = 0;
    if (!densityHome) canvas.setAttribute("aria-label","三维轨迹，拖动或方向键旋转，右键或 Shift 拖动平移，滚轮、双指或加减键缩放，双击或 Home 复位");
    canvas.addEventListener("keydown", keydown);
    gestures.setZoom(view.zoom);
    resize();
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(resize) : null;
    if (observer) observer.observe(stage);
    else global.addEventListener("resize", resize);
    return {advance, reset, focus, lock:gestures.lock, zoom:factor=>factor ? transform(factor) : reset(), dispose() {
      if (observer) observer.disconnect();
      else global.removeEventListener("resize", resize);
      canvas.removeEventListener("keydown", keydown);
      gestures.dispose();
    }};
  }

  function create(canvas, options) {
    const settings = options || {};
    const stage = canvas.parentElement;
    const renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
      powerPreference: "high-performance",
    });
    renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, 2));
    renderer.setClearColor(0x000000, 0);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 100);
    const geometry = new THREE.SphereGeometry(1, 96, 64);
    const material = new THREE.ShaderMaterial({
      uniforms: { uMap: { value: null } },
      vertexShader: VERTEX,
      fragmentShader: FRAGMENT,
    });
    const globe = new THREE.Mesh(geometry, material);
    scene.add(globe);

    const graticule = new THREE.Group();
    scene.add(graticule);
    const labels = stage.querySelector(".globe-labels") || document.createElement("div");
    if (!labels.parentElement) {
      labels.className = "globe-labels";
      stage.appendChild(labels);
    }
    let marks = [];
    let annotationKey = "";

    const home = homeRotation(
      Number.isFinite(settings.initialLongitude) ? settings.initialLongitude : 0,
    );
    const view = {...home, zoom:1, panX:0, panY:0};
    let needsRender = true;
    let frameHandle = 0;
    let disposed = false;
    let texture = null;
    let textureRevision = 0;

    const controls = navigation(renderer, camera, stage, view, {
      densityHome:home, invalidate() { needsRender = true; },
    });

    const worldNormal = new THREE.Vector3();
    const screenPoint = new THREE.Vector3();
    const viewDir = new THREE.Vector3();
    const localCameraDir = new THREE.Vector3();
    const inverseMatrix = new THREE.Matrix4();

    function clearGraticule() {
      for (const child of [...graticule.children]) {
        child.geometry.dispose();
        child.material.dispose();
        graticule.remove(child);
      }
    }

    function addCurve(points, opacity) {
      const curveGeometry = new THREE.BufferGeometry().setFromPoints(points);
      const curveMaterial = new THREE.LineBasicMaterial({
        color: 0xffffff,
        transparent: true,
        opacity,
        depthWrite: false,
      });
      graticule.add(new THREE.Line(curveGeometry, curveMaterial));
    }

    function meridianLabel(item, longitude) {
      const element = document.createElement("span");
      element.className = "globe-label globe-label--meridian";
      const name = document.createElement("b");
      name.textContent = item.label || `${longitude}°`;
      const time = document.createElement("span");
      const offset = Number(item.day_offset) || 0;
      time.textContent = item.time
        ? offset === 0
          ? item.time
          : `${item.time} ${offset > 0 ? "+1d" : "−1d"}`
        : "";
      element.append(name, time);
      return element;
    }

    /* Meridian labels carry the local mean solar time of the grid instant; the
       day offset is spelled out whenever the local date differs from the UTC
       date, so a label can never imply the wrong day. */
    function setAnnotations(annotations) {
      const data = annotations || {};
      const meridians = Array.isArray(data.meridians) ? data.meridians : [];
      const parallels = Array.isArray(data.parallels) ? data.parallels : [];
      const key = JSON.stringify([
        meridians.map((item) => [item.longitude, item.label, item.time, item.day_offset]),
        parallels,
      ]);
      if (key === annotationKey) return;
      annotationKey = key;

      clearGraticule();
      labels.replaceChildren();
      marks = [];
      for (const item of meridians) {
        const longitude = Number(item.longitude);
        if (!Number.isFinite(longitude)) continue;
        addCurve(meridianPoints(longitude, GRATICULE_RADIUS), longitude === 0 ? 0.7 : 0.32);
        labels.appendChild(meridianLabel(item, longitude));
        marks.push({ element: labels.lastElementChild, longitude, latitude: 0, offset: false });
      }
      for (const value of parallels) {
        const latitude = Number(value);
        if (!Number.isFinite(latitude)) continue;
        addCurve(parallelPoints(latitude, GRATICULE_RADIUS), latitude === 0 ? 0.7 : 0.32);
        // The equator is already marked by the brightest line and by the first
        // row of meridian labels, so it gets no pill of its own.
        if (latitude === 0) continue;
        const element = document.createElement("span");
        element.className = "globe-label globe-label--parallel";
        element.textContent = `${Math.abs(latitude)}°${latitude > 0 ? "N" : "S"}`;
        labels.appendChild(element);
        marks.push({ element, latitude, offset: true });
      }
      // Nothing may paint before the first projection places each label.
      for (const mark of marks) mark.element.style.visibility = "hidden";
      needsRender = true;
    }

    function updateLabels() {
      if (!marks.length) return;
      const width = stage.clientWidth;
      const height = stage.clientHeight;
      if (width < 2 || height < 2) return;
      globe.updateMatrixWorld();
      inverseMatrix.copy(globe.matrixWorld).invert();
      viewDir.copy(camera.position).normalize();
      localCameraDir.copy(viewDir).applyMatrix4(inverseMatrix);
      const centerLongitude = Math.atan2(-localCameraDir.z, localCameraDir.x) / DEG;
      /* A surface point is visible only in front of the sphere's horizon, which
         sits at 1/d for a unit sphere seen from distance d. */
      const horizon = 1 / camera.position.length();
      const start = horizon + 0.01;
      const full = start + LABEL_FADE_WIDTH;
      for (const mark of marks) {
        const longitude = mark.offset
          ? centerLongitude + PARALLEL_LABEL_SHIFT_DEG
          : mark.longitude;
        worldNormal
          .copy(spherePoint(longitude, mark.latitude, 1))
          .applyMatrix4(globe.matrixWorld);
        const cosine = worldNormal.dot(viewDir);
        if (cosine <= start) {
          mark.element.style.visibility = "hidden";
          continue;
        }
        screenPoint.copy(worldNormal).project(camera);
        const x = (screenPoint.x * 0.5 + 0.5) * width;
        const y = (-screenPoint.y * 0.5 + 0.5) * height - (mark.offset ? PARALLEL_LABEL_LIFT_PX : 0);
        const strength = Math.min(1, (cosine - start) / (full - start));
        mark.element.style.visibility = "visible";
        mark.element.style.opacity = (0.2 + 0.8 * strength).toFixed(3);
        mark.element.style.transform =
          `translate(-50%, -50%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
      }
    }

    function render() {
      globe.rotation.set(view.pitch, view.yaw, 0, "XYZ");
      renderer.render(scene, camera);
      updateLabels();
    }

    function tick(now) {
      if (disposed) return;
      frameHandle = global.requestAnimationFrame(tick);
      controls.advance(now);
      if (needsRender) {
        needsRender = false;
        render();
      }
    }

    function setTexture(url, onReady, onError) {
      controls.lock();
      const revision = ++textureRevision;
      new THREE.TextureLoader().load(
        url,
        (loaded) => {
          if (disposed || revision !== textureRevision) {
            loaded.dispose();
            return;
          }
          // No colour-space conversion: the shader writes the PNG's sRGB values
          // straight through, so the globe matches the flat map pixel for pixel.
          loaded.colorSpace = THREE.NoColorSpace;
          loaded.wrapS = THREE.RepeatWrapping;
          loaded.wrapT = THREE.ClampToEdgeWrapping;
          loaded.minFilter = THREE.LinearFilter;
          loaded.magFilter = THREE.LinearFilter;
          loaded.generateMipmaps = false;
          loaded.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
          if (texture) texture.dispose();
          texture = loaded;
          material.uniforms.uMap.value = loaded;
          needsRender = true;
          if (onReady) onReady();
        },
        undefined,
        (error) => {
          if (!disposed && revision === textureRevision && onError) onError(error);
        },
      );
    }

    function capture() { render(); }

    function dispose() {
      disposed = true;
      global.cancelAnimationFrame(frameHandle);
      controls.dispose();
      canvas.removeEventListener("thermodensity-capture", capture);
      clearGraticule();
      labels.replaceChildren();
      marks = [];
      if (texture) texture.dispose();
      geometry.dispose();
      material.dispose();
      renderer.dispose();
    }

    canvas.addEventListener("thermodensity-capture", capture);
    frameHandle = global.requestAnimationFrame(tick);

    return {
      setTexture,
      setAnnotations,
      reset: controls.reset,
      dispose,
      get rotation() {
        return { yaw:view.yaw, pitch:view.pitch };
      },
    };
  }

  return { create, navigation, three: THREE };
};
