"""Debounce RTK recovery and change GNSS covariance without a hard pose reset."""
import numpy as np
from localization_initial import is_fixed


class GnssPolicy:
    def __init__(self, config, topic):
        self.config,self.topic=config,topic
        if (not isinstance(config.get('gnss_fixed_confirmation_samples',5),int) or
                config.get('gnss_fixed_confirmation_samples',5)<1 or
                not np.isfinite(config.get('gnss_fixed_recovery_ramp_s',3.)) or
                config.get('gnss_fixed_recovery_ramp_s',3.)<=0 or
                not np.isfinite(config.get('gnss_fixed_variance_floor_m2',.04)) or
                not np.isfinite(config.get('gnss_uncertain_variance_floor_m2',4.)) or
                not 0<config.get('gnss_fixed_variance_floor_m2',.04)<=config.get('gnss_uncertain_variance_floor_m2',4.)):
            raise ValueError('GNSS 确认次数须为正整数，恢复时长须为有限正数，方差下限须为正且非固定不小于固定')
        self.count=0
        self.previous_stamp=None
        self.confirmed_stamp=None

    def update(self, fix, covariance, stamp):
        fixed=is_fixed(fix,self.topic,self.config)
        if self.previous_stamp is not None and (stamp<=self.previous_stamp or stamp-self.previous_stamp>2):
            self.count=0;self.confirmed_stamp=None
        self.previous_stamp=stamp
        if not fixed:
            self.count=0;self.confirmed_stamp=None
        else:
            self.count+=1
            if self.count>=self.config.get('gnss_fixed_confirmation_samples',5) and self.confirmed_stamp is None:
                self.confirmed_stamp=stamp
        trusted=self.confirmed_stamp is not None
        uncertain=self.config.get('gnss_uncertain_variance_floor_m2',4.)
        target=self.config.get('gnss_fixed_variance_floor_m2',.04)
        progress=min(1.,max(0.,(stamp-self.confirmed_stamp)/self.config.get('gnss_fixed_recovery_ramp_s',3.))) if trusted else 0.
        floor=uncertain+(target-uncertain)*progress
        matrix=np.asarray(covariance,dtype=float).reshape(3,3)
        if (fix['covariance_type']==0 or not np.isfinite(matrix).all() or
                not np.allclose(matrix,matrix.T,atol=1e-8) or np.linalg.eigvalsh((matrix+matrix.T)/2).min()<0):
            matrix=np.diag([floor,floor,max(floor,4.)])
        else:
            matrix=matrix.copy()
            for i in range(2):matrix[i,i]+=max(0.,floor-matrix[i,i])
        return dict(fixed=fixed,trusted_fixed=trusted,state='fixed' if trusted else ('recovering' if fixed else 'uncertain'),
                    confirmation_count=self.count,covariance=matrix)
