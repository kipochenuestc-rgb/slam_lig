"""Resolve selected sensor frames and record actual EKF poses in exported map axes."""
import csv
import json
from pathlib import Path
import sys

import numpy as np
import yaml


def prepare(out, bag, topics):
    from bag_tf import describe

    geometry = describe(bag, topics[-1], topics[:-2], topics[-2])
    for row in geometry['rows']:
        if row['error']:
            raise ValueError(f"{row['topic']} ({row['frame']}): {row['error']}")
    (out/'bag_tf.json').write_text(json.dumps(geometry))
    run = json.loads((out/'request.json').read_text())['map_run']
    params = dict(bag_tf_file=str(out/'bag_tf.json'), map_run=run,
                  lidar_topics=topics[:-2], reliable_replay=True)
    (out/'frontend.yaml').write_text(yaml.safe_dump({'/**': {'ros__parameters': params}}))
    qos = {topic: dict(history='keep_last', depth=512 if topic == topics[-2] else 20,
                       reliability='reliable', durability='volatile') for topic in topics}
    (out/'qos.yaml').write_text(yaml.safe_dump(qos))


def record(out, bag, run):
    import rclpy
    from nav_msgs.msg import Odometry
    from rosgraph_msgs.msg import Clock
    from rclpy.qos import qos_profile_sensor_data
    from std_msgs.msg import String
    from scipy.spatial.transform import Rotation

    alignment = json.loads((run/'gnss_alignment.json').read_text())
    rotation = Rotation.from_matrix(np.asarray(alignment['enu_to_map_rotation']).T)
    translation = np.asarray(alignment['enu_to_map_translation'])
    height = alignment['reference_wgs84'][2]
    metadata = yaml.safe_load((bag/'metadata.yaml').read_text())['rosbag2_bagfile_information']
    origin = metadata['starting_time']['nanoseconds_since_epoch']
    rclpy.init()
    node = rclpy.create_node('adtoolbox_recorder')
    with (out/'trajectory.csv').open('w', buffering=1) as stream, (out/'quality.jsonl').open('w', buffering=1) as quality:
        writer = csv.writer(stream)
        writer.writerow(['bag_s', 'x','y','z','qx','qy','qz','qw'])

        def pose(msg):
            p, q = msg.pose.pose.position, msg.pose.pose.orientation
            xyz = rotation.apply(np.array([p.x,p.y,p.z]) - translation)
            xyz[2] += height
            orientation = rotation * Rotation.from_quat([q.x,q.y,q.z,q.w])
            stamp = msg.header.stamp
            writer.writerow([(stamp.sec*10**9 + stamp.nanosec-origin)*1e-9, *xyz, *orientation.as_quat()])

        last_clock = None

        def clock(msg):
            nonlocal last_clock
            t = (msg.clock.sec*10**9 + msg.clock.nanosec-origin)*1e-9
            if last_clock is None or abs(t-last_clock) >= .2:
                tmp = out/'clock.tmp'
                tmp.write_text(str(t))
                tmp.replace(out/'clock')
                last_clock = t

        node.create_subscription(Clock, '/clock', clock, qos_profile_sensor_data)
        node.create_subscription(Odometry, '/localization/ekf', pose, 500)
        node.create_subscription(String, '/localization/ndt_status', lambda msg: quality.write(msg.data+'\n'), 100)
        while not (node.count_subscribers('/localization/input_scan')
                   and node.count_publishers('/localization/input_scan')):
            rclpy.spin_once(node, timeout_sec=.1)
        (out/'ready').touch()
        rclpy.spin(node)


if __name__ == '__main__':
    operation, folder, directory, *args = sys.argv[1:]
    if operation == 'prepare':
        prepare(Path(folder), Path(directory), args)
    else:
        record(Path(folder), Path(directory), Path(args[0]))
