import {validateVehicleConfig, drawVehicle} from './vehicle-config.js';

class SimulationPanel extends HTMLElement {
  connectedCallback() {
    const panel = this;
    panel.innerHTML = `
      <style>
        simulation-panel{display:block;overflow:auto;padding:20px;color:#183b31;font:15px "Microsoft YaHei",sans-serif}
        simulation-panel h1{font-size:24px;margin:0 0 20px}
        simulation-panel .sim-controls{background:white;border:1px solid #d8e4df;border-radius:10px;padding:20px;max-width:850px}
        simulation-panel label{display:block;margin-bottom:8px}
        simulation-panel .sim-fields{display:flex;gap:16px;flex-wrap:wrap}
        simulation-panel .sim-fields select{display:block;margin-top:6px}
        simulation-panel .pose-fields{display:flex;gap:10px;align-items:end;flex-wrap:wrap;margin:16px 0}
        simulation-panel .pose-fields input{display:block;width:120px;padding:8px;margin-top:5px;font:inherit;border:1px solid #b6cac3;border-radius:5px}
        simulation-panel select,simulation-panel button{font:inherit;padding:8px 12px;border:1px solid #b6cac3;border-radius:5px;max-width:100%}
        simulation-panel button{background:#176d59;color:white;cursor:pointer}simulation-panel button:disabled{opacity:.6}
        simulation-panel pre{white-space:pre-wrap;overflow-wrap:anywhere}
        simulation-panel .vehicle-preview{margin:20px 0;padding:16px;border:1px solid #d8e4df;border-radius:8px;background:#f7faf8}
        simulation-panel .vehicle-preview canvas{display:block;width:100%;height:300px}
        simulation-panel .vehicle-preview input[type=file]{max-width:100%;font:inherit}
        simulation-panel .vehicle-preview dl{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0}
        simulation-panel .vehicle-preview dt{color:#536760}simulation-panel .vehicle-preview dd{margin:0}
      </style>
      <h1>规划仿真</h1><section class="sim-controls"><div class="sim-fields">
      <label for="mode">运行模式<select id="mode"><option value="minimal">最小仿真 · 沿车道行驶</option><option value="full">完整规划仿真</option></select></label>
      <label for="maps">仿真地图<select id="maps"></select></label></div>
      <section class="vehicle-preview" id="vehicle-section">
        <h2>车辆参数</h2>
        <label for="vehicle-file">导入车辆 JSON 配置<input id="vehicle-file" type="file" accept=".json,application/json"></label>
        <p id="vehicle-status" role="status">正在加载默认车辆配置…</p>
        <canvas id="vehicle-canvas" role="img" aria-label="车辆俯视图、轴距与轮距"></canvas>
        <label for="steering-preview">转向预览 <output id="steering-value">0°</output><input id="steering-preview" type="range" min="-40" max="40" value="0" step="any"></label>
        <p id="vehicle-summary"></p>
        <details><summary>查看全部参数</summary><pre id="vehicle-json"></pre></details>
      </section>
      <p><button id="launch" type="button" disabled>启动仿真</button> <button id="stop" type="button">关闭仿真</button></p>
      <p><button id="drive" type="button" disabled>开始行驶</button> <button id="park" type="button" disabled>停车</button></p>
      <section id="pose-inputs">
        <div class="pose-fields"><label>起点 X / m<input type="number" step="0.1" id="initial-x"></label><label>起点 Y / m<input type="number" step="0.1" id="initial-y"></label><label>起点朝向 / °<input type="number" step="1" id="initial-yaw"></label><button id="initial" type="button" disabled>设置起点</button></div>
        <div class="pose-fields"><label>终点 X / m<input type="number" step="0.1" id="goal-x"></label><label>终点 Y / m<input type="number" step="0.1" id="goal-y"></label><label>终点朝向 / °<input type="number" step="1" id="goal-yaw"></label><button id="goal" type="button" disabled>设置终点</button></div>
        <p>朝向以东为 0°，北为 90°。也可在 RViz 使用 2D Pose Estimate 和 2D Goal Pose。</p>
      </section>
      <p id="hint"></p><p id="status" role="status"></p><p id="runtime" role="status"></p><p id="command-message" role="alert"></p>
      <details id="nodes-panel" hidden><summary>运行节点</summary><pre id="nodes"></pre></details><pre id="log"></pre></section>`;
    const select = panel.querySelector('#maps');
    const launch = panel.querySelector('#launch');
    const stop = panel.querySelector('#stop');
    const mode = panel.querySelector('#mode');
    const drive = panel.querySelector('#drive');
    const park = panel.querySelector('#park');
    const vehicleFile = panel.querySelector('#vehicle-file');
    let vehicleConfig = null;
    let importingVehicle = false;
    let runtime = null;
    let commandPending = false;
    let stopping = false;
    const status = panel.querySelector('#status');
    let maps = [];
    let busy = false;

    function controls() {
      const map = maps.find(item => item.id === select.value);
      select.disabled = busy || !maps.length;
      mode.disabled = busy;
      launch.disabled = busy || importingVehicle || !map || (mode.value === 'minimal' && !vehicleConfig);
      vehicleFile.disabled = busy || importingVehicle;
      panel.querySelector('#vehicle-section').hidden = mode.value !== 'minimal';
      stop.disabled = stopping;
      drive.disabled = busy || commandPending || !runtime?.ready || runtime?.driving || mode.value !== 'minimal';
      park.disabled = busy || commandPending || !runtime || mode.value !== 'minimal';
      drive.hidden = park.hidden = mode.value !== 'minimal';
      panel.querySelector('#pose-inputs').hidden = mode.value !== 'minimal';
      for (const target of ['initial', 'goal']) panel.querySelector('#' + target).disabled = busy || commandPending || !runtime || runtime.driving;
      panel.querySelector('#hint').textContent = !map ? '请将含 Lanelet2、点云和投影配置的地图放入 D:\\slam\\slam_lig\\maps 目录。'
        : mode.value === 'minimal' ? '启动后车辆静止放置在默认起点，可修改起点并设置终点。准备就绪后点击开始行驶，最高速度 2 m/s。'
        : '启动后将在 RViz 中打开所选地图，车辆保持静止。';
    }

    async function refresh() {
      clearTimeout(panel.timer);
      const response = await fetch('/api/simulation');
      if (!response.ok) throw Error('无法读取仿真服务状态');
      const data = await response.json();
      const selected = select.value || data.job.map;
      maps = data.maps;
      select.replaceChildren(...maps.map(map => new Option(map.label, map.id)));
      if (maps.some(map => map.id === selected)) select.value = selected;
      const job = data.job;
      runtime = data.runtime;
      for (const target of ['initial', 'goal']) {
        const suggestion = runtime?.[target === 'initial' ? 'suggested_start' : 'suggested_goal'];
        if (suggestion) for (const key of ['x', 'y', 'yaw']) {
          const input = panel.querySelector('#' + target + '-' + key);
          if (input.value === '') input.value = suggestion[key].toFixed(2);
        }
      }
      stopping = job.state === 'stopping';
      busy = job.state === 'starting' || stopping;
      const label = maps.find(map => map.id === job.map)?.label || '';
      const stateText = runtime?.map_ready && !busy ? '最小仿真运行中' :
        ({idle:'',starting:'正在启动',launched:'上次启动成功',failed:'操作失败',stopping:'正在关闭',stopped:'仿真已关闭'})[job.state];
      status.textContent = stateText + (label ? ' · ' + label : '');
      panel.querySelector('#log').textContent = job.log || '';
      panel.querySelector('#runtime').textContent = runtime ? `${runtime.state} · ${(runtime.speed * 3.6).toFixed(1)} km/h${runtime.position ? ' · X ' + runtime.position.x.toFixed(2) + ' / Y ' + runtime.position.y.toFixed(2) : ''}${runtime.error ? ' · ' + runtime.error : ''}` : '';
      panel.querySelector('#nodes-panel').hidden = !runtime;
      panel.querySelector('#nodes-panel summary').textContent = `运行节点（${runtime?.nodes?.length || 0}）`;
      panel.querySelector('#nodes').textContent = runtime?.nodes?.join('\n') || '';
      controls();
      if (panel.isConnected) panel.timer = setTimeout(() => refresh().catch(showError), 2000);
    }

    function showError(error) {
      status.textContent = error.message;
      busy = false;
      controls();
    }
    select.onchange = controls;
    mode.onchange = controls;
    launch.onclick = async () => {
      busy = true; controls();
      try {
        panel.querySelector('#command-message').textContent = '';
        const response = await fetch('/api/simulation?map=' + encodeURIComponent(select.value) + '&mode=' + mode.value, {method:'POST'});
        const data = await response.json();
        if (!response.ok) throw Error(data.error || '启动失败');
        await refresh();
      } catch (error) { showError(error); }
    };
    stop.onclick = async () => {
      stopping = true; busy = true; controls();
      clearTimeout(panel.timer);
      try {
        const response = await fetch('/api/simulation?action=stop', {method:'POST'});
        const data = await response.json();
        if (!response.ok) throw Error(data.error || '关闭失败');
        await refresh();
      } catch (error) { stopping = false; showError(error); }
    };
    async function command(action) {
      commandPending = true;
      controls();
      try {
        const query = new URLSearchParams({action});
        if (action === 'initial' || action === 'goal') {
          for (const key of ['x', 'y', 'yaw']) {
            const input = panel.querySelector('#' + action + '-' + key);
            if (input.value.trim() === '' || !Number.isFinite(Number(input.value))) throw Error('请输入有效的位置和朝向');
            query.set(key, input.value);
          }
        }
        const response = await fetch('/api/simulation?' + query, {method:'POST'});
        const data = await response.json();
        if (!response.ok) throw Error(data.error || '操作失败');
        panel.querySelector('#command-message').textContent = data.message;
      } catch (error) { panel.querySelector('#command-message').textContent = error.message; }
      finally { commandPending = false; await refresh().catch(showError); }
    }
    drive.onclick = () => command('drive');
    park.onclick = () => command('park');
    panel.querySelector('#initial').onclick = () => command('initial');
    panel.querySelector('#goal').onclick = () => command('goal');
    function renderVehicle() {
      if (!vehicleConfig) return;
      const angle = Number(panel.querySelector('#steering-preview').value);
      drawVehicle(panel.querySelector('#vehicle-canvas'), vehicleConfig, angle * Math.PI / 180);
      panel.querySelector('#steering-value').textContent = angle.toFixed(1) + '°';
    }
    function showVehicle(config, source) {
      vehicleConfig = validateVehicleConfig(config);
      const v = vehicleConfig.vehicle, s = vehicleConfig.simulator;
      const limit = Math.min(v.max_steer_angle, s.steer_lim) * 180 / Math.PI;
      const slider = panel.querySelector('#steering-preview');
      slider.min = -limit; slider.max = limit; slider.value = 0;
      panel.querySelector('#vehicle-status').textContent = vehicleConfig.name + ' · ' + source + ' · 下次启动最小仿真时使用';
      panel.querySelector('#vehicle-summary').textContent = `最大前轮转角 ${(v.max_steer_angle * 180 / Math.PI).toFixed(1)}° · 最小运动学转弯半径 ${(v.wheel_base / Math.tan(Math.min(v.max_steer_angle, s.steer_lim))).toFixed(2)} m · 转向延迟 ${s.steer_time_delay} s · 加速度延迟 ${s.acc_time_delay} s`;
      panel.querySelector('#vehicle-json').textContent = JSON.stringify(vehicleConfig, null, 2);
      renderVehicle(); controls();
    }
    vehicleFile.onchange = async () => {
      const file = vehicleFile.files[0];
      if (!file) return;
      importingVehicle = true; controls();
      try {
        if (file.size > 32000) throw Error('车辆配置文件过大');
        const config = validateVehicleConfig(JSON.parse((await file.text()).replace(/^\uFEFF/, '')));
        const response = await fetch('/api/simulation?action=vehicle', {
          method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(config),
        });
        const data = await response.json();
        if (!response.ok) throw Error(data.error || '车辆配置保存失败');
        showVehicle(data.config, file.name);
      } catch (error) {
        panel.querySelector('#vehicle-status').textContent = error.message + '，继续使用已加载的车辆配置';
      } finally { importingVehicle = false; vehicleFile.value = ''; controls(); }
    };
    panel.querySelector('#steering-preview').oninput = renderVehicle;
    this.vehicleResize = new ResizeObserver(renderVehicle);
    this.vehicleResize.observe(panel.querySelector('#vehicle-canvas'));
    fetch('/api/simulation?action=vehicle').then(async response => {
      const data = await response.json();
      if (!response.ok) throw Error(data.error || '车辆配置加载失败');
      showVehicle(data.config, data.source);
    }).catch(error => { panel.querySelector('#vehicle-status').textContent = error.message; });
    refresh().catch(showError);

  }
  disconnectedCallback() { clearTimeout(this.timer); this.vehicleResize?.disconnect(); }
}
customElements.define('simulation-panel', SimulationPanel);

const tabs = document.querySelector('#viewer-tabs');
if (tabs && window.self === window.top) {
  tabs.hidden = false;
  const map = document.querySelector('#viewer-map');
  const simulation = document.querySelector('#viewer-simulation');
  tabs.addEventListener('click', event => {
    const tab = event.target.closest('button[data-panel]');
    if (!tab) return;
    const active = tab.dataset.panel === 'simulation';
    map.hidden = active;
    simulation.hidden = !active;
    document.body.classList.toggle('simulation-view', active);
    for (const button of tabs.querySelectorAll('button')) button.setAttribute('aria-pressed', String(button === tab));
    if (active && !simulation.firstChild) simulation.append(document.createElement('simulation-panel'));
    if (!active) window.dispatchEvent(new Event('resize'));
  });
}
