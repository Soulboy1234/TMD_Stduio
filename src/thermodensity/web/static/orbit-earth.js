/* Offline geography for the orbit view. ITRS: x at Greenwich, y at 90°E, z north. */
"use strict";
(() => {
  const DEG = Math.PI / 180;
  const POLAR_RATIO = 6356752.314245 / 6378137;
  const SURFACE_LIFT = 1.002;
  let coastlinePromise;

  function point(T, longitude, latitude, lift = SURFACE_LIFT) {
    const lon = longitude * DEG, lat = latitude * DEG;
    const n = 1 / Math.sqrt(1 - (1 - POLAR_RATIO ** 2) * Math.sin(lat) ** 2);
    return new T.Vector3(
      lift * n * Math.cos(lat) * Math.cos(lon),
      lift * n * Math.cos(lat) * Math.sin(lon),
      lift * n * POLAR_RATIO ** 2 * Math.sin(lat),
    );
  }

  function loadCoastlines() {
    if (!coastlinePromise) {
      coastlinePromise = fetch("/static/orbit-coastlines.geojson")
        .then(response => {
          if (!response.ok) throw new Error("海岸线资源加载失败");
          return response.json();
        })
        .then(asset => {
          if (asset.geometry?.type !== "MultiLineString") throw new Error("海岸线格式无效");
          return asset.geometry.coordinates;
        })
        .catch(error => { coastlinePromise = null; throw error; });
    }
    return coastlinePromise;
  }

  function longitudeLabel(lon) {
    return lon === 0 || Math.abs(lon) === 180 ? `${Math.abs(lon)}°` : `${Math.abs(lon)}°${lon > 0 ? "E" : "W"}`;
  }

  function createSurface(T, options = {}) {
    // Explicit geodetic UVs avoid the default y-up sphere UVs mirroring or
    // rotating an ITRS texture. The JPEG has north at the top and 180°W at left.
    const columns = 128, rows = 64, positions = [], normals = [], uvs = [], indices = [];
    for (let row = 0; row <= rows; row++) {
      const latitude = -90 + row / rows * 180;
      for (let column = 0; column <= columns; column++) {
        const longitude = -180 + column / columns * 360;
        const p = point(T, longitude, latitude, 1);
        positions.push(p.x, p.y, p.z);
        normals.push(Math.cos(latitude * DEG) * Math.cos(longitude * DEG),
          Math.cos(latitude * DEG) * Math.sin(longitude * DEG), Math.sin(latitude * DEG));
        uvs.push(column / columns, row / rows);
      }
    }
    for (let row = 0; row < rows; row++) {
      for (let column = 0; column < columns; column++) {
        const a = row * (columns + 1) + column, b = a + 1;
        const c = a + columns + 1, d = c + 1;
        if (row > 0) indices.push(a, b, c);
        if (row < rows - 1) indices.push(b, d, c);
      }
    }
    const geometry = new T.BufferGeometry();
    geometry.setAttribute("position", new T.Float32BufferAttribute(positions, 3));
    geometry.setAttribute("normal", new T.Float32BufferAttribute(normals, 3));
    geometry.setAttribute("uv", new T.Float32BufferAttribute(uvs, 2));
    geometry.setIndex(indices);
    const material = new T.MeshBasicMaterial({color: 0x173b61});
    const mesh = new T.Mesh(geometry, material);
    mesh.name = "earth-natural-color";
    let disposed = false;
    const texture = new T.TextureLoader().load("/static/earth-natural-color-2048.jpg", loaded => {
      if (disposed) { loaded.dispose(); return; }
      loaded.colorSpace = T.SRGBColorSpace;
      loaded.wrapS = T.RepeatWrapping;
      loaded.wrapT = T.ClampToEdgeWrapping;
      loaded.anisotropy = Math.max(1, Math.min(4, options.anisotropy || 1));
      material.map = loaded;
      material.color.set(0xffffff);
      material.needsUpdate = true;
    }, undefined, error => {
      if (!disposed && options.onError) options.onError(error);
    });
    // The scene owns geometry/material disposal; the image/map needs explicit release.
    return {mesh, dispose() { disposed = true; texture.dispose(); }};
  }

  function create(T, earth, stage, coastlines) {
    const group = new T.Group();
    group.name = "orbit-geography";
    earth.add(group);
    const overlay = document.createElement("div");
    overlay.className = "orbit-earth-labels";
    overlay.setAttribute("aria-hidden", "true");
    stage.appendChild(overlay);
    const marks = [];

    function line(points, color, opacity) {
      const material = new T.LineBasicMaterial({color, transparent: true, opacity, depthWrite: false});
      group.add(new T.Line(new T.BufferGeometry().setFromPoints(points), material));
    }

    // Each source part is separate. Densify for an ellipsoid surface rather than
    // drawing a long chord through the globe, including across the antimeridian.
    if (coastlines) {
      const vertices = [];
      for (const part of coastlines) {
        for (let i = 1; i < part.length; i++) {
          const [lon, lat] = part[i - 1], [nextLon, nextLat] = part[i];
          const deltaLon = ((nextLon - lon + 540) % 360) - 180;
          const steps = Math.max(1, Math.ceil(Math.max(Math.abs(deltaLon), Math.abs(nextLat - lat))));
          for (let step = 0; step < steps; step++) {
            for (const fraction of [step / steps, (step + 1) / steps]) {
              vertices.push(point(T, lon + fraction * deltaLon, lat + fraction * (nextLat - lat)));
            }
          }
        }
      }
      const coast = new T.LineSegments(new T.BufferGeometry().setFromPoints(vertices),
        new T.LineBasicMaterial({color: 0xc8e4d9, transparent: true, opacity: .95, depthWrite: false}));
      coast.name = "coastlines";
      group.add(coast);
    }

    function mark(text, longitude, latitude, parallel = false) {
      const element = document.createElement("span");
      element.className = "orbit-earth-label";
      element.textContent = text;
      element.style.visibility = "hidden";
      overlay.appendChild(element);
      marks.push({element, longitude, latitude, parallel});
    }
    for (let lon = -180; lon < 180; lon += 30) {
      const points = [];
      for (let lat = -90; lat <= 90; lat++) points.push(point(T, lon, lat));
      line(points, lon === 0 ? 0xa8d2ed : 0x5886a6, lon === 0 ? .8 : .4);
      mark(longitudeLabel(lon), lon, 0);
    }
    for (let lat = -60; lat <= 60; lat += 30) {
      const points = [];
      for (let lon = -180; lon <= 180; lon++) points.push(point(T, lon, lat));
      line(points, lat === 0 ? 0xa8d2ed : 0x5886a6, lat === 0 ? .8 : .4);
      mark(lat === 0 ? "赤道 0°" : `${Math.abs(lat)}°${lat > 0 ? "N" : "S"}`, 0, lat, true);
    }

    function updateLabels(camera) {
      const width = stage.clientWidth, height = stage.clientHeight;
      if (!width || !height) return;
      earth.updateWorldMatrix(true, false);
      camera.updateMatrixWorld();
      const localCamera = earth.worldToLocal(camera.position.clone());
      const centerLongitude = Math.atan2(localCamera.y, localCamera.x) / DEG;
      const occupied = [];
      for (const mark of marks) {
        const lon = mark.parallel ? centerLongitude - 42 : mark.longitude;
        const surface = point(T, lon, mark.latitude, 1);
        const normal = new T.Vector3(Math.cos(mark.latitude * DEG) * Math.cos(lon * DEG),
          Math.cos(mark.latitude * DEG) * Math.sin(lon * DEG), Math.sin(mark.latitude * DEG));
        const visibility = normal.dot(localCamera.clone().sub(surface).normalize());
        const projected = earth.localToWorld(surface.clone()).project(camera);
        const x = (projected.x + 1) * width / 2;
        const y = (1 - projected.y) * height / 2 + (mark.parallel && mark.latitude === 0 ? 19 : -8);
        const halfWidth = mark.element.offsetWidth / 2 + 3;
        const halfHeight = mark.element.offsetHeight / 2 + 2;
        const box = {left: x - halfWidth, right: x + halfWidth, top: y - halfHeight, bottom: y + halfHeight};
        const overlaps = occupied.some(other => box.left < other.right && box.right > other.left && box.top < other.bottom && box.bottom > other.top);
        const visible = visibility > .08 && projected.z > -1 && projected.z < 1 &&
          box.left >= 0 && box.right <= width && box.top >= 0 && box.bottom <= height && !overlaps;
        mark.element.style.visibility = visible ? "visible" : "hidden";
        if (visible) {
          occupied.push(box);
          mark.element.style.opacity = Math.min(1, visibility * 3).toFixed(3);
          mark.element.style.transform = `translate(-50%, -50%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
        }
      }
    }
    return {updateLabels, dispose() { overlay.remove(); }};
  }

  window.OrbitEarth = {create, createSurface, loadCoastlines, point, longitudeLabel};
})();
