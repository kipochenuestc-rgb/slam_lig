import unittest
import numpy as np
from localization_gnss_policy import GnssPolicy


class GnssSwitchTests(unittest.TestCase):
    def test_float_immediately_reduces_weight_fixed_recovers_after_confirmation_and_ramp(self):
        config=dict(initial_search_fixed_status=2,initial_search_fixed_max_variance_m2=.25,
                    initial_search_trust_fixed_topic=True,gnss_fixed_confirmation_samples=3,
                    gnss_fixed_recovery_ramp_s=2.)
        policy=GnssPolicy(config,'/gnss/fix_fixed')
        fix=dict(status=2,covariance_type=0,horizontal_variance=0.)
        for stamp in [0.,1.]:
            q=policy.update(fix,np.zeros((3,3)),stamp)
            self.assertFalse(q['trusted_fixed'])
        q=policy.update(fix,np.zeros((3,3)),2.)
        self.assertTrue(q['trusted_fixed'])
        self.assertEqual(q['covariance'][0,0],4.)
        mid=policy.update(fix,np.zeros((3,3)),3.)
        self.assertGreater(mid['covariance'][0,0],.04)
        self.assertLess(mid['covariance'][0,0],4.)
        q=policy.update(fix,np.zeros((3,3)),4.)
        self.assertAlmostEqual(q['covariance'][0,0],.04)
        q=policy.update({**fix,'status':0},np.eye(3)*.01,5.)
        self.assertFalse(q['trusted_fixed'])
        self.assertGreaterEqual(q['covariance'][0,0],4.)
        q=policy.update(fix,np.zeros((3,3)),6.)
        self.assertFalse(q['trusted_fixed'])
        policy.update(fix,np.zeros((3,3)),7.)
        q=policy.update(fix,np.zeros((3,3)),12.)
        self.assertFalse(q['trusted_fixed'])
