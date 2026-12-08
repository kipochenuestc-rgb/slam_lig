import {spawn} from 'node:child_process';
import {readdir, stat, readFile, writeFile, rename} from 'node:fs/promises';
import {validateVehicleConfig} from './public/vehicle-config.js';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const project = fileURLToPath(new URL('../autoware/', import.meta.url));
const required = ['pointcloud_map.pcd', 'map_projector_info.yaml'];
let job = {state: 'idle'};
let commandPending = false;

async function runtimeStatus() {
  try {
    const status = JSON.parse(await readFile(path.join(project, 'runtime/status.json'), 'utf8'));
    return Date.now() / 1000 - status.updated < 4 ? status : null;
  } catch { return null; }
}

function command(action, coordinates = []) {
  return new Promise((resolve, reject) => {
    const child = spawn('wsl.exe', ['-d','Ubuntu-24.04','--cd',path.resolve(project),'--exec',
      'docker','compose','-f','compose.yaml','-f','minimal.compose.yaml','exec','-T','-u','aw',
      'planning-simulator','bash','-c','source /opt/autoware/setup.bash && python3 /minimal/control.py ' +
      [action, ...coordinates].join(' ')],
      {windowsHide:true, stdio:['ignore','pipe','pipe']});
    let output = '';
    child.stdout.on('data', data => { output = (output + data).slice(-3000); });
    child.stderr.on('data', data => { output = (output + data).slice(-3000); });
    const timer = setTimeout(() => { child.kill(); reject(Error('控制请求超时')); }, 18000);
    child.on('error', error => { clearTimeout(timer); reject(error); });
    child.on('close', code => { clearTimeout(timer); code === 0 ? resolve(output.trim()) : reject(Error(output.trim() || '控制请求失败')); });
  });
}

async function catalog() {
  const maps = [];
  for (const root of ['../maps']) {
    const directory = path.resolve(project, root);
    let entries;
    try { entries = await readdir(directory, {withFileTypes: true}); }
    catch (error) { if (error.code === 'ENOENT') continue; throw error; }
    for (const entry of entries) {
      if (!entry.isDirectory()) continue;
      const folder = path.join(directory, entry.name);
      const files = await Promise.all(required.map(file => stat(path.join(folder, file)).catch(() => null)));
      const laneletFiles = await Promise.all(['new_lanelet2_maps.osm', 'lanelet2_map.osm']
        .map(file => stat(path.join(folder, file)).catch(() => null)));
      if (files.every(file => file?.isFile()) && laneletFiles.some(file => file?.isFile())) {
        const id = root + '/' + entry.name;
        maps.push({id, label: entry.name});
      }
    }
  }
  return maps;
}

export async function simulationApi(req, res, url, port) {
  function reply(code, value) {
    res.writeHead(code, {'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store'});
    res.end(JSON.stringify(value));
  }
  try {
    if (req.method === 'GET' && url.searchParams.get('action') === 'vehicle') {
      let source = 'vehicle.selected.json';
      let contents;
      try { contents = await readFile(path.join(project, 'minimal', source), 'utf8'); }
      catch (error) {
        if (error.code !== 'ENOENT') throw error;
        source = 'vehicle.sample.json';
        contents = await readFile(path.join(project, 'minimal', source), 'utf8');
      }
      return reply(200, {config:validateVehicleConfig(JSON.parse(contents)), source});
    }
    if (req.method === 'GET') return reply(200, {maps: await catalog(), job, runtime: await runtimeStatus()});
    if (req.method !== 'POST') return reply(405, {error:'请求方式不支持'});
    if (![`http://localhost:${port}`, `http://127.0.0.1:${port}`].includes(req.headers.origin))
      return reply(403, {error:'请从本机工作台启动'});
    const action = url.searchParams.get('action');
    if (action === 'vehicle') {
      if (['starting', 'stopping'].includes(job.state) || commandPending) return reply(409, {error:'请等待当前操作完成'});
      commandPending = true;
      try {
        let body = '';
        for await (const chunk of req) {
          body += chunk;
          if (body.length > 32000) return reply(413, {error:'车辆配置文件过大'});
        }
        let config;
        try { config = validateVehicleConfig(JSON.parse(body)); }
        catch (error) { return reply(400, {error:error.message}); }
        const filename = path.join(project, 'minimal/vehicle.selected.json');
        await writeFile(filename + '.tmp', JSON.stringify(config, null, 2) + '\n', 'utf8');
        await rename(filename + '.tmp', filename);
        return reply(200, {config, source:'vehicle.selected.json', message:'车辆配置已保存，下次启动最小仿真时生效'});
      } finally { commandPending = false; }
    }
    if (['drive', 'park', 'initial', 'goal'].includes(action)) {
      if (['starting', 'stopping'].includes(job.state) || commandPending) return reply(409, {error:'请等待当前操作完成'});
      if (!await runtimeStatus()) return reply(409, {error:'最小仿真尚未就绪'});
      const coordinates = [];
      if (action === 'initial' || action === 'goal') {
        for (const key of ['x', 'y', 'yaw']) {
          const value = url.searchParams.get(key);
          if (value === null || value.trim() === '' || !Number.isFinite(Number(value)) || Math.abs(Number(value)) > 10000000)
            return reply(400, {error:'请输入有效的位置和朝向'});
          coordinates.push(Number(value));
        }
      }
      commandPending = true;
      try { return reply(200, {message: await command(action, coordinates)}); }
      finally { commandPending = false; }
    }
    if (url.searchParams.get('action') === 'stop') {
      if (job.state === 'stopping') return reply(202, {job});
      const current = {state:'stopping', map:job.map, log:'正在关闭仿真…\n'};
      job = current;
      const stop = spawn('wsl.exe', ['-d','Ubuntu-24.04','--cd',path.resolve(project),'--exec',
        'python3','./stop-simulation.py'], {windowsHide:true, stdio:['ignore','pipe','pipe']});
      const append = data => { current.log = (current.log + data).slice(-6000); };
      stop.stdout.on('data', append);
      stop.stderr.on('data', append);
      stop.on('error', error => { current.state = 'failed'; append(error.message); });
      stop.on('close', code => { current.state = code === 0 ? 'stopped' : 'failed'; });
      return reply(202, {job:current});
    }
    if (job.state === 'stopping' || commandPending) return reply(409, {error:'请等待当前操作完成'});
    const mode = url.searchParams.get('mode') || 'full';
    if (!['minimal', 'full'].includes(mode)) return reply(400, {error:'仿真模式无效'});
    const map = (await catalog()).find(item => item.id === url.searchParams.get('map'));
    if (!map) return reply(400, {error:'所选地图不存在或缺少仿真文件'});
    if (job.state === 'starting') return reply(409, {error:'正在启动仿真'});
    const current = {state:'starting', map:map.id, mode, log:''};
    job = current;
    const child = spawn('wsl.exe', ['-d','Ubuntu-24.04','--cd',path.resolve(project),'--exec',
      'bash','./run-map-demo.sh',map.id,mode], {windowsHide:true, stdio:['ignore','pipe','pipe']});
    const append = data => { current.log = (current.log + data).slice(-6000); };
    child.stdout.on('data', append);
    child.stderr.on('data', append);
    child.on('error', error => { if (job === current) current.state = 'failed'; append(error.message); });
    child.on('close', code => { if (job === current) current.state = code === 0 ? 'launched' : 'failed'; });
    reply(202, {job:current});
  } catch (error) {
    reply(500, {error:error.message});
  }
}
