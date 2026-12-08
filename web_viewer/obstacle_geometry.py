"""低速差速底盘点云障碍区域。坐标使用 perception_ground（米）。"""
import math
import numpy as np


def collision_points(points, velocity, yaw_rate):
    """检查保守扫掠矩形；前后均覆盖，转弯按离散圆弧采样并外扩。"""
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    finite = np.isfinite(points).all(axis=1)
    # 约 0.955m x 0.666m 车体，额外留出边界；地面 8cm 以下不作为障碍。
    body = (np.abs(points[:, 0]) <= .55) & (np.abs(points[:, 1]) <= .38)
    valid = finite & ~body & (points[:, 2] >= .08) & (points[:, 2] <= 1.5)
    p = points[valid]
    distance = max(1.0, abs(velocity) * .5 + velocity * velocity / (2 * .5) + .4)
    direction = -1 if velocity < 0 else 1
    curvature = yaw_rate / velocity if abs(velocity) > .02 else 0.0
    hits = np.zeros(len(p), dtype=bool)
    poses = []
    for s in np.linspace(0, distance, int(distance / .08) + 2):
        travel = direction * s
        angle = curvature * travel
        x = math.sin(angle) / curvature if abs(curvature) > 1e-6 else travel
        y = (1 - math.cos(angle)) / curvature if abs(curvature) > 1e-6 else 0.0
        poses.append((x, y, angle))
        dx, dy = p[:, 0] - x, p[:, 1] - y
        local_x = dx * math.cos(angle) + dy * math.sin(angle)
        local_y = -dx * math.sin(angle) + dy * math.cos(angle)
        hits |= (np.abs(local_x) <= .60) & (np.abs(local_y) <= .48)
    return p[hits], poses
