"""Humble 容器中的实时定位准备与 GNSS 先验；不发布车辆控制。"""
import json
import copy
import math
from pathlib import Path
import sys
import time
import numpy as np
import yaml
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2, Imu, NavSatFix
from nav_msgs.msg import Odometry
from geometry_msgs.msg import PoseWithCovarianceStamped
from std_msgs.msg import String
from tf2_ros import Buffer, TransformListener
from scipy.spatial.transform import Rotation

ROOT=Path('/project')
RUNTIME=ROOT/'runs/real-localization'
MAP=ROOT/'maps/map_20261128_164837'
MAP_RUN=ROOT/'runs'/json.loads((MAP/'localization_source.json').read_text())['run']
sys.path.insert(0,str(ROOT/'scripts'))
from gnss_core import LocalENU


class LiveSupport(Node):
    def __init__(self):
        super().__init__('real_localization_input',namespace='/localization')
        self.tf=Buffer();self.listener=TransformListener(self.tf,self)
        self.frames={};self.fix=None;self.gnss_at=0.;self.gnss_topic='/sensing/Data_GPS'
        self.geoid=None;self.geoid_at=0.
        self.normalized_fix=self.create_publisher(NavSatFix,'/real/gnss/fix',10)
        self.manual_prior=None;self.manual_until=0.
        self.alignment=json.loads((MAP_RUN/'gnss_alignment.json').read_text())
        self.enu=LocalENU(*self.alignment['reference_wgs84'])
        self.rotation=np.array(self.alignment['enu_to_map_rotation'])
        self.translation=np.array(self.alignment['enu_to_map_translation'])
        self.prior=self.create_publisher(Odometry,'/localization/initial_prior',10)
        self.create_subscription(PointCloud2,'/sensing/point_cloud_hasco_4lidars',lambda m:self.frames.update(cloud=m.header.frame_id),qos_profile_sensor_data)
        self.create_subscription(Imu,'/sensing/Data_IMU',lambda m:self.frames.update(imu=m.header.frame_id),qos_profile_sensor_data)
        # 不依赖人工初始点；兼容驱动原始 GNSS 和现有校正 GNSS 接口。
        self.gnss_subscriptions=[self.create_subscription(NavSatFix,topic,
            lambda msg,t=topic:self.on_fix(msg,t),qos_profile_sensor_data)
            for topic in ('/sensing/Data_GPS','/sensing/gnss/fix_fixed','/gnss/fix_fixed')]
        self.create_subscription(String,'/localization/ndt_status',self.on_quality,10)
        self.create_subscription(String,'/sensing/gnss/nmea_gga',self.on_gga,qos_profile_sensor_data)
        self.create_subscription(Odometry,'/localization/ekf',self.on_pose,10)
        self.create_subscription(PoseWithCovarianceStamped,'/initialpose',self.on_initial_pose,10)
        self.create_timer(.1,self.publish_manual_prior)

    def on_initial_pose(self,msg):
        if msg.header.frame_id!='map':return
        p=msg.pose.pose.position;q=msg.pose.pose.orientation
        values=[p.x,p.y,p.z,q.x,q.y,q.z,q.w]
        if not all(math.isfinite(v) for v in values):return
        if np.linalg.norm(values[3:])<.1:return
        # 2D Pose Estimate 的 Z 默认为零；使用地图相邻车道高程，避免误用海拔零点。
        if abs(p.z)<1e-6:
            sys.path.insert(0,str(ROOT/'autoware/minimal'))
            from geometry import MapGeometry
            if not hasattr(self,'map_geometry'):self.map_geometry=MapGeometry(str(MAP/'lanelet2_map.osm'))
            points=np.concatenate([lane['center'] for lane in self.map_geometry.lanes.values()])
            p.z=float(points[np.argmin(np.linalg.norm(points[:,:2]-[p.x,p.y],axis=1)),2])
        # RViz 使用导出地图；NDT 使用原始建图坐标，转换初始搜索中心。
        xyz=self.rotation@np.array([p.x,p.y,p.z-self.alignment['reference_wgs84'][2]])+self.translation
        prior=Odometry();prior.header.frame_id='map';prior.child_frame_id='localization_base'
        prior.pose.pose.position.x,prior.pose.pose.position.y,prior.pose.pose.position.z=map(float,xyz)
        quat=(Rotation.from_matrix(self.rotation)*Rotation.from_quat(values[3:])).as_quat()
        prior.pose.pose.orientation.x,prior.pose.pose.orientation.y,prior.pose.pose.orientation.z,prior.pose.pose.orientation.w=map(float,quat)
        self.manual_prior=prior;self.manual_until=time.monotonic()+30
        self.save('manual_initial_pose.json',{'received_at':time.time(),'x':p.x,'y':p.y,'z':p.z,'valid_seconds':30})
        self.get_logger().info('收到 RViz 初始位置，30 秒内作为 NDT 初始搜索中心；航向仍由 NDT 全方向搜索确认')

    def publish_manual_prior(self):
        if (time.monotonic()-self.gnss_at>1. and self.manual_prior is not None
                and time.monotonic()<self.manual_until):
            self.manual_prior.header.stamp=self.get_clock().now().to_msg()
            self.prior.publish(self.manual_prior)

    def on_gga(self,msg):
        fields=msg.data.strip().split(',')
        try:
            if len(fields)>12 and fields[0].endswith('GGA') and int(fields[6])>0 and fields[12]=='M':
                separation=float(fields[11])
                if math.isfinite(separation) and abs(separation)<150:
                    self.geoid=separation;self.geoid_at=time.monotonic()
        except (ValueError,IndexError):pass

    def on_fix(self,msg,topic='/sensing/Data_GPS'):
        self.frames['gnss']=msg.header.frame_id
        if topic=='/sensing/Data_GPS':
            # 原始驱动 Data_GPS 使用 GGA 海拔，地图 LocalENU 使用 WGS84 椭球高。
            if self.geoid is None or time.monotonic()-self.geoid_at>3:
                self.save('gnss_status.json',{'received_at':time.time(),'valid':False,'topic':topic,
                    'reason':'GNSS 已接收，等待 GGA 大地水准面差以统一地图高程'})
                return
            msg=copy.deepcopy(msg);msg.altitude+=self.geoid
        values=[msg.longitude,msg.latitude,msg.altitude]
        if (msg.status.status<0 or not all(math.isfinite(v) for v in values)
                or abs(msg.longitude)>180 or abs(msg.latitude)>90):
            if time.monotonic()-self.gnss_at>1.:
                self.save('gnss_status.json',{'received_at':time.time(),'valid':False,
                    'topic':topic,'reason':'GNSS 无有效定位解或坐标无效','fix_status':msg.status.status})
            return
        age=self.get_clock().now().nanoseconds/1e9-msg.header.stamp.sec-msg.header.stamp.nanosec/1e9
        if not -.1<=age<=1.:
            if time.monotonic()-self.gnss_at>1.:
                self.save('gnss_status.json',{'received_at':time.time(),'valid':False,
                    'topic':topic,'reason':'GNSS 时间戳过期或超前','age_s':age})
            return
        enu=self.enu.convert(*values)
        if np.linalg.norm(enu[:2])>1000:
            self.save('input_error.json',{'error':'GNSS 距地图原点超过 1km，拒绝作为定位先验',
                'longitude':msg.longitude,'latitude':msg.latitude,'altitude':msg.altitude,
                'received_at':time.time()})
            return
        self.fix=msg
        self.normalized_fix.publish(msg)
        self.gnss_at=time.monotonic();self.gnss_topic=topic
        self.manual_prior=None;self.manual_until=0.
        xyz=self.rotation@enu+self.translation
        arm=np.array(self.alignment.get('antenna_lever_arm_m',[0,0,0]))
        xyz-=arm  # 初始航向未知；后续 NDT 全航向搜索纠正杆臂和朝向。
        p=Odometry();p.header=msg.header;p.header.frame_id='map';p.child_frame_id='localization_base'
        p.pose.pose.position.x,p.pose.pose.position.y,p.pose.pose.position.z=map(float,xyz)
        p.pose.pose.orientation.w=1.
        self.prior.publish(p)
        (RUNTIME/'input_error.json').unlink(missing_ok=True)
        self.save('gnss_status.json',{'received_at':time.time(),'valid':True,'topic':topic,
            'reason':'有效 GNSS 已自动提供定位初值，无需手动设置初始位置','age_s':age})

    def on_quality(self,msg):
        try:data=json.loads(msg.data)
        except ValueError:return
        data['received_at']=time.time()
        self.save('quality.json',data)

    def on_pose(self,msg):
        p=msg.pose.pose.position
        self.save('pose.json',{'stamp':msg.header.stamp.sec+msg.header.stamp.nanosec*1e-9,
            'received_at':time.time(),'x':p.x,'y':p.y,'z':p.z})

    @staticmethod
    def save(name,data):
        tmp=RUNTIME/(name+'.tmp');tmp.write_text(json.dumps(data));tmp.replace(RUNTIME/name)

    def prepare(self):
        end=time.monotonic()+15
        rows=[]
        topics={'cloud':'/sensing/point_cloud_hasco_4lidars','imu':'/sensing/Data_IMU','gnss':'/sensing/Data_GPS'}
        while time.monotonic()<end:
            rclpy.spin_once(self,timeout_sec=.1)
            if len(self.frames)!=3:continue
            try:
                rows=[]
                for key in ('cloud','imu','gnss'):
                    frame=self.frames[key]
                    if frame=='base_link':matrix=np.eye(4)
                    else:
                        t=self.tf.lookup_transform('base_link',frame,rclpy.time.Time()).transform
                        matrix=np.eye(4)
                        matrix[:3,:3]=Rotation.from_quat([t.rotation.x,t.rotation.y,t.rotation.z,t.rotation.w]).as_matrix()
                        matrix[:3,3]=[t.translation.x,t.translation.y,t.translation.z]
                    rows.append({'topic':topics[key],'frame':frame,'pose':matrix.tolist()})
                break
            except Exception:continue
        if len(rows)!=3:raise RuntimeError('实时点云、IMU、GNSS 或对应 TF 未就绪，未使用历史外参替代')
        rows[-1]['topic']=self.gnss_topic
        self.save('live_tf.json',{'rows':rows,'reference_frame':'base_link','source':'live TF'})
        params={'bag_tf_file':str(RUNTIME/'live_tf.json'),'map_run':str(MAP_RUN),
            'calibration_dir':str(ROOT/'config/calibration'),
            'gyro_bias_file':str(ROOT/'config/imu_initial_bias.json'),
            'lidar_topics':['/sensing/point_cloud_hasco_4lidars'],'imu_topic':'/sensing/Data_IMU',
            'gnss_topic':'/real/gnss/fix','reliable_replay':False,'use_gnss':True,'use_sim_time':False,
            'lidar_queue_depth':1}
        (RUNTIME/'frontend.yaml').write_text(yaml.safe_dump({'/**':{'ros__parameters':params}}))
        ndt=yaml.safe_load((ROOT/'third_party/localization/config/ndt_initial_search.yaml').read_text())['/**']['ros__parameters']
        # GNSS/前端融合和 state_adapter 使用原始建图 map，不能在此混用导出 ENU 地图。
        ndt_map=MAP_RUN/'map/GlobalMap.pcd'
        if not ndt_map.is_file():raise RuntimeError('缺少原始建图点云，无法保证 NDT 与 GNSS 坐标一致')
        ndt.update(map_file=str(ndt_map),initial_pose=[0.,0.,0.,0.,0.,0.],
            initial_search_require_current_prior=True,initial_prior_time_tolerance_s=2.,
            # 初次全局搜索实测需 6–8 秒，避免超过确认间隔后反复重新搜索。
            initial_confirmation_timeout_s=15.,
            scan_queue_depth=1,
            initial_search_position_radius_m=8.,use_sim_time=False)
        (RUNTIME/'ndt.yaml').write_text(yaml.safe_dump({'/**':{'ros__parameters':ndt}}))
        ekf=yaml.safe_load((ROOT/'third_party/localization/config/ndt_ekf.yaml').read_text())
        ekf['/localization/ekf_filter_node']['ros__parameters'].update(use_sim_time=False,publish_tf=False)
        (RUNTIME/'ekf.yaml').write_text(yaml.safe_dump(ekf))
        print('LIVE_TF_READY',flush=True)


if __name__=='__main__':
    RUNTIME.mkdir(parents=True,exist_ok=True)
    rclpy.init();node=LiveSupport()
    try:
        if len(sys.argv)>1 and sys.argv[1]=='prepare':node.prepare()
        else:rclpy.spin(node)
    finally:
        node.destroy_node()
        if rclpy.ok():rclpy.shutdown()
