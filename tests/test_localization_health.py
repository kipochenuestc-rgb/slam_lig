"""验证定位状态分类、旧日志兼容和扫描预览坐标。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np
from localization_health import localization_health
from localization_scan import preview_scan
from localization_covariance import pose_covariance


class HealthTests(unittest.TestCase):
    def test_ndt_rejection_returns_to_initialization_despite_old_ekf_pose(self):
        with TemporaryDirectory() as directory:
            job = Path(directory)
            snapshot = dict(scans=10, accepted=3, bag_s=10, consecutive_rejected=1,
                            latest=dict(accepted=False, initialized=False, confirmation_count=0))
            (job/'quality_status.json').write_text(json.dumps(snapshot))
            latest = [10, 'base_link', [1, 2, 500]]
            self.assertEqual(localization_health(job, 'playing', 10, latest)['state'], 'relocalizing')
            snapshot['latest']['confirmation_count'] = 1
            (job/'quality_status.json').write_text(json.dumps(snapshot))
            self.assertEqual(localization_health(job, 'playing', 10, latest)['state'], 'confirming')

    def test_fresh_ekf_does_not_hide_lost_registration_or_large_uncertainty(self):
        with TemporaryDirectory() as directory:
            job = Path(directory)
            snapshot = dict(scans=100, accepted=9, consecutive_rejected=91, bag_s=139,
                            last_accepted_bag_s=122.7, latest=dict(accepted=False, rejection_reasons=['low_inlier_fraction']))
            (job/'quality_status.json').write_text(json.dumps(snapshot))
            latest = [139, 'base_link', [-697, 212, 565]]
            health = localization_health(job, 'playing', 139, latest)
            self.assertEqual(health['state'], 'lost')
            self.assertIn('no_recent_accepted_pose', health['rejection_reasons'])
            snapshot['latest']['accepted'] = True
            snapshot['last_accepted_bag_s'] = 139
            (job/'quality_status.json').write_text(json.dumps(snapshot))
            (job/'pose_covariance.json').write_text(json.dumps(dict(valid=True, bag_s=139, horizontal_sigma_major_m=432)))
            health = localization_health(job, 'playing', 139, latest)
            self.assertEqual(health['state'], 'lost')
            self.assertIn('fusion_uncertainty', health['rejection_reasons'])

    def test_covariance_rotates_all_blocks_and_reports_standard_deviation(self):
        """显示 EKF 实际协方差，保留位置姿态交叉项并采用正确单位。"""
        covariance = np.diag([1., 4., 9., .01, .04, .09])
        covariance[0, 5] = covariance[5, 0] = .02
        rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        result = pose_covariance(covariance.ravel(), rotation, 12)
        self.assertTrue(result['valid'])
        np.testing.assert_allclose(result['position_variance_m2'], [4, 1, 9])
        np.testing.assert_allclose(result['position_sigma_m'], [2, 1, 3])
        self.assertAlmostEqual(result['matrix'][1][5], .02)
        self.assertAlmostEqual(result['horizontal_sigma_major_m'], 2)
        np.testing.assert_allclose(result['orientation_sigma_deg'], np.degrees([.2, .1, .3]))
        self.assertFalse(pose_covariance(np.zeros(36), rotation, 12)['valid'])
        covariance[0, 0] = np.nan
        self.assertFalse(pose_covariance(covariance.ravel(), rotation, 12)['valid'])

    def test_covariance_age_is_exposed(self):
        """协方差时间与 bag 时钟对齐，过期值必须有标记。"""
        with TemporaryDirectory() as directory:
            job = Path(directory)
            (job/'pose_covariance.json').write_text(json.dumps(dict(valid=True, bag_s=5)))
            health = localization_health(job, 'playing', 10, None)
            self.assertEqual(health['covariance']['age_s'], 5)
            self.assertTrue(health['covariance']['stale'])

    def test_searching_tracking_rejection_and_stale_pose(self):
        """播放状态与是否建立定位分开判断，过期位姿不能显示为正常。"""
        with TemporaryDirectory() as directory:
            job = Path(directory)
            self.assertEqual(localization_health(job, 'playing', 10, None)['state'], 'waiting_scan')
            snapshot = dict(scans=8, accepted=0, consecutive_rejected=8, bag_s=9.5,
                            latest=dict(accepted=False, fitness_m2=.6, inlier_fraction=.4))
            (job/'quality_status.json').write_text(json.dumps(snapshot))
            state = localization_health(job, 'playing', 10, None)
            self.assertEqual(state['state'], 'searching')
            self.assertIn('low_inlier_fraction', state['rejection_reasons'])
            snapshot.update(accepted=1, consecutive_rejected=0)
            snapshot['latest']['accepted'] = True
            (job/'quality_status.json').write_text(json.dumps(snapshot))
            latest = [9.8, 'base_link', [1, 2, 3]]
            self.assertEqual(localization_health(job, 'playing', 10, latest)['state'], 'tracking')
            self.assertEqual(localization_health(job, 'playing', 15, latest)['state'], 'lost')
            paused = localization_health(job, 'paused', 10, latest)
            self.assertTrue(paused['paused'])
            snapshot['latest']['accepted'] = False
            (job/'quality_status.json').write_text(json.dumps(snapshot))
            self.assertEqual(localization_health(job, 'playing', 10, latest)['state'], 'degraded')

    def test_scan_preview_transform_sampling_and_invalid_points(self):
        """候选点坐标变换与车体轨迹一致，剔除无效点并限制预览大小。"""
        points = np.array([[11, 22, 33], [np.nan, 0, 0], [12, 23, 34]], dtype='<f4')
        message = SimpleNamespace(fields=[SimpleNamespace(name=k, offset=i*4, datatype=7)
            for i, k in enumerate('xyz')], is_bigendian=False, height=1, width=3,
            data=points.tobytes(), row_step=36, point_step=12,
            header=SimpleNamespace(stamp=SimpleNamespace(sec=12, nanosec=0)))
        rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        preview = preview_scan(message, rotation, np.array([10, 20, 30]), 400, 10*10**9, False)
        np.testing.assert_allclose(preview['points'][0], [-2, 1, 403])
        self.assertEqual(preview['bag_s'], 2)
        self.assertFalse(preview['accepted'])
        self.assertEqual(preview['point_count'], 2)
        self.assertLessEqual(len(preview_scan(message, rotation, np.zeros(3), 0, 0, True, limit=1)['points']), 1)


if __name__ == '__main__':
    unittest.main()
