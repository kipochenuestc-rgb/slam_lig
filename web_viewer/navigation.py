"""Navigation maps and ordered station missions, stored in local SQLite."""
import json
import math
import sqlite3
import subprocess
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from projection import _pcd_sample
from real_localization import ROOT, docker, keep_host_alive

router=APIRouter(prefix='/api/navigation')
DB=ROOT/'data/navigation.sqlite3'
mission_lock=threading.Lock()
mission_process=None
drafts={}

@contextmanager
def db():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON')
    c.executescript('''CREATE TABLE IF NOT EXISTS navigation_maps (
    id TEXT PRIMARY KEY,name TEXT NOT NULL,pointcloud_path TEXT NOT NULL,hdmap_path TEXT NOT NULL,
    scan_snapshot TEXT NOT NULL DEFAULT '{}',updated_at REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS stations(id TEXT PRIMARY KEY,map_id TEXT NOT NULL REFERENCES navigation_maps(id) ON DELETE CASCADE,
    name TEXT NOT NULL,x REAL NOT NULL,y REAL NOT NULL,z REAL NOT NULL,yaw REAL NOT NULL,position INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS navigation_tasks(id TEXT PRIMARY KEY,map_id TEXT NOT NULL REFERENCES navigation_maps(id),
    name TEXT NOT NULL,station_ids TEXT NOT NULL,created_at REAL NOT NULL);''')
    columns={r[1] for r in c.execute('PRAGMA table_info(navigation_maps)')}
    for column in ('folder_path','projector_path'):
        if column not in columns:c.execute(f"ALTER TABLE navigation_maps ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    try:
        with c:yield c
    finally:c.close()

def origin(request):
    if request.headers.get('origin')!=str(request.base_url).rstrip('/'):raise HTTPException(403,'请从本机页面操作')

def map_record(ident):
    if ident in drafts:return drafts[ident]
    with db() as c:
        row=c.execute('SELECT * FROM navigation_maps WHERE id=?',(ident,)).fetchone()
        if not row:raise HTTPException(404,'导航地图不存在')
        result=dict(row);result['scan_snapshot']=json.loads(result['scan_snapshot'])
        result['stations']=[dict(r) for r in c.execute('SELECT * FROM stations WHERE map_id=? ORDER BY position',(ident,))]
        return result

def map_file(value,suffix):
    if not isinstance(value,str) or not value:raise HTTPException(400,'请选择地图文件')
    p=Path(value).resolve()
    if p.suffix.lower()!=suffix or not p.is_file():
        raise HTTPException(400,'地图文件不存在或类型不正确')
    return str(p)

def folder_record(value):
    folder=Path(value).resolve()
    if not folder.is_dir():raise HTTPException(400,'请选择有效的 Autoware 地图文件夹')
    cloud=folder/'pointcloud_map.pcd';hdmap=folder/'lanelet2_map.osm';projector=folder/'map_projector_info.yaml'
    if not hdmap.exists() and (folder/'lanelet2_maps.osm').is_file():hdmap=folder/'lanelet2_maps.osm'
    if not all(p.is_file() for p in (cloud,hdmap,projector)):
        raise HTTPException(400,'文件夹必须包含 pointcloud_map.pcd、lanelet2_map.osm（或 lanelet2_maps.osm）和 map_projector_info.yaml')
    import yaml
    config=yaml.safe_load(projector.read_text(encoding='utf-8-sig'))
    if not isinstance(config,dict) or not config.get('projector_type'):raise HTTPException(400,'投影文件缺少 projector_type')
    try:ET.parse(hdmap)
    except ET.ParseError:raise HTTPException(400,'OSM 文件格式无效')
    return {'folder_path':str(folder),'pointcloud_path':str(cloud),'hdmap_path':str(hdmap),'projector_path':str(projector)}

@router.post('/import-folder')
async def import_folder(request:Request):
    origin(request);data=await request.json();record=folder_record(data.get('folder_path',''))
    ident='draft-'+str(uuid.uuid4())
    result={**record,'id':ident,'name':Path(record['folder_path']).name,'stations':[],'scan_snapshot':{},'draft':True}
    if len(drafts)>=32:drafts.pop(next(iter(drafts)))
    drafts[ident]=result
    return result

@router.get('/files')
def files():
    root=ROOT/'maps'
    return {'pointcloud':[str(p) for p in root.rglob('*.pcd')], 'hdmap':[str(p) for p in root.rglob('*.osm')]}

@router.get('/maps')
def maps():
    with db() as c:return [dict(r) for r in c.execute('SELECT id,name,pointcloud_path,hdmap_path,updated_at FROM navigation_maps ORDER BY updated_at DESC')]

@router.get('/maps/{ident}')
def get_map(ident:str):return map_record(ident)

@router.post('/maps')
async def save_map(request:Request):
    origin(request);data=await request.json();old_id=data.get('id');ident=old_id if old_id and not old_id.startswith('draft-') else str(uuid.uuid4())
    if old_id and not old_id.startswith('draft-'):
        existing=map_record(old_id)
        # 编辑数据库地图只能修改名称与站点，不替换来源文件。
        for key in ('folder_path','pointcloud_path','hdmap_path','projector_path'):
            data[key]=existing.get(key,'')
    name=str(data.get('name','')).strip()
    if not name or len(name)>100:raise HTTPException(400,'地图名称需要 1–100 个字符')
    cloud=map_file(data.get('pointcloud_path',''),'.pcd');hdmap=map_file(data.get('hdmap_path',''),'.osm')
    folder=folder_record(data['folder_path']) if data.get('folder_path') else {'folder_path':str(Path(cloud).parent),'projector_path':''}
    if data.get('folder_path') and (cloud!=folder['pointcloud_path'] or hdmap!=folder['hdmap_path']):raise HTTPException(400,'地图文件必须来自所导入的同一文件夹')
    stations=data.get('stations',[])
    if not isinstance(stations,list) or len(stations)>1000:raise HTTPException(400,'站点列表无效')
    validated=[];ids=set()
    for index,s in enumerate(stations):
        try:
            values=[float(s[k]) for k in ('x','y','z','yaw')]
            station_id=str(s.get('id') or uuid.uuid4());label=str(s['name']).strip()
            if not all(math.isfinite(v) for v in values) or not label or station_id in ids:raise ValueError()
            ids.add(station_id);validated.append((station_id,ident,label,*values,index))
        except (KeyError,TypeError,ValueError):raise HTTPException(400,'站点名称、坐标或朝向无效')
    snapshot=live()
    with db() as c:
        c.execute('INSERT INTO navigation_maps (id,name,pointcloud_path,hdmap_path,scan_snapshot,updated_at,folder_path,projector_path) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,pointcloud_path=excluded.pointcloud_path,hdmap_path=excluded.hdmap_path,scan_snapshot=excluded.scan_snapshot,updated_at=excluded.updated_at,folder_path=excluded.folder_path,projector_path=excluded.projector_path',
                  (ident,name,cloud,hdmap,json.dumps(snapshot),time.time(),folder['folder_path'],folder['projector_path']))
        c.execute('DELETE FROM stations WHERE map_id=?',(ident,));c.executemany('INSERT INTO stations VALUES (?,?,?,?,?,?,?,?)',validated)
    return map_record(ident)

@router.delete('/maps/{ident}')
def delete_map(ident:str,request:Request):
    origin(request)
    with db() as c:
        if c.execute('SELECT 1 FROM navigation_tasks WHERE map_id=?',(ident,)).fetchone():
            raise HTTPException(409,'该地图仍有关联任务，请保留地图或先移除任务')
        c.execute('DELETE FROM navigation_maps WHERE id=?',(ident,))
    return {'deleted':True}

@router.get('/maps/{ident}/cloud')
def cloud(ident:str):
    points,_=_pcd_sample(Path(map_record(ident)['pointcloud_path']))
    return Response(points.tobytes(),media_type='application/octet-stream')

@router.get('/maps/{ident}/lanes')
def lanes(ident:str):
    root=ET.parse(map_record(ident)['hdmap_path']).getroot();nodes={}
    for n in root.findall('node'):
        t={v.get('k'):v.get('v') for v in n.findall('tag')}
        if all(k in t for k in ('local_x','local_y','ele')):nodes[n.get('id')]=[float(t[k]) for k in ('local_x','local_y','ele')]
    ways={w.get('id'):[nodes[n.get('ref')] for n in w.findall('nd') if n.get('ref') in nodes] for w in root.findall('way')}
    return [{'role':m.get('role'),'points':ways.get(m.get('ref'),[])} for r in root.findall('relation') for m in r.findall('member') if m.get('role') in ('left','right','centerline')]

@router.get('/live')
def live():
    try:
        data=json.loads((ROOT/'runs/real-navigation/live.json').read_text())
        data['stale']=time.time()-data['received_at']>2
        return data
    except (OSError,ValueError,KeyError):return {'stale':True,'points':[],'message':'尚未收到 map 坐标系下的实时扫描，请启动定位及地图显示模块'}

@router.get('/tasks')
def tasks():
    with db() as c:
        result=[dict(r) for r in c.execute('SELECT * FROM navigation_tasks ORDER BY created_at DESC')]
    for t in result:t['station_ids']=json.loads(t['station_ids'])
    return result

@router.post('/tasks')
async def save_task(request:Request):
    origin(request);d=await request.json();m=map_record(d['map_id']);ids=d.get('station_ids',[])
    if not ids or len(ids)>200 or not set(ids)<=set(s['id'] for s in m['stations']):raise HTTPException(400,'请选择有效站点，最多 200 站')
    ident=str(uuid.uuid4());name=str(d.get('name','任务')).strip()[:100]
    with db() as c:c.execute('INSERT INTO navigation_tasks VALUES(?,?,?,?,?)',(ident,m['id'],name,json.dumps(ids),time.time()))
    return {'id':ident}

@router.get('/mission')
def mission():
    try:
        data=json.loads((ROOT/'runs/navigation-mission/status.json').read_text())
        if data.get('state') in ('running','planning') and time.time()-data.get('received_at',0)>5:
            data.update(state='unknown',message='任务状态超时，请检查节点；不要重复启动')
        return data
    except (OSError,ValueError):return {'state':'idle','message':'尚未运行任务'}

@router.post('/tasks/{ident}/run')
def run_task(ident:str,request:Request):
    global mission_process
    origin(request)
    with mission_lock:
        if mission_process and mission_process.poll() is None:raise HTTPException(409,'已有任务正在执行')
        if mission().get('state') in ('running','planning','unknown'):
            raise HTTPException(409,'已有任务运行或状态未确认，请先停止原任务')
        with db() as c:row=c.execute('SELECT * FROM navigation_tasks WHERE id=?',(ident,)).fetchone()
        if not row:raise HTTPException(404,'任务不存在')
        m=map_record(row['map_id'])
        active=(ROOT/'maps/map_20261128_164837/lanelet2_map.osm').resolve()
        if Path(m['hdmap_path']).resolve()!=active or Path(m['pointcloud_path']).resolve()!=active.with_name('pointcloud_map.pcd'):
            raise HTTPException(409,'该地图尚未接入当前实车定位/规划配置，请先切换实车地图配置；不会在另一张地图上行驶')
        lookup={s['id']:s for s in m['stations']}
        try:stations=[lookup[s] for s in json.loads(row['station_ids'])]
        except KeyError:raise HTTPException(409,'站点已被删除，请重建任务')
        from real_system import planning_status,manual_lock
        current=planning_status()
        if manual_lock.locked() or not current.get('inputs_ready'):raise HTTPException(409,'请断开手动控制并确认定位和底盘就绪')
        if current.get('autonomous_enabled'):raise HTTPException(409,'请先停止当前自动行驶')
        folder=ROOT/'runs/navigation-mission';folder.mkdir(parents=True,exist_ok=True)
        (folder/'stop').unlink(missing_ok=True)
        (folder/'input.json').write_text(json.dumps({'task_id':ident,'stations':stations}))
        (folder/'status.json').write_text(json.dumps({'state':'planning','message':'正在连接规划服务','received_at':time.time()}))
        keep_host_alive()
        with (folder/'runner.log').open('w') as log:
            mission_process=subprocess.Popen(['wsl.exe','-d','Ubuntu-24.04','--exec','docker','exec','-e','ADTOOLBOX_PROFILE=localization','adtoolbox-real-planning','bash','/project/docker/entrypoint.sh','python3','-u','/project/autoware/real/navigation_mission.py'],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    return mission()

@router.post('/mission/stop')
def stop(request:Request):
    origin(request);folder=ROOT/'runs/navigation-mission';folder.mkdir(parents=True,exist_ok=True);(folder/'stop').touch()
    from real_system import autonomous_action
    return autonomous_action('stop',request)
