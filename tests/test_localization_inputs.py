"""验证定位适配层对合并点云和四路独立输入的支持。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

import localization_record
import localization_jobs


class LocalizationInputTests(unittest.TestCase):
    def test_prepare_preserves_selected_topics_and_imu_qos(self):
        """一或四路点云都将实际话题传给 TF 检查、前端和回放 QoS。"""
        for count in (1, 4):
            topics = [f'/cloud/{i}' for i in range(count)] + ['/new/imu', '/new/fix']
            with self.subTest(count=count), tempfile.TemporaryDirectory() as directory:
                out = Path(directory)
                (out / 'request.json').write_text(json.dumps({'map_run': '/map/run'}))
                geometry = {'rows': [{'error': '', 'topic': t, 'frame': t} for t in topics]}
                with patch('bag_tf.describe', return_value=geometry) as describe:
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
            (run / 'run_status.json').write_text(json.dumps({'bag': localization_jobs.linux(bag)}))
            (run / 'params_from_tf.yaml').write_text(yaml.safe_dump({
                '/**': {'ros__parameters': {'lidarFrame': 'base_link'}},
            }))
            for name in ['gnss_alignment.json', 'map/SurfMap.pcd', 'map/transformations.pcd', 'trajectory.csv']:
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
