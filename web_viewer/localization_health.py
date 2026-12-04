"""根据实际 NDT 与 EKF 输出生成定位状态和质量摘要。"""
import json
import time
from pathlib import Path

import yaml


def read_snapshot(path, default=''):
    """Windows can briefly deny opening a snapshot during a WSL rename."""
    for attempt in range(5):
        try:
            return path.read_text(encoding='utf-8')
        except PermissionError:
            if attempt == 4:
                return default
            time.sleep(.005 * (attempt + 1))
        except FileNotFoundError:
            return default


def read_json(path):
    """读取原子更新的 JSON 文件，尚未产生数据时返回空值。"""
    try:
        return json.loads(read_snapshot(path))
    except (OSError, ValueError):
        return None


def quality_snapshot(job):
    """读取累计快照，并兼容更新前已启动任务的末条完整质量日志。"""
    snapshot = read_json(job/'quality_status.json')
    if snapshot is not None:
        return snapshot
    try:
        with (job/'quality.jsonl').open('rb') as stream:
            stream.seek(max(0, stream.seek(0, 2)-16000))
            lines = stream.read().split(b'\n')[:-1]
        latest = json.loads(lines[-1])
        request = read_json(job/'request.json')
        info = yaml.safe_load((Path(request['directory'])/'metadata.yaml').read_text(encoding='utf-8'))
        origin = info['rosbag2_bagfile_information']['starting_time']['nanoseconds_since_epoch']*1e-9
        return dict(latest=latest, bag_s=latest['stamp_s']-origin,
                    scans=None, accepted=None, consecutive_rejected=None)
    except (OSError, ValueError, IndexError, KeyError, TypeError):
        return None


def localization_health(job, phase, clock, latest):
    """结合配准接受情况和相对 bag 时钟的延迟，区分搜索、正常跟踪和丢失。"""
    snapshot = quality_snapshot(job)
    covariance = read_json(job/'pose_covariance.json')
    if covariance is not None:
        covariance['age_s'] = max(0, clock-covariance['bag_s']) if clock is not None else None
        covariance['stale'] = covariance['age_s'] is not None and covariance['age_s'] > 2
    quality = snapshot.get('latest') if snapshot else None
    pose_age = max(0, clock-latest[0]) if clock is not None and latest else None
    ndt_age = max(0, clock-snapshot['bag_s']) if clock is not None and snapshot else None
    accepted_stamp = snapshot.get('last_accepted_bag_s') if snapshot else None
    accepted_age = max(0, clock-accepted_stamp) if clock is not None and accepted_stamp is not None else None
    uncertain = bool(covariance and covariance.get('valid') and
                     covariance.get('horizontal_sigma_major_m', 0) > 2.0)
    if phase in {'failed', 'stopped', 'done', 'loading', 'ready'}:
        state = phase
    elif quality is None:
        state = 'waiting_scan'
    elif quality.get('initialized') is False:
        state = 'confirming' if quality.get('confirmation_count', 0) else ('relocalizing' if snapshot.get('accepted', 0) else 'searching')
    elif not latest:
        state = 'waiting_fusion' if quality.get('accepted') else 'searching'
    elif (pose_age is not None and pose_age > 2) or (ndt_age is not None and ndt_age > 2):
        state = 'lost'
    elif uncertain or (accepted_age is not None and accepted_age > 2):
        state = 'lost'
    else:
        state = ('degraded' if quality.get('relaxed') else 'tracking') if quality.get('accepted') else 'degraded'
    reasons = list(quality.get('rejection_reasons', [])) if quality else []
    if uncertain:
        reasons.append('fusion_uncertainty')
    if accepted_age is not None and accepted_age > 2:
        reasons.append('no_recent_accepted_pose')
    if quality and not quality.get('accepted') and not reasons:
        if quality.get('fitness_m2', 0) >= quality.get('fitness_limit_m2', .3):
            reasons.append('fitness_limit')
        if quality.get('inlier_fraction', 1) <= quality.get('inlier_limit', .75):
            reasons.append('low_inlier_fraction')
        if quality.get('correction_m', 0) >= 2:
            reasons.append('translation_limit')
    return dict(state=state, paused=phase == 'paused', quality=quality,
                gnss=read_json(job/'gnss_quality.json'),
                covariance=covariance,
                scans=snapshot.get('scans') if snapshot else None,
                accepted=snapshot.get('accepted') if snapshot else None,
                consecutive_rejected=snapshot.get('consecutive_rejected') if snapshot else None,
                pose_age_s=pose_age, ndt_age_s=ndt_age, accepted_pose_age_s=accepted_age,
                rejection_reasons=reasons,
                initialization=read_json(job/'initialization.json'))
