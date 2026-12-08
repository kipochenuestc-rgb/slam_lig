"""Humble 容器中的实时定位准备与 GNSS 先验；不发布车辆控制。"""
import json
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
        self.frames={};self.fix=None
        self.alignment=json.loads((MAP_RUN/'gnss_alignment.json').read_text())
        self.enu=LocalENU(*self.alignment['reference_wgs84'])
        self.rotation=np.array(self.alignment['enu_to_map_rotation'])
        self.translation=np.array(self.alignment['enu_to_map_translation'])
        self.prior=self.create_publisher(Odometry,'/localization/initial_prior',10)
        self.create_subscription(PointCloud2,'/sensing/point_cloud_hasco_4lidars',lambda m:self.frames.update(cloud=m.header.frame_id),qos_profile_sensor_data)
        self.create_subscription(Imu,'/sensing/Data_IMU',lambda m:self.frames.update(imu=m.header.frame_id),qos_profile_sensor_data)
        self.create_subscription(NavSatFix,'/sensing/Data_GPS',self.on_fix,qos_profile_sensor_data)
        self.create_subscription(String,'/localization/ndt_status',self.on_quality,10)
        self.create_subscription(Odometry,'/localization/ekf',self.on_pose,10)

    def on_fix(self,msg):
        self.frames['gnss']=msg.header.frame_id
        values=[msg.longitude,msg.latitude,msg.altitude]
        if (msg.status.status<0 or not all(math.isfinite(v) for v in values)
                or abs(msg.longitude)>180 or abs(msg.latitude)>90):return
        enu=self.enu.convert(*values)
        if np.linalg.norm(enu[:2])>1000:
            self.save('input_error.json',{'error':'GNSS 距地图原点超过 1km，拒绝作为定位先验',
                'longitude':msg.longitude,'latitude':msg.latitude,'altitude':msg.altitude,
                'received_at':time.time()})
            return
        self.fix=msg
        xyz=self.rotation@enu+self.translation
        arm=np.array(self.alignment.get('antenna_lever_arm_m',[0,0,0]))
        xyz-=arm  # 初始航向未知；后续 NDT 全航向搜索纠正杆臂和朝向。
        p=Odometry();p.header=msg.header;p.header.frame_id='map';p.child_frame_id='localization_base'
        p.pose.pose.position.x,p.pose.pose.position.y,p.pose.pose.position.z=map(float,xyz)
        p.pose.pose.orientation.w=1.
        self.prior.publish(p)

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
        self.save('live_tf.json',{'rows':rows,'reference_frame':'base_link','source':'live TF'})
        params={'bag_tf_file':str(RUNTIME/'live_tf.json'),'map_run':str(MAP_RUN),
            'lidar_topics':['/sensing/point_cloud_hasco_4lidars'],'imu_topic':'/sensing/Data_IMU',
            'gnss_topic':'/sensing/Data_GPS','reliable_replay':False,'use_gnss':True,'use_sim_time':False}
        (RUNTIME/'frontend.yaml').write_text(yaml.safe_dump({'/**':{'ros__parameters':params}}))
        ndt=yaml.safe_load((ROOT/'third_party/localization/config/ndt_initial_search.yaml').read_text())['/**']['ros__parameters']
        ndt.update(map_file=str(MAP/'pointcloud_map.pcd'),initial_pose=[0.,0.,0.,0.,0.,0.],
            initial_search_require_current_prior=True,initial_search_position_radius_m=8.,use_sim_time=False)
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
