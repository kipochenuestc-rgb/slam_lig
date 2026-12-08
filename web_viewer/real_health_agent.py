"""短时订阅实际数据，返回节点与关键话题接收健康度。"""
import json
import time


def main():
    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from rosidl_runtime_py.utilities import get_message
    from std_msgs.msg import String
    rclpy.init()
    node = rclpy.create_node('adtoolbox_health_probe')
    topics = {
        '/sensing/point_cloud_hasco_4lidars': 'sensor_msgs/msg/PointCloud2',
        '/sensing/Data_IMU': 'sensor_msgs/msg/Imu',
        '/sensing/Data_Cam_Global': 'sensor_msgs/msg/Image',
        '/sensing/Data_GPS': 'sensor_msgs/msg/NavSatFix',
        '/sensing/odom': 'nav_msgs/msg/Odometry',
        '/vehicle/status/velocity_status': 'autoware_vehicle_msgs/msg/VelocityReport',
    }
    samples = {t: {'count': 0, 'last': None} for t in topics}
    subscriptions = []
    def receive(topic):
        samples[topic]['count'] += 1
        samples[topic]['last'] = time.monotonic()
    errors = {}
    guard = [None]
    def on_guard(msg):
        try:
            guard[0] = json.loads(msg.data)
        except ValueError:
            pass
    subscriptions.append(node.create_subscription(String, '/safety/obstacle_stop/status', on_guard, 1))
    topics['/safety/obstacle_stop/status'] = 'std_msgs/msg/String'
    samples['/safety/obstacle_stop/status'] = {'count': 0, 'last': None}
    for topic, typename in topics.items():
        try:
            subscriptions.append(node.create_subscription(get_message(typename), topic,
                lambda _, t=topic: receive(t), qos_profile_sensor_data, raw=True))
        except Exception:
            errors[topic] = '消息类型不可用'
    start = time.monotonic()
    while time.monotonic() - start < 3:
        rclpy.spin_once(node, timeout_sec=0.05)
    now = time.monotonic()
    graph = sorted(set(ns.rstrip('/') + '/' + name for name, ns in node.get_node_names_and_namespaces()
                       if name != node.get_name()))
    for topic, item in samples.items():
        item['hz'] = round(item['count'] / (now - start), 1)
        last = item.pop('last')
        item['age'] = round(now - last, 2) if last is not None else None
        item['error'] = errors.get(topic)
    print(json.dumps({'nodes': graph, 'samples': samples, 'obstacle_stop': guard[0]}), flush=True)
    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
