"""低速障碍停车门控；支持在电脑 Humble Docker 内运行。"""
import json
import math
import time
import os
from pathlib import Path
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.executors import ExternalShutdownException
from rclpy.qos import qos_profile_sensor_data
from geometry_msgs.msg import Twist, Point
from nav_msgs.msg import Odometry
from sensor_msgs.msg import PointCloud2
from sensor_msgs_py import point_cloud2
from std_msgs.msg import String
from std_srvs.srv import Trigger
from tf2_ros import Buffer, TransformListener
from visualization_msgs.msg import Marker, MarkerArray
from obstacle_geometry import collision_points


class ObstacleGuard(Node):
    def __init__(self):
        super().__init__('real_obstacle_guard')
        self.observe = self.declare_parameter('observe_only', False).value
        self.tf = Buffer()
        self.listener = TransformListener(self.tf, self)
        self.request = Twist()
        self.request_at = self.cloud_at = self.odom_at = 0.0
        self.latched = True
        self.reason = '等待点云和人工恢复'
        self.cloud = None
        self.cloud_error = ''
        self.hits = np.empty((0, 3))
        self.poses = []
        self.speed = self.yaw = 0.0
        self.output = self.create_publisher(Twist, '/cmd_vel', 1) if not self.observe else None
        self.status = self.create_publisher(String, '/safety/obstacle_stop/status', 1)
        self.markers = self.create_publisher(MarkerArray, '/safety/obstacle_stop/markers', 1)
        self.create_subscription(PointCloud2, '/sensing/point_cloud_hasco_4lidars', self.on_cloud, qos_profile_sensor_data)
        self.create_subscription(Twist, '/adtoolbox/control/cmd_vel', self.on_request, 1)
        self.create_subscription(Odometry, '/sensing/odom', self.on_odom, qos_profile_sensor_data)
        self.create_service(Trigger, '/safety/obstacle_stop/resume', self.resume)
        self.create_timer(.05, self.tick)

    def on_odom(self, msg):
        self.speed, self.yaw = msg.twist.twist.linear.x, msg.twist.twist.angular.z
        self.odom_at = time.monotonic() if math.isfinite(self.speed) and math.isfinite(self.yaw) else 0.0

    def on_request(self, msg):
        if not all(math.isfinite(v) for v in (msg.linear.x, msg.angular.z)) or abs(msg.linear.x) > .3 or abs(msg.angular.z) > .8:
            self.latched = True
            self.reason = '指令无效或超出低速范围'
            return
        self.request = Twist()
        self.request.linear.x = msg.linear.x
        self.request.angular.z = msg.angular.z
        self.request_at = time.monotonic()

    def on_cloud(self, msg):
        try:
            now_ros = self.get_clock().now().nanoseconds / 1e9
            stamp = msg.header.stamp.sec + msg.header.stamp.nanosec / 1e9
            if not -.1 <= now_ros - stamp <= .5:
                raise ValueError('点云时间戳过期')
            # Humble read_points_numpy 检查全部字段类型；实际雷达还有 uint8 intensity、uint32 timestamp。
            rows = point_cloud2.read_points(msg, field_names=('x', 'y', 'z'), skip_nans=True)
            points = np.column_stack([rows[name].reshape(-1) for name in ('x', 'y', 'z')])
            if not len(points):
                raise ValueError('空点云')
            if msg.header.frame_id != 'perception_ground':
                transform = self.tf.lookup_transform('perception_ground', msg.header.frame_id,
                                                     rclpy.time.Time.from_msg(msg.header.stamp)).transform
                q = transform.rotation
                x, y, z, w = q.x, q.y, q.z, q.w
                rotation = np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                    [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                    [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])
                t = transform.translation
                points = points @ rotation.T + [t.x, t.y, t.z]
            self.cloud = points
            self.cloud_error = ''
            self.cloud_at = time.monotonic()
        except Exception as error:
            self.cloud_at = 0
            self.cloud_error = str(error)[:150]
            self.latched = True
            self.reason = '点云或 TF 无效: ' + str(error)[:100]

    def assess(self):
        now = time.monotonic()
        if now - self.cloud_at > .5:
            return '点云无效: ' + self.cloud_error if self.cloud_error else '点云缺失或超时'
        if now - self.odom_at > .5:
            return '底盘反馈缺失或超时'
        # 同时检查期望行驶方向与当前运动，避免倒车或急转命令改变检测区。
        first, self.poses = collision_points(self.cloud, self.request.linear.x, self.request.angular.z)
        second, _ = collision_points(self.cloud, self.speed, self.yaw)
        self.hits = np.concatenate([first, second])
        if len(self.hits):
            return '检测区域内有障碍物'
        return ''

    def resume(self, request, response):
        reason = self.assess()
        if abs(self.speed) > .02 or abs(self.request.linear.x) > .001 or abs(self.request.angular.z) > .001:
            reason = '请先松开控制并停稳'
        response.success = not reason
        response.message = reason or '已恢复，等待新的控制指令'
        if not reason:
            self.latched = False
            self.request_at = 0.0
        return response

    def tick(self):
        reason = self.assess()
        if self.output and any(p.node_name != self.get_name() for p in self.get_publishers_info_by_topic('/cmd_vel')):
            reason = '发现其他底盘指令发布器'
        if reason:
            self.latched = True
            self.reason = reason
        active = not self.latched and time.monotonic() - self.request_at < .3
        if self.output:
            self.output.publish(self.request if active else Twist())
        health = {'blocked': self.latched,
            'reason': self.reason if self.latched else '通行', 'observe_only': self.observe,
            'cloud_age': round(time.monotonic()-self.cloud_at, 2) if self.cloud_at else None,
            'obstacle_points': len(self.hits)}
        self.status.publish(String(data=json.dumps(health, ensure_ascii=False)))
        if os.environ.get('OBSTACLE_STATUS_FILE'):
            destination = Path(os.environ['OBSTACLE_STATUS_FILE'])
            temporary = destination.with_suffix('.tmp')
            temporary.write_text(json.dumps({**health, 'received_at':time.time()}), encoding='utf-8')
            temporary.replace(destination)
        self.visualize()

    def visualize(self):
        markers = []
        for ident, kind in ((0, Marker.LINE_LIST), (1, Marker.POINTS), (2, Marker.TEXT_VIEW_FACING)):
            m = Marker()
            m.header.frame_id = 'perception_ground'
            m.header.stamp = self.get_clock().now().to_msg()
            m.ns = 'obstacle_stop'
            m.id, m.type, m.action = ident, kind, Marker.ADD
            m.pose.orientation.w = 1.0
            m.color.a = .9
            m.color.r = 1.0 if self.latched else .1
            m.color.g = .2 if self.latched else 1.0
            m.scale.x = m.scale.y = .035 if ident != 2 else .2
            m.scale.z = .2
            m.lifetime.nanosec = 300000000
            if ident == 0:
                for x,y,a in self.poses:
                    corners = [(x+dx*math.cos(a)-dy*math.sin(a),y+dx*math.sin(a)+dy*math.cos(a))
                               for dx,dy in [(-.6,-.48),(.6,-.48),(.6,.48),(-.6,.48)]]
                    for i in range(4):
                        for px,py in (corners[i],corners[(i+1)%4]):m.points.append(Point(x=px,y=py,z=.08))
            elif ident == 1:
                m.points = [Point(x=float(x),y=float(y),z=float(z)) for x,y,z in self.hits[:2000]]
            else:
                m.pose.position.z = 1.8
                m.text = self.reason if self.latched else 'CLEAR'
            markers.append(m)
        self.markers.publish(MarkerArray(markers=markers))


def main():
    import fcntl
    guard_lock = open('/run/adtoolbox-obstacle-guard.lock', 'w')
    fcntl.flock(guard_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    rclpy.init()
    node = ObstacleGuard()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node.output and rclpy.ok():
            for _ in range(3):
                node.output.publish(Twist())
                time.sleep(.05)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
        guard_lock.close()


if __name__ == '__main__':
    main()
