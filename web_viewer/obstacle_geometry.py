"""车辆前方 0.5 m 的低速障碍停车区，坐标轴按车辆朝向，单位为米。"""
import numpy as np


VEHICLE_FRONT_X = .55
STOP_DISTANCE = .5
HALF_WIDTH = .38
MIN_HEIGHT = .08
MAX_HEIGHT = 1.5
CLEAR_CONFIRM_SECONDS = .5
MAX_CLOUD_STAMP_AGE_S = .75


def valid_cloud_stamp_age(age):
    """Accept normal fused-lidar transport delay, reject stale/future stamps."""
    return np.isfinite(age) and -.1 <= age <= MAX_CLOUD_STAMP_AGE_S


def collision_points(points):
    """仅返回车头前方 0.5 m、车身宽度范围内的有效障碍点。"""
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    finite = np.isfinite(points).all(axis=1)
    front_zone = ((points[:, 0] >= VEHICLE_FRONT_X) &
                  (points[:, 0] <= VEHICLE_FRONT_X + STOP_DISTANCE) &
                  (np.abs(points[:, 1]) <= HALF_WIDTH) &
                  (points[:, 2] >= MIN_HEIGHT) &
                  (points[:, 2] <= MAX_HEIGHT))
    return points[finite & front_zone]


def vehicle_to_map(points, position, orientation):
    """将车辆坐标中的三维点按 map→base_link 位姿转到 map。"""
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    x, y, z, w = np.asarray(orientation, dtype=float)
    norm = np.linalg.norm([x, y, z, w])
    if not np.isfinite(norm) or norm < 1e-6:
        raise ValueError('定位姿态四元数无效')
    x, y, z, w = np.asarray([x, y, z, w]) / norm
    rotation = np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)],
    ])
    return points @ rotation.T + np.asarray(position, dtype=float)


def update_guard_latch(blocked, clear_since, now, reason):
    """Block on an active hazard; auto-clear after conditions stay healthy."""
    if reason:
        return True, None, reason
    if not blocked:
        return False, None, '通行'
    if clear_since is None:
        return True, now, '安全条件已恢复，正在自动确认'
    if now-clear_since < CLEAR_CONFIRM_SECONDS:
        return True, clear_since, '安全条件已恢复，正在自动确认'
    return False, None, '通行'
