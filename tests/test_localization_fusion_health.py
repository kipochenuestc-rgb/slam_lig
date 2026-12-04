import unittest
import numpy as np
from localization_fusion_health import healthy_fusion


class FusionHealthTests(unittest.TestCase):
    def test_only_fresh_fixed_consistent_gnss_and_finite_covariance_permit_relaxation(self):
        fix=dict(fixed=True,stamp_s=10.,position=[1.,2.,3.])
        cov=np.eye(6)*.01
        self.assertTrue(healthy_fusion([1,2,3],cov,10.2,fix))
        for bad in [None,{**fix,'fixed':False},{**fix,'stamp_s':5.},{**fix,'stamp_s':11.},
                    {**fix,'position':[100,100,3]}]:
            self.assertFalse(healthy_fusion([1,2,3],cov,10.2,bad))
        self.assertFalse(healthy_fusion([1,2,3],np.eye(6)*100,10.2,fix))
        self.assertFalse(healthy_fusion([1,2,float('nan')],cov,10.2,fix))
        self.assertFalse(healthy_fusion([1,2,3],np.zeros((6,6)),10.2,fix))
