"""把经过确认的真实定位及轮速连接到规划器；不生成模拟位姿。"""
import copy
import json
import time
import uuid
import math
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, qos_profile_sensor_data
from nav_msgs.msg import Odometry
from geometry_msgs.msg import AccelWithCovarianceStamped, PoseStamped, TransformStamped
from autoware_adapi_v1_msgs.msg import OperationModeState
from autoware_planning_msgs.srv import SetWaypointRoute, ClearRoute
from autoware_vehicle_msgs.msg import SteeringReport
from std_msgs.msg import String, Bool
from std_srvs.srv import SetBool
from tf2_ros import TransformBroadcaster


class StateAdapter(Node):
    def __init__(self):
        super().__init__('real_state_adapter')
        root=Path('/project'); folder=root/'maps/map_20261128_164837'
        self.vehicle_config=json.loads(Path(__file__).with_name('vehicle.json').read_text())
        run=json.loads((folder/'localization_source.json').read_text())['run']
        alignment=json.loads((root/'runs'/run/'gnss_alignment.json').read_text())
        self.rotation=np.asarray(alignment['enu_to_map_rotation'])
        self.translation=np.asarray(alignment['enu_to_map_translation'])
        self.height=alignment['reference_wgs84'][2]
        self.pose=None;self.pose_at=0.;self.wheel=None;self.wheel_at=0.;self.good_at=0.
        self.guard_at=0.;self.blocked=True;self.enabled=False;self.error='等待真实定位和底盘反馈'
        self.disable_reason='';self.quality_detail={};self.guard_reason='';self.rejected_stamps={}
        self.route=self.create_client(SetWaypointRoute,'/planning/mission_planner/set_waypoint_route')
        self.clear_route=self.create_client(ClearRoute,'/planning/mission_planner/clear_route')
        self.pending=False
        self.planning_state='idle';self.planning_message='请在 RViz 设置终点'
        self.planning_started=0.;self.expected_route_id='';self.last_goal=None
        latched=QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.odom=self.create_publisher(Odometry,'/localization/kinematic_state',1)
        self.accel=self.create_publisher(AccelWithCovarianceStamped,'/localization/acceleration',1)
        self.steering=self.create_publisher(SteeringReport,'/vehicle/status/steering_status',1)
        self.mode=self.create_publisher(OperationModeState,'/system/operation_mode/state',latched)
        self.driving=self.create_publisher(Bool,'/minimal/driving',latched)
        self.enabled_pub=self.create_publisher(Bool,'/real/autonomous_enabled',latched)
        self.tf=TransformBroadcaster(self)
        self.previous_speed=None;self.acceleration=0.
        self.create_subscription(Odometry,'/localization/ekf',self.on_pose,1)
        self.create_subscription(Odometry,'/sensing/odom',self.on_wheel,qos_profile_sensor_data)
        self.create_subscription(String,'/localization/ndt_status',self.on_quality,1)
        self.create_subscription(String,'/safety/obstacle_stop/status',self.on_guard,1)
        self.create_subscription(PoseStamped,'/goal_pose',self.on_goal,1)
        self.create_subscription(String,'/minimal/route_status',self.on_trajectory_status,1)
        self.create_service(SetBool,'/real/set_autonomous_enabled',self.enable)
        self.create_timer(.05,self.tick)

    def fresh_stamp(self,stamp):
        age=self.get_clock().now().nanoseconds/1e9-stamp.sec-stamp.nanosec/1e9
        return -.1 <= age <= .5

    def on_pose(self,msg):
        p=msg.pose.pose.position;q=msg.pose.pose.orientation
        values=(p.x,p.y,p.z,q.x,q.y,q.z,q.w)
        if (all(math.isfinite(v) for v in values) and sum(v*v for v in values[3:])>.1
                and msg.header.frame_id=='map' and self.fresh_stamp(msg.header.stamp)):
            self.pose=msg;self.pose_at=time.monotonic()
        else:self.rejected_stamps['pose']=self.get_clock().now().nanoseconds/1e9-msg.header.stamp.sec-msg.header.stamp.nanosec/1e9

    def on_wheel(self,msg):
        if not self.fresh_stamp(msg.header.stamp):
            self.rejected_stamps['wheel']=self.get_clock().now().nanoseconds/1e9-msg.header.stamp.sec-msg.header.stamp.nanosec/1e9
            return
        now=time.monotonic();speed=msg.twist.twist.linear.x
        if not all(math.isfinite(v) for v in (speed,msg.twist.twist.angular.z)):return
        if self.previous_speed is not None and now>self.wheel_at:
            self.acceleration=float(np.clip((speed-self.previous_speed)/(now-self.wheel_at),-5,5))
        self.previous_speed=speed;self.wheel=msg;self.wheel_at=now

    def on_quality(self,msg):
        try:
            data=json.loads(msg.data)
            age=self.get_clock().now().nanoseconds/1e9-data.get('stamp_s',0)
            self.quality_detail={'age_s':age,'accepted':data.get('accepted'),'initialized':data.get('initialized'),'reasons':data.get('rejection_reasons')}
            if not (data.get('accepted') and data.get('initialized')):
                self.good_at=0.
            elif -.1<=age<=.5:
                self.good_at=time.monotonic()
            # 延迟到达的成功消息不能抹掉上一条有效记录；ready() 仍在
            # 最后一次新鲜成功消息之后 0.5 秒失效，失败匹配则立即失效。
        except ValueError:self.good_at=0.

    def on_guard(self,msg):
        try:
            data=json.loads(msg.data);self.blocked=bool(data['blocked']);self.guard_reason=data.get('reason','');self.guard_at=time.monotonic()
        except (ValueError,KeyError):self.blocked=True

    def ready(self):
        now=time.monotonic()
        return self.pose is not None and self.wheel is not None and all(now-t<.5 for t in (self.pose_at,self.wheel_at,self.good_at))

    def enable(self,req,res):
        if not req.data:self.enabled=False;res.success=True;res.message='自动控制已禁用';return res
        if self.vehicle_config.get('dimensions_verified') is not True:
            self.enabled=False;res.success=False;res.message='真实轴距与车辆尺寸尚未确认，禁止自动行驶';return res
        res.success=self.ready() and not self.blocked and time.monotonic()-self.guard_at<.3
        self.enabled=res.success
        res.message='自动控制已启用' if res.success else '定位、底盘或障碍状态未就绪'
        return res

    def on_trajectory_status(self,msg):
        try:data=json.loads(msg.data)
        except ValueError:return
        if data.get('route_id')!=self.expected_route_id or not self.expected_route_id:return
        if data.get('error'):
            self.planning_state='failed';self.planning_message='轨迹生成失败：'+data['error']
        elif data.get('ready') and not self.pending:
            self.planning_state='success';self.planning_message='路径及轨迹已生成；行驶状态见自动控制'

    def on_goal(self,msg):
        self.last_goal={'x':msg.pose.position.x,'y':msg.pose.position.y,'z':msg.pose.position.z}
        self.planning_state='failed'
        if not self.ready() or self.enabled or abs(self.wheel.twist.twist.linear.x)>.02 or self.pending:
            self.error='停车并等待有效定位后再设置目标';self.planning_message=self.error;return
        if msg.header.frame_id!='map' or not self.route.service_is_ready():
            self.error='目标坐标系或路由服务未就绪';self.planning_message=self.error;return
        request=SetWaypointRoute.Request();request.header=msg.header;request.goal_pose=msg.pose
        request.uuid.uuid=list(uuid.uuid4().bytes)
        self.expected_route_id=str(list(request.uuid.uuid))
        self.planning_started=time.monotonic();self.planning_state='planning';self.planning_message='正在清除上一程并规划新路线…'
        self.pending=True
        def done(future):
            self.pending=False
            try:
                result=future.result();self.error=result.status.message
                if not result.status.success:
                    reason=result.status.message or '规划服务未提供原因'
                    if 'planned route is empty' in reason:
                        reason='规划结果为空：请检查起点、终点是否在可通行车道内、目标朝向及车道连通性（规划器未提供更详细原因）'
                    elif 'ARRIVED' in reason:
                        reason='上一程仍为已到达状态，当前不允许设置新路线'
                    self.planning_state='failed';self.planning_message=f'路线规划失败（代码 {result.status.code}）：{reason}'
                else:
                    self.planning_message='路线已接受，正在生成轨迹…'
            except Exception as exc:
                self.error=str(exc);self.planning_state='failed';self.planning_message='规划服务异常：'+str(exc)
        # ARRIVED 状态不能直接设下一程；停车后清除上一程再提交。
        # 新目标失败时也不应继续沿旧路线行驶。
        if not self.clear_route.service_is_ready():
            self.pending=False;self.error='清除上一程路线服务未就绪';self.planning_state='failed';self.planning_message=self.error;return
        def cleared(future):
            try:
                result=future.result()
                if not result.status.success:
                    self.pending=False;self.error='清除上一程路线失败: '+str(result);self.planning_state='failed';self.planning_message=self.error;return
                self.route.call_async(request).add_done_callback(done)
            except Exception as exc:
                self.pending=False;self.error=str(exc);self.planning_state='failed';self.planning_message='清除路线异常：'+str(exc)
        self.clear_route.call_async(ClearRoute.Request()).add_done_callback(cleared)

    def tick(self):
        ready=self.ready();now=self.get_clock().now().to_msg()
        if self.planning_state=='planning' and time.monotonic()-self.planning_started>10:
            self.planning_state='timeout';self.planning_message='规划超过 10 秒仍未完成，请检查规划节点、服务与轨迹生成日志；尚未确认成功'
        if not ready or self.blocked or time.monotonic()-self.guard_at>.3:
            if self.enabled:
                clock=time.monotonic()
                self.disable_reason=json.dumps({'ages':{k:round(clock-v,3) for k,v in [('pose',self.pose_at),('wheel',self.wheel_at),('quality',self.good_at),('guard',self.guard_at)]},'quality':self.quality_detail,'blocked':self.blocked,'guard_reason':self.guard_reason,'rejected_stamps':self.rejected_stamps},ensure_ascii=False)
                self.get_logger().error('自动控制退出: '+self.disable_reason)
            self.enabled=False
        self.driving.publish(Bool(data=self.enabled));self.enabled_pub.publish(Bool(data=self.enabled))
        self.mode.publish(OperationModeState(stamp=now,mode=OperationModeState.AUTONOMOUS if self.enabled else OperationModeState.STOP,
            is_autoware_control_enabled=self.enabled,is_stop_mode_available=True,is_autonomous_mode_available=ready))
        if ready:
            msg=copy.deepcopy(self.pose);p=msg.pose.pose.position;q=msg.pose.pose.orientation
            xyz=self.rotation.T@(np.array([p.x,p.y,p.z])-self.translation);xyz[2]+=self.height
            p.x,p.y,p.z=map(float,xyz)
            quat=(Rotation.from_matrix(self.rotation.T)*Rotation.from_quat([q.x,q.y,q.z,q.w])).as_quat()
            q.x,q.y,q.z,q.w=map(float,quat)
            # Position covariance is in the original map axes; rotate into the exported map axes.
            transform=np.zeros((6,6));transform[:3,:3]=self.rotation.T;transform[3:,3:]=self.rotation.T
            msg.pose.covariance=(transform@np.asarray(msg.pose.covariance).reshape(6,6)@transform.T).reshape(-1).tolist()
            msg.child_frame_id='base_link';msg.twist=copy.deepcopy(self.wheel.twist)
            self.odom.publish(msg)
            tf=TransformStamped(header=msg.header,child_frame_id='base_link')
            tf.transform.translation.x=p.x;tf.transform.translation.y=p.y;tf.transform.translation.z=p.z
            tf.transform.rotation=q;self.tf.sendTransform(tf)
            accel=AccelWithCovarianceStamped();accel.header.stamp=now;accel.header.frame_id='base_link'
            accel.accel.accel.linear.x=self.acceleration;self.accel.publish(accel)
            speed=self.wheel.twist.twist.linear.x;yaw=self.wheel.twist.twist.angular.z
            steer=SteeringReport();steer.stamp=now
            # 这是从速度/角速度推算的运动学转角，不是真实转角传感器反馈。
            steer.steering_tire_angle=float(np.arctan(self.vehicle_config['wheel_base']*yaw/speed)) if abs(speed)>.02 else 0.
            self.steering.publish(steer)
        path=Path('/project/runs/real-stack/planning.json')
        temporary=path.with_suffix('.tmp')
        try:
            temporary.write_text(json.dumps({'received_at':time.time(),'ready':ready,'enabled':self.enabled,
                'message':'真实定位和反馈已连接' if ready else '等待有效 NDT 定位及新鲜底盘反馈','route_status':self.error,'disable_reason':self.disable_reason,'quality_detail':self.quality_detail,'rejected_stamps':self.rejected_stamps,
                'planning':{'state':self.planning_state,'message':self.planning_message,'goal':self.last_goal}}))
            temporary.replace(path)
        except OSError as exc:
            # Windows 读取挂载目录时可能暂时锁住目标文件；状态遥测失败不能终止规划。
            self.get_logger().warning(f'规划状态文件暂时不可写: {exc}',throttle_duration_sec=10.)


if __name__=='__main__':
    rclpy.init();node=StateAdapter()
    try:rclpy.spin(node)
    finally:node.destroy_node();rclpy.try_shutdown()
