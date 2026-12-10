"""Humble 容器测试：用内存发布器检查预览，不向实车 ROS 图发布数据。"""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import rclpy
from std_msgs.msg import Header
from sensor_msgs_py import point_cloud2

FILE=Path(__file__).resolve().parents[1]/'autoware/real/visualization.py'
spec=importlib.util.spec_from_file_location('real_visualization_test',FILE)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class PreviewTest(unittest.TestCase):
    def test_unlocalized_cloud_preview_is_removed(self):
        self.assertFalse(hasattr(module.Visualization, 'preview'))
        self.assertFalse(hasattr(module.Visualization, 'preview_height'))


if __name__=='__main__':unittest.main()
