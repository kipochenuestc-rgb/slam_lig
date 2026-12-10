import {setupRealVehicle} from './real-vehicle.js';
class RealSystemPanel extends HTMLElement {
  async request(url,options={},timeout=45000){
    const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),timeout);
    try{
      const response=await fetch(url,{...options,signal:controller.signal});
      const data=await response.json();if(!response.ok)throw Error(data.detail||'请求失败');return data;
    }catch(error){if(error.name==='AbortError')throw Error('请求超时，执行结果尚未确认。请检查健康状态，不要重复启动。');throw error;}
    finally{clearTimeout(timer);}
  }
  connectedCallback() {
    this.innerHTML = `<style>
      real-system-panel{display:block;padding:24px;overflow:auto;font:15px 'Microsoft YaHei',sans-serif;color:#263238}
      real-system-panel h1{font-size:26px;margin-top:0}real-system-panel section{background:#fff;border:1px solid #ddd;border-radius:8px;padding:20px;margin-bottom:16px}
      real-system-panel button{font:inherit;padding:10px 16px;cursor:pointer;border:1px solid #db9d30;border-radius:5px;background:#ffb535;margin-right:10px}
      real-system-panel button:disabled{opacity:.5;cursor:default}real-system-panel table{width:100%;border-collapse:collapse}real-system-panel th,real-system-panel td{text-align:left;padding:12px;border-bottom:1px solid #eee;vertical-align:top}
      real-system-panel .real-tabs{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 20px;border-bottom:1px solid #ddd;padding-bottom:12px}
      real-system-panel .real-tabs button{background:#fff;border-color:#ddd;margin:0}
      real-system-panel .real-tabs button[aria-selected="true"]{background:#ffb535;border-color:#db9d30;font-weight:bold}
      real-system-panel [role="tabpanel"][hidden]{display:none}
      real-system-panel .vehicle-file-actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
      real-system-panel .vehicle-file-actions label{margin:0;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
      real-system-panel .vehicle-file-actions input[type="file"]{width:310px;max-width:100%;box-sizing:border-box}
      real-system-panel #notice{display:block;margin:12px 0;overflow-wrap:anywhere}
      real-system-panel code{display:block;font-size:13px;overflow-wrap:anywhere}real-system-panel pre{white-space:pre-wrap;max-height:400px;overflow:auto}real-system-panel .ok{color:#16804a}real-system-panel .muted{color:#777}real-system-panel .bad{color:#c43822}real-system-panel .warn{color:#a86600}real-system-panel label{display:inline-block;margin:12px}real-system-panel input{font:inherit;width:120px;padding:8px}real-system-panel #hold{touch-action:none;user-select:none}real-system-panel .stop{background:#d64332;color:white}
    </style><h1>实车系统</h1>
    <section><p>域控：传感器、底盘驱动 → 电脑：实时定位、规划、控制 → 域控：底盘执行</p>
      <button id="all-start">一键全部拉起</button><button id="all-stop" class="stop">一键全部关闭</button><button id="probe">检查健康状态</button><span id="notice" role="status">正在读取配置…</span>
      <p>打开页面不会启动节点。实时定位和 RViz 在 Humble Docker 中运行；底盘接口只反馈状态，实车地图、规划、控制已接入，自动行驶默认关闭。</p>
      <button id="time-check">检查时间同步情况</button><button id="time-sync">时间同步</button>
      <p>时间同步使用互联网 NTP；Windows 校时可能弹出管理员授权窗口。请在车辆停止时执行。</p>
      <div id="time-result" role="status">尚未检查时间同步</div>
    </section><section><h2>路径规划状态</h2><p id="planning-state" role="status" aria-live="polite">正在读取规划状态…</p><code id="planning-goal"></code><p>在 RViz 设置终点后自动更新；规划成功不代表已启用自动行驶。</p></section><section id="real-vehicle"><h2>实车参数</h2>
    <div class="vehicle-file-actions"><button id="vehicle-load-default">加载默认 JSON</button><label>选择其他 JSON <input type="file" accept=".json,application/json"></label><button id="vehicle-download">下载当前配置</button></div>
    <p>默认 JSON 地址：<code id="vehicle-default-path">autoware/real/vehicle.json</code></p>
    <p>阿克曼车型：前轮转向、后轮保持直行。长度 m；速度 m/s；角度 rad（同时显示 °）；角速度 rad/s。轴距指前后车轴中心距离。</p>
    <div style="display:flex;flex-wrap:wrap;gap:20px"><div style="flex:1;min-width:300px"><canvas style="width:100%;height:330px"></canvas><label>前轮中心转向预览 / ° <input type="range" min="-34" max="34" step="1" value="0"></label></div>
    <table style="flex:1;min-width:280px"><thead><tr><th>参数</th><th>数值</th><th>单位</th></tr></thead><tbody></tbody></table></div><p role="status">正在加载参数…</p>
    </section><section><h2>手动控制</h2><p>阿克曼车型：前进速度为正，倒车为负，左转角为正。底盘指令转换与真实轴距尚待核实，当前不能依据示意图认定控制已完成适配。</p>
    <label>速度 / m/s <input id="manual-speed" type="number" min="-0.3" max="0.3" step="0.05" value="0"></label>
    <label>前轮中心转角 / ° <input id="manual-steer" type="number" min="-34" max="34" step="1" value="0"></label>
    <button id="manual-connect">连接手动控制</button><button id="hold" disabled>按住发送</button><button id="manual-stop" class="stop">停车并断开</button>
    <p id="manual-state" role="status">未连接。松开、切换页面或窗口失焦即归零；断网由域控心跳超时归零。</p></section>
    <section><h2>障碍停车</h2><p id="obstacle-state">尚未检查。点云、TF 或底盘反馈缺失时保持停车；障碍移除后需手动恢复。</p><button id="obstacle-resume">障碍移除后恢复</button></section>
    <section><h2>节点部署与健康</h2><p id="health-time">尚未采样。健康检查订阅关键话题 3 秒；节点在线不等于数据正常。</p><table><thead><tr><th>位置 / 模块</th><th>节点全名与在线状态</th><th>健康情况</th><th>操作</th></tr></thead><tbody id="modules"></tbody></table></section>
    <section><h2>域控实际运行情况</h2><p id="board"></p><pre id="discovered">点击“检查域控节点”读取，不启动驱动。</pre><details><summary>话题与网络</summary><pre id="topics"></pre></details></section>`;
    this.setupTabs();
    this.querySelector('#probe').onclick = () => this.load(true);
    this.querySelector('#time-check').onclick=()=>this.timeAction('check');
    this.querySelector('#time-sync').onclick=()=>this.timeAction('sync');
    this.querySelector('#all-start').onclick=()=>this.operate('all','start');
    this.querySelector('#all-stop').onclick=()=>{this.disconnectManual();this.operate('all','stop');};
    this.querySelector('#manual-connect').onclick=()=>this.connectManual();
    this.querySelector('#obstacle-resume').onclick=()=>{this.releaseManual();this.operate('obstacle_stop','resume');};
    this.querySelector('#manual-stop').onclick=()=>this.disconnectManual();
    const hold=this.querySelector('#hold');
    hold.onpointerdown=e=>{if(this.socket?.readyState!==1)return;e.preventDefault();hold.setPointerCapture(e.pointerId);this.held=true;this.sendManual();};
    hold.onpointerup=hold.onpointercancel=hold.onlostpointercapture=()=>this.releaseManual();
    this.onBlur=()=>this.releaseManual();this.onVisibility=()=>{if(document.hidden)this.releaseManual();};
    window.addEventListener('blur',this.onBlur);document.addEventListener('visibilitychange',this.onVisibility);
    const planningSection=this.querySelector('#planning-state').parentElement;
    const controls=document.createElement('div');
    controls.innerHTML='<button id="auto-start" disabled>启用自动行驶</button><button id="auto-stop" class="stop">停止自动行驶</button><p id="auto-state" role="status" aria-live="polite">自动行驶状态读取中…</p>';
    planningSection.append(controls);
    this.querySelector('#auto-start').onclick=()=>this.autonomous('start');
    this.querySelector('#auto-stop').onclick=()=>this.autonomous('stop');
    this.load(false);
    this.pollPlanning();
    setupRealVehicle(this).then(cleanup=>{if(this.isConnected)this.vehicleCleanup=cleanup;else cleanup();});
  }
  setupTabs(){
    // 移动原有 DOM，保留控件 ID、事件绑定和状态更新入口。
    const sections=[...this.querySelectorAll(':scope > section')];
    const [runtime,planning,vehicle,manual,obstacle,health,board]=sections;
    health.querySelector('h2').after(this.querySelector('#probe'));
    const timeSection=document.createElement('section');
    const heading=document.createElement('h2');heading.textContent='时间同步';timeSection.append(heading);
    const check=this.querySelector('#time-check'),sync=this.querySelector('#time-sync');
    const explanation=sync.nextElementSibling,result=this.querySelector('#time-result');
    timeSection.append(check,sync,explanation,result);
    const nav=document.createElement('div');nav.className='real-tabs';nav.setAttribute('role','tablist');nav.setAttribute('aria-label','实车系统功能');
    const connection=document.createElement('div');connection.id='real-connection-content';
    const definitions=[['vehicle','整车参数',[vehicle]],['connection','域控连接',[connection]],['time','时间同步',[timeSection]],['runtime','运行控制',[runtime,planning,manual,obstacle,health,board]]];
    this.querySelector('h1').after(nav);
    for(const [key,label,content] of definitions){
      const button=document.createElement('button');button.type='button';button.id=`real-tab-${key}`;button.textContent=label;
      button.setAttribute('role','tab');button.setAttribute('aria-controls',`real-panel-${key}`);
      const panel=document.createElement('div');panel.id=`real-panel-${key}`;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',button.id);
      panel.append(...content);this.append(panel);nav.append(button);
      button.onclick=()=>this.selectTab(key);
      button.onkeydown=event=>{
        const buttons=[...nav.children];let index=buttons.indexOf(button);
        if(event.key==='ArrowRight')index=(index+1)%buttons.length;
        else if(event.key==='ArrowLeft')index=(index+buttons.length-1)%buttons.length;
        else if(event.key==='Home')index=0;else if(event.key==='End')index=buttons.length-1;else return;
        event.preventDefault();buttons[index].click();buttons[index].focus();
      };
    }
    this.selectTab('runtime');
  }
  selectTab(key){
    const changed=this.activeTab!==key;
    if(this.activeTab&&this.activeTab!==key)this.releaseManual();
    this.activeTab=key;
    for(const button of this.querySelectorAll('.real-tabs [role="tab"]')){
      const active=button.id===`real-tab-${key}`;
      button.setAttribute('aria-selected',String(active));button.tabIndex=active?0:-1;
      this.querySelector(`#${button.getAttribute('aria-controls')}`).hidden=!active;
    }
    // 车辆画布首次展示时重新测量，避免隐藏面板初始化为零宽度。
    requestAnimationFrame(()=>window.dispatchEvent(new Event('resize')));
    if(key==='connection'&&changed)window.dispatchEvent(new Event('real-connection-open'));
  }
  async autonomous(action){
    this.autoBusy=true;this.querySelector('#auto-start').disabled=true;
    const output=this.querySelector('#auto-state');output.textContent=action==='start'?'正在启用自动行驶…':'正在停止自动行驶…';
    try{
      const result=await this.request(`/api/real-system/autonomous/${action}`,{method:'POST'},12000);
      output.textContent=result.message;output.className='ok';
    }catch(error){output.textContent=error.message;output.className='bad';}
    finally{this.autoBusy=false;}
  }
  async pollPlanning(){
    try{
      const data=await this.request('/api/real-system/planning-status',{},4000);
      if(!this.isConnected)return;
      const state=this.querySelector('#planning-state');
      const labels={idle:'等待终点',planning:'规划中',success:'规划成功',failed:'规划失败',timeout:'规划超时',unknown:'状态未知'};
      state.textContent=`${labels[data.state]||'状态未知'}：${data.message}`;
      state.className=data.state==='success'?'ok':['failed','timeout'].includes(data.state)?'bad':'warn';
      this.querySelector('#planning-goal').textContent=data.goal?`目标（map / m）：X=${data.goal.x.toFixed(2)}，Y=${data.goal.y.toFixed(2)}，Z=${data.goal.z.toFixed(2)}`:'';
      this.querySelector('#auto-start').disabled=this.autoBusy||data.state!=='success'||!data.inputs_ready||data.autonomous_enabled===true;
      if(!this.autoBusy&&this.lastAutoEnabled!==data.autonomous_enabled){
        this.querySelector('#auto-state').textContent=data.autonomous_enabled===true?'自动行驶已启用':data.autonomous_enabled===false?'自动行驶未启用':'自动行驶状态未知';
        this.lastAutoEnabled=data.autonomous_enabled;
      }
    }catch(error){if(this.isConnected){const state=this.querySelector('#planning-state');state.textContent='规划状态获取失败：'+error.message;state.className='bad';}}
    finally{if(this.isConnected)this.planningTimer=setTimeout(()=>this.pollPlanning(),1000);}
  }
  async timeAction(action){
    const output=this.querySelector('#time-result');
    const buttons=[this.querySelector('#time-check'),this.querySelector('#time-sync')];
    if(action==='sync')this.disconnectManual();
    buttons.forEach(b=>b.disabled=true);
    output.textContent=action==='check'?'正在检查 Windows、WSL / Docker 和域控…':'正在请求 NTP 校时，请留意 Windows 管理员授权窗口…';
    const render=result=>{
      output.replaceChildren();
      const checked=document.createElement('div');checked.textContent=`检查时间：${new Date(result.checked_at*1000).toLocaleTimeString()}`;output.append(checked);
      const table=document.createElement('table');
      const header=table.createTHead().insertRow();
      for(const name of ['设备','同步状态','与 Windows 时差','时间源']){const cell=document.createElement('th');cell.textContent=name;header.append(cell);}
      const body=table.createTBody();
      for(const d of result.devices||[]){
        const source=(d.details||'').match(/(?:^|\n)\s*(?:Server|源)\s*:\s*([^\n]+)/)?.[1]
          ||(d.details||'').match(/(?:^|\n)\*([^\s]+)/)?.[1];
        const row=body.insertRow();
        const values=[d.name,d.error?'检查失败':d.synchronized?'已同步':'未同步',
          d.name==='Windows'?'基准':d.offset_ms===undefined?'—':`${d.offset_ms>0?'+':''}${d.offset_ms} ms`,source||'—'];
        values.forEach(value=>{row.insertCell().textContent=value;});
        row.cells[1].className=d.error||!d.synchronized?'warn':'ok';
        if(d.uncertainty_ms!==undefined)row.cells[2].title=`测量不确定度 ±${d.uncertainty_ms} ms`;
      }
      output.append(table);
      const details=document.createElement('details'),summary=document.createElement('summary'),pre=document.createElement('pre');
      summary.textContent='详细信息';pre.textContent=(result.devices||[]).map(d=>`${d.name}\n${d.error||d.details||'无详细信息'}`).join('\n\n');
      details.append(summary,pre);output.append(details);
    };
    try{
      if(action==='check'){
        render(await this.request('/api/real-system/time/check',{method:'POST'},60000));
      }else{
        let job=await this.request('/api/real-system/time/sync',{method:'POST'});
        while(job.state==='running'&&this.isConnected){
          output.textContent=job.message;
          await new Promise(resolve=>setTimeout(resolve,1500));
          job=await this.request('/api/real-system/time/status');
        }
        if(job.result){render(job.result);const message=document.createElement('div');message.textContent=job.message;output.prepend(message);}
        else output.textContent=job.message;
      }
    }catch(error){output.textContent=error.message;}
    finally{buttons.forEach(b=>b.disabled=false);}
  }
  async load(probe) {
    const button=this.querySelector('#probe'), notice=this.querySelector('#notice');
    button.disabled=true;
    notice.textContent=probe?'正在只读检查域控…':'读取配置…';
    try {
      const data=await this.request('/api/real-system'+(probe?'/probe':''),{method:probe?'POST':'GET'});
      notice.textContent=data.note;
      const nodes=new Set((data.board?.nodes?.stdout||'').split('\n').filter(x=>x.startsWith('/')));
      const tbody=this.querySelector('#modules');tbody.replaceChildren();
      for(const mod of data.modules) {
        const row=document.createElement('tr');
        const title=row.insertCell();title.textContent=mod.device+' · '+mod.name;
        const path=document.createElement('code');path.textContent=mod.path;title.append(path);
        const names=row.insertCell();
        for(const name of mod.nodes){const item=document.createElement('code');item.textContent=(mod.device==='域控'&&data.board?(nodes.has(name)?'● ':'○ '):'')+name;item.className=mod.device==='域控'&&data.board?(nodes.has(name)?'ok':'bad'):'';names.append(item);}
        const state=row.insertCell();
        if(mod.device==='域控'&&data.board){
          const count=mod.nodes.filter(n=>nodes.has(n)).length;
          const topics={sensors:['/sensing/point_cloud_hasco_4lidars','/sensing/Data_IMU','/sensing/Data_Cam_Global','/sensing/Data_GPS'],chassis:['/sensing/odom'],vehicle_interface:['/vehicle/status/velocity_status'],obstacle_stop:['/safety/obstacle_stop/status']}[mod.id]||[];
          const h=data.board.health||{};const received=topics.filter(t=>h[t]?.count>0&&h[t]?.age<1).length;
          state.textContent=`节点 ${count}/${mod.nodes.length} · `+(data.board.health?`数据 ${received}/${topics.length}`:'数据未采样');
          state.className=count===mod.nodes.length&&received===topics.length&&data.board.health?'ok':count?'warn':'bad';
          for(const t of topics){const v=h[t];const line=document.createElement('code');line.textContent=t+': '+(v?(v.error||`${v.hz} Hz · ${v.age===null?'未收到':v.age+'s 前'}`):'未检查');state.append(line);}
        }
        else state.textContent=data.stack?.[mod.id]?data.stack[mod.id].message:mod.id==='obstacle_stop'?(data.obstacle?.message||'状态未知'):mod.id==='localization'?(data.localization?.message||'定位状态未知'):mod.id==='rviz'?(data.rviz_running?'RViz 进程运行 · Humble / Domain 0 直连':'未启动；点击后直接接收域控点云'):mod.device==='域控'?'尚未检查':'实车启动待接入';
        const action=row.insertCell();
        const managed=data.managed_modules.includes(mod.id);
        const exists=data.stack?.[mod.id]?!!data.stack[mod.id].running:mod.id==='obstacle_stop'?!!data.obstacle?.running:mod.id==='localization'?!!data.localization?.running:mod.id==='rviz'?data.rviz_running:mod.nodes.some(n=>nodes.has(n));
        const owned=data.stack?.[mod.id]?!!data.stack[mod.id].running:mod.id==='obstacle_stop'?!!data.obstacle?.running:mod.id==='localization'?!!data.localization?.running:mod.id==='rviz'?data.rviz_running:!!data.board?.managed?.[mod.id];
        const start=document.createElement('button');start.textContent=mod.id==='rviz'?'打开 RViz':mod.id==='vehicle_interface'?'启动（只反馈）':'启动';
        start.disabled=!managed||(mod.device==='域控'&&!data.board)||exists;start.title=managed?'手动启动，RViz 独立运行':'电脑实车启动配置接入中';
        start.onclick=()=>this.operate(mod.id,'start');action.append(start);
        if(managed){
          const stop=document.createElement('button');stop.textContent='停止';stop.disabled=!owned;stop.title='仅停止本页面启动的单元';stop.onclick=()=>this.operate(mod.id,'stop');action.append(stop);
          const logs=document.createElement('button');logs.textContent='日志';logs.onclick=()=>this.operate(mod.id,'logs');action.append(logs);
          if(exists&&!owned){const note=document.createElement('div');note.textContent='外部运行，本页面未接管';action.append(note);}
        }
        tbody.append(row);
      }
      if(data.board){
        const guard=data.obstacle?.health||data.board.obstacle_stop;
        this.querySelector('#obstacle-state').textContent=guard?`${guard.observe_only?'观察模式 · ':''}${guard.blocked?'停车锁定':'通行'} · ${guard.reason} · 障碍点 ${guard.obstacle_points} · 点云延迟 ${guard.cloud_age??'未知'} s`:'障碍停车节点未收到状态，禁止依赖此时的障碍保护。';
        this.querySelector('#health-time').textContent=data.board.checked_at?'采样时间：'+new Date(data.board.checked_at*1000).toLocaleTimeString()+'（每次检查采样 3 秒）':'此结果未包含数据健康采样';
        this.querySelector('#board').textContent=`${data.board.hostname} · ${data.board.architecture} · ROS 2 Humble / Domain 0`;
        this.querySelector('#discovered').textContent='实际发现的节点：\n'+data.board.nodes.stdout+'\n驱动进程：\n'+data.board.processes.map(p=>`${p.pid}  ${p.command}`).join('\n');
        this.querySelector('#topics').textContent=data.board.topics.stdout+'\n'+data.board.network.stdout;
      }
    } catch(error){
      notice.textContent=error.message;
      if(probe){this.querySelector('#health-time').textContent='检查失败，下面是上次结果，当前健康状态未知。';this.querySelectorAll('tbody .ok, tbody .warn, tbody .bad').forEach(el=>el.className='muted');}
    }finally{button.disabled=false;}
  }
  async operate(module,action){
    const notice=this.querySelector('#notice');
    this.releaseManual();
    const previous=[...this.querySelectorAll('button')].map(b=>[b,b.disabled]);
    this.querySelectorAll('button:not(#manual-stop):not([role="tab"]):not(#auto-stop)').forEach(b=>b.disabled=true);
    const started=Date.now();
    notice.textContent='正在提交操作…';
    const progress=setInterval(()=>{notice.textContent=`正在执行 ${Math.floor((Date.now()-started)/1000)} 秒；完成后请检查节点状态。`;},1000);
    try{
      let data;
      if(module==='all'&&action==='start'){
        data=await this.request('/api/real-system/startup',{method:'POST'},5000);
        clearInterval(progress);
        notice.textContent='启动请求已接收；各模块并行启动中，等待逐项结果。';
        while(data.state==='starting'&&this.isConnected){
          await new Promise(resolve=>setTimeout(resolve,500));
          data=await this.request('/api/real-system/startup');
          if(data.state==='starting')notice.textContent=`已提交启动 · 后台处理 ${Math.floor(Date.now()/1000-data.started_at)} 秒；尚未确认全部启动。`;
        }
        if(!this.isConnected)return;
      }else data=await this.request(`/api/real-system/${module}/${action}`,{method:'POST'},module==='all'?150000:45000);
      clearInterval(progress);
      if(action==='logs')this.querySelector('#discovered').textContent=data.message;
      else {
        await this.load(false);
        if(data.results)this.querySelector('#discovered').textContent=data.results.map(r=>`${r.module} [${r.state}]${r.elapsed_s===undefined?'':` ${r.elapsed_s}s`} ${r.message}`).join('\n');
        notice.textContent=data.message+'；点击“检查健康状态”确认实际运行情况。';
      }
      if(action==='logs')notice.textContent='日志已显示';
    }catch(error){notice.textContent=error.message;}
    finally{
      clearInterval(progress);
      for(const [button,disabled] of previous)if(button.isConnected)button.disabled=disabled;
      // load() 可能在操作期间记录到临时禁用状态，健康检查始终允许重新执行。
      const probe=this.querySelector('#probe');if(probe)probe.disabled=false;
    }
  }
  connectManual(){
    if(this.socket)return;
    const state=this.querySelector('#manual-state');state.textContent='正在连接域控控制会话…';
    const socket=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/api/real-system/manual`);this.socket=socket;
    socket.onmessage=e=>{const d=JSON.parse(e.data);if(d.error){state.textContent=d.error;this.disconnectManual(false);}if(d.state==='ready'){state.textContent='已连接；按住发送才执行，松开归零。';this.querySelector('#hold').disabled=false;this.manualTimer=setInterval(()=>this.sendManual(),100);this.sendManual();}};
    socket.onclose=()=>{this.disconnectManual(false);state.textContent='控制会话已断开，指令归零。';};
    socket.onerror=()=>{state.textContent='控制连接失败';};
  }
  sendManual(){
    if(this.socket?.readyState!==1)return;
    const speed=Number(this.querySelector('#manual-speed').value),angle=Number(this.querySelector('#manual-steer').value);
    const valid=Number.isFinite(speed)&&Math.abs(speed)<=0.3&&Number.isFinite(angle)&&Math.abs(angle)<=34;
    if(!valid){this.held=false;this.querySelector('#manual-state').textContent='输入超限，已归零';}
    this.socket.send(JSON.stringify({velocity:this.held&&valid?speed:0,steering:this.held&&valid?angle*Math.PI/180:0}));
  }
  releaseManual(){this.held=false;this.sendManual();}
  disconnectManual(message=true){
    this.releaseManual();clearInterval(this.manualTimer);const socket=this.socket;this.socket=null;
    if(socket){socket.onclose=null;socket.close();}this.querySelector('#hold').disabled=true;
    if(message)this.querySelector('#manual-state').textContent='已停车并断开。';
  }
  disconnectedCallback(){clearTimeout(this.planningTimer);this.vehicleCleanup?.();this.disconnectManual();window.removeEventListener('blur',this.onBlur);document.removeEventListener('visibilitychange',this.onVisibility);}
}
customElements.define('real-system-panel',RealSystemPanel);
