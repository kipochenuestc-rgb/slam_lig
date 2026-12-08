"""SSH 只读 ROS 数据桥；独立 DDS 域，二进制帧有长度上限。"""
import os
import struct
import sys
import threading
import time
from collections import deque
import rclpy
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
from rclpy.serialization import serialize_message, deserialize_message
from rosidl_runtime_py.utilities import get_message

TOPICS = {
    1: ('/sensing/point_cloud_hasco_4lidars', 'sensor_msgs/msg/PointCloud2'),
    2: ('/sensing/Data_IMU', 'sensor_msgs/msg/Imu'),
    3: ('/sensing/gnss/fix_fixed', 'sensor_msgs/msg/NavSatFix'),
    4: ('/sensing/odom', 'nav_msgs/msg/Odometry'),
    5: ('/tf_static', 'tf2_msgs/msg/TFMessage'),
    6: ('/safety/obstacle_stop/status', 'std_msgs/msg/String'),
    7: ('/safety/obstacle_stop/markers', 'visualization_msgs/msg/MarkerArray'),
    8: ('/sensing/Data_GPS', 'sensor_msgs/msg/NavSatFix'),
}


def read_exact(stream, size):
    data = bytearray()
    while len(data) < size:
        part = stream.read(size-len(data))
        if not part:
            raise EOFError()
        data.extend(part)
    return bytes(data)


def main():
    board = sys.argv[1] == 'board'
    rclpy.init()
    node = rclpy.create_node('adtoolbox_board_transport' if board else 'real_vehicle_transport')
    incoming = deque(maxlen=512)
    outgoing = {}
    condition = threading.Condition()
    last_cloud = [0.0]
    stats={'received':0,'sent':0,'published':0}
    def queue(channel, msg):
        if channel == 1:
            now=time.monotonic()
            if now-last_cloud[0]<.18:return
            last_cloud[0]=now
        data=serialize_message(msg)
        stats['received']+=1
        with condition:
            # IMU needs temporal continuity; other channels retain newest data.
            if channel==2:
                outgoing.setdefault(channel,deque(maxlen=400)).append(data)
            else:outgoing[channel]=data
            condition.notify()
    publishers={}
    for channel,(topic,typename) in TOPICS.items():
        cls=get_message(typename)
        qos=QoSProfile(depth=100 if channel==2 else 2,reliability=ReliabilityPolicy.BEST_EFFORT)
        if channel==5:qos=QoSProfile(depth=1,reliability=ReliabilityPolicy.RELIABLE,durability=DurabilityPolicy.TRANSIENT_LOCAL)
        if not board:
            if not board:
                qos.reliability=ReliabilityPolicy.RELIABLE
            publishers[channel]=(node.create_publisher(cls,topic,qos),cls)
        else:
            node.create_subscription(cls,topic,lambda msg,c=channel:queue(c,msg),qos)
    def reader():
        try:
            while True:
                channel,size=struct.unpack('!BI',read_exact(sys.stdin.buffer,5))
                if size>32*1024*1024 or channel not in publishers:raise ValueError('invalid frame')
                incoming.append((channel,read_exact(sys.stdin.buffer,size)))
                stats['sent']+=1
        except Exception:
            os._exit(1)
    def writer():
        try:
            while True:
                with condition:
                    if not outgoing:condition.wait(.2)
                    pending=dict(outgoing);outgoing.clear()
                for channel,data in sorted(pending.items(),key=lambda x:x[0]==1):
                    for frame in data if isinstance(data,deque) else [data]:
                        sys.stdout.buffer.write(struct.pack('!BI',channel,len(frame))+frame)
                        sys.stdout.buffer.flush()
        except Exception:os._exit(1)
    def drain():
        for _ in range(min(len(incoming),100)):
            channel,data=incoming.popleft()
            publisher,cls=publishers[channel]
            publisher.publish(deserialize_message(data,cls))
            stats['published']+=1
            stats[str(channel)]=stats.get(str(channel),0)+1
    if not board:
        threading.Thread(target=reader,daemon=True).start()
    threading.Thread(target=writer,daemon=True).start()
    node.create_timer(.005,drain)
    def report():
        import json
        from pathlib import Path
        stats['updated_at']=time.time()
        Path('/tmp/adtoolbox-transport-'+('board' if board else 'local')+'.json').write_text(json.dumps(stats))
        if not board:
            target=Path('/mnt/d/slam/slam_lig/runs/real-transport/data-status.json')
            target.parent.mkdir(parents=True,exist_ok=True)
            temporary=target.with_suffix('.tmp')
            temporary.write_text(json.dumps(stats))
            temporary.replace(target)
    node.create_timer(1.,report)
    rclpy.spin(node)


if __name__=='__main__':main()
