import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'web_viewer'))
from obstacle_geometry import collision_points


class Geometry(unittest.TestCase):
    def test_ground_body_nan_and_distant_points_filtered(self):
        points = [[.8,0,.3],[.8,0,.01],[0,0,.5],[3,0,.5],[float('nan'),0,.5],[.8,0,2]]
        hit, _ = collision_points(points,.3,0)
        np.testing.assert_allclose(hit, [[.8,0,.3]])

    def test_reverse_detects_rear_obstacle(self):
        points = [[-.9,0,.3]]
        self.assertEqual(len(collision_points(points,-.2,0)[0]),1)
        self.assertEqual(len(collision_points(points,.2,0)[0]),0)

    def test_turning_sweep_covers_outer_edge(self):
        self.assertEqual(len(collision_points([[.6,.85,.3]],.3,.5)[0]),1)
        self.assertEqual(len(collision_points([[.6,.85,.3]],.3,0)[0]),0)

    def test_single_obstacle_point_stops(self):
        self.assertEqual(len(collision_points([[1,0,.1]],.3,0)[0]),1)
        self.assertEqual(len(collision_points([],0,0)[0]),0)


if __name__ == '__main__':
    unittest.main()
