"""将 EKF 位姿协方差旋转到导出地图坐标并计算可显示的不确定度。"""
import numpy as np


def pose_covariance(values, rotation, bag_s):
    """保留完整 6×6 协方差及交叉项，返回位置与姿态的一倍标准差。"""
    covariance = np.asarray(values, dtype=float).reshape(6, 6)
    if not np.isfinite(covariance).all() or not np.allclose(covariance, covariance.T, atol=1e-8):
        return dict(valid=False, bag_s=bag_s, reason='协方差包含无效数值或不对称')
    covariance = (covariance + covariance.T) / 2
    if np.linalg.eigvalsh(covariance).min() < -1e-8 or np.trace(covariance) <= 0:
        return dict(valid=False, bag_s=bag_s, reason='协方差尚未有效初始化')
    transform = np.zeros((6, 6))
    transform[:3, :3] = transform[3:, 3:] = rotation
    covariance = transform @ covariance @ transform.T
    variances = np.maximum(np.diag(covariance), 0)
    sigma = np.sqrt(variances)
    horizontal_sigma = np.sqrt(max(0, np.linalg.eigvalsh(covariance[:2, :2]).max()))
    return dict(valid=True, bag_s=bag_s, frame='exported_map_ENU',
                axes=['E', 'N', 'U', 'roll', 'pitch', 'yaw'], matrix=covariance.tolist(),
                position_variance_m2=variances[:3].tolist(),
                orientation_variance_rad2=variances[3:].tolist(),
                position_sigma_m=sigma[:3].tolist(), orientation_sigma_deg=np.degrees(sigma[3:]).tolist(),
                horizontal_sigma_major_m=float(horizontal_sigma))
