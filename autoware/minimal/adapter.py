import copy
import json
import math
import os
from pathlib import Path
import time
import uuid

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy
from geometry_msgs.msg import PoseWithCovarianceStamped, PoseStamped, Point
from nav_msgs.msg import Odometry
from std_msgs.msg import Bool, String
from std_srvs.srv import Trigger
from rcl_interfaces.srv import SetParametersAtomically
from rcl_interfaces.msg import ParameterType
from visualization_msgs.msg import Marker, MarkerArray
from autoware_control_msgs.msg import Control
from autoware_vehicle_msgs.msg import GearCommand, Engage
from autoware_adapi_v1_msgs.msg import OperationModeState
from autoware_planning_msgs.msg import Trajectory
from autoware_map_msgs.msg import LaneletMapBin
from autoware_planning_msgs.srv import SetWaypointRoute, ClearRoute
from geometry import MapGeometry
from vehicle_config import load_vehicle_config


class SimAdapter(Node):
    def __init__(self):
        super().__init__('minimal_sim_adapter')
        self.geometry = MapGeometry(self.declare_parameter('map_file', '').value)
        self.profile = load_vehicle_config()
        self.status_file = Path(self.declare_parameter('status_file', '/tmp/minimal-status.json').value)
        self.odometry = None
        self.odom_time = 0.0
        self.initialized = False
        self.map_ready = False
        self.driving = False
        self.stopping = False
        self.ready = False
        self.error = ''
        self.goal = None
        self.command = None
        self.command_time = 0.0
        self.trajectory_time = 0.0
        self.pending = False
        self.route_epoch = 0
        self.expected_route_id = None
        self.marker_counter = 0
        line = next(iter(self.geometry.lanes.values()))['center']
        def suggested(index):
            point = line[index]
            direction = line[index + 1] - point
            return dict(x=float(point[0]), y=float(point[1]),
                        yaw=math.degrees(math.atan2(direction[1], direction[0])))
        self.suggested_start = suggested(min(20, len(line) // 5))
        self.suggested_goal = suggested(min(80, len(line) - 2))
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.control = self.create_publisher(Control, '/control/command/control_cmd', 1)
        self.gear = self.create_publisher(GearCommand, '/control/command/gear_cmd', 1)
        self.engage = self.create_publisher(Engage, '/vehicle/engage', 1)
        self.mode = self.create_publisher(OperationModeState, '/system/operation_mode/state', latched)
        self.enabled = self.create_publisher(Bool, '/minimal/driving', 1)
        self.reset = self.create_publisher(Bool, '/minimal/reset', latched)
        self.initial_pose = self.create_publisher(PoseWithCovarianceStamped, '/initialpose3d', 1)
        self.markers = self.create_publisher(MarkerArray, '/minimal/markers', latched)
        self.route_client = self.create_client(SetWaypointRoute, '/planning/mission_planner/set_waypoint_route')
        self.clear_client = self.create_client(ClearRoute, '/planning/mission_planner/clear_route')
        self.create_subscription(PoseWithCovarianceStamped, '/initialpose', self.on_initial_pose, 1)
        self.create_subscription(PoseStamped, '/goal_pose', self.on_goal, 1)
        self.create_subscription(Odometry, '/localization/kinematic_state', self.on_odometry, 1)
        self.create_subscription(Control, '/minimal/controller_cmd', self.on_command, 1)
        self.create_subscription(Trajectory, '/planning/trajectory', self.on_trajectory, 1)
        self.create_subscription(String, '/minimal/route_status', self.on_route_status, 1)
        self.create_subscription(LaneletMapBin, '/map/vector_map', self.on_map, latched)
        self.create_service(Trigger, '/minimal/start', self.start)
        self.create_service(Trigger, '/minimal/stop', self.stop)
        self.create_service(SetParametersAtomically, '/minimal/set_pose', self.set_pose)
        self.create_timer(0.03, self.tick)
        self.create_timer(0.5, self.write_status)
        self.reset.publish(Bool(data=True))

    def on_map(self, message):
        self.map_ready = True

    def pose_message(self, values):
        message = PoseStamped()
        message.header.frame_id = 'map'
        message.header.stamp = self.get_clock().now().to_msg()
        message.pose.position.x = values['x']
        message.pose.position.y = values['y']
        yaw = math.radians(values['yaw'])
        message.pose.orientation.z = math.sin(yaw / 2)
        message.pose.orientation.w = math.cos(yaw / 2)
        return message

    def set_pose(self, request, response):
        values = {}
        for parameter in request.parameters:
            if parameter.name == 'target' and parameter.value.type == ParameterType.PARAMETER_STRING:
                values['target'] = parameter.value.string_value
            elif parameter.name in ('x', 'y', 'yaw') and parameter.value.type == ParameterType.PARAMETER_DOUBLE:
                values[parameter.name] = parameter.value.double_value
        if set(values) != {'target', 'x', 'y', 'yaw'} or values.get('target') not in ('initial', 'goal') or not all(math.isfinite(values[key]) for key in ('x', 'y', 'yaw')):
            response.result.reason = '位置输入无效'
            return response
        message = self.pose_message(values)
        if values['target'] == 'initial':
            initial = PoseWithCovarianceStamped(header=message.header)
            initial.pose.pose = message.pose
            self.on_initial_pose(initial)
        else:
            self.on_goal(message)
        response.result.successful = not self.error
        response.result.reason = self.error or '已提交' + ('起点' if values['target'] == 'initial' else '终点')
        return response

    def on_odometry(self, message):
        self.odometry = message
        self.odom_time = time.monotonic()

    def on_command(self, message):
        self.command = message
        self.command_time = time.monotonic()

    def on_trajectory(self, message):
        if len(message.points) >= 2:
            self.trajectory_time = time.monotonic()
            self.last_trajectory = message

    def on_route_status(self, message):
        state = json.loads(message.data)
        if self.expected_route_id is not None and state.get('route_id') == self.expected_route_id:
            self.ready = state['ready']
            self.error = state['error']
            if self.error:
                self.driving = False

    def speed(self):
        return abs(self.odometry.twist.twist.linear.x) if self.odometry else 0.0

    def on_initial_pose(self, message):
        if self.driving or self.speed() > 0.05 or self.pending:
            self.error = '请先停车，再设置起点'
            return
        if message.header.frame_id != 'map':
            self.error = '初始位置必须使用 map 坐标系'
            return
        try:
            pose = copy.deepcopy(message)
            pose.pose.pose = self.geometry.nearest_pose(pose.pose.pose)
        except ValueError as exception:
            self.error = str(exception)
            return
        self.route_epoch += 1
        self.command_time = 0.0
        self.expected_route_id = None
        self.ready = False
        self.trajectory_time = 0.0
        if hasattr(self, 'last_trajectory'):
            del self.last_trajectory
        self.goal = None
        self.reset.publish(Bool(data=True))
        if self.clear_client.service_is_ready():
            self.clear_client.call_async(ClearRoute.Request())
        pose.header.stamp = self.get_clock().now().to_msg()
        self.initial_pose.publish(pose)
        self.initialized = True
        self.error = ''

    def on_goal(self, message):
        if not self.initialized or not self.odometry:
            self.error = '请先设置初始位置'
            return
        if self.driving or self.speed() > 0.05 or self.pending:
            self.error = '请先停车，等待当前路线请求完成'
            return
        if message.header.frame_id != 'map' or not self.route_client.service_is_ready():
            self.error = '路线服务尚未就绪或坐标系错误'
            return
        request = SetWaypointRoute.Request()
        request.header = message.header
        try:
            request.goal_pose = self.geometry.nearest_pose(copy.deepcopy(message.pose))
        except ValueError as exception:
            self.error = str(exception)
            return
        request.uuid.uuid = list(uuid.uuid4().bytes)
        self.expected_route_id = str(list(request.uuid.uuid))
        self.goal = request.goal_pose
        self.pending = True
        self.command_time = 0.0
        self.ready = False
        self.trajectory_time = 0.0
        self.error = ''
        self.reset.publish(Bool(data=True))
        epoch = self.route_epoch
        def route_done(future):
            self.pending = False
            if epoch != self.route_epoch:
                return
            try:
                response = future.result()
                if not response.status.success:
                    self.error = response.status.message or '无法规划连通的路线'
            except Exception as exception:
                self.error = str(exception)
        # Clear a previous route before submitting a new goal.
        def submit(_=None):
            self.route_client.call_async(request).add_done_callback(route_done)
        if self.clear_client.service_is_ready():
            self.clear_client.call_async(ClearRoute.Request()).add_done_callback(submit)
        else:
            submit()

    def start(self, request, response):
        if self.stopping:
            response.success = False
            response.message = '请等待车辆停稳'
            return response
        if not self.ready or self.error or time.monotonic() - self.trajectory_time > 1.0:
            response.success = False
            response.message = self.error or '请先设置起点和终点，等待轨迹生成'
            return response
        if time.monotonic() - self.odom_time > 0.5:
            response.success = False
            response.message = '车辆状态已超时'
            return response
        self.driving = True
        self.stopping = False
        response.success = True
        response.message = '开始行驶'
        return response

    def stop(self, request, response):
        self.driving = False
        self.stopping = self.speed() > 0.05
        response.success = True
        response.message = '已请求停车'
        return response

    def tick(self):
        now = self.get_clock().now().to_msg()
        if not self.initialized and self.map_ready and self.initial_pose.get_subscription_count() > 0:
            message = self.pose_message(self.suggested_start)
            initial = PoseWithCovarianceStamped(header=message.header)
            initial.pose.pose = message.pose
            self.on_initial_pose(initial)
        if self.driving and (time.monotonic() - self.command_time > 0.8 or time.monotonic() - self.odom_time > 0.5):
            self.driving = False
            self.error = '控制或车辆状态超时，已停车'
        if self.driving and self.goal and self.odometry:
            position = self.odometry.pose.pose.position
            distance = math.hypot(position.x - self.goal.position.x, position.y - self.goal.position.y)
            if distance < 1.0 and self.speed() < 0.1:
                self.driving = False
                self.ready = False
                self.error = ''
        if self.stopping and self.speed() < 0.05:
            self.stopping = False
        command = Control()
        if self.driving and self.command:
            command = copy.deepcopy(self.command)
            command.longitudinal.velocity = max(0.0, min(2.0, self.profile['simulator']['vel_lim'], command.longitudinal.velocity))
            command.longitudinal.acceleration = max(-2.0, min(1.0, command.longitudinal.acceleration))
        else:
            command.longitudinal.acceleration = -1.5 if self.speed() > 0.01 else 0.0
            command.longitudinal.is_defined_acceleration = True
            if self.command:
                command.lateral = copy.deepcopy(self.command.lateral)
        command.stamp = command.lateral.stamp = command.longitudinal.stamp = now
        self.control.publish(command)
        self.gear.publish(GearCommand(stamp=now, command=GearCommand.DRIVE))
        self.engage.publish(Engage(stamp=now, engage=True))
        self.enabled.publish(Bool(data=self.driving))
        mode = OperationModeState(stamp=now, mode=OperationModeState.AUTONOMOUS if self.driving else OperationModeState.STOP,
                                  is_autoware_control_enabled=True, is_stop_mode_available=True,
                                  is_autonomous_mode_available=self.ready)
        self.mode.publish(mode)
        self.marker_counter += 1
        if self.marker_counter % 30 == 0:
            self.publish_markers()

    def publish_markers(self):
        result = MarkerArray()
        for identifier, lane in self.geometry.lanes.items():
            for offset, role in enumerate(('left', 'right', 'center')):
                marker = Marker()
                marker.header.frame_id = 'map'
                marker.ns = role
                marker.id = identifier
                marker.type = Marker.LINE_STRIP
                marker.pose.orientation.w = 1.0
                marker.scale.x = 0.08 if role == 'center' else 0.15
                marker.color.r, marker.color.g, marker.color.b, marker.color.a = (1.0, 0.65, 0.15, 1.0) if role == 'center' else (0.7, 0.8, 0.8, 1.0)
                marker.points = [Point(x=float(p[0]), y=float(p[1]), z=float(p[2])) for p in lane[role]]
                result.markers.append(marker)
        if self.odometry:
            marker = Marker()
            marker.header.frame_id = 'base_link'
            marker.ns = 'vehicle'
            marker.id = 0
            marker.type = Marker.CUBE
            vehicle = self.profile['vehicle']
            length = vehicle['rear_overhang'] + vehicle['wheel_base'] + vehicle['front_overhang']
            marker.pose.position.x = length / 2 - vehicle['rear_overhang']
            marker.pose.position.y = (vehicle['left_overhang'] - vehicle['right_overhang']) / 2
            marker.pose.position.z = vehicle['vehicle_height'] / 2
            marker.pose.orientation.w = 1.0
            marker.scale.x = length
            marker.scale.y = vehicle['wheel_tread'] + vehicle['wheel_width'] + vehicle['left_overhang'] + vehicle['right_overhang']
            marker.scale.z = vehicle['vehicle_height']
            marker.color.g, marker.color.b, marker.color.a = 0.8, 0.7, 0.9
            result.markers.append(marker)
        if hasattr(self, 'last_trajectory'):
            marker = Marker()
            marker.header.frame_id = 'map'
            marker.ns = 'trajectory'
            marker.id = 0
            marker.type = Marker.LINE_STRIP
            marker.pose.orientation.w = 1.0
            marker.scale.x = 0.12
            marker.color.g, marker.color.b, marker.color.a = 1.0, 0.3, 1.0
            marker.points = [point.pose.position for point in self.last_trajectory.points]
            result.markers.append(marker)
        self.markers.publish(result)

    def write_status(self):
        state = '等待起点'
        if self.initialized:
            state = '等待终点'
        if self.pending:
            state = '正在规划'
        if self.ready:
            state = '准备就绪'
        if self.driving:
            state = '正在行驶'
        if self.stopping:
            state = '正在停车'
        data = {'state': state, 'ready': self.ready and not self.error, 'map_ready': self.map_ready, 'driving': self.driving,
                'suggested_start': self.suggested_start, 'suggested_goal': self.suggested_goal,
                'vehicle_name': self.profile['name'],
                'position': {'x': self.odometry.pose.pose.position.x, 'y': self.odometry.pose.pose.position.y,
                             'z': self.odometry.pose.pose.position.z} if self.odometry else None,
                'speed': self.speed(), 'error': self.error, 'updated': time.time(),
                'nodes': sorted(set(namespace.rstrip('/') + '/' + name for name, namespace in self.get_node_names_and_namespaces()
                                    if not name.startswith('_ros2cli_daemon')))}
        self.status_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.status_file.with_suffix('.tmp')
        temporary.write_text(json.dumps(data, ensure_ascii=False))
        os.replace(temporary, self.status_file)


def main():
    rclpy.init()
    node = SimAdapter()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
