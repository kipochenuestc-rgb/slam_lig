import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'web_viewer'))
from obstacle_geometry import (collision_points, vehicle_to_map, update_guard_latch,
                               valid_cloud_stamp_age)


class Geometry(unittest.TestCase):
    def test_only_front_half_meter_and_vehicle_width_are_checked(self):
        points = [[.54,0,.3],[.55,0,.3],[.8,0,.3],[1.05,0,.3],
                  [1.051,0,.3],[.8,.381,.3],[.8,0,.01],[.8,0,2],
                  [float('nan'),0,.3],[-.8,0,.3],[.8,0.38,.3]]
        np.testing.assert_allclose(collision_points(points),
                                   [[.55,0,.3],[.8,0,.3],[1.05,0,.3],[.8,0.38,.3]])

    def test_rear_obstacle_does_not_trigger_front_guard(self):
        self.assertEqual(len(collision_points([[-.9,0,.3]])),0)

    def test_side_obstacle_outside_vehicle_width_does_not_trigger(self):
        self.assertEqual(len(collision_points([[.8,.85,.3]])),0)

    def test_single_obstacle_point_stops(self):
        self.assertEqual(len(collision_points([[1,0,.1]])),1)
        self.assertEqual(len(collision_points([])),0)

    def test_vehicle_points_transform_into_map_with_yaw(self):
        point = vehicle_to_map([[1, 0, 0]], [10, 20, 3], [0, 0, 2**-.5, 2**-.5])
        np.testing.assert_allclose(point, [[10, 21, 3]], atol=1e-7)

    def test_guard_automatically_unblocks_after_clear_period(self):
        blocked, since, reason = update_guard_latch(True, None, 10., '')
        self.assertTrue(blocked)
        self.assertEqual(reason, '安全条件已恢复，正在自动确认')
        blocked, since, _ = update_guard_latch(blocked, since, 10.49, '')
        self.assertTrue(blocked)
        blocked, since, reason = update_guard_latch(blocked, since, 10.5, '')
        self.assertFalse(blocked)
        self.assertEqual(reason, '通行')

    def test_active_hazard_keeps_guard_blocked_and_resets_clear_timer(self):
        blocked, since, reason = update_guard_latch(True, 4., 10., '检测区域内有障碍物')
        self.assertTrue(blocked)
        self.assertIsNone(since)
        self.assertEqual(reason, '检测区域内有障碍物')

    def test_sensor_cloud_allows_measured_transport_delay_but_rejects_stale_data(self):
        self.assertTrue(valid_cloud_stamp_age(.43))
        self.assertTrue(valid_cloud_stamp_age(-.05))
        self.assertFalse(valid_cloud_stamp_age(.76))
        self.assertFalse(valid_cloud_stamp_age(-.11))


if __name__ == '__main__':
    unittest.main()
