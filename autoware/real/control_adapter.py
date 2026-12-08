"""真实轨迹控制接入障碍门控；默认禁止输出，失效后必须重新启用。"""
import json
import math
import time
from pathlib import Path
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy
from autoware_control_msgs.msg import Control
from autoware_planning_msgs.msg import Trajectory
from nav_msgs.msg import Odometry
from std_msgs.msg import Bool, String
from geometry_msgs.msg import Twist


def to_twist(velocity,steer,config):
    if not all(math.isfinite(v) for v in (velocity,steer)):
        raise ValueError('控制指令包含无效数值')
    velocity=max(0.,min(config['max_speed'],velocity))
    steer=max(-config['max_steer_angle'],min(config['max_steer_angle'],steer))
    if config.get('kinematic_model','ackermann') != 'ackermann':
        raise ValueError('控制转换只支持阿克曼车型')
    wheel_base=config['wheel_base']
    if not math.isfinite(wheel_base) or wheel_base<=0:
        raise ValueError('真实轴距必须大于零')
    curvature=math.tan(steer)/wheel_base
    # 角速度超限时降低车速，保留目标曲率，不能仅裁剪 yaw 改变转弯半径。
    if abs(curvature)>1e-9:
        velocity=min(velocity,config['max_yaw_rate']/abs(curvature))
    return velocity,velocity*curvature


class ControlAdapter(Node):
    def __init__(self):
        super().__init__('real_control_adapter')
        self.config=json.loads(Path(__file__).with_name('vehicle.json').read_text())
        self.enabled=False;self.was_enabled=False;self.enable_at=0.;self.command=None;self.command_at=0.
        self.odom_at=0.;self.trajectory_at=0.;self.guard_at=0.;self.blocked=True
        self.output=None
        latched=QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(Bool,'/real/autonomous_enabled',self.on_enabled,latched)
        self.create_subscription(Control,'/minimal/controller_cmd',self.on_command,1)
        self.create_subscription(Odometry,'/localization/kinematic_state',self.on_odometry,1)
        self.create_subscription(Trajectory,'/planning/trajectory',self.on_trajectory,1)
        self.create_subscription(String,'/safety/obstacle_stop/status',self.on_guard,1)
        self.create_timer(.05,self.tick)

    def fresh(self,stamp):
        age=self.get_clock().now().nanoseconds/1e9-stamp.sec-stamp.nanosec/1e9
        return -.1 <= age <= .5

    def on_enabled(self,msg):
        self.enabled=msg.data;self.enable_at=time.monotonic()

    def on_command(self,msg):
        if self.fresh(msg.stamp):self.command=msg;self.command_at=time.monotonic()

    def on_odometry(self,msg):
        if self.fresh(msg.header.stamp):self.odom_at=time.monotonic()

    def on_trajectory(self,msg):
        if len(msg.points)>1 and self.fresh(msg.header.stamp):self.trajectory_at=time.monotonic()

    def on_guard(self,msg):
        try:self.blocked=bool(json.loads(msg.data)['blocked']);self.guard_at=time.monotonic()
        except (ValueError,KeyError):self.blocked=True

    def tick(self):
        now=time.monotonic()
        fresh=all(now-t<.3 for t in (self.enable_at,self.command_at,self.odom_at,self.trajectory_at,self.guard_at))
        conflict=any(p.node_name!=self.get_name() for p in self.get_publishers_info_by_topic('/adtoolbox/control/cmd_vel'))
        active=(self.enabled and fresh and not self.blocked and not conflict and self.command is not None
                and self.config.get('dimensions_verified') is True)
        message=Twist()
        if active:
            try:message.linear.x,message.angular.z=to_twist(self.command.longitudinal.velocity,self.command.lateral.steering_tire_angle,self.config)
            except ValueError:active=False
        # 默认只等待，不与手动控制争发零速。自动控制失效时补发停车。
        if active:
            if self.output is None:self.output=self.create_publisher(Twist,'/adtoolbox/control/cmd_vel',1)
            self.output.publish(message)
        elif self.output is not None:
            self.output.publish(Twist())
            self.destroy_publisher(self.output);self.output=None
        self.was_enabled=active
        dest=Path('/project/runs/real-stack/control.json');tmp=dest.with_suffix('.tmp')
        tmp.write_text(json.dumps({'received_at':time.time(),'active':bool(active),'ready':bool(fresh and not self.blocked),
            'message':'自动控制输出中' if active else '禁止行驶，等待显式启用及有效输入'}));tmp.replace(dest)


if __name__=='__main__':
    rclpy.init();node=ControlAdapter()
    try:rclpy.spin(node)
    finally:node.destroy_node();rclpy.try_shutdown()
