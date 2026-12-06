"""使用定位录制的 GNSS 或手动地图坐标构造 NDT 首帧先验。"""
import json
import math
from pathlib import Path

import numpy as np
import yaml

from gnss_core import LocalENU


def first_fix(bag, topic, start):
    """读取回放起点后五秒内的首条有效 GNSS，使用录包时间选择窗口。"""
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from sensor_msgs.msg import NavSatFix

    metadata = yaml.safe_load((bag/'metadata.yaml').read_text(encoding='utf-8'))['rosbag2_bagfile_information']
    target = metadata['starting_time']['nanoseconds_since_epoch'] + int(start * 1e9)
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(bag), storage_id=metadata['storage_identifier']),
                rosbag2_py.ConverterOptions('', ''))
    reader.set_filter(rosbag2_py.StorageFilter(topics=[topic]))
    reader.seek(target)
    while reader.has_next():
        _, raw, stamp = reader.read_next()
        if stamp > target + 5_000_000_000:
            break
        if stamp < target:
            continue
        fix = deserialize_message(raw, NavSatFix)
        llh = [fix.longitude, fix.latitude, fix.altitude]
        if (fix.status.status >= 0 and np.isfinite(llh).all()
                and abs(llh[0]) <= 180 and abs(llh[1]) < 90):
            return dict(llh=llh, status=int(fix.status.status),
                        covariance_type=int(fix.position_covariance_type),
                        horizontal_variance=max(float(fix.position_covariance[0]),
                                                float(fix.position_covariance[4])))
    raise ValueError('回放起点后五秒内没有有效 GNSS，请调整起点或填写初始地图坐标')


def initial_pose(settings, geometry, bag, fix=None):
    """将导出地图的 ENU 坐标与朝向转为建图本地坐标，并补偿 GNSS 杆臂。"""
    from scipy.spatial.transform import Rotation
    alignment = json.loads((Path(settings['map_run'])/'gnss_alignment.json').read_text(encoding='utf-8'))
    rotation = np.asarray(alignment['enu_to_map_rotation'])
    translation = np.asarray(alignment['enu_to_map_translation'])
    origin = alignment['reference_wgs84']
    yaw = math.radians(settings.get('initial_yaw_deg', 0))
    attitude = Rotation.from_matrix(rotation) * Rotation.from_euler('z', yaw)
    position = settings.get('initial_position')
    if position is None:
        fix = fix or first_fix(bag, settings['topic'], settings['start'])
        llh = fix['llh']
        enu = LocalENU(*origin).convert(*llh)
        xyz = rotation @ enu + translation
        arm = np.asarray(geometry['rows'][-1]['pose'])[:3, 3]
        xyz -= attitude.apply(arm)
    else:
        if not np.isfinite(position).all():
            raise ValueError('初始地图坐标必须是有限数值')
        enu = np.asarray(position, dtype=float).copy()
        enu[2] -= origin[2]
        xyz = rotation @ enu + translation
    return [*map(float, xyz), *map(float, attitude.as_euler('xyz'))]


def search_config():
    """加载初始化搜索及当前驱动的 GNSS 固定解判定规则。"""
    config = Path(__file__).resolve().parents[1] / 'third_party/localization/config/ndt_initial_search.yaml'
    return yaml.safe_load(config.read_text(encoding='utf-8'))['/**']['ros__parameters']


def is_fixed(fix, topic, search):
    """按驱动状态、协方差和受信任话题规则判断当前观测是否为固定解。"""
    known = fix['covariance_type'] != 0
    variance = fix['horizontal_variance']
    precise = known and math.isfinite(variance) and 0 < variance <= search['initial_search_fixed_max_variance_m2']
    trusted = not known and search['initial_search_trust_fixed_topic'] and topic.endswith('/fix_fixed')
    return fix['status'] == search['initial_search_fixed_status'] and (precise or trusted)


def prepare_initial(settings, geometry, bag):
    """按当前 GNSS 质量选择配置中的搜索半径，手动输入可显式覆盖半径。"""
    search = search_config()
    fix = None
    quality = 'manual'
    if settings.get('initial_position') is None:
        fix = first_fix(bag, settings['topic'], settings['start'])
        fixed = is_fixed(fix, settings['topic'], search)
        quality = 'fixed' if fixed else 'uncertain'
    radius = settings.get('search_radius_m')
    if radius is None:
        radius = search[f'initial_search_{quality}_radius_m']
    params = dict(initial_pose=initial_pose(settings, geometry, bag, fix),
                  initial_search_require_current_prior=settings.get('initial_position') is None,
                  initial_search_position_radius_m=float(radius))
    return params, dict(quality=quality, radius_m=radius, gnss=fix)
