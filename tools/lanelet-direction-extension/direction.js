(() => {
  'use strict';
  if (window.__laneletDirectionViewer) return;
  window.__laneletDirectionViewer = true;

  // Observe WebGL matrices without changing the editor's render state.
  const views = new Map();
  for (const type of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
    if (!type) continue;
    const prototype = type.prototype;
    const locations = new WeakMap();
    const programs = new WeakMap();
    const getLocation = prototype.getUniformLocation;
    const uniform = prototype.uniformMatrix4fv;
    prototype.getUniformLocation = function (program, name) {
      const location = getLocation.call(this, program, name);
      if (location && ['projectionMatrix', 'viewMatrix', 'modelViewMatrix', 'modelMatrix'].includes(name)) {
        locations.set(location, {program, name});
      }
      return location;
    };
    prototype.uniformMatrix4fv = function (location, transpose, values, offset = 0, length) {
      const result = uniform.apply(this, arguments);
      const entry = locations.get(location);
      if (entry) {
        let state = programs.get(entry.program);
        if (!state) { state = {}; programs.set(entry.program, state); }
        state[entry.name] = Array.from(values).slice(offset, offset + 16);
        if (state.projectionMatrix && (state.viewMatrix || state.modelViewMatrix)) {
          views.set(this.canvas, state);
        }
      }
      return result;
    };
  }

  function multiply(matrix, point) {
    return [0, 1, 2, 3].map(row => matrix[row] * point[0] +
      matrix[row + 4] * point[1] + matrix[row + 8] * point[2] + matrix[row + 12] * point[3]);
  }

  function projected(point, view, width, height) {
    const eye = multiply(view.viewMatrix || view.modelViewMatrix, [point.x, point.y, point.z, 1]);
    const clip = multiply(view.projectionMatrix, eye);
    if (clip[3] <= 0 || Math.abs(clip[2] / clip[3]) > 1) return null;
    return [(clip[0] / clip[3] + 1) * width / 2, (1 - clip[1] / clip[3]) * height / 2];
  }

  // Follow React's current tree rather than retaining a previous map after edits.
  function findMaps() {
    cameras = [];
    const app = document.getElementById('app');
    if (!app) return [];
    const roots = [];
    if (app._reactRootContainer?._internalRoot?.current) roots.push(app._reactRootContainer._internalRoot.current);
    for (const element of [app, ...app.querySelectorAll('canvas')]) {
      for (const key of Object.keys(element)) {
        if (/^__react(Fiber|Container|InternalInstance)/.test(key)) roots.push(element[key]);
      }
    }
    const seen = new Set();
    const objects = [];
    const maps = [];
    const queue = [...roots];
    // Fiber links are separate from application data, which may contain millions of points.
    for (let index = 0; index < queue.length && index < 20000; index++) {
      const fiber = queue[index];
      if (!fiber || seen.has(fiber)) continue;
      seen.add(fiber);
      if (fiber.child) queue.push(fiber.child);
      if (fiber.sibling) queue.push(fiber.sibling);
      if (fiber.return) queue.push(fiber.return);
      if (fiber.stateNode?.current?.child) queue.push(fiber.stateNode.current);
      objects.push([fiber.memoizedProps, 0], [fiber.memoizedState, 0], [fiber.stateNode, 0]);
      for (let dependency = fiber.dependencies?.firstContext; dependency; dependency = dependency.next) {
        objects.push([dependency.memoizedValue, 0]);
      }
    }
    seen.clear();
    for (let index = 0; index < objects.length && index < 30000; index++) {
      const [object, depth] = objects[index];
      if (!object || typeof object !== 'object' || seen.has(object) || object instanceof Node ||
          ArrayBuffer.isView(object) || object instanceof ArrayBuffer) continue;
      seen.add(object);
      if (object.lanelets && object.linestrings && object.points &&
          typeof object.getLinestringPoints === 'function') {
        maps.push(object);
        continue;
      }
      if (object.isCamera && object.projectionMatrix && object.matrixWorldInverse) {
        cameras.push(object);
        continue;
      }
      if (depth >= 8 || object.isObject3D || object.isBufferGeometry || object.isMaterial) continue;
      if (object instanceof Map || object instanceof Set) {
        if (object.size <= 100) for (const value of object.values()) objects.push([value, depth + 1]);
      } else {
        if (Array.isArray(object) && object.length > 200) continue;
        for (const key of Object.keys(object)) {
          if (['alternate', 'return', 'child', 'sibling', '_owner', 'children'].includes(key)) continue;
          const descriptor = Object.getOwnPropertyDescriptor(object, key);
          if (descriptor && 'value' in descriptor) objects.push([descriptor.value, depth + 1]);
        }
      }
    }
    return [...new Set(maps)].filter(map => !map.isReadonly);
  }

  let overlay, checkbox, status, enabled = false;
  let paths = [];
  let cameras = [];
  let error = '';

  function refreshMaps() {
    if (!enabled) return;
    try {
      const maps = findMaps();
      paths = [];
      for (const map of maps) {
        map.lanelets.forEach(lane => {
          // The editor computes this path from both bounds and their inversion flags.
          // It therefore also works when no explicit centerline exists.
          const points = lane.getCenterlinePositions(map);
          if (points.length > 1) paths.push({id: lane.id, points, twoWay: lane.one_way === 'no'});
        });
      }
      error = '';
    } catch (exception) {
      paths = [];
      error = '地图接口不兼容，请更新插件';
      console.warn('[Lanelet Direction Viewer]', exception);
    }
  }

  function arrow(context, x, y, angle, color, id) {
    context.save();
    context.translate(x, y);
    context.rotate(angle);
    context.beginPath();
    context.moveTo(10, 0);
    context.lineTo(-7, -6);
    context.lineTo(-3, 0);
    context.lineTo(-7, 6);
    context.closePath();
    context.fillStyle = color;
    context.strokeStyle = '#15202b';
    context.lineWidth = 2;
    context.stroke();
    context.fill();
    context.restore();
    context.font = 'bold 11px sans-serif';
    context.strokeStyle = '#15202b';
    context.lineWidth = 3;
    context.strokeText(String(id), x + 12, y - 9);
    context.fillStyle = '#fff';
    context.fillText(String(id), x + 12, y - 9);
  }

  function draw() {
    requestAnimationFrame(draw);
    if (!overlay || !enabled) return;
    const candidates = [...views].filter(([canvas]) => canvas.isConnected && canvas.clientWidth > 100);
    candidates.sort((a, b) => b[0].clientWidth * b[0].clientHeight - a[0].clientWidth * a[0].clientHeight);
    const current = candidates[0];
    const context = overlay.getContext('2d');
    context.clearRect(0, 0, overlay.width, overlay.height);
    status.textContent = error || (!paths.length ? '等待加载 Lanelet 地图' :
      !current ? '等待编辑器视角数据，请移动视图' : paths.length + ' 条车道 · 青色单向 / 黄色双向');
    if (!current || !paths.length) return;
    const [canvas, observedView] = current;
    const camera = cameras.find(candidate => candidate.isOrthographicCamera) || cameras[0];
    const view = camera ? {
      projectionMatrix: camera.projectionMatrix.elements,
      viewMatrix: camera.matrixWorldInverse.elements,
    } : observedView;
    const rect = canvas.getBoundingClientRect();
    overlay.style.left = rect.left + 'px';
    overlay.style.top = rect.top + 'px';
    overlay.style.width = rect.width + 'px';
    overlay.style.height = rect.height + 'px';
    const ratio = devicePixelRatio || 1;
    if (overlay.width !== Math.round(rect.width * ratio) || overlay.height !== Math.round(rect.height * ratio)) {
      overlay.width = Math.round(rect.width * ratio);
      overlay.height = Math.round(rect.height * ratio);
    }
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    for (const path of paths) {
      let previous = null, untilArrow = 50;
      for (const point of path.points) {
        const next = projected(point, view, rect.width, rect.height);
        if (previous && next) {
          const length = Math.hypot(next[0] - previous[0], next[1] - previous[1]);
          let offset = untilArrow;
          for (; offset <= length; offset += 100) {
            const fraction = offset / length;
            const x = previous[0] + fraction * (next[0] - previous[0]);
            const y = previous[1] + fraction * (next[1] - previous[1]);
            if (x < 0 || x > rect.width || y < 0 || y > rect.height) continue;
            const angle = Math.atan2(next[1] - previous[1], next[0] - previous[0]);
            arrow(context, x, y, angle, path.twoWay ? '#ffd54a' : '#20e3d1', path.id);
            if (path.twoWay) arrow(context, x - 22 * Math.cos(angle), y - 22 * Math.sin(angle), angle + Math.PI, '#ffd54a', '↔');
          }
          untilArrow = offset - length;
        } else untilArrow = 50;
        previous = next;
      }
    }
    context.setTransform(1, 0, 0, 1, 0, 0);
  }

  function mount() {
    const panel = document.createElement('div');
    panel.style.cssText = 'position:fixed;right:16px;bottom:18px;z-index:2147483646;padding:10px 14px;background:#17252bea;color:white;border:1px solid #20e3d1;border-radius:8px;font:13px sans-serif;max-width:310px';
    const label = document.createElement('label');
    label.style.cssText = 'display:flex;gap:8px;align-items:center;cursor:pointer';
    checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    label.append(checkbox, document.createTextNode('显示 Lanelet 行驶方向'));
    status = document.createElement('div');
    status.style.cssText = 'margin-top:6px;font-size:12px;color:#c9dadb';
    status.textContent = '开启后显示箭头和车道 ID';
    panel.append(label, status);
    overlay = document.createElement('canvas');
    overlay.style.cssText = 'position:fixed;pointer-events:none;z-index:2147483645;display:none';
    overlay.setAttribute('aria-hidden', 'true');
    document.body.append(overlay, panel);
    checkbox.addEventListener('change', () => {
      enabled = checkbox.checked;
      overlay.style.display = enabled ? 'block' : 'none';
      if (!enabled) status.textContent = '方向显示已关闭';
      refreshMaps();
    });
    setInterval(refreshMaps, 700);
    requestAnimationFrame(draw);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once: true});
  else mount();
})();
