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

  window.OrbitEarth = {create, loadCoastlines, point, longitudeLabel};
})();
