from concurrent.futures import Future
from types import SimpleNamespace as NS
import sys
import unittest
from unittest.mock import Mock, patch

from localization_filter_control import FilterControl


class Reset:
    @staticmethod
    def Request():
        return NS(pose=NS(header=NS(stamp=NS(), frame_id=''), pose=NS(
            pose=NS(position=NS(), orientation=NS()), covariance=[0.]*36)))


class Toggle:
    @staticmethod
    def Request():
        return NS(on=False)


class Client:
    def __init__(self):
        self.calls = []

    def service_is_ready(self):
        return True

    def call_async(self, request):
        future = Future()
        self.calls.append((request, future))
        return future

    def complete(self):
        self.calls[-1][1].set_result(NS(status=True))


class FilterControlTests(unittest.TestCase):
    def setUp(self):
        self.reset, self.toggle, self.activate = Client(), Client(), Client()
        node = Mock()
        node.create_client.side_effect = [self.reset, self.toggle, self.activate]
        with patch.dict(sys.modules, {'robot_localization.srv':NS(SetPose=Reset, ToggleFilterProcessing=Toggle),
                                     'std_srvs.srv':NS(Empty=Toggle)}):
            self.control = FilterControl(node)
        self.valid = dict(initialized=True, accepted=True, stamp_s=10., pose=[1.,2.,3.,0.,0.,0.,1.])

    def test_reset_before_enable_and_pause_on_first_rejection(self):
        self.control.update(dict(initialized=False, accepted=False))
        self.assertFalse(self.reset.calls)
        self.assertFalse(self.toggle.calls)
        self.control.update(self.valid)
        self.activate.complete()
        self.control.observe_output()
        self.assertEqual(self.reset.calls[0][0].pose.pose.pose.position.z, 3.)
        self.assertFalse(self.toggle.calls)
        self.reset.complete()
        self.assertTrue(self.control.enabled)
        self.control.update({**self.valid,'accepted':False})
        self.assertFalse(self.toggle.calls[-1][0].on)
        self.toggle.complete()
        self.assertFalse(self.control.enabled)

    def test_failure_during_reset_cancels_enable(self):
        self.control.update(self.valid)
        self.activate.complete()
        self.control.observe_output()
        self.control.update(None)
        self.reset.complete()
        self.assertFalse(self.toggle.calls[-1][0].on)
        self.toggle.complete()
        self.assertFalse(self.control.enabled)

    def test_failure_during_enable_immediately_requests_pause(self):
        self.control.update(self.valid)
        self.control.update(None)
        self.activate.complete()
        self.assertFalse(self.toggle.calls[-1][0].on)
        self.toggle.complete()
        self.assertFalse(self.control.enabled)
