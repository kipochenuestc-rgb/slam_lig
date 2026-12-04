"""Resolve selected sensor frames and record actual EKF poses in exported map axes."""
import csv
import json
from pathlib import Path
import sys

import numpy as np
import yaml


def prepare(out, bag, topics):
    from bag_tf import describe
    from localization_initial import prepare_initial

    geometry = describe(bag, topics[-1], topics[:-2], topics[-2])
    for row in geometry['rows']:
        if row['error']:
            raise ValueError(f"{row['topic']} ({row['frame']}): {row['error']}")
    (out/'bag_tf.json').write_text(json.dumps(geometry))
    settings = json.loads((out/'request.json').read_text())
    run = settings['map_run']
    initial, quality = prepare_initial(settings, geometry, bag)
    (out/'initialization.json').write_text(json.dumps(quality))
    (out/'ndt.yaml').write_text(yaml.safe_dump({'/**': {'ros__parameters': initial}}))
    params = dict(bag_tf_file=str(out/'bag_tf.json'), map_run=run,
                  lidar_topics=topics[:-2], reliable_replay=True, use_gnss=False)
    (out/'frontend.yaml').write_text(yaml.safe_dump({'/**': {'ros__parameters': params}}))
    qos = {topic: dict(history='keep_last', depth=512 if topic == topics[-2] else 20,
                       reliability='reliable', durability='volatile') for topic in topics}
    (out/'qos.yaml').write_text(yaml.safe_dump(qos))


def record(out, bag, run):
    import rclpy
    import copy
    from nav_msgs.msg import Odometry
    from rosgraph_msgs.msg import Clock
    from rclpy.qos import qos_profile_sensor_data
    from std_msgs.msg import String
    from scipy.spatial.transform import Rotation
    from sensor_msgs.msg import NavSatFix
    from localization_initial import is_fixed, search_config
    from localization_scan import preview_scan
    from sensor_msgs.msg import PointCloud2
    from localization_covariance import pose_covariance
    from localization_pose_gate import trusted_pose
    from localization_filter_control import FilterControl
    from localization_fusion_health import healthy_fusion
    from gnss_core import LocalENU
    from localization_gnss_policy import GnssPolicy

    alignment = json.loads((run/'gnss_alignment.json').read_text())
    rotation = Rotation.from_matrix(np.asarray(alignment['enu_to_map_rotation']).T)
    translation = np.asarray(alignment['enu_to_map_translation'])
    height = alignment['reference_wgs84'][2]
    metadata = yaml.safe_load((bag/'metadata.yaml').read_text())['rosbag2_bagfile_information']
    origin = metadata['starting_time']['nanoseconds_since_epoch']
    settings = json.loads((out/'request.json').read_text())
    search = search_config()
    geometry = json.loads((out/'bag_tf.json').read_text(encoding='utf-8'))
    from localization_initial import initial_pose
    rclpy.init()
    node = rclpy.create_node('adtoolbox_recorder', namespace='/localization')
    from localization_files import write_snapshot

    def snapshot(name, text):
        if not write_snapshot(out/name, text):
            node.get_logger().warning(
                f'{name} 正被读取，保留上一份快照，下次更新重试', throttle_duration_sec=5.)

    prior_publisher = node.create_publisher(Odometry, '/localization/initial_prior', qos_profile_sensor_data)
    valid_pose_publisher = node.create_publisher(Odometry, '/localization/pose', 10)
    ndt_fusion_publisher = node.create_publisher(Odometry, '/localization/ndt_fusion', 10)

    def fusion_measurement(msg):
        # run_web_localization.sh 固定 map -> localization_odom 为恒等变换。
        # 直接使用 EKF 世界帧，避免首个测量因 TF 尚未被发现而被丢弃。
        measurement=copy.deepcopy(msg)
        measurement.header.frame_id='localization_odom'
        ndt_fusion_publisher.publish(measurement)
    filter_control = FilterControl(node)
    fusion_health_publisher = node.create_publisher(String, '/localization/fusion_health', 1)
    search_radius_publisher = node.create_publisher(String, '/localization/search_radius', 1)
    current_gnss = None
    latest_raw_pose = None
    enu = LocalENU(*alignment['reference_wgs84'])
    enu_to_map = np.asarray(alignment['enu_to_map_rotation'])
    arm = np.asarray(geometry['rows'][-1]['pose'])[:3,3]
    gnss_policy=GnssPolicy(search,settings['topic'])
    gnss_publisher=node.create_publisher(Odometry,'/localization/gnss',20)
    with (out/'trajectory.csv').open('w', buffering=1) as stream, (out/'quality.jsonl').open('w', buffering=1) as quality, \
            (out/'ekf_raw.csv').open('w', buffering=1) as raw_stream:
        writer = csv.writer(stream)
        writer.writerow(['bag_s', 'x','y','z','qx','qy','qz','qw'])
        raw_writer = csv.writer(raw_stream)
        raw_writer.writerow(['bag_s', 'x','y','z','qx','qy','qz','qw'])
        last_covariance_stamp = None

        def pose(msg):
            """记录 EKF 位姿，并按 5 Hz 保存实际输出的完整位姿协方差。"""
            nonlocal last_covariance_stamp, latest_raw_pose
            p, q = msg.pose.pose.position, msg.pose.pose.orientation
            xyz = rotation.apply(np.array([p.x,p.y,p.z]) - translation)
            xyz[2] += height
            orientation = rotation * Rotation.from_quat([q.x,q.y,q.z,q.w])
            stamp = msg.header.stamp
            seconds = stamp.sec+stamp.nanosec*1e-9
            latest_raw_pose = msg
            filter_control.observe_output()
            healthy = filter_control.enabled and not filter_control.reset_needed and healthy_fusion(
                [p.x,p.y,p.z], msg.pose.covariance, seconds, current_gnss,
                search.get('tracking_fusion_max_sigma_m',1.0),search.get('tracking_gnss_max_innovation_m',2.0))
            health_message = String()
            health_message.data = f'{seconds:.9f} {int(healthy)}'
            fusion_health_publisher.publish(health_message)
            row = [(stamp.sec*10**9 + stamp.nanosec-origin)*1e-9, *xyz, *orientation.as_quat()]
            raw_writer.writerow(row)
            trusted = filter_control.enabled and not filter_control.reset_needed and trusted_pose([p.x,p.y,p.z], msg.pose.covariance,
                                   stamp.sec+stamp.nanosec*1e-9, last_quality)
            if trusted:
                writer.writerow(row)
                valid_pose_publisher.publish(msg)
            bag_s = (stamp.sec*10**9 + stamp.nanosec-origin)*1e-9
            if last_covariance_stamp is None or abs(bag_s-last_covariance_stamp) >= .2:
                covariance = pose_covariance(msg.pose.covariance, rotation.as_matrix(), bag_s)
                covariance['trusted'] = trusted
                snapshot('fusion_health.json',json.dumps(dict(healthy=bool(healthy),bag_s=bag_s,
                    gnss_fixed=bool(current_gnss and current_gnss['fixed']),
                    gnss_age_s=seconds-current_gnss['stamp_s'] if current_gnss else None,
                    gnss_innovation_m=float(np.linalg.norm(np.array([p.x,p.y])-np.asarray(current_gnss['position'])[:2])) if current_gnss else None,
                    horizontal_sigma_m=covariance.get('horizontal_sigma_major_m')),allow_nan=False))
                snapshot('pose_covariance.json', json.dumps(covariance, allow_nan=False))
                last_covariance_stamp = bag_s

        last_clock = None
        counts = dict(scans=0, accepted=0, consecutive_rejected=0, last_accepted_bag_s=None)
        last_quality = None
        pending_scan = None

        def write_preview():
            """仅将同时间戳的候选扫描和质量结果配对后写入地图预览。"""
            nonlocal pending_scan
            if pending_scan is None or last_quality is None:
                return
            stamp = pending_scan.header.stamp
            seconds = stamp.sec + stamp.nanosec*1e-9
            if abs(seconds-last_quality['stamp_s']) > .00001:
                return
            data = preview_scan(pending_scan, rotation.as_matrix(), translation, height,
                                origin, last_quality['accepted'])
            snapshot('scan.json', json.dumps(data, allow_nan=False))
            pending_scan = None

        def scan(msg):
            """缓存当前候选扫描，等待对应质量消息。"""
            nonlocal pending_scan
            pending_scan = msg
            write_preview()

        def ndt(msg):
            """持续记录 NDT 质量，并原子更新页面所需的累计状态。"""
            nonlocal last_quality
            quality.write(msg.data+'\n')
            last_quality = json.loads(msg.data)
            filter_control.update(last_quality)
            counts['scans'] += 1
            counts['accepted'] += int(last_quality['accepted'])
            if last_quality['accepted']:
                counts['last_accepted_bag_s'] = last_quality['stamp_s']-origin*1e-9
            counts['consecutive_rejected'] = 0 if last_quality['accepted'] else counts['consecutive_rejected']+1
            snapshot('quality_status.json', json.dumps(dict(**counts, latest=last_quality,
                bag_s=last_quality['stamp_s']-origin*1e-9)))
            write_preview()

        def gnss(msg):
            """保存当前定位流的 GNSS 状态，供手动重定位权限检查使用。"""
            nonlocal current_gnss
            fix = dict(status=int(msg.status.status), covariance_type=int(msg.position_covariance_type),
                       horizontal_variance=max(float(msg.position_covariance[0]), float(msg.position_covariance[4])))
            fixed = is_fixed(fix, settings['topic'], search)
            if settings.get('initial_position') is None:
                radius=settings.get('search_radius_m')
                if radius is None:radius=search['initial_search_fixed_radius_m'] if fixed else search['initial_search_uncertain_radius_m']
                radius_message=String();radius_message.data=str(float(radius))
                search_radius_publisher.publish(radius_message)
            quality_state=gnss_policy.update(fix,msg.position_covariance,
                                            msg.header.stamp.sec+msg.header.stamp.nanosec*1e-9)
            # 自动初始化持续使用本次定位流的位置；手动先验不被 GNSS 覆盖。
            llh = [msg.longitude, msg.latitude, msg.altitude]
            if (latest_raw_pose is not None and msg.status.status >= 0 and np.isfinite(llh).all()
                    and abs(llh[0])<=180 and abs(llh[1])<90):
                q = latest_raw_pose.pose.pose.orientation
                antenna = enu_to_map @ enu.convert(*llh) + translation
                reference = antenna-Rotation.from_quat([q.x,q.y,q.z,q.w]).apply(arm)
                current_gnss = dict(position=reference.tolist(),fixed=bool(quality_state['trusted_fixed']),
                                    stamp_s=msg.header.stamp.sec+msg.header.stamp.nanosec*1e-9)
                p=latest_raw_pose.pose.pose.position
                innovation=float(np.linalg.norm(reference[:2]-[p.x,p.y]))
                if filter_control.enabled and not filter_control.reset_needed and innovation<=search.get('gnss_max_innovation_m',3.):
                    measurement=Odometry()
                    measurement.header=msg.header;measurement.header.frame_id='localization_odom'
                    measurement.child_frame_id='localization_base'
                    measurement.pose.pose.position.x,measurement.pose.pose.position.y,measurement.pose.pose.position.z=map(float,reference)
                    measurement.pose.pose.orientation.w=1.
                    covariance=enu_to_map@quality_state['covariance']@enu_to_map.T
                    for row in range(3):
                        for col in range(3):measurement.pose.covariance[row*6+col]=float(covariance[row,col])
                    gnss_publisher.publish(measurement)
            else:
                current_gnss = None
            if (settings.get('initial_position') is None and msg.status.status >= 0
                    and np.isfinite(llh).all() and abs(llh[0]) <= 180 and abs(llh[1]) < 90):
                prior = initial_pose(settings, geometry, bag, dict(llh=llh))
                measurement = Odometry()
                measurement.header = msg.header
                measurement.header.frame_id = 'map'
                measurement.pose.pose.position.x, measurement.pose.pose.position.y, measurement.pose.pose.position.z = prior[:3]
                measurement.pose.pose.orientation.w = 1.
                prior_publisher.publish(measurement)
            bag_s = (msg.header.stamp.sec*10**9 + msg.header.stamp.nanosec-origin)*1e-9
            snapshot('gnss_quality.json', json.dumps(dict(fixed=bool(fixed),trusted_fixed=quality_state['trusted_fixed'],
                quality_state=quality_state['state'],confirmation_count=quality_state['confirmation_count'],
                horizontal_variance_m2=float(max(quality_state['covariance'][0,0],quality_state['covariance'][1,1])),
                status=fix['status'], bag_s=bag_s)))

        def clock(msg):
            nonlocal last_clock
            t = (msg.clock.sec*10**9 + msg.clock.nanosec-origin)*1e-9
            if last_quality and msg.clock.sec+msg.clock.nanosec*1e-9-last_quality['stamp_s'] > .5:
                filter_control.update(None)
            if last_clock is None or abs(t-last_clock) >= .2:
                snapshot('clock', str(t))
                last_clock = t

        node.create_subscription(Clock, '/clock', clock, qos_profile_sensor_data)
        node.create_subscription(NavSatFix, settings['topic'], gnss, qos_profile_sensor_data)
        node.create_subscription(Odometry, '/localization/ekf', pose, 500)
        node.create_subscription(Odometry, '/localization/ndt', fusion_measurement, 20)
        node.create_subscription(String, '/localization/ndt_status', ndt, 100)
        node.create_subscription(PointCloud2, '/localization/candidate_scan', scan, qos_profile_sensor_data)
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
