"""实车地图及位置显示，不发布控制、模拟定位或初始位置。"""
import json
from pathlib import Path
import sys
import time
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2, NavSatFix
from sensor_msgs_py import point_cloud2
from scipy.spatial.transform import Rotation
from tf2_ros import Buffer, TransformListener, StaticTransformBroadcaster
from geometry_msgs.msg import Point, PoseStamped, PoseWithCovarianceStamped, TransformStamped
import copy
from nav_msgs.msg import Odometry, Path as NavPath
from autoware_planning_msgs.msg import Trajectory
from visualization_msgs.msg import Marker, MarkerArray
from std_msgs.msg import String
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
        self.localization_marker=self.create_publisher(MarkerArray,'/real/localization_status',1)
        self.quality=None;self.quality_at=0.
        self.pose_at=0.;self.tf=Buffer();self.tf_listener=TransformListener(self.tf,self)
        self.gnss_height=None;self.gnss_height_at=0.;self.gnss_frame=''
        self.config=json.loads(Path(__file__).with_name('vehicle.json').read_text())
        self.inputs={}
        self.create_subscription(Odometry,'/localization/kinematic_state',self.pose,1)
        self.create_subscription(PoseWithCovarianceStamped,'/initialpose',lambda m:self.input_pose('initial',m.header,m.pose.pose),1)
        self.create_subscription(PoseStamped,'/goal_pose',lambda m:self.input_pose('goal',m.header,m.pose),1)
        self.create_subscription(Trajectory,'/planning/trajectory',self.trajectory,1)
        self.navigation_scan_at=0.
        self.create_subscription(PointCloud2,'/sensing/point_cloud_hasco_4lidars',self.navigation_scan,qos_profile_sensor_data)
        self.create_subscription(String,'/localization/ndt_status',self.on_quality,1)
        # 使用已归一到 WGS84 椭球高的输入，不能再次使用原始 GGA 海拔。
        self.create_subscription(NavSatFix,'/real/gnss/fix',self.on_gnss_height,qos_profile_sensor_data)
        self.create_timer(.5,self.publish_localization_status)
        geometry=MapGeometry('/project/maps/map_20261128_164837/lanelet2_map.osm')
        centers=np.concatenate([lane['center'] for lane in geometry.lanes.values()])
        self.map_height=float(centers[np.argmin(np.linalg.norm(centers[:,:2],axis=1)),2])
        # RViz 的二维工具与固定坐标系 z=0 相交；显示原点移到地图地面，
        # 输入单独转换回 map，绝不修改定位、地图或目标的平面坐标。
        self.ground_tf=StaticTransformBroadcaster(self)
        ground=TransformStamped();ground.header.frame_id='map';ground.child_frame_id='rviz_ground'
        ground.header.stamp=self.get_clock().now().to_msg()
        ground.transform.translation.z=self.map_height;ground.transform.rotation.w=1.
        self.ground_tf.sendTransform(ground)
        self.goal_pub=self.create_publisher(PoseStamped,'/goal_pose',1)
        self.initial_pub=self.create_publisher(PoseWithCovarianceStamped,'/initialpose',1)
        self.create_subscription(PoseStamped,'/real/rviz_goal_pose',self.ground_goal,1)
        self.create_subscription(PoseWithCovarianceStamped,'/real/rviz_initialpose',self.ground_initial,1)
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

    def ground_goal(self,msg):
        if msg.header.frame_id!='rviz_ground':return
        result=copy.deepcopy(msg);result.header.frame_id='map'
        result.pose.position.z+=self.map_height
        self.goal_pub.publish(result)

    def navigation_scan(self,msg):
        if time.monotonic()-self.navigation_scan_at<.5:return
        self.navigation_scan_at=time.monotonic()
        try:
            tf=self.tf.lookup_transform('map',msg.header.frame_id,rclpy.time.Time.from_msg(msg.header.stamp))
            values=point_cloud2.read_points_numpy(msg,field_names=('x','y','z'),skip_nans=True)
            values=values[::max(1,len(values)//2500)]
            q=tf.transform.rotation;t=tf.transform.translation
            xyz=Rotation.from_quat([q.x,q.y,q.z,q.w]).apply(values)+[t.x,t.y,t.z]
            folder=Path('/project/runs/real-navigation');folder.mkdir(exist_ok=True)
            temp=folder/'live.tmp';temp.write_text(json.dumps({'frame':'map','map_file':'maps/map_20261128_164837/lanelet2_map.osm','received_at':time.time(),'stamp':msg.header.stamp.sec+msg.header.stamp.nanosec/1e9,'points':xyz.tolist()}));temp.replace(folder/'live.json')
        except Exception as exc:
            self.get_logger().debug('Navigation scan unavailable: '+str(exc))

    def ground_initial(self,msg):
        if msg.header.frame_id!='rviz_ground':return
        result=copy.deepcopy(msg);result.header.frame_id='map'
        result.pose.pose.position.z+=self.map_height
        self.initial_pub.publish(result)

    def on_quality(self,msg):
        try:self.quality=json.loads(msg.data);self.quality_at=time.monotonic()
        except ValueError:pass

    def on_gnss_height(self,msg):
        age=self.get_clock().now().nanoseconds/1e9-msg.header.stamp.sec-msg.header.stamp.nanosec/1e9
        if msg.status.status>=0 and np.isfinite(msg.altitude) and -.1<=age<=1.:
            self.gnss_height=float(msg.altitude);self.gnss_frame=msg.header.frame_id
            self.gnss_height_at=time.monotonic()

    def publish_localization_status(self):
        m=Marker();m.header.frame_id='map';m.header.stamp=self.get_clock().now().to_msg()
        m.ns='localization_status';m.id=0;m.type=Marker.TEXT_VIEW_FACING
        m.pose.orientation.w=1.;m.pose.position.z=self.map_height+3.;m.scale.z=.55;m.color.a=1.
        m.color.r=1.;m.color.g=.7;m.lifetime.sec=2
        if self.quality is None:
            m.text='LOCALIZATION: waiting for NDT status'
        elif time.monotonic()-self.quality_at>3:
            m.text='LOCALIZATION: NDT status timeout';m.color.g=.1
        elif self.quality.get('initialized') and self.quality.get('accepted'):
            m.text='LOCALIZATION: initialized / matching accepted'
            m.color.r=0.;m.color.g=1.
        elif 'waiting_current_prior' in self.quality.get('rejection_reasons',[]):
            try:
                gnss=json.loads(Path('/project/runs/real-localization/gnss_status.json').read_text())
            except (OSError,ValueError):gnss={}
            if gnss.get('valid') and time.time()-gnss.get('received_at',0)<3:
                m.text='GNSS VALID: NDT waiting for time-aligned prior (not localized)'
            else:
                m.text='INITIALIZING: waiting for valid GNSS automatic initialization'
        else:
            m.text='NOT LOCALIZED: '+', '.join(self.quality.get('rejection_reasons',[]))
        self.localization_marker.publish(MarkerArray(markers=[m]))

    def pose(self,msg):
        age=self.get_clock().now().nanoseconds/1e9-msg.header.stamp.sec-msg.header.stamp.nanosec/1e9
        if not -.1<=age<=.5:return
        self.pose_at=time.monotonic()
        v=self.config;m=Marker();m.header=msg.header;m.ns='vehicle';m.id=0;m.type=Marker.ARROW
        m.pose=msg.pose.pose;m.scale.x=v['wheel_base']+v['front_overhang']+v['rear_overhang']
        m.scale.y=.22;m.scale.z=.22;m.color.g=1.;m.color.a=1.;m.lifetime.nanosec=500000000
        self.pose_pub.publish(MarkerArray(markers=[m]))

    def trajectory(self,msg):
        path=NavPath();path.header=msg.header
        path.poses=[PoseStamped(header=msg.header,pose=p.pose) for p in msg.points]
        # 只抬高显示副本，避免与地图线和点云重叠；不修改控制轨迹。
        path.poses=copy.deepcopy(path.poses)
        for pose in path.poses:pose.pose.position.z+=.2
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
