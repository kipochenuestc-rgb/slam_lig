import {displayHealth} from './localization_quality.js';
const $ = id => document.getElementById(id);
let bag = '', duration = 0, rows = [], version = 0, inspection = 0;
let timer = null, current = null, lastTick = 0;
let trail = [], scanPreview = null;
let fusionTracking = false;
let currentQuaternion = null;
let mapPrior = null, pickingPrior = false, priorDataset = '';
let view3d = true;
$('view-3d').onclick = () => { view3d=!view3d; finishPick(); baseMap(); };
$('settings-open').onclick = () => $('settings-dialog').showModal();
for (const id of ['settings-close','settings-done']) $(id).onclick = () => $('settings-dialog').close();
$('quality-open').onclick = () => $('quality-dialog').showModal();
$('quality-close').onclick = () => $('quality-dialog').close();
$('scan-visible').onchange = send;
$('pick-mode').onclick = () => pickingPrior ? finishPick() : beginPick();
$('pick-prior').onclick = beginPick;
$('prior-done').onclick = finishPick;
$('prior-clear').onclick = () => {
    mapPrior=null;pickingPrior=false;$('initial-mode').value='gnss';
    clearPriorValues();
    $('initial-position').hidden=true;sendPrior();buttons();
};
$('prior-apply').onclick = () => {
    if (job) $('relocalize').click(); else $('run').click();
};
window.addEventListener('keydown',event=>{if(event.key==='Escape' && pickingPrior)finishPick();});
function beginPick() {
    if (!$('maps').value || busy) return;
    $('initial-mode').value='manual';$('initial-position').hidden=false;
    if (view3d) {view3d=false;baseMap();}
    pickingPrior=true;$('settings-dialog').close();sendPrior();buttons();
}
function finishPick() {pickingPrior=false;sendPrior();buttons();}
function clearPriorValues() {
    for (const axis of 'xyz') $('initial-'+axis).value='';
    $('initial-yaw').value='0';$('search-radius').value='';
}
function sendPrior() {
    const manual=$('initial-mode').value==='manual';
    $('map').contentWindow?.postMessage({type:'localization-prior',editing:pickingPrior,prior:manual?mapPrior:null},location.origin);
    $('prior-overlay').hidden=!pickingPrior && !(manual && mapPrior);
    const summary=mapPrior ? `E ${mapPrior.position[0].toFixed(2)} m　N ${mapPrior.position[1].toFixed(2)} m　朝向 ${mapPrior.yaw_deg.toFixed(1)}°　半径 ${mapPrior.radius_m.toFixed(1)} m` : '尚未选点';
    $('prior-map-summary').textContent=summary;
    $('prior-settings-summary').textContent=summary+(mapPrior?.height_source?' · '+mapPrior.height_source:'');
    $('pick-mode').textContent=pickingPrior?'完成选点':'地图选点';
    $('pick-mode').setAttribute('aria-pressed',String(pickingPrior));
    $('prior-done').hidden=!pickingPrior;
}
$('initial-z').onchange = () => {
    if (!mapPrior || !$('initial-z').value.trim() || !Number.isFinite(Number($('initial-z').value))) return;
    mapPrior.position[2]=Number($('initial-z').value);mapPrior.height_source='手动调整高程';sendPrior();
};
window.addEventListener('message',event=>{
    if (event.origin!==location.origin || event.source!==$('map').contentWindow) return;
    if (event.data?.type==='localization-ready') {sendPrior();return;}
    if (event.data?.type==='localization-prior-cancel') {finishPick();return;}
    if (event.data?.type!=='localization-prior-selected' || !pickingPrior) return;
    const prior=event.data.prior;
    if (prior && (!Array.isArray(prior.position) || prior.position.length!==3 ||
        !prior.position.every(Number.isFinite) || !Number.isFinite(prior.yaw_deg) ||
        !Number.isFinite(prior.radius_m) || prior.radius_m<0 || prior.radius_m>50)) return;
    mapPrior=prior;
    if (prior) {
        for (const [i,axis] of [...'xyz'].entries()) $('initial-'+axis).value=String(prior.position[i]);
        $('initial-yaw').value=String(prior.yaw_deg);$('search-radius').value=String(prior.radius_m);
    }
    sendPrior();buttons();
});
async function api(path, options) {
    const response = await fetch(path, options);
    if (!response.ok) throw Error((await response.json()).detail || '读取失败');
    return response.json();
}
function options(select, items) {
    select.replaceChildren(...items.map(item => new Option(item.label, item.id)));
}
function pause() {
    clearInterval(timer); timer = null; $('play').textContent = '播放';
}
function send() {
    const scan = $('scan-visible').checked ? scanPreview : null;
    $('scan-legend').hidden = !scan;
    if (scan) $('scan-legend').textContent = (scan.accepted ? '绿色 · 已通过配准的扫描' : '橙色 · 未通过检查的候选扫描') + ' · ' + scan.points.length + ' 点 · ' + scan.bag_s.toFixed(2) + ' s';
    const valid = $('mode').value !== 'ndt' || fusionTracking;
    $('map').contentWindow?.postMessage({type:'localization-position', xyz:valid?current:null,
        quaternion:valid?currentQuaternion:null, trail:valid?trail:[], scan}, location.origin);
}
function showTime(t = Number($('time').value)) {
    $('stamp').textContent = t.toFixed(2) + ' / ' + duration.toFixed(2) + ' s';
    let lo = 0, hi = rows.length;
    while (lo < hi) {
        const mid = Math.floor((lo + hi)/2);
        if (rows[mid][0] <= t) lo = mid + 1;
        else hi = mid;
    }
    const sample = rows[lo - 1];
    current = sample?.[2] || null;
    currentQuaternion = sample?.[3] || null;
    // Keep invalid fixes as breaks and reduce stationary jitter in the displayed line.
    trail = [];
    let segment = [];
    for (let i = 0; i < lo; i++) {
        const point = rows[i][2];
        if (!point) { segment = []; continue; }
        if (!segment.length) trail.push(segment);
        const last = segment.at(-1);
        if (!last || i === lo - 1 || Math.hypot(point[0]-last[0], point[1]-last[1]) >= .2) {
            segment.push(point);
        }
    }
    $('pos').textContent = current ? current.map((v,i) => 'XYZ'[i] + ' ' + v.toFixed(2) + ' m').join('　') : '当前无有效定位';
    $('detail').textContent = sample ? sample[1] + ' · 最近采样 ' + sample[0].toFixed(2) + ' s · 距当前 ' + (t-sample[0]).toFixed(2) + ' s' : '';
    send();
}
function resetSamples() {
    pause(); version++; rows = []; scanPreview = null;
    $('time').min = 0; $('time').max = duration;
    $('time').disabled = $('play').disabled = true;
    showTime();
}
function baseMap() {
    const dataset = $('maps').value;
    if (dataset!==priorDataset) {
        mapPrior=null;pickingPrior=false;priorDataset=dataset;
        clearPriorValues();
        if ($('initial-mode').value==='manual') $('initial-mode').value='gnss';
        $('initial-position').hidden=true;
    }
    $('map-label').textContent = $('maps').selectedOptions[0]?.textContent || '请选择地图';
    $('view-3d').setAttribute('aria-pressed', String(view3d));
    $('view-3d').textContent = view3d ? '切换 2D 地图' : '切换 3D 点云';
    $('sat').disabled=view3d;
    if (view3d && dataset) {
        $('map').src='/pointcloud.html?localization=1&dataset='+encodeURIComponent(dataset);
        return;
    }
    $('map').src = dataset ? '/atlas/' + encodeURIComponent(dataset) + '/index.html?localization=1&view=' + ($('sat').checked?'satellite':'local') : 'about:blank';
    sendPrior();
}
function selectedLidars() {
    return sensors.slice(0,4).filter(select => !select.parentElement.hidden).map(select => select.value);
}
function inputsReady() {
    const lidars = selectedLidars();
    return Boolean(bag && $('maps').value && $('topic').value && sensors[4].value &&
        [1,4].includes(lidars.length) && lidars.every(Boolean) && new Set(lidars).size === lidars.length);
}
async function positions() {
    resetSamples();
    const id = version;
    const fused = $('mode').value === 'ndt';
    $('fusion').hidden = !fused;
    $('run').hidden = !fused;
    $('run').disabled = !inputsReady();
    if (fused) {
        $('play').textContent = '播放 bag';
        $('time').disabled = !bag;
        $('status').textContent = bag ? '使用定位 bag 的 GNSS 或手动坐标初始化，请设置车辆初始朝向' : '请选择 bag';
        return;
    }
    if (!bag || !$('maps').value || !$('topic').value) return;
    $('status').textContent = '正在读取所选 topic…';
    try {
        const data = await api('/api/localization/positions?' + new URLSearchParams({directory:bag,topic:$('topic').value,dataset:$('maps').value}));
        if (id !== version) return;
        rows = data.samples;
        $('health-state').textContent = 'GNSS 天线回放';
        $('health-state').dataset.state = 'gnss';
        $('quality-summary').textContent = '显示 GNSS 观测位置';
        if (rows.length && Number($('time').value) === 0) {
            const first = rows.find(sample => sample[2]);
            if (first) $('time').value = Math.min(duration, Math.ceil(first[0]*100)/100);
        }
        $('status').textContent = rows.length ? '地图原点 ' + data.origin.latitude + '°, ' + data.origin.longitude + '°' : 'topic 无采样';
        $('time').disabled = $('play').disabled = !rows.length;
        showTime();
    } catch(e) { if (id === version) $('status').textContent = e.message; }
}
async function inspect() {
    const id = ++inspection;
    resetSamples(); bag = ''; options($('topic'), []);
    $('run').disabled = true;
    sensors.forEach(select => options(select, []));
    const directory = $('bag').value.trim();
    $('status').textContent = '正在读取 bag…';
    try {
        const info = await api('/api/localization/bag?' + new URLSearchParams({directory}));
        if (id !== inspection) return;
        bag = directory; duration = info.duration;
        $('time').max = duration; $('time').value = 0;
        options($('topic'), info.topics.map(name => ({id:name,label:name})));
        sensors.forEach((select, i) => {
            select.parentElement.hidden = info.lidars.length === 1 && i > 0 && i < 4;
            select.parentElement.firstChild.textContent = i === 4 ? 'IMU ' :
                (info.lidars.length === 1 ? '合并点云 ' : '雷达 ' + (i+1) + ' ');
            const names = i === 4 ? info.imus : info.lidars;
            options(select, names.map(name => ({id:name,label:name})));
            const preferred = i === 4 ? '/imu/data' : '/point_cloud_hasco' + (i+1);
            select.value = names.includes(preferred) ? preferred : names[i === 4 ? 0 : i] || '';
        });
        if (info.topics.includes('/gnss/fix_fixed')) $('topic').value = '/gnss/fix_fixed';
        $('status').textContent = info.topics.length ? '请选择 Autoware 地图' : 'bag 内没有 NavSatFix topic';
        await positions();
    } catch(e) { if (id === inspection) $('status').textContent = e.message; }
}
async function maps(selected) {
    const items = await api('/api/localization/maps');
    options($('maps'), items);
    if (selected) $('maps').value = selected;
    baseMap();
}
$('bagForm').onsubmit = e => { e.preventDefault(); inspect(); };
$('browse').onclick = async () => {
    const picker = parent.pywebview?.api;
    if (!picker) { $('bag').focus(); $('status').textContent='请粘贴 bag 文件夹的完整路径，再点击读取 bag'; return; }
    const path = await picker.choose_directory('bags');
    if (path) { $('bag').value = path; inspect(); }
};
$('import').onclick = async () => {
    $('importForm').style.display='grid'; $('dir').focus();
    if (parent.pywebview?.api) {
        const path = await parent.pywebview.api.choose_directory('maps');
        if (path) { $('dir').value=path; $('importForm').requestSubmit(); }
    }
};
$('importForm').onsubmit = async e => {
    e.preventDefault();
    try {
        const result = await api('/api/datasets/import',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({directory:$('dir').value.trim()})});
        await maps(result.id); $('importForm').style.display='none'; await positions();
    } catch(error) { $('status').textContent=error.message; }
};
$('maps').onchange = () => { baseMap(); positions(); };
$('topic').onchange = positions;
$('sat').onchange = baseMap;
$('play').onclick = () => {
    if ($('mode').value === 'ndt') {
        interact(async () => {
            const target = Number($('time').value);
            if (!job) return;
            if (phase === 'ready' && Math.abs(target - nodeStart) > .01) {
                await stopNodes();
                await startNodes(target);
            }
            const action = phase === 'playing' ? 'pause' : 'play';
            await command(action, target);
            await waitFor(action === 'pause' ? 'paused' : 'playing');
        });
        return;
    }
    if (timer) { pause(); return; }
    const end = Number($('time').max);
    if (Number($('time').value) >= end - .01) $('time').value = $('time').min;
    lastTick = performance.now(); $('play').textContent='暂停';
    timer = setInterval(() => {
        const now=performance.now(), t=Number($('time').value)+(now-lastTick)/1000;
        lastTick=now; $('time').value=Math.min(t,end); showTime();
        if (t >= end) pause();
    },80);
};
window.addEventListener('message',e=>{
    if (e.origin===location.origin && e.source===$('map').contentWindow && e.data?.type==='localization-ready') send();
});
const sensors = ['雷达 1','雷达 2','雷达 3','雷达 4','IMU'].map(name => {
    const label = document.createElement('label');
    const select = document.createElement('select');
    label.append(name + ' ', select);
    $('sensors').append(label);
    select.onchange = positions;
    return select;
});
$('mode').onchange = positions;
$('initial-mode').onchange = () => {
    const manual = $('initial-mode').value === 'manual';
    $('initial-position').hidden = !manual;
    for (const axis of 'xyz') $('initial-' + axis).required = manual;
    if (!manual) {pickingPrior=false;clearPriorValues();}
    sendPrior();
    buttons();
};
$('bag').oninput = () => {
    inspection++;
    bag = '';
    resetSamples();
    $('run').disabled = true;
    $('status').textContent = '请点击读取 bag';
};
let job = '', phase = '', busy = false, dragging = false, nodeStart = 0, manualAllowed = false;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const path = () => '/api/localization/jobs/' + job;
const command = (action, target = 0) => api(path() + '/' + action + '?position=' + encodeURIComponent(target), {method:'POST'});

function buttons() {
    const locked = busy || Boolean(job);
    for (const control of document.querySelectorAll('#bagForm input,#bagForm button,#sensors select,#mode,#topic,#maps,#import,#importForm button')) control.disabled = locked;
    for (const control of document.querySelectorAll('#fusion input,#initial-mode')) control.disabled = busy;
    $('relocalize').disabled = busy || !job || ($('initial-mode').value === 'manual' && !manualAllowed);
    $('run').disabled = busy || (!job && !inputsReady());
    $('run').textContent = job ? '停止定位节点' : '启动定位节点';
    $('play').disabled = busy || !job || phase === 'loading';
    $('play').textContent = phase === 'playing' ? '暂停 bag' : '播放 bag';
    $('time').disabled = busy || !bag;
    $('pick-mode').disabled=busy || !$('maps').value || $('mode').value!=='ndt';
    $('pick-prior').disabled=busy;
    $('prior-apply').disabled=busy || !mapPrior || (job ? !manualAllowed : !inputsReady());
    $('prior-apply').textContent=job?'提交手动重定位':'使用此初值启动';
}
async function interact(action) {
    if (busy) return;
    busy = true;
    buttons();
    try { await action(); }
    catch (error) { $('status').textContent = error.message; }
    finally { busy = false; buttons(); }
}
async function refreshJob() {
    const id = job;
    const data = await api(path());
    if (id !== job) return;
    scanPreview = data.scan || null;
    fusionTracking = ['tracking','degraded'].includes(data.health?.state) && Boolean(data.latest) && Boolean(data.health?.quality?.accepted);
    displayHealth(data);
    send();
    if (data.state !== 'running') {
        phase = data.state;
        job = '';
        if (phase === 'failed') throw Error(data.error);
        if (phase === 'done' && data.samples) {
            rows = data.samples;
            showTime();
        }
        $('status').textContent = phase === 'done' ? 'bag 已播完' : '定位节点已停止';
        return;
    }
    phase = data.phase;
    manualAllowed = Boolean(data.manual_relocalization?.allowed);
    $('gnss-state').textContent = data.manual_relocalization?.reason || '';
    if (!dragging && (data.clock != null || data.latest)) {
        if (data.latest && (!rows.length || data.latest[0] > rows.at(-1)[0])) rows.push(data.latest);
        const t = Math.max(data.clock, data.latest?.[0] ?? 0);
        $('time').value = t;
        showTime(t);
    }
    const labels = {loading:'正在启动定位节点',ready:'定位节点已就绪，可以播放 bag',playing:'正在播放 bag',paused:'bag 已暂停'};
    if (phase === 'playing' && !data.latest) {
        $('pos').textContent = data.clock == null ? '等待 bag 时钟 /clock' : '等待融合位姿 /localization/ekf';
    }
    if (!fusionTracking) {
        $('pos').textContent = data.health?.state === 'lost' || data.health?.state === 'relocalizing'
            ? '定位丢失 · 等待重新确认' : '尚未建立有效定位';
    }
    $('status').textContent = labels[phase];
}
async function waitFor(expected) {
    while (job) {
        await refreshJob();
        if (phase === expected || !job) break;
        await delay(300);
    }
}
function initialSettings() {
    if ($('initial-mode').value==='manual' && !mapPrior) throw Error('请先在地图上选择初始位置');
    if (!$('initial-yaw').value.trim()) throw Error('请填写初始朝向');
    if ($('initial-mode').value === 'manual' && [...'xyz'].some(axis => !$('initial-' + axis).value.trim())) {
        throw Error('请填写完整的 E、N 和高程坐标');
    }
    const initialPosition = $('initial-mode').value === 'manual'
        ? [...'xyz'].map(axis => Number($('initial-' + axis).value)) : null;
    if (!$('fusion').reportValidity()) throw Error('请填写有效的初始化参数');
    return {initial_yaw_deg:Number($('initial-yaw').value),initial_position:initialPosition,
        search_radius_m:$('search-radius').value.trim() ? Number($('search-radius').value) : null};
}
async function startNodes(target) {
    $('status').textContent = '正在启动定位节点…';
    const result = await api('/api/localization/jobs', {method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({directory:bag,dataset:$('maps').value,lidars:selectedLidars(),
            imu:sensors[4].value,topic:$('topic').value,start:target,
            ...initialSettings()})});
    nodeStart = target;
    job = result.id;
    phase = 'loading';
    rows = [];
    scanPreview = null;
    pickingPrior=false;sendPrior();
    $('settings-dialog').close();
    $('time').value = target;
    showTime();
    await waitFor('ready');
}
async function relocalizeAt(target, useGnss = false) {
    const prior = initialSettings();
    if (useGnss) prior.initial_position = null;
    const action = prior.initial_position ? 'manual-relocalize' : 'relocalize';
    const result = await api(path() + '/' + action, {method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({start:target,...prior})});
    job = result.id; phase = 'loading'; nodeStart = target; rows = []; scanPreview = null;
    pickingPrior=false;sendPrior();
    $('settings-dialog').close();
    $('time').value = target;
    showTime();
    await waitFor('ready');
}
$('relocalize').onclick = () => interact(async () => {
    const resume = phase === 'playing';
    const target = Number($('time').value);
    await relocalizeAt(target);
    if (resume) { await command('play', target); await waitFor('playing'); }
});
async function stopNodes() {
    $('status').textContent = '正在停止定位节点…';
    await command('stop');
    await waitFor('stopped');
}
$('fusion').onsubmit = event => {
    event.preventDefault();
    interact(() => job ? stopNodes() : startNodes(Number($('time').value)));
};
$('time').oninput = () => {
    dragging = true;
    lastTick = performance.now();
    showTime();
};
$('time').onpointerup = () => { dragging = false; };
$('time').onchange = () => {
    dragging = false;
    if (!job || busy || phase === 'ready') return;
    const target = Number($('time').value);
    const resume = phase === 'playing';
    interact(async () => {
        await relocalizeAt(target, true);
        if (resume) {
            await command('play', target);
            await waitFor('playing');
        }
    });
};
async function pollJob() {
    if (job && !busy) {
        try { await refreshJob(); }
        catch (error) { $('status').textContent = error.message; }
        if (!busy) buttons();
    }
    setTimeout(pollJob, 500);
}
pollJob();
window.addEventListener('pagehide', () => {
    if (job) navigator.sendBeacon(path() + '/stop');
});
try {
    await maps();
    const defaults = await api('/api/default-paths');
    if (!$('bag').value) $('bag').value = defaults.bags;
    $('dir').value = defaults.maps;
} catch(e) { $('status').textContent = e.message; }
