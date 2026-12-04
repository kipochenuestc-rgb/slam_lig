"""Launch an isolated fixed-map localization replay in ROS 2 Jazzy."""
import csv
import json
import os
from pathlib import Path
import subprocess
import threading
import uuid
from math import isfinite

import yaml
from fastapi import HTTPException
from pydantic import BaseModel, Field

from localization_view import bag_info
from localization_health import localization_health, read_json, read_snapshot
from map_directory import localization_run

ROOT = Path(__file__).resolve().parents[1]
JOBS = ROOT / 'runs' / 'localization'
lock = threading.Lock()
active = None
active_job = ''


class Replay(BaseModel):
    directory: str
    dataset: str
    lidars: list[str] = Field(min_length=1, max_length=4)
    imu: str
    topic: str
    start: float = Field(default=0, ge=0, allow_inf_nan=False)
    duration: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    initial_yaw_deg: float = Field(default=0, allow_inf_nan=False)
    initial_position: list[float] | None = Field(default=None, min_length=3, max_length=3)
    search_radius_m: float | None = Field(default=None, ge=0, le=50, allow_inf_nan=False)


class Relocalize(BaseModel):
    start: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    initial_yaw_deg: float | None = Field(default=None, allow_inf_nan=False)
    initial_position: list[float] | None = Field(default=None, min_length=3, max_length=3)
    search_radius_m: float | None = Field(default=None, ge=0, le=50, allow_inf_nan=False)


def linux(path):
    if os.name != 'nt':
        return str(path)
    if len(path.drive) != 2:
        raise ValueError('请选择 WSL 可访问的本地盘符目录')
    return '/mnt/' + path.drive[0].lower() + '/' + '/'.join(path.parts[1:])


def launch(replay, folder):
    global active, active_job
    run = localization_run(folder, ROOT/'runs')
    bag = Path(replay.directory).resolve()
    if replay.initial_position is not None and not all(map(isfinite, replay.initial_position)):
        raise ValueError('初始地图坐标必须是有限数值')
    params = yaml.safe_load((run/'params_from_tf.yaml').read_text(encoding='utf-8'))['/**']['ros__parameters']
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
        (job/'request.json').write_text(json.dumps(settings), encoding='utf-8')
        prefix = ['wsl.exe','-d','Ubuntu-24.04','--exec'] if os.name == 'nt' else []
        cmd = [*prefix, 'bash', linux(ROOT/'scripts/run_web_localization.sh'), linux(job), linux(bag),
               linux(run), str(replay.start), str(min(info['duration']-replay.start, replay.duration)) if replay.duration else 'interactive', *topics]
        log = (job/'launch.log').open('wb')
        try:
            active = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                      creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            active_job = job.name
        finally:
            log.close()
        threading.Thread(target=finish, args=(active, job), daemon=True).start()
    return {'id': job.name}


def relocalize(identifier, changes, folder):
    """停止指定的活动回放，在指定时刻按新的位置先验启动定位并等待播放。"""
    job = JOBS / identifier.hex
    if not (job/'request.json').is_file():
        raise HTTPException(404, '找不到定位任务')
    settings = json.loads((job/'request.json').read_text(encoding='utf-8'))
    if changes.start is None:
        settings['start'] = float((job/'clock').read_text(encoding='utf-8')) if (job/'clock').exists() else settings['start']
    settings.update(changes.model_dump(exclude_unset=True))
    if settings.get('start') is None:
        raise ValueError('重定位起点不能为空')
    replay = Replay.model_validate(settings)
    if replay.initial_position is not None:
        permission = manual_relocalization_state(job)
        if not permission['allowed']:
            raise HTTPException(409, permission['reason'])
    if replay.initial_position is not None and not all(map(isfinite, replay.initial_position)):
        raise ValueError('初始地图坐标必须是有限数值')
    if replay.start >= bag_info(Path(replay.directory))['duration']:
        raise ValueError('开始时刻超出 bag 时长')
    with lock:
        process = active if active_job == job.name else None
        if process and process.poll() is None:
            (job/'stop').touch()
    if process and process.poll() is None:
        try:
            process.wait(timeout=45)
        except subprocess.TimeoutExpired as error:
            raise HTTPException(409, '旧定位任务仍在停止，请稍后重试') from error
    return launch(replay, folder)


def manual_relocalization_state(job):
    """仅在当前回放时钟附近收到明确的非固定解时接受手动重定位。"""
    try:
        sample = json.loads((job/'gnss_quality.json').read_text(encoding='utf-8'))
        clock = float((job/'clock').read_text(encoding='utf-8'))
        fresh = isfinite(clock) and isfinite(sample['bag_s']) and abs(clock-sample['bag_s']) <= 3
        if not fresh or type(sample['fixed']) is not bool:
            raise ValueError('GNSS 状态未更新')
    except (OSError, ValueError, KeyError, TypeError):
        return dict(allowed=False, reason='等待当前 GNSS 状态，暂不能手动重定位', fixed=None)
    if sample['fixed']:
        return dict(allowed=False, reason='当前 GNSS 为固定解，拒绝手动重定位', fixed=True)
    return dict(allowed=True, reason='当前 GNSS 为非固定解，可手动重定位', fixed=False)


def finish(process, job):
    code = process.wait()
    try:
        if code:
            detail = (job/'launch.log').read_text(encoding='utf-8', errors='replace').strip()[-800:]
            for name in ['recorder', 'ndt', 'ekf', 'frontend', 'bag', 'tf']:
                path = job/(name+'.log')
                if not path.exists():
                    continue
                tail = path.read_text(encoding='utf-8', errors='replace')[-4000:]
                if any(marker in tail for marker in ['Traceback (most recent call last)', '[FATAL]', '[ERROR]', 'terminate called', 'Segmentation fault']):
                    detail = name+'.log: '+tail.strip()[-1200:]
                    break
            raise ValueError(detail or f'退出码 {code}')
        quality = [json.loads(row) for row in (job/'quality.jsonl').read_text(encoding='utf-8').splitlines()]
        accepted = sum(bool(row['accepted']) for row in quality)
        if not accepted or len((job/'trajectory.csv').read_text(encoding='utf-8').splitlines()) < 2:
            raise ValueError('该时段没有有效的 NDT/EKF 位姿，请查看日志或调整回放时段')
        result = dict(state='done', scans=len(quality), accepted=accepted)
    except (ValueError, OSError, KeyError) as error:
        result = dict(state='failed', error=str(error))
    if code == 0 and (job/'stop').exists():
        result = dict(state='stopped')
    temp = job/'result.tmp'
    temp.write_text(json.dumps(result), encoding='utf-8')
    temp.replace(job/'result.json')


def latest_sample(job):
    # The recorder flushes each CSV line. Ignore a final line still being written.
    try:
        with (job/'trajectory.csv').open('rb') as stream:
            stream.seek(max(0, stream.seek(0, 2) - 4096))
            lines = stream.read().split(b'\n')[:-1]
    except (FileNotFoundError, PermissionError):
        return None
    if not lines or lines[-1].startswith(b'bag_s,'):
        return None
    stamp, x, y, z, *quaternion = map(float, lines[-1].split(b','))
    return [stamp, 'base_link', [x, y, z], quaternion]


def status(identifier):
    job = JOBS / identifier.hex
    if not job.is_dir():
        raise HTTPException(404, '找不到定位任务')
    result = read_json(job/'result.json')
    clock_text = read_snapshot(job/'clock').strip()
    clock = float(clock_text) if clock_text else None
    if result is None:
        phase = read_snapshot(job/'phase', 'loading').strip()
        latest = latest_sample(job)
        health = localization_health(job, phase, clock, latest)
        if (health['state'] not in {'tracking','degraded'} or not health.get('quality',{}).get('accepted')
                or (clock is not None and latest and clock-latest[0] > .5)):
            latest = None
        return dict(state='running', phase=phase, clock=clock, folder=str(job), latest=latest,
                    manual_relocalization=manual_relocalization_state(job),
                    health=health, scan=read_json(job/'scan.json'))
    if result['state'] == 'done':
        with (job/'trajectory.csv').open(encoding='utf-8', newline='') as stream:
            result['samples'] = sorted([float(r['bag_s']), 'base_link', [float(r[k]) for k in 'xyz'],
                                        [float(r[k]) for k in ['qx','qy','qz','qw']]]
                                       for r in csv.DictReader(stream))
    return {**result, 'folder': str(job),
            'health': localization_health(job, result['state'], clock, latest_sample(job)),
            'scan': read_json(job/'scan.json')}
