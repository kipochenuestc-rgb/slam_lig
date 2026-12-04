"""Default storage and copied-map provenance remain usable after relocation."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from map_directory import localization_run
import studio_api


class MapDefaultsTests(unittest.TestCase):
    def test_default_maps_are_discovered_without_import(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            maps = root/'maps'
            folder = maps/'map_test'
            folder.mkdir(parents=True)
            (folder/'pointcloud_map.pcd').touch()
            (folder/'map_projector_info.yaml').touch()
            with patch.object(studio_api, 'DEFAULT_MAPS', maps), \
                    patch.object(studio_api, 'DEFAULT_BAGS', root/'bags'):
                self.assertEqual(studio_api.default_paths(), dict(bags=str(root/'bags'), maps=str(maps)))
                rows = [row for row in studio_api.sources() if row[2] == folder]
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0][3], 'autoware')

    def test_copied_map_must_match_original_before_reusing_localization(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            runs = root/'runs'
            run = runs/'web_test'
            original = run/'exports/map'
            original.mkdir(parents=True)
            (run/'map').mkdir()
            for name in ['map/SurfMap.pcd', 'gnss_alignment.json', 'params_from_tf.yaml']:
                (run/name).touch()
            copied = root/'maps/map'
            copied.mkdir(parents=True)
            for folder in [original, copied]:
                (folder/'pointcloud_map.pcd').write_bytes(b'PCD original')
                (folder/'map_projector_info.yaml').write_bytes(b'projector_type: LocalCartesian')
            self.assertEqual(localization_run(copied, runs), run)
            (copied/'pointcloud_map.pcd').write_bytes(b'PCD modified')
            with self.assertRaises(ValueError):
                localization_run(copied, runs)
            (copied/'localization_source.json').write_text(json.dumps({'run':run.name}))
            self.assertEqual(localization_run(copied, runs), run)
            (copied/'localization_source.json').write_text(json.dumps({'run':'../web_test'}))
            with self.assertRaises(ValueError):
                localization_run(copied, runs)
