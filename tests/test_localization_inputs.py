"""验证定位适配层对合并点云和四路独立输入的支持。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import yaml

import localization_record
import localization_jobs
from localization_initial import prepare_initial


class LocalizationInputTests(unittest.TestCase):
    def test_search_radius_follows_fix_quality_and_manual_override(self):
        """固定解与其他解使用不同半径，手动先验和显式半径优先。"""
        settings = {'topic': '/sensing/gnss/fix_fixed', 'start': 0}
        with patch('localization_initial.initial_pose', return_value=[0.] * 6):
            for status, covariance_type, variance, expected in [
                (2, 0, 0., 'fixed'), (2, 2, .01, 'fixed'),
                (2, 2, 4., 'uncertain'), (1, 0, 0., 'uncertain'),
                (0, 2, .01, 'uncertain'),
            ]:
                fix = dict(status=status, covariance_type=covariance_type, horizontal_variance=variance)
                with patch('localization_initial.first_fix', return_value=fix):
                    params, info = prepare_initial(settings, {}, Path('/bag'))
                self.assertEqual(info['quality'], expected)
                self.assertTrue(params['initial_search_require_current_prior'])
                self.assertEqual(params['initial_search_position_radius_m'], 1.5 if expected == 'fixed' else 8.)
            params, info = prepare_initial({**settings, 'initial_position': [1, 2, 3],
                                            'search_radius_m': 5}, {}, Path('/bag'))
            self.assertEqual(info['quality'], 'manual')
            self.assertFalse(params['initial_search_require_current_prior'])
            self.assertEqual(params['initial_search_position_radius_m'], 5.)

    def test_relocalize_uses_current_clock_and_explicit_prior(self):
        """重定位接口继承当前回放时间，并传递显式初值给新任务。"""
        with tempfile.TemporaryDirectory() as directory:
            jobs = Path(directory)
            identifier = uuid4()
            job = jobs / identifier.hex
            job.mkdir()
            settings = dict(directory=str(jobs), dataset='map', lidars=['/cloud'],
                            imu='/imu', topic='/fix', start=0)
            (job/'request.json').write_text(json.dumps(settings))
            (job/'clock').write_text('42.5')
            (job/'gnss_quality.json').write_text(json.dumps({'fixed': False, 'bag_s': 42, 'status': 0}))
            changes = localization_jobs.Relocalize(initial_position=[10, 20, 400],
                                                   initial_yaw_deg=180, search_radius_m=8)
            with patch.object(localization_jobs, 'JOBS', jobs), \
                    patch.object(localization_jobs, 'active_job', ''), \
                    patch.object(localization_jobs, 'bag_info', return_value={'duration': 100}), \
                    patch.object(localization_jobs, 'launch', return_value={'id': 'new'}) as launch:
                self.assertEqual(localization_jobs.relocalize(identifier, changes, jobs), {'id': 'new'})
                replay = launch.call_args.args[0]
                self.assertEqual(replay.start, 42.5)
                self.assertEqual(replay.initial_position, [10, 20, 400])
                self.assertEqual(replay.initial_yaw_deg, 180)
                self.assertEqual(replay.search_radius_m, 8)
                launch.reset_mock()
                (job/'gnss_quality.json').write_text(json.dumps({'fixed': True, 'bag_s': 42.5}))
                with self.assertRaises(localization_jobs.HTTPException) as rejected:
                    localization_jobs.relocalize(identifier, changes, jobs)
                self.assertEqual(rejected.exception.status_code, 409)
                launch.assert_not_called()
                self.assertFalse((job/'stop').exists())

    def test_manual_relocalization_requires_current_nonfixed_gnss(self):
        """固定解、未知和过期状态均不开放接口，当前非固定解才允许。"""
        with tempfile.TemporaryDirectory() as directory:
            job = Path(directory)
            self.assertFalse(localization_jobs.manual_relocalization_state(job)['allowed'])
            (job/'clock').write_text('100')
            for fixed, bag_s, allowed in [(True, 99, False), (False, 99, True), (False, 90, False)]:
                (job/'gnss_quality.json').write_text(json.dumps({'fixed': fixed, 'bag_s': bag_s}))
                self.assertEqual(localization_jobs.manual_relocalization_state(job)['allowed'], allowed)

    def test_prepare_preserves_selected_topics_and_imu_qos(self):
        """一或四路点云都将实际话题传给 TF 检查、前端和回放 QoS。"""
        for count in (1, 4):
            topics = [f'/cloud/{i}' for i in range(count)] + ['/new/imu', '/new/fix']
            with self.subTest(count=count), tempfile.TemporaryDirectory() as directory:
                out = Path(directory)
                (out / 'request.json').write_text(json.dumps({'map_run': '/map/run'}))
                geometry = {'rows': [{'error': '', 'topic': t, 'frame': t} for t in topics]}
                with patch('bag_tf.describe', return_value=geometry) as describe, \
                        patch('localization_initial.prepare_initial', return_value=(
                            {'initial_pose': [0.] * 6}, {'quality': 'manual', 'radius_m': 2})):
                    localization_record.prepare(out, out / 'bag', topics)
                describe.assert_called_once_with(out / 'bag', topics[-1], topics[:-2], topics[-2])
                params = yaml.safe_load((out / 'frontend.yaml').read_text())['/**']['ros__parameters']
                self.assertEqual(params['lidar_topics'], topics[:-2])
                qos = yaml.safe_load((out / 'qos.yaml').read_text())
                self.assertEqual(qos[topics[-2]]['depth'], 512)
                self.assertEqual(set(qos), set(topics))

    def test_launch_validates_sensor_count_and_unique_topics(self):
        """接口支持一或四路输入，拒绝二路及重复话题，保持旧格式有效。"""
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            folder = run / 'exports' / 'map'
            folder.mkdir(parents=True)
            (run / 'map').mkdir()
            bag = run / 'bag'
            (run / 'params_from_tf.yaml').write_text(yaml.safe_dump({
                '/**': {'ros__parameters': {'lidarFrame': 'base_link'}},
            }))
            for name in ['gnss_alignment.json', 'map/SurfMap.pcd']:
                (run / name).touch()
            info = {'duration': 100, 'lidars': ['/c1', '/c2', '/c3', '/c4'],
                    'imus': ['/imu'], 'topics': ['/fix']}
            with patch.object(localization_jobs, 'bag_info', return_value=info), \
                    patch.object(localization_jobs, 'JOBS', run / 'jobs'), \
                    patch.object(localization_jobs, 'active', None), \
                    patch.object(localization_jobs.subprocess, 'Popen') as process, \
                    patch.object(localization_jobs.threading, 'Thread'):
                process.return_value.poll.return_value = 0
                for lidars in (['/c1'], info['lidars']):
                    replay = localization_jobs.Replay(directory=str(bag), dataset='map',
                        lidars=lidars, imu='/imu', topic='/fix', duration=10)
                    result = localization_jobs.launch(replay, folder)
                    self.assertTrue((run / 'jobs' / result['id'] / 'request.json').exists())
                    self.assertEqual(process.call_args.args[0][-len(lidars)-2:], lidars + ['/imu', '/fix'])
                for lidars in (['/c1', '/c2'], ['/c1'] * 4):
                    replay = localization_jobs.Replay(directory=str(bag), dataset='map',
                        lidars=lidars, imu='/imu', topic='/fix')
                    with self.assertRaises(ValueError):
                        localization_jobs.launch(replay, folder)


if __name__ == '__main__':
    unittest.main()
