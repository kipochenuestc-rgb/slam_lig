import json
import math

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy
from autoware_planning_msgs.msg import LaneletRoute, Trajectory, TrajectoryPoint
from nav_msgs.msg import Odometry
from std_msgs.msg import String, Bool
from geometry import MapGeometry
from vehicle_config import load_vehicle_config


class LaneTrajectory(Node):
    def __init__(self):
        super().__init__('minimal_lane_trajectory')
        self.geometry = MapGeometry(self.declare_parameter('map_file', '').value)
        self.profile = load_vehicle_config()
        real_file = self.declare_parameter('real_vehicle_file', '').value
        if real_file:
            from pathlib import Path
            config = json.loads(Path(real_file).read_text())
            self.profile['vehicle'].update({k:v for k,v in config.items() if k in self.profile['vehicle']})
            self.profile['simulator'].update(steer_lim=config['max_steer_angle'],vel_lim=config['max_speed'])
        self.route_points = None
        self.speed = 0.0
        self.odometry = None
        self.enabled = False
        self.error = ''
        self.route_id = ''
        self.publisher = self.create_publisher(Trajectory, '/minimal/raw_trajectory', 1)
        self.state = self.create_publisher(String, '/minimal/route_status', 1)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(LaneletRoute, '/planning/route', self.on_route, latched)
        self.create_subscription(Odometry, '/localization/kinematic_state', self.on_odometry, 1)
        self.create_subscription(Bool, '/minimal/driving', self.on_driving, 1)
        self.create_subscription(Bool, '/minimal/reset', self.on_reset, latched)
        self.create_timer(0.1, self.publish)

    def on_odometry(self, message):
        self.odometry = message

    def on_driving(self, message):
        self.enabled = message.data

    def on_reset(self, message):
        self.route_points = None
        self.error = ''
        self.route_id = ''

    def on_route(self, route):
        self.route_points = None
        self.route_id = str(list(route.uuid.uuid))
        try:
            self.route_points, self.speed = self.geometry.route(
                [segment.preferred_primitive.id for segment in route.segments], route.start_pose, route.goal_pose,
                max_curvature=math.tan(min(self.profile['vehicle']['max_steer_angle'], self.profile['simulator']['steer_lim'])) / self.profile['vehicle']['wheel_base'])
            self.speed = min(self.speed, self.profile['simulator']['vel_lim'])
            self.error = ''
        except (ValueError, KeyError) as exception:
            self.error = str(exception)
            self.get_logger().error(self.error)

    def publish(self):
        ready = self.route_points is not None and self.odometry is not None
        self.state.publish(String(data=json.dumps({'ready': ready, 'error': self.error, 'route_id': self.route_id})))
        if not ready:
            return
        xyz = self.route_points
        pose = self.odometry.pose.pose.position
        nearest = int(np.argmin(np.linalg.norm(xyz[:, :2] - [pose.x, pose.y], axis=1)))
        points = xyz[max(0, nearest - 6):]
        if len(points) < 2:
            return
        remaining = np.r_[np.cumsum(np.linalg.norm(np.diff(points[:, :2], axis=0), axis=1)[::-1])[::-1], 0]
        result = Trajectory()
        result.header.frame_id = 'map'
        result.header.stamp = self.get_clock().now().to_msg()
        for index, point in enumerate(points):
            direction = points[min(index + 1, len(points) - 1)] - points[max(0, index - 1)]
            yaw = math.atan2(direction[1], direction[0])
            item = TrajectoryPoint()
            item.pose.position.x, item.pose.position.y, item.pose.position.z = map(float, point)
            item.pose.orientation.z = math.sin(yaw / 2)
            item.pose.orientation.w = math.cos(yaw / 2)
            item.longitudinal_velocity_mps = min(self.speed, math.sqrt(max(0.0, 1.2 * remaining[index]))) if self.enabled else 0.0
            result.points.append(item)
        self.publisher.publish(result)


def main():
    rclpy.init()
    node = LaneTrajectory()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
