"""将 NDT 候选扫描转为 Web 地图坐标并限制预览点数。"""
import numpy as np


def preview_scan(message, rotation, translation, height, origin, accepted, limit=2500):
    """保留候选扫描的时间和接受状态，以导出地图坐标输出有限数量的点。"""
    fields = {field.name: field for field in message.fields}
    if any(name not in fields or fields[name].datatype != 7 for name in 'xyz'):
        raise ValueError('扫描预览需要 float32 XYZ 字段')
    endian = '>' if message.is_bigendian else '<'
    coordinates = [np.ndarray((message.height, message.width), dtype=endian+'f4',
                   buffer=message.data, offset=fields[name].offset,
                   strides=(message.row_step, message.point_step)).ravel() for name in 'xyz']
    xyz = np.column_stack(coordinates)
    xyz = xyz[np.isfinite(xyz).all(axis=1)]
    count = len(xyz)
    xyz = xyz[::max(1, int(np.ceil(count/limit)))]
    xyz = (xyz - translation) @ rotation.T
    xyz[:, 2] += height
    stamp = message.header.stamp
    return dict(bag_s=(stamp.sec*10**9+stamp.nanosec-origin)*1e-9,
                accepted=bool(accepted), point_count=count, points=np.round(xyz, 3).tolist())
