"""Windows SSH 与 WSL 数据通道，凭据只读本机忽略配置。"""
import base64
from pathlib import Path
import subprocess
import threading
from real_system import connect, SETUP
import shlex
import socket

ROOT=Path(__file__).resolve().parents[1]


def main():
    client=connect()
    source=(ROOT/'autoware/real/transport.py').read_bytes()
    code="import base64;exec(compile(base64.b64decode('"+base64.b64encode(source).decode()+"'),'<transport>','exec'))"
    channel=client.get_transport().open_session(timeout=10)
    channel.exec_command('bash -lc '+shlex.quote(SETUP+'python3 -u -c '+shlex.quote(code)+' board'))
    channel.settimeout(1)
    process=subprocess.Popen(['wsl.exe','-d','Ubuntu-24.04','--exec','bash','-lc',
        'source /opt/ros/jazzy/setup.bash; export ROS_DOMAIN_ID=91 ROS_LOCALHOST_ONLY=0 RMW_IMPLEMENTATION=rmw_cyclonedds_cpp; export CYCLONEDDS_URI=file:///mnt/d/slam/slam_lig/autoware/real/local_cyclone.xml; exec python3 -u /mnt/d/slam/slam_lig/autoware/real/transport.py local'],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    def upstream():
        try:
            while True:
                data=process.stdout.read(65536)
                if not data:break
                channel.sendall(data)
        finally:channel.close()
    threading.Thread(target=upstream,daemon=True).start()
    try:
        while not (ROOT/'runs/real-transport/stop').exists():
            try:data=channel.recv(65536)
            except socket.timeout:continue
            if not data:break
            remaining=memoryview(data)
            while remaining:
                size=process.stdin.write(remaining)
                remaining=remaining[size:]
            process.stdin.flush()
    finally:
        process.stdin.close()
        try:process.wait(timeout=4)
        except subprocess.TimeoutExpired:process.terminate()
        channel.close()
        client.close()


if __name__=='__main__':main()
