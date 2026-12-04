"""Windows readers must not terminate the ROS recording process."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from localization_files import write_snapshot


class SnapshotTests(unittest.TestCase):
    def test_busy_reader_retries_then_replaces_complete_snapshot(self):
        with TemporaryDirectory() as directory:
            target = Path(directory)/'scan.json'
            target.write_text('old', encoding='utf-8')
            replace = Path.replace
            attempts = []

            def busy(source, destination):
                attempts.append(1)
                if len(attempts) < 3:
                    self.assertEqual(target.read_text(encoding='utf-8'), 'old')
                    raise PermissionError('Windows reader')
                return replace(source, destination)

            with patch.object(Path, 'replace', busy), patch('localization_files.time.sleep'):
                self.assertTrue(write_snapshot(target, '新扫描'))
            self.assertEqual(target.read_text(encoding='utf-8'), '新扫描')
            self.assertEqual(len(attempts), 3)

    def test_prolonged_lock_preserves_previous_then_next_update_recovers(self):
        with TemporaryDirectory() as directory:
            target = Path(directory)/'clock'
            target.write_text('100', encoding='utf-8')
            with patch.object(Path, 'replace', side_effect=PermissionError('busy')), \
                    patch('localization_files.time.sleep'):
                self.assertFalse(write_snapshot(target, '101'))
            self.assertEqual(target.read_text(encoding='utf-8'), '100')
            self.assertTrue(write_snapshot(target, '102'))
            self.assertEqual(target.read_text(encoding='utf-8'), '102')

    def test_real_io_error_is_not_silenced(self):
        with TemporaryDirectory() as directory:
            with patch.object(Path, 'replace', side_effect=OSError('disk unavailable')):
                with self.assertRaises(OSError):
                    write_snapshot(Path(directory)/'scan.json', '{}')
