"""在域控运行的短生命周期手动控制会话；stdin 心跳过期即归零。"""
import json
import math
import os
import select
import sys
import time


def command(values):
    velocity, steering = values.get('velocity', 0), values.get('steering', 0)
    if (type(velocity) not in (int, float) or type(steering) not in (int, float)
            or not math.isfinite(velocity) or not math.isfinite(steering)
            or abs(velocity) > 0.3 or abs(steering) > 0.6):
        raise ValueError('速度或转角超限')
    # 差速底盘：以域控配置的 0.27m 等效轴距换算 yaw rate。
    return float(velocity), max(-0.8, min(0.8, velocity * math.tan(steering) / 0.27))


def main():
    import fcntl
    import rclpy
    from geometry_msgs.msg import Twist
    from nav_msgs.msg import Odometry
    from std_msgs.msg import String
    from rclpy.qos import qos_profile_sensor_data
    guard = open('/run/adtoolbox-manual.lock', 'w')
    fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    rclpy.init()
    node = rclpy.create_node('adtoolbox_manual_control')
    publisher = node.create_publisher(Twist, '/adtoolbox/control/cmd_vel', 1)
    feedback = [0.0]
    guard_status = [0.0]
    node.create_subscription(String, '/safety/obstacle_stop/status',
        lambda m: guard_status.__setitem__(0, time.monotonic()), 1)
    node.create_subscription(Odometry, '/sensing/odom', lambda m: feedback.__setitem__(0, time.monotonic()), qos_profile_sensor_data)
    vx = wz = 0.0
    last = time.monotonic()
    buffer = b''
    os.set_blocking(sys.stdin.fileno(), False)
    try:
        deadline = time.monotonic() + 3
        def guard_subscribed():
            return any(p.node_name == 'real_obstacle_guard' for p in
                       node.get_subscriptions_info_by_topic('/adtoolbox/control/cmd_vel'))
        while (not feedback[0] or not guard_status[0] or not guard_subscribed()) and time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.05)
        if not feedback[0]:
            raise RuntimeError('底盘 /odom 无反馈')
        if not guard_status[0]:
            raise RuntimeError('请先启动障碍停车节点')
        if not guard_subscribed():
            raise RuntimeError('未发现障碍门控的指令订阅')
        print(json.dumps({'state': 'ready'}), flush=True)
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.01)
            if select.select([sys.stdin], [], [], 0)[0]:
                part = os.read(sys.stdin.fileno(), 4096)
                if not part:
                    break
                buffer += part
                if len(buffer) > 8192:
                    break
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    vx, wz = command(json.loads(line))
                    last = time.monotonic()
            now = time.monotonic()
            # 两层保护：浏览器心跳和真实底盘反馈均必须保持新鲜。
            active = now - last <= 0.35 and now - feedback[0] <= 0.5 and now - guard_status[0] <= .3
            # 不与另一个 ROS 命令发布器争用底盘。
            writers = node.get_publishers_info_by_topic('/adtoolbox/control/cmd_vel')
            conflict = any(p.node_name != node.get_name() for p in writers)
            if conflict:
                vx = wz = 0.0
            message = Twist()
            message.linear.x = vx if active and not conflict else 0.0
            message.angular.z = wz if active and not conflict else 0.0
            publisher.publish(message)
            if now - last > 1.0 or now - feedback[0] > 0.5 or now - guard_status[0] > .3 or conflict:
                break
            time.sleep(0.04)
    finally:
        for _ in range(5):
            publisher.publish(Twist())
            time.sleep(0.03)
        node.destroy_node()
        rclpy.shutdown()
        guard.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False), flush=True)
