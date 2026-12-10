"""实车控制验证只模拟 SSH；禁止通过测试启动驱动或发布实车指令。"""
import math
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'web_viewer'))
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import real_system as system
from real_manual_agent import command


class Controls(unittest.TestCase):
    def test_services_have_explicit_ros_log_directory(self):
        for module in system.COMMANDS:
            command = system.service_start_command(module)
            self.assertIn('--setenv=ROS_LOG_DIR=/run/adtoolbox-real-', command)
            self.assertIn('--property=RuntimeDirectory=adtoolbox-real-', command)

    def test_feedback_interface_does_not_claim_control_topics(self):
        command = system.COMMANDS['vehicle_interface']
        self.assertIn('odom_topic:=/sensing/odom', command)
        self.assertIn('cmd_vel_topic:=/vehicle/interface/disabled_cmd_vel', command)
        self.assertIn('enable_cmd_output:=false', command)

    def setUp(self):
        app = FastAPI()
        app.include_router(system.router)
        self.client = TestClient(app)
        self.headers = {'origin': 'http://testserver'}

    def test_command_bounds_and_kinematics(self):
        self.assertEqual(command({'velocity': 0, 'steering': .6}), (0, .6))
        v, w = command({'velocity': .2, 'steering': .3})
        self.assertEqual((v,w),(.2,.3))
        self.assertEqual(command({'velocity': .2, 'steering': -.3}),(.2,-.3))
        for value in (True, float('nan'), float('inf'), .31, '0.1'):
            with self.assertRaises(ValueError):
                command({'velocity': value})
        with self.assertRaises(ValueError):
            command({'steering': .61})

    def test_bulk_rejects_cross_origin(self):
        with patch.object(system, 'connect') as connect:
            self.assertEqual(self.client.post('/api/real-system/all/start').status_code, 403)
            connect.assert_not_called()

    def test_bulk_start_reports_unconfigured_and_existing(self):
        def operate(module, action, request, **kwargs):
            if module == 'sensors':
                raise HTTPException(409, 'already running')
            return {'message': 'submitted'}
        with patch.object(system, 'operate', side_effect=operate) as operation, \
             patch.object(system, 'connect') as connect, \
             patch.object(system, 'remote', return_value=(0, '', '')):
            result = self.client.post('/api/real-system/all/start', headers=self.headers)
        self.assertEqual(result.status_code, 200)
        rows = result.json()['results']
        self.assertEqual(rows[0]['state'], 'skipped')
        self.assertCountEqual([c.args[0] for c in operation.call_args_list], list(system.COMMANDS) + ['obstacle_stop', 'localization', 'map', 'planning', 'control'])
        self.assertFalse(any(r['state'] == 'unconfigured' for r in rows))
        connect.assert_called_once()

    def test_bulk_connection_failure_is_not_retried_for_each_module(self):
        with patch.object(system, 'connect', side_effect=TimeoutError()) as connect, \
             patch.object(system.real_localization, 'operate', return_value='submitted'), \
             patch.object(system.real_stack, 'operate', return_value='submitted'):
            result = self.client.post('/api/real-system/all/start', headers=self.headers)
        connect.assert_called_once()
        rows = result.json()['results']
        self.assertEqual(len([r for r in rows if r['module'] in system.COMMANDS and r['state']=='failed']),len(system.COMMANDS))

    def test_real_stack_routes_to_docker_without_board_commands(self):
        for group in ('map','planning','control'):
            with patch.object(system.real_stack,'operate',return_value='submitted') as operation, \
                 patch.object(system,'connect') as connect:
                response=self.client.post('/api/real-system/'+group+'/start',headers=self.headers)
                self.assertEqual(response.status_code,200)
                operation.assert_called_once_with(group,'start')
                connect.assert_not_called()

    def test_localization_uses_local_docker_without_board_ssh(self):
        with patch.object(system.real_localization, 'operate', return_value='submitted') as operation, \
             patch.object(system, 'connect') as connect:
            response = self.client.post('/api/real-system/localization/start', headers=self.headers)
        self.assertEqual(response.status_code, 200)
        operation.assert_called_once_with('start')
        connect.assert_not_called()

    def test_obstacle_start_accepts_absent_old_service(self):
        with patch.object(system, 'connect'), \
             patch.object(system, 'remote', return_value=(0, '', '')) as remote, \
             patch.object(system.real_obstacle_docker, 'operate', return_value='running') as operation:
            response = self.client.post('/api/real-system/obstacle_stop/start', headers=self.headers)
        self.assertEqual(response.status_code, 200)
        command = remote.call_args.args[1]
        self.assertIn('not-found', command)
        self.assertIn("pgrep -f '[r]eal_obstacle_guard.py'", command)
        operation.assert_called_once_with('start')

    def test_obstacle_start_rejects_remaining_board_process(self):
        with patch.object(system, 'connect'), \
             patch.object(system, 'remote', return_value=(1, '', 'old process still running')), \
             patch.object(system.real_obstacle_docker, 'operate') as operation:
            response = self.client.post('/api/real-system/obstacle_stop/start', headers=self.headers)
        self.assertEqual(response.status_code, 502)
        operation.assert_not_called()

    def test_localization_rejects_cross_origin(self):
        with patch.object(system.real_localization, 'operate') as operation:
            self.assertEqual(self.client.post('/api/real-system/localization/start').status_code, 403)
        operation.assert_not_called()

    def test_manual_excludes_start(self):
        system.manual_lock.acquire()
        try:
            with patch.object(system, 'connect') as connect:
                self.assertEqual(self.client.post('/api/real-system/all/start', headers=self.headers).status_code, 409)
                connect.assert_not_called()
        finally:
            system.manual_lock.release()

    def test_websocket_rejects_cross_origin(self):
        with patch.object(system, 'connect') as connect:
            from starlette.websockets import WebSocketDisconnect
            with self.assertRaises(WebSocketDisconnect):
                with self.client.websocket_connect('/api/real-system/manual', headers={'origin': 'http://elsewhere'}):
                    pass
            connect.assert_not_called()


if __name__ == '__main__':
    unittest.main()
