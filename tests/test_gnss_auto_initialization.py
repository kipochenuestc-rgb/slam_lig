"""在 Humble 中验证 GNSS 自动初值，不向 ROS 图发布消息。"""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import numpy as np
import rclpy
from sensor_msgs.msg import NavSatFix

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'autoware/real'))
import localization_live as live


class GnssAutoInitialization(unittest.TestCase):
    def test_gga_geoid_separation_is_read(self):
        node=SimpleNamespace(geoid=None,geoid_at=0.)
        live.LiveSupport.on_gga(node,SimpleNamespace(data='$GNGGA,0,0,N,0,E,4,22,0.90,505.520,M,-41.391,M,,'))
        self.assertAlmostEqual(505.520+node.geoid,464.129)

    def test_valid_gnss_overrides_manual_and_publishes_without_initialpose(self):
        now=rclpy.time.Time(seconds=100)
        node=SimpleNamespace(frames={},gnss_at=0.,manual_prior=object(),manual_until=time.monotonic()+30,
            enu=SimpleNamespace(convert=lambda *a:np.array([1.,2.,3.])),rotation=np.eye(3),
            translation=np.zeros(3),alignment={},prior=Mock(),normalized_fix=Mock(),save=Mock(),
            get_clock=lambda:SimpleNamespace(now=lambda:now))
        msg=NavSatFix();msg.header.stamp=now.to_msg();msg.header.frame_id='gps'
        msg.status.status=0;msg.longitude=103.96;msg.latitude=30.65;msg.altitude=460.
        with tempfile.TemporaryDirectory() as folder,patch.object(live,'RUNTIME',Path(folder)):
            live.LiveSupport.on_fix(node,msg,'/sensing/gnss/fix_fixed')
        node.prior.publish.assert_called_once()
        self.assertIsNone(node.manual_prior)
        self.assertEqual(node.gnss_topic,'/sensing/gnss/fix_fixed')
        self.assertEqual(node.prior.publish.call_args.args[0].pose.pose.position.x,1.)


if __name__=='__main__':unittest.main()
