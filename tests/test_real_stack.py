"""在 Humble 容器中运行；只检查函数和启动描述，不启动 ROS 节点。"""
import importlib.util
import json
from pathlib import Path
import os
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]


def load(name,filename):
    spec=importlib.util.spec_from_file_location(name,ROOT/'autoware/real'/filename)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


class RealStackTests(unittest.TestCase):
    def test_twist_conversion_bounds_and_invalid_numbers(self):
        module=load('real_control','control_adapter.py')
        config=json.loads((ROOT/'autoware/real/vehicle.json').read_text())
        self.assertEqual(module.to_twist(0.,.6,config),(0.,0.))
        speed,yaw=module.to_twist(1.,1.,config)
        self.assertLessEqual(speed,.3);self.assertLessEqual(abs(yaw),.8)
        import math
        self.assertAlmostEqual(yaw/speed,math.tan(config['max_steer_angle'])/config['wheel_base'])
        self.assertEqual(module.to_twist(-1.,.1,config),(0.,0.))
        for value in (float('nan'),float('inf')):
            with self.assertRaises(ValueError):module.to_twist(value,0.,config)

    def test_enable_requires_valid_pose_and_clear_guard(self):
        module=load('real_state','state_adapter.py')
        class Stub:
            vehicle_config={'dimensions_verified':True}
            enabled=False
            blocked=True
            guard_at=0.
            def ready(self):return False
        class Value:pass
        state=Stub();request=Value();request.data=True;response=Value()
        result=module.StateAdapter.enable(state,request,response)
        self.assertFalse(result.success);self.assertFalse(state.enabled)
        state.ready=lambda:True;state.guard_at=module.time.monotonic()
        self.assertFalse(module.StateAdapter.enable(state,request,response).success)
        state.blocked=False
        self.assertTrue(module.StateAdapter.enable(state,request,response).success)
        request.data=False
        self.assertTrue(module.StateAdapter.enable(state,request,response).success)
        self.assertFalse(state.enabled)
        state.vehicle_config={'dimensions_verified':False};request.data=True
        self.assertFalse(module.StateAdapter.enable(state,request,response).success)

    def test_launch_groups_exclude_simulator_and_rviz(self):
        module=load('real_launch','stack.launch.py')
        with patch.dict(os.environ,{'REAL_GROUP':'map'}):
            self.assertEqual(len(module.generate_launch_description().entities),10)
        with patch.dict(os.environ,{'REAL_GROUP':'planning'}):
            self.assertEqual(len(module.generate_launch_description().entities),8)
        with patch.dict(os.environ,{'REAL_GROUP':'control'}):
            self.assertEqual(len(module.generate_launch_description().entities),4)
        source=(ROOT/'autoware/real/stack.launch.py').read_text()
        self.assertNotIn('create_planning_simulator(',source)
        self.assertNotIn('create_sim_adapter(',source)


if __name__=='__main__':unittest.main()
