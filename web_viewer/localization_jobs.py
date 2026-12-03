"""Launch an isolated fixed-map localization replay in ROS 2 Jazzy."""
import csv
import json
import os
from pathlib import Path
import subprocess
import threading
import uuid

import yaml
from fastapi import HTTPException
from pydantic import BaseModel, Field

from localization_view import bag_info

ROOT = Path(__file__).resolve().parents[1]
JOBS = ROOT / 'runs' / 'localization'
lock = threading.Lock()
active = None


class Replay(BaseModel):
    directory: str
    dataset: str
    lidars: list[str] = Field(min_length=1, max_length=4)
    imu: str
    topic: str
    start: float = Field(default=0, ge=0, allow_inf_nan=False)
    duration: float | None = Field(default=None, gt=0, allow_inf_nan=False)


def linux(path):
    if os.name != 'nt':
        return str(path)
    if len(path.drive) != 2:
        raise ValueError('请选择 WSL 可访问的本地盘符目录')
    return '/mnt/' + path.drive[0].lower() + '/' + '/'.join(path.parts[1:])


def launch(replay, folder):
    global active
    run = folder.parent.parent
    required = ['run_status.json', 'gnss_alignment.json', 'map/SurfMap.pcd',
                'map/transformations.pcd', 'trajectory.csv', 'params_from_tf.yaml']
    if folder.parent.name != 'exports' or not all((run/file).is_file() for file in required):
        raise ValueError('融合定位需要选择保留建图轨迹及 SurfMap 的 ADToolBox 导出地图')
    bag = Path(replay.directory).resolve()
    if json.loads((run/'run_status.json').read_text())['bag'] != linux(bag):
        raise ValueError('首帧使用建图轨迹初始化，请选择该地图对应的原始 bag')
    params = yaml.safe_load((run/'params_from_tf.yaml').read_text())['/**']['ros__parameters']
    if params.get('lidarFrame') != 'base_link':
        raise ValueError('请选择以 base_link 为基准建图的地图')
    info = bag_info(bag)
    topics = [*replay.lidars, replay.imu, replay.topic]
    if (len(replay.lidars) not in {1, 4} or len(set(topics)) != len(topics)
            or not set(replay.lidars) <= set(info['lidars'])
            or replay.imu not in info['imus'] or replay.topic not in info['topics']):
        raise ValueError('请选择一路合并点云或四路独立点云，以及 IMU 和 NavSatFix')
    if replay.start >= info['duration']:
        raise ValueError('开始时刻超出 bag 时长')
    with lock:
        if active and active.poll() is None:
            raise HTTPException(409, '已有融合定位任务正在运行')
        job = JOBS / uuid.uuid4().hex
        job.mkdir(parents=True)
        settings = {**replay.model_dump(), 'map_run': linux(run)}
        (job/'request.json').write_text(json.dumps(settings))
        prefix = ['wsl.exe','-d','Ubuntu-24.04','--exec'] if os.name == 'nt' else []
        cmd = [*prefix, 'bash', linux(ROOT/'scripts/run_web_localization.sh'), linux(job), linux(bag),
               linux(run), str(replay.start), str(min(info['duration']-replay.start, replay.duration)) if replay.duration else 'interactive', *topics]
        log = (job/'launch.log').open('wb')
        try:
            active = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                      creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        finally:
            log.close()
        threading.Thread(target=finish, args=(active, job), daemon=True).start()
    return {'id': job.name}


def finish(process, job):
    code = process.wait()
    try:
        if code:
            raise ValueError((job/'launch.log').read_text(errors='replace').strip()[-800:] or f'退出码 {code}')
        quality = [json.loads(row) for row in (job/'quality.jsonl').read_text().splitlines()]
        accepted = sum(bool(row['accepted']) for row in quality)
        if not accepted or len((job/'trajectory.csv').read_text().splitlines()) < 2:
            raise ValueError('该时段没有有效的 NDT/EKF 位姿，请查看日志或调整回放时段')
        result = dict(state='done', scans=len(quality), accepted=accepted)
    except (ValueError, OSError, KeyError) as error:
        result = dict(state='failed', error=str(error))
    if code == 0 and (job/'stop').exists():
        result = dict(state='stopped')
    temp = job/'result.tmp'
    temp.write_text(json.dumps(result))
    temp.replace(job/'result.json')


def latest_sample(job):
    # The recorder flushes each CSV line. Ignore a final line still being written.
    try:
        with (job/'trajectory.csv').open('rb') as stream:
            stream.seek(max(0, stream.seek(0, 2) - 4096))
            lines = stream.read().split(b'\n')[:-1]
    except FileNotFoundError:
        return None
    if not lines or lines[-1].startswith(b'bag_s,'):
        return None
    stamp, x, y, z, *_ = map(float, lines[-1].split(b','))
    return [stamp, 'base_link', [x, y, z]]


def status(identifier):
    job = JOBS / identifier.hex
    if not job.is_dir():
        raise HTTPException(404, '找不到定位任务')
    if not (job/'result.json').exists():
        phase = (job/'phase').read_text().strip() if (job/'phase').exists() else 'loading'
        clock = float((job/'clock').read_text()) if (job/'clock').exists() else None
        return dict(state='running', phase=phase, clock=clock, folder=str(job), latest=latest_sample(job))
    result = json.loads((job/'result.json').read_text())
    if result['state'] == 'done':
        with (job/'trajectory.csv').open() as stream:
            result['samples'] = sorted([float(r['bag_s']), 'base_link', [float(r[k]) for k in 'xyz']]
                                       for r in csv.DictReader(stream))
    return {**result, 'folder': str(job)}
