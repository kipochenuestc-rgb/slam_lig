"""Regression checks for the minimal simulator's route acceptance rules."""
import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np

spec = importlib.util.spec_from_file_location('minimal_geometry', Path(__file__).resolve().parents[1] / 'autoware/minimal/geometry.py')
geometry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geometry)


def pose(x, y=0):
    return SimpleNamespace(position=SimpleNamespace(x=x, y=y, z=0.0))


class MinimalLaneGeometryTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.filename = Path(self.directory.name) / 'map.osm'
        nodes = ''.join(f'<node id="{i}"><tag k="local_x" v="{x}"/><tag k="local_y" v="{y}"/><tag k="ele" v="4"/></node>'
                        for i, x, y in [(1, 0, 2), (2, 20, 2), (3, 0, -2), (4, 20, -2),
                                        (5, 0, 0), (6, 20, 0)])
        self.filename.write_text('<osm>' + nodes + '''
          <way id="11"><nd ref="1"/><nd ref="2"/></way>
          <way id="12"><nd ref="3"/><nd ref="4"/></way>
          <way id="13"><nd ref="6"/><nd ref="5"/></way>
          <relation id="100"><member role="left" ref="11"/><member role="right" ref="12"/>
          <member role="centerline" ref="13"/><tag k="type" v="lanelet"/><tag k="speed_limit" v="30"/></relation>
        </osm>''')
        self.map = geometry.MapGeometry(self.filename)

    def test_reversed_centerline_and_speed_cap(self):
        points, speed = self.map.route([100], pose(2), pose(16))
        self.assertLess(points[0, 0], points[-1, 0])
        self.assertEqual(speed, 2.0)
        self.assertTrue(np.isfinite(points).all())

    def test_goal_behind_start_is_rejected(self):
        with self.assertRaises(ValueError):
            self.map.route([100], pose(16), pose(2))

    def test_initial_pose_outside_lane_is_rejected(self):
        with self.assertRaises(ValueError):
            self.map.nearest_pose(pose(5, 8))

    def test_initial_pose_height_comes_from_map(self):
        self.assertEqual(self.map.nearest_pose(pose(5)).position.z, 4.0)

    def test_disconnected_lane_is_rejected(self):
        lane = {key: value.copy() if isinstance(value, np.ndarray) else value for key, value in self.map.lanes[100].items()}
        for key in ('left', 'right', 'center', 'polygon'):
            lane[key][:, 0] += 24
        self.map.lanes[101] = lane
        with self.assertRaisesRegex(ValueError, '间隙'):
            self.map.route([100, 101], pose(2), pose(35))


if __name__ == '__main__':
    unittest.main()
