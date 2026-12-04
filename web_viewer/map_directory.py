"""解析用户选择的地图文件、导出目录或建图目录。"""
from pathlib import Path
import filecmp
import json


def localization_run(folder, runs):
    """Resolve exported map provenance; copied maps must match the original bytes."""
    required = ('gnss_alignment.json', 'map/SurfMap.pcd', 'params_from_tf.yaml')

    def valid(run):
        return all((run/name).is_file() for name in required)

    if folder.parent.name == 'exports' and valid(folder.parent.parent):
        return folder.parent.parent
    manifest = folder/'localization_source.json'
    if manifest.is_file():
        name = json.loads(manifest.read_text(encoding='utf-8')).get('run', '')
        if isinstance(name, str) and name and Path(name).name == name:
            run = runs/name
            if valid(run):
                return run
    cloud = folder/'pointcloud_map.pcd'
    projector = folder/'map_projector_info.yaml'
    if cloud.is_file() and projector.is_file():
        for original in runs.glob('web_*/exports/*/pointcloud_map.pcd'):
            other_projector = original.with_name('map_projector_info.yaml')
            if (valid(original.parent.parent.parent) and other_projector.is_file()
                    and cloud.stat().st_size == original.stat().st_size
                    and projector.read_bytes() == other_projector.read_bytes()
                    and filecmp.cmp(cloud, original, shallow=False)):
                return original.parent.parent.parent
    raise ValueError('融合定位需要地图对应的 GNSS 对齐及 SurfMap；请选择保留建图来源的导出地图')


def resolve_map_directory(value):
    """返回包含完整 Autoware 地图文件的目录，歧义时显示候选路径。"""
    folder = Path(value.strip().strip('"'))
    if not folder.is_absolute():
        raise ValueError('请选择地图文件夹或输入绝对路径')
    folder = folder.resolve()
    if folder.is_file():
        folder = folder.parent
    required = ('pointcloud_map.pcd', 'map_projector_info.yaml')

    def complete(candidate):
        """检查候选目录是否具有地图点云和投影配置。"""
        return all((candidate / name).is_file() for name in required)

    if complete(folder):
        return folder
    candidates = sorted({candidate for pattern in ('*', 'exports/*')
                         for candidate in folder.glob(pattern) if complete(candidate)})
    if len(candidates) == 1:
        return candidates[0]
    if candidates:
        raise ValueError('所选目录包含多份地图，请选择具体目录：' + '；'.join(map(str, candidates)))
    raise ValueError(f'所选目录 {folder} 中需要 pointcloud_map.pcd 和 map_projector_info.yaml')
