"""实车地图及位置显示，不发布控制、模拟定位或初始位置。"""
import json
from pathlib import Path
import sys
import time
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2
from sensor_msgs_py import point_cloud2
from scipy.spatial.transform import Rotation
from tf2_ros import Buffer, TransformListener
from geometry_msgs.msg import Point, PoseStamped, PoseWithCovarianceStamped
from nav_msgs.msg import Odometry, Path as NavPath
from autoware_planning_msgs.msg import Trajectory
from visualization_msgs.msg import Marker, MarkerArray
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'minimal'))
from geometry import MapGeometry


class Visualization(Node):
    def __init__(self):
        super().__init__('real_visualization')
        latched=QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.map_pub=self.create_publisher(MarkerArray,'/real/hd_map',latched)
        self.pose_pub=self.create_publisher(MarkerArray,'/real/vehicle_marker',1)
        self.input_pub=self.create_publisher(MarkerArray,'/real/input_markers',latched)
        self.path_pub=self.create_publisher(NavPath,'/real/trajectory_path',1)
        self.preview_pub=self.create_publisher(PointCloud2,'/real/unlocalized_points',1)
        self.preview_marker=self.create_publisher(MarkerArray,'/real/preview_status',1)
        self.pose_at=0.;self.tf=Buffer();self.tf_listener=TransformListener(self.tf,self)
        self.config=json.loads(Path(__file__).with_name('vehicle.json').read_text())
        self.inputs={}
        self.create_subscription(Odometry,'/localization/kinematic_state',self.pose,1)
        self.create_subscription(PoseWithCovarianceStamped,'/initialpose',lambda m:self.input_pose('initial',m.header,m.pose.pose),1)
        self.create_subscription(PoseStamped,'/goal_pose',lambda m:self.input_pose('goal',m.header,m.pose),1)
        self.create_subscription(Trajectory,'/planning/trajectory',self.trajectory,1)
        self.create_subscription(PointCloud2,'/sensing/point_cloud_hasco_4lidars',self.preview,qos_profile_sensor_data)
        geometry=MapGeometry('/project/maps/map_20261128_164837/lanelet2_map.osm')
        self.map=MarkerArray()
        for ident,lane in geometry.lanes.items():
            for role in ('left','right','center'):
                m=Marker();m.header.frame_id='map';m.ns=role;m.id=ident;m.type=Marker.LINE_STRIP
                m.pose.orientation.w=1.;m.scale.x=.08 if role=='center' else .12
                m.color.r,m.color.g,m.color.b,m.color.a=(1.,.7,.1,1.) if role=='center' else (.3,.9,.8,1.)
                m.points=[Point(x=float(p[0]),y=float(p[1]),z=float(p[2])) for p in lane[role]]
                self.map.markers.append(m)
        self.map_pub.publish(self.map)
        self.create_timer(2,lambda:self.map_pub.publish(self.map))

    def pose(self,msg):
        age=self.get_clock().now().nanoseconds/1e9-msg.header.stamp.sec-msg.header.stamp.nanosec/1e9
        if not -.1<=age<=.5:return
        self.pose_at=time.monotonic()
        v=self.config;m=Marker();m.header=msg.header;m.ns='vehicle';m.id=0;m.type=Marker.ARROW
        m.pose=msg.pose.pose;m.scale.x=v['wheel_base']+v['front_overhang']+v['rear_overhang']
        m.scale.y=.22;m.scale.z=.22;m.color.g=1.;m.color.a=1.;m.lifetime.nanosec=500000000
        self.pose_pub.publish(MarkerArray(markers=[m]))

    def preview(self,msg):
        # 只供显示：不会发布 map→base_link，也不会进入定位、规划或控制输入。
        if time.monotonic()-self.pose_at<.5:return
        try:
            rows=point_cloud2.read_points(msg,field_names=('x','y','z'),skip_nans=True)
            xyz=np.column_stack([rows[k].reshape(-1) for k in ('x','y','z')])
            origin='vehicle'
            if msg.header.frame_id!='base_link':
                try:
                    t=self.tf.lookup_transform('base_link',msg.header.frame_id,rclpy.time.Time()).transform
                    q=t.rotation;r=Rotation.from_quat([q.x,q.y,q.z,q.w]).as_matrix()
                    xyz=xyz@r.T+[t.translation.x,t.translation.y,t.translation.z]
                except Exception:
                    origin='sensor '+msg.header.frame_id
            # 独立预览话题的 map 原点仅是显示约定，不是车辆定位结果。
            from std_msgs.msg import Header
            header=Header(stamp=self.get_clock().now().to_msg(),frame_id='map')
            self.preview_pub.publish(point_cloud2.create_cloud_xyz32(header,xyz))
            label=Marker();label.header=header;label.ns='unlocalized';label.id=0;label.type=Marker.TEXT_VIEW_FACING
            label.pose.orientation.w=1.;label.pose.position.z=2.;label.scale.z=.5
            label.color.r=1.;label.color.g=.65;label.color.a=1.;label.lifetime.nanosec=300000000
            label.text='UNLOCALIZED: '+origin+' preview at (0, 0, 0)'
            self.preview_marker.publish(MarkerArray(markers=[label]))
        except Exception as error:
            self.get_logger().warning('点云预览等待传感器外参: '+str(error),throttle_duration_sec=5.)

    def trajectory(self,msg):
        path=NavPath();path.header=msg.header
        path.poses=[PoseStamped(header=msg.header,pose=p.pose) for p in msg.points]
        self.path_pub.publish(path)

    def input_pose(self,kind,header,pose):
        if header.frame_id!='map':return
        m=Marker();m.header=header;m.ns=kind;m.id=0;m.type=Marker.ARROW;m.pose=pose
        m.scale.x=1.;m.scale.y=.16;m.scale.z=.16;m.color.a=1.
        if kind=='goal':m.color.r=1.;m.color.g=.3
        else:m.color.b=1.;m.color.g=.6
        self.inputs[kind]=m
        self.input_pub.publish(MarkerArray(markers=list(self.inputs.values())))


if __name__=='__main__':
    rclpy.init();node=Visualization()
    try:rclpy.spin(node)
    finally:node.destroy_node();rclpy.try_shutdown()
