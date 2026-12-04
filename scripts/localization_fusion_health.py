"""Independent GNSS and EKF checks for bounded tracking relaxation."""
import numpy as np


def healthy_fusion(position, covariance, stamp, gnss, max_sigma=1.0, max_innovation=2.0):
    if gnss is None or not gnss['fixed'] or not 0 <= stamp-gnss['stamp_s'] <= 2.0:
        return False
    matrix = np.asarray(covariance,dtype=float).reshape(6,6)
    xyz = np.asarray(position,dtype=float)
    if not np.isfinite(matrix).all() or not np.isfinite(xyz).all():
        return False
    if not np.allclose(matrix,matrix.T,atol=1e-8) or np.trace(matrix) <= 0:
        return False
    if np.linalg.eigvalsh((matrix+matrix.T)/2).min() < -1e-8:
        return False
    if np.sqrt(max(0,np.linalg.eigvalsh(matrix[:2,:2]).max())) > max_sigma:
        return False
    if np.max(np.diag(matrix)[2:3]) > max_sigma**2:
        return False
    return bool(np.linalg.norm(xyz[:2]-np.asarray(gnss['position'])[:2]) <= max_innovation)
