class SimulationPanel extends HTMLElement {
  connectedCallback() {
    const panel = this;
    panel.innerHTML = `
      <style>
        simulation-panel{display:block;overflow:auto;padding:20px;color:#183b31;font:15px "Microsoft YaHei",sans-serif}
        simulation-panel h1{font-size:24px;margin:0 0 20px}
        simulation-panel .sim-controls{background:white;border:1px solid #d8e4df;border-radius:10px;padding:20px;max-width:850px}
        simulation-panel label{display:block;margin-bottom:8px}
        simulation-panel select,simulation-panel button{font:inherit;padding:8px 12px;border:1px solid #b6cac3;border-radius:5px;max-width:100%}
        simulation-panel button{background:#176d59;color:white;cursor:pointer}simulation-panel button:disabled{opacity:.6}
        simulation-panel pre{white-space:pre-wrap;overflow-wrap:anywhere}
      </style>
      <h1>规划仿真</h1><section class="sim-controls"><label for="maps">仿真地图</label>
      <select id="maps"></select> <button id="launch" type="button" disabled>启动仿真</button> <button id="stop" type="button">关闭仿真</button>
      <p id="hint"></p><p id="status" role="status"></p><pre id="log"></pre></section>`;
    const select = panel.querySelector('#maps');
    const launch = panel.querySelector('#launch');
    const stop = panel.querySelector('#stop');
    let stopping = false;
    const status = panel.querySelector('#status');
    let maps = [];
    let busy = false;

    function controls() {
      const map = maps.find(item => item.id === select.value);
      select.disabled = busy || !maps.length;
      launch.disabled = busy || !map;
      stop.disabled = stopping;
      panel.querySelector('#hint').textContent = !map ? '请将含 Lanelet2、点云和投影配置的地图放入 D:\\slam\\slam_lig\\maps 目录。'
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
      stopping = job.state === 'stopping';
      busy = job.state === 'starting' || stopping;
      const label = maps.find(map => map.id === job.map)?.label || '';
      status.textContent = ({idle:'',starting:'正在启动',launched:'上次启动成功',failed:'操作失败',stopping:'正在关闭',stopped:'仿真已关闭'})[job.state] + (label ? ' · ' + label : '');
      panel.querySelector('#log').textContent = job.log || '';
      controls();
      if (busy && panel.isConnected) panel.timer = setTimeout(() => refresh().catch(showError), 1500);
    }

    function showError(error) {
      status.textContent = error.message;
      busy = false;
      controls();
    }
    select.onchange = controls;
    launch.onclick = async () => {
      busy = true; controls();
      try {
        const response = await fetch('/api/simulation?map=' + encodeURIComponent(select.value), {method:'POST'});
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
    refresh().catch(showError);

  }
  disconnectedCallback() { clearTimeout(this.timer); }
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
