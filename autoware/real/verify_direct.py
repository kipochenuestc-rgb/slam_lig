"""主机直接 DDS 接收验证；只订阅，不发布或转发传感器数据。"""
import json
import time
import rclpy
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2, Imu
from tf2_ros import Buffer, TransformListener

rclpy.init()
node=rclpy.create_node('adtoolbox_direct_check')
buffer=Buffer()
listener=TransformListener(buffer,node)
count={'cloud':0,'imu':0}
last={}
def cloud(msg):
    count['cloud']+=1
    last.update(points=msg.width*msg.height,frame=msg.header.frame_id)
node.create_subscription(PointCloud2,'/sensing/point_cloud_hasco_4lidars',cloud,qos_profile_sensor_data)
node.create_subscription(Imu,'/sensing/Data_IMU',lambda _:count.update(imu=count['imu']+1),qos_profile_sensor_data)
start=time.monotonic()
while time.monotonic()-start<12:
    rclpy.spin_once(node,timeout_sec=.02)
duration=time.monotonic()-start
nodes=sorted(set(ns.rstrip('/')+'/'+name for name,ns in node.get_node_names_and_namespaces() if name!=node.get_name()))
print(json.dumps({'domain':0,'bridge':False,'nodes':nodes,'samples':count,
                  'hz':{key:round(value/duration,1) for key,value in count.items()},
                  'last_cloud':last,'lidar_tf':bool(buffer.can_transform('base_link','hasco_lidar',rclpy.time.Time())),
                  'ground_tf':bool(buffer.can_transform('base_link','perception_ground',rclpy.time.Time()))},ensure_ascii=False),flush=True)
node.destroy_node()
rclpy.shutdown()
