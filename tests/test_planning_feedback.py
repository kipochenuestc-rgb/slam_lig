"""规划反馈只读取临时遥测，不连接域控或启动 ROS。"""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'web_viewer'))
import real_system


class PlanningFeedbackTests(unittest.TestCase):
    def test_current_failure_preserves_reason_and_goal(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'runs/real-stack/planning.json'
            path.parent.mkdir(parents=True)
            feedback={'state':'failed','message':'路线规划失败：找不到对应车道','goal':{'x':1,'y':2,'z':460}}
            path.write_text(json.dumps({'received_at':time.time(),'planning':feedback}))
            with patch.object(real_system.real_localization,'ROOT',root):
                self.assertEqual(real_system.planning_status(),{**feedback,'autonomous_enabled':False,'inputs_ready':False})

    def test_enable_requires_successful_route_without_sending_command(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app=FastAPI();app.include_router(real_system.router)
        with patch.object(real_system,'planning_status',return_value={'state':'failed','message':'车道不连通'}),patch.object(real_system.real_localization,'docker') as docker:
            result=TestClient(app).post('/api/real-system/autonomous/start',headers={'origin':'http://testserver'})
            self.assertEqual(result.status_code,409);docker.assert_not_called()

    def test_stop_calls_disable_service_even_without_route(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app=FastAPI();app.include_router(real_system.router)
        with patch.object(real_system.real_localization,'docker',return_value='{"success":true,"message":"已禁用"}') as docker:
            result=TestClient(app).post('/api/real-system/autonomous/stop',headers={'origin':'http://testserver'})
            self.assertEqual(result.status_code,200);self.assertEqual(docker.call_args.args[-1],'stop')

    def test_stale_success_is_unknown(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'runs/real-stack/planning.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'received_at':time.time()-10,'planning':{'state':'success'}}))
            with patch.object(real_system.real_localization,'ROOT',root):
                self.assertEqual(real_system.planning_status()['state'],'unknown')

    def test_missing_status_is_unknown(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(real_system.real_localization,'ROOT',Path(folder)):
                self.assertEqual(real_system.planning_status()['state'],'unknown')
