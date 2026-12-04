"""WSL logs and localization task files use UTF-8 on Windows too."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import localization_jobs
from localization_health import read_json


class LocalizationEncodingTests(unittest.TestCase):
    def test_locked_snapshots_do_not_break_status_polling(self):
        with tempfile.TemporaryDirectory() as directory:
            identifier = uuid4()
            job = Path(directory)/identifier.hex
            job.mkdir()
            with patch.object(localization_jobs, 'JOBS', Path(directory)), \
                    patch.object(Path, 'read_text', side_effect=PermissionError('rename in progress')), \
                    patch('localization_health.time.sleep'):
                result = localization_jobs.status(identifier)
            self.assertEqual(result['state'], 'running')
            self.assertIsNone(result['clock'])

    def test_failed_recorder_surfaces_exception_instead_of_mcap_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            job = Path(directory)
            (job/'launch.log').write_text('节点退出\n[WARN] serialized_metadata missing', encoding='utf-8')
            (job/'recorder.log').write_text('Traceback (most recent call last):\nPermissionError: scan.tmp -> scan.json', encoding='utf-8')
            localization_jobs.finish(Mock(wait=Mock(return_value=1)), job)
            result = read_json(job/'result.json')
            self.assertIn('recorder.log:', result['error'])
            self.assertIn('PermissionError', result['error'])
            self.assertNotIn('serialized_metadata', result['error'])

    def test_failed_log_survives_result_and_status(self):
        with tempfile.TemporaryDirectory() as directory:
            identifier = uuid4()
            job = Path(directory) / identifier.hex
            job.mkdir()
            message = '定位节点退出，请查看 /mnt/d/地图/日志 中的日志'
            original = (message + '\n').encode('utf-8')
            (job / 'launch.log').write_bytes(original)
            localization_jobs.finish(Mock(wait=Mock(return_value=1)), job)
            with patch.object(localization_jobs, 'JOBS', Path(directory)):
                result = localization_jobs.status(identifier)
            self.assertEqual(result['error'], message)
            self.assertEqual((job / 'launch.log').read_bytes(), original)
            self.assertEqual(read_json(job / 'result.json')['error'], message)

    def test_non_utf8_byte_does_not_hide_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            job = Path(directory)
            (job / 'launch.log').write_bytes('节点退出 '.encode('utf-8') + b'\xff')
            localization_jobs.finish(Mock(wait=Mock(return_value=1)), job)
            result = json.loads((job / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(result['error'], '节点退出 \ufffd')

    def test_snapshot_with_literal_chinese(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'initialization.json'
            expected = {'reason': '定位地图：成都', 'directory': 'D:/地图/定位'}
            path.write_text(json.dumps(expected, ensure_ascii=False), encoding='utf-8')
            self.assertEqual(read_json(path), expected)


if __name__ == '__main__':
    unittest.main()
