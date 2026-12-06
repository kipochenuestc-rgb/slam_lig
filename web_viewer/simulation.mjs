import {spawn} from 'node:child_process';
import {readdir, stat} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const project = fileURLToPath(new URL('../autoware/', import.meta.url));
const required = ['pointcloud_map.pcd', 'map_projector_info.yaml'];
let job = {state: 'idle'};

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
    if (req.method === 'GET') return reply(200, {maps: await catalog(), job});
    if (req.method !== 'POST') return reply(405, {error:'请求方式不支持'});
    if (![`http://localhost:${port}`, `http://127.0.0.1:${port}`].includes(req.headers.origin))
      return reply(403, {error:'请从本机工作台启动'});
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
    if (job.state === 'stopping') return reply(409, {error:'正在关闭仿真，请稍候'});
    const map = (await catalog()).find(item => item.id === url.searchParams.get('map'));
    if (!map) return reply(400, {error:'所选地图不存在或缺少仿真文件'});
    if (job.state === 'starting') return reply(409, {error:'正在启动仿真'});
    const current = {state:'starting', map:map.id, log:''};
    job = current;
    const child = spawn('wsl.exe', ['-d','Ubuntu-24.04','--cd',path.resolve(project),'--exec',
      'bash','./run-map-demo.sh',map.id], {windowsHide:true, stdio:['ignore','pipe','pipe']});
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
