"""时间按钮只做模拟调用测试，不触发系统校时或管理员弹窗。"""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'web_viewer'))
import real_system as system
import real_time


class TimeApiTests(unittest.TestCase):
    def setUp(self):
        app=FastAPI();app.include_router(system.router)
        self.client=TestClient(app);self.headers={'origin':'http://testserver'}

    def test_check_only_reads(self):
        with patch.object(real_time,'inspect',return_value={'devices':[]}) as inspect, \
             patch.object(real_time,'start') as start:
            response=self.client.post('/api/real-system/time/check',headers=self.headers)
        self.assertEqual(response.status_code,200);inspect.assert_called_once();start.assert_not_called()

    def test_sync_rejects_foreign_origin(self):
        with patch.object(real_time,'start') as start:
            response=self.client.post('/api/real-system/time/sync')
        self.assertEqual(response.status_code,403);start.assert_not_called()

    def test_sync_blocked_during_autonomous_output(self):
        with patch.object(system.real_stack,'status',return_value={'control':{'active':True}}), \
             patch.object(real_time,'start') as start:
            response=self.client.post('/api/real-system/time/sync',headers=self.headers)
        self.assertEqual(response.status_code,409);start.assert_not_called()

    def test_sync_returns_background_job(self):
        with patch.object(system.real_stack,'status',return_value={}), \
             patch.object(real_time,'start',return_value={'state':'running'}):
            response=self.client.post('/api/real-system/time/sync',headers=self.headers)
        self.assertEqual(response.json()['state'],'running')


if __name__=='__main__':unittest.main()
