/* Interactive globe: drag to rotate, view-space lighting stays put while it spins.
   Expects three.js r155 (global THREE) to be loaded first. */

"use strict";

(function (global) {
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

  const SENSITIVITY = 0.0055; // radians per pixel
  const PITCH_LIMIT = (78 * Math.PI) / 180;
  const MIN_SPIN = 1e-4;
  const DECAY = 0.93;

  function clampPitch(value) {
    return Math.max(-PITCH_LIMIT, Math.min(PITCH_LIMIT, value));
  }

  function homeRotation(longitudeDeg) {
    return {
      yaw: -Math.PI / 2 - (longitudeDeg * Math.PI) / 180,
      pitch: 0.12,
    };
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

    const home = homeRotation(
      Number.isFinite(settings.initialLongitude) ? settings.initialLongitude : 0,
    );
    let yaw = home.yaw;
    let pitch = home.pitch;
    let velocityYaw = 0;
    let velocityPitch = 0;
    let dragging = false;
    let pointerId = null;
    let lastX = 0;
    let lastY = 0;
    let lastDx = 0;
    let lastDy = 0;
    let needsRender = true;
    let frameHandle = 0;
    let lastFrame = 0;
    let disposed = false;
    let texture = null;

    function fitCamera() {
      const width = Math.max(1, stage.clientWidth);
      const height = Math.max(1, stage.clientHeight);
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      const halfVertical = (camera.fov * Math.PI) / 360;
      const halfHorizontal = Math.atan(Math.tan(halfVertical) * camera.aspect);
      const limiting = Math.min(halfVertical, halfHorizontal);
      const distance = (1 / Math.sin(limiting)) * 1.06;
      camera.position.set(0, 0, distance);
      camera.lookAt(0, 0, 0);
      camera.updateProjectionMatrix();
      needsRender = true;
    }

    function render() {
      globe.rotation.set(pitch, yaw, 0, "XYZ");
      renderer.render(scene, camera);
    }

    function tick(now) {
      if (disposed) return;
      frameHandle = global.requestAnimationFrame(tick);
      const delta = lastFrame ? Math.min(40, now - lastFrame) : 16.7;
      lastFrame = now;
      if (!dragging && (Math.abs(velocityYaw) > MIN_SPIN || Math.abs(velocityPitch) > MIN_SPIN)) {
        const step = delta / 16.7;
        yaw += velocityYaw * step;
        pitch = clampPitch(pitch + velocityPitch * step);
        const decay = Math.pow(DECAY, step);
        velocityYaw *= decay;
        velocityPitch *= decay;
        needsRender = true;
      }
      if (needsRender) {
        needsRender = false;
        render();
      }
    }

    function onPointerDown(event) {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      dragging = true;
      pointerId = event.pointerId;
      lastX = event.clientX;
      lastY = event.clientY;
      lastDx = 0;
      lastDy = 0;
      velocityYaw = 0;
      velocityPitch = 0;
      stage.classList.add("dragging");
      try {
        canvas.setPointerCapture(pointerId);
      } catch (_) {
        /* capture is a nicety; dragging still works without it */
      }
      event.preventDefault();
    }

    function onPointerMove(event) {
      if (!dragging || event.pointerId !== pointerId) return;
      const dx = event.clientX - lastX;
      const dy = event.clientY - lastY;
      lastX = event.clientX;
      lastY = event.clientY;
      lastDx = dx;
      lastDy = dy;
      yaw += dx * SENSITIVITY;
      pitch = clampPitch(pitch + dy * SENSITIVITY);
      needsRender = true;
      event.preventDefault();
    }

    function onPointerUp(event) {
      if (!dragging) return;
      if (event.pointerId !== undefined && pointerId !== null && event.pointerId !== pointerId) {
        return;
      }
      dragging = false;
      stage.classList.remove("dragging");
      velocityYaw = lastDx * SENSITIVITY * 0.85;
      velocityPitch = lastDy * SENSITIVITY * 0.85;
      lastDx = 0;
      lastDy = 0;
      try {
        if (pointerId !== null && canvas.hasPointerCapture(pointerId)) {
          canvas.releasePointerCapture(pointerId);
        }
      } catch (_) {
        /* the pointer may already be gone */
      }
      pointerId = null;
      needsRender = true;
    }

    function onKeyDown(event) {
      const step = 0.09;
      if (event.key === "ArrowLeft") yaw -= step;
      else if (event.key === "ArrowRight") yaw += step;
      else if (event.key === "ArrowUp") pitch = clampPitch(pitch + step);
      else if (event.key === "ArrowDown") pitch = clampPitch(pitch - step);
      else if (event.key === "Home") reset();
      else return;
      velocityYaw = 0;
      velocityPitch = 0;
      needsRender = true;
      event.preventDefault();
    }

    function reset() {
      yaw = home.yaw;
      pitch = home.pitch;
      velocityYaw = 0;
      velocityPitch = 0;
      needsRender = true;
    }

    function setTexture(url, onReady, onError) {
      new THREE.TextureLoader().load(
        url,
        (loaded) => {
          if (disposed) {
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
          if (onError) onError(error);
        },
      );
    }

    function dispose() {
      disposed = true;
      global.cancelAnimationFrame(frameHandle);
      if (typeof ResizeObserver !== "undefined") observer.disconnect();
      else global.removeEventListener("resize", fitCamera);
      canvas.removeEventListener("pointerdown", onPointerDown);
      canvas.removeEventListener("pointermove", onPointerMove);
      canvas.removeEventListener("pointerup", onPointerUp);
      canvas.removeEventListener("pointercancel", onPointerUp);
      canvas.removeEventListener("lostpointercapture", onPointerUp);
      canvas.removeEventListener("keydown", onKeyDown);
      if (texture) texture.dispose();
      geometry.dispose();
      material.dispose();
      renderer.dispose();
    }

    canvas.addEventListener("pointerdown", onPointerDown, { passive: false });
    canvas.addEventListener("pointermove", onPointerMove, { passive: false });
    canvas.addEventListener("pointerup", onPointerUp);
    canvas.addEventListener("pointercancel", onPointerUp);
    canvas.addEventListener("lostpointercapture", onPointerUp);
    canvas.addEventListener("keydown", onKeyDown);

    const observer =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => fitCamera())
        : null;
    if (observer) observer.observe(stage);
    else global.addEventListener("resize", fitCamera);

    fitCamera();
    frameHandle = global.requestAnimationFrame(tick);

    return {
      setTexture,
      reset,
      dispose,
      get rotation() {
        return { yaw, pitch };
      },
    };
  }

  global.Globe3D = { create };
})(window);
