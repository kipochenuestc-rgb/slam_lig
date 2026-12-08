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
    def test_unlocalized_sensor_at_origin_without_tf(self):
        msg=point_cloud2.create_cloud_xyz32(Header(frame_id='lidar'),[[1.,2.,3.]])
        node=SimpleNamespace(pose_at=0.,tf=Mock(),preview_pub=Mock(),preview_marker=Mock(),
            get_clock=lambda:SimpleNamespace(now=lambda:rclpy.time.Time(seconds=10)),get_logger=lambda:Mock())
        node.tf.lookup_transform.side_effect=RuntimeError('no TF')
        module.Visualization.preview(node,msg)
        output=node.preview_pub.publish.call_args.args[0]
        self.assertEqual(output.header.frame_id,'map')
        points=point_cloud2.read_points(output,field_names=('x','y','z'))
        self.assertEqual(float(points[0]['x']),1.)
        self.assertIn('sensor lidar',node.preview_marker.publish.call_args.args[0].markers[0].text)

    def test_fresh_localization_disables_origin_preview(self):
        node=SimpleNamespace(pose_at=module.time.monotonic(),preview_pub=Mock())
        module.Visualization.preview(node,None)
        node.preview_pub.publish.assert_not_called()


if __name__=='__main__':unittest.main()
