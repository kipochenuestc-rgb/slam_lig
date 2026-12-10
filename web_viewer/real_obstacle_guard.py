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
from obstacle_geometry import (collision_points, vehicle_to_map, update_guard_latch,
                               valid_cloud_stamp_age, VEHICLE_FRONT_X, STOP_DISTANCE,
                               HALF_WIDTH)

# The fused four-lidar topic is delivered about 0.36 s after its capture stamp.
# Keep rejecting genuinely stale data while allowing normal transport latency.
class ObstacleGuard(Node):
    def __init__(self):
        super().__init__('real_obstacle_guard')
        self.observe = self.declare_parameter('observe_only', False).value
        self.tf = Buffer()
        self.listener = TransformListener(self.tf, self)
        self.request = Twist()
        self.request_at = self.cloud_at = self.odom_at = 0.0
        self.latched = True
        self.clear_since = None
        self.reason = '等待有效点云和底盘反馈'
        self.last_reported_reason = None
        self.cloud = None
        self.cloud_error = ''
        self.hits = np.empty((0, 3))
        self.pose = None
        self.pose_at = 0.0
        self.poses = []
        self.speed = self.yaw = 0.0
        self.output = self.create_publisher(Twist, '/cmd_vel', 1) if not self.observe else None
        self.status = self.create_publisher(String, '/safety/obstacle_stop/status', 1)
        self.markers = self.create_publisher(MarkerArray, '/safety/obstacle_stop/markers', 1)
        self.create_subscription(PointCloud2, '/sensing/point_cloud_hasco_4lidars', self.on_cloud, qos_profile_sensor_data)
        self.create_subscription(Twist, '/adtoolbox/control/cmd_vel', self.on_request, 1)
        self.create_subscription(Odometry, '/sensing/odom', self.on_odom, qos_profile_sensor_data)
        self.create_subscription(Odometry, '/localization/kinematic_state', self.on_pose, 1)
        self.create_service(Trigger, '/safety/obstacle_stop/resume', self.resume)
        self.create_timer(.05, self.tick)

    def on_odom(self, msg):
        self.speed, self.yaw = msg.twist.twist.linear.x, msg.twist.twist.angular.z
        self.odom_at = time.monotonic() if math.isfinite(self.speed) and math.isfinite(self.yaw) else 0.0

    def on_pose(self, msg):
        pose = msg.pose.pose
        position = pose.position
        orientation = pose.orientation
        speed = msg.twist.twist.linear.x
        yaw = msg.twist.twist.angular.z
        values = (position.x, position.y, position.z,
                  orientation.x, orientation.y, orientation.z, orientation.w)
        stamp = msg.header.stamp.sec + msg.header.stamp.nanosec / 1e9
        now_ros = self.get_clock().now().nanoseconds / 1e9
        if (msg.header.frame_id == 'map' and -.1 <= now_ros - stamp <= .5
                and all(math.isfinite(value) for value in values)
                and sum(value*value for value in values[3:]) > .5):
            self.pose = pose
            self.pose_at = time.monotonic()
            # StateAdapter republishes the same fresh wheel odometry with the
            # map pose. This keeps the guard safe when raw odometry discovery
            # is unavailable to this participant but localization is healthy.
            if math.isfinite(speed) and math.isfinite(yaw):
                self.speed, self.yaw = speed, yaw
                self.odom_at = self.pose_at

    def on_request(self, msg):
        # angular.z follows the custom chassis steering protocol (rad, left positive).
        if not all(math.isfinite(v) for v in (msg.linear.x, msg.angular.z)) or abs(msg.linear.x) > .3 or abs(msg.angular.z) > .6:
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
            if not valid_cloud_stamp_age(now_ros - stamp):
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
        self.hits = collision_points(self.cloud)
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
        if reason and reason != self.last_reported_reason:
            self.get_logger().warning(json.dumps({'stop_reason':reason,
                'cloud_age':time.monotonic()-self.cloud_at,
                'odom_age':time.monotonic()-self.odom_at,
                'obstacle_points':self.hits[:20].tolist()},ensure_ascii=False))
        self.last_reported_reason=reason
        self.latched, self.clear_since, self.reason = update_guard_latch(
            self.latched, self.clear_since, time.monotonic(), reason)
        active = not self.latched and time.monotonic() - self.request_at < .3
        if self.output:
            self.output.publish(self.request if active else Twist())
        health = {'blocked': self.latched,
            'reason': self.reason if self.latched else '通行', 'observe_only': self.observe,
            'cloud_age': round(time.monotonic()-self.cloud_at, 2) if self.cloud_at else None,
            'obstacle_points': len(self.hits),
            'map_pose_age': round(time.monotonic()-self.pose_at, 2) if self.pose_at else None,
            'marker_frame': 'map' if self.pose_at and time.monotonic()-self.pose_at <= .5 else None}
        self.status.publish(String(data=json.dumps(health, ensure_ascii=False)))
        if os.environ.get('OBSTACLE_STATUS_FILE'):
            destination = Path(os.environ['OBSTACLE_STATUS_FILE'])
            temporary = destination.with_suffix('.tmp')
            try:
                temporary.write_text(json.dumps({**health, 'received_at':time.time()}), encoding='utf-8')
                temporary.replace(destination)
            except OSError as exc:
                self.get_logger().warning(f'障碍状态文件暂时不可写: {exc}',throttle_duration_sec=10.)
        self.visualize()

    def visualize(self):
        if self.pose is None or time.monotonic()-self.pose_at > .5:
            # No valid map pose means there is no truthful way to place vehicle
            # relative points in RViz's map fixed frame. Clear old markers quietly.
            clear = Marker()
            clear.header.frame_id = 'map'
            clear.header.stamp = self.get_clock().now().to_msg()
            clear.action = Marker.DELETEALL
            self.markers.publish(MarkerArray(markers=[clear]))
            return
        position = self.pose.position
        orientation = self.pose.orientation
        origin = [position.x, position.y, position.z]
        rotation = [orientation.x, orientation.y, orientation.z, orientation.w]
        markers = []
        for ident, kind in ((0, Marker.LINE_LIST), (1, Marker.POINTS), (2, Marker.TEXT_VIEW_FACING)):
            m = Marker()
            # RViz 使用 map 固定坐标系；直接用新鲜定位位姿变换，避免依赖
            # perception_ground→map 这条可能缺失的 TF 链路。
            m.header.frame_id = 'map'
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
                corners = [(VEHICLE_FRONT_X, -HALF_WIDTH),
                           (VEHICLE_FRONT_X + STOP_DISTANCE, -HALF_WIDTH),
                           (VEHICLE_FRONT_X + STOP_DISTANCE, HALF_WIDTH),
                           (VEHICLE_FRONT_X, HALF_WIDTH)]
                for i in range(4):
                    for px,py in (corners[i],corners[(i+1)%4]):
                        mapped = vehicle_to_map([[px, py, .08]], origin, rotation)[0]
                        m.points.append(Point(x=float(mapped[0]),y=float(mapped[1]),z=float(mapped[2])))
            elif ident == 1:
                mapped = vehicle_to_map(self.hits[:2000], origin, rotation)
                m.points = [Point(x=float(x),y=float(y),z=float(z)) for x,y,z in mapped]
            else:
                mapped = vehicle_to_map([[0, 0, 1.8]], origin, rotation)[0]
                m.pose.position.x, m.pose.position.y, m.pose.position.z = map(float, mapped)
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
