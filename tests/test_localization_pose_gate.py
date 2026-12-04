import unittest
import numpy as np
from localization_pose_gate import trusted_pose


class PoseGateTests(unittest.TestCase):
    def test_confirmation_rejection_and_stale_pose_never_become_valid_output(self):
        q = dict(initialized=True, accepted=True, stamp_s=10., pose=[1.,2.,3.,0.,0.,0.,1.])
        cov = np.eye(6)*.01
        self.assertTrue(trusted_pose([1,2,3], cov, 10.1, q))
        for change in [dict(initialized=False), dict(accepted=False)]:
            self.assertFalse(trusted_pose([1,2,3], cov, 10.1, {**q, **change}))
        self.assertFalse(trusted_pose([1,2,3], cov, 10.6, q))
        self.assertFalse(trusted_pose([1,2,3], cov, 9.9, q))
        self.assertFalse(trusted_pose([1,2,100], cov, 10.1, q))
        self.assertFalse(trusted_pose([1,2,3], np.eye(6)*100, 10.1, q))
        self.assertFalse(trusted_pose([1,2,3], np.zeros((6,6)), 10.1, q))
