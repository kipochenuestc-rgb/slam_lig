"""Only confirmed map localization may become a public vehicle pose."""
import numpy as np


def trusted_pose(position, covariance, stamp, quality):
    if not quality or not quality.get('initialized', False) or not quality.get('accepted', False):
        return False
    age = stamp-quality['stamp_s']
    if not 0 <= age <= .5:
        return False
    xyz = np.asarray(position, dtype=float)
    matrix = np.asarray(covariance, dtype=float).reshape(6, 6)
    if not np.isfinite(xyz).all() or not np.isfinite(matrix).all():
        return False
    if not np.allclose(matrix, matrix.T, atol=1e-8) or np.trace(matrix) <= 0:
        return False
    if np.linalg.eigvalsh((matrix+matrix.T)/2).min() < -1e-8:
        return False
    if np.linalg.eigvalsh(matrix[:2, :2]).max() > 4.0:
        return False
    return bool((np.abs(xyz-np.asarray(quality['pose'][:3])) < 2.0).all())
