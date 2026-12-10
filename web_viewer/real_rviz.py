"""实车 RViz 独立进程；仅显式按钮启动，不附带算法或仿真。"""
from pathlib import Path
import subprocess
import threading
import real_transport

ROOT = Path(__file__).resolve().parents[1]
lock = threading.Lock()
process = None


def linux(path):
    return '/mnt/' + path.drive[0].lower() + '/' + '/'.join(path.parts[1:])


def active():
    if process is not None and process.poll() is None:
        return True
    try:
        result = subprocess.run(['wsl.exe','-d','Ubuntu-24.04','--exec','docker','inspect',
            '--format','{{.State.Running}}','adtoolbox-real-rviz'],stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=5,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return result.returncode == 0 and result.stdout.strip() == 'true'
    except (OSError,subprocess.TimeoutExpired):
        return False


def operate(action):
    global process
    runtime = ROOT / 'runs/real-rviz'
    runtime.mkdir(parents=True, exist_ok=True)
    with lock:
        if action == 'logs':
            log = runtime / 'rviz.log'
            return log.read_text(encoding='utf-8', errors='replace')[-12000:] if log.exists() else '暂无日志'
        if action == 'stop':
            if active():
                # WSL 中脚本 trap 负责关闭唯一的 RViz 子进程。
                (runtime / 'stop').touch()
                if process is not None:
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        raise RuntimeError('RViz 退出尚未确认，请检查日志')
                else:
                    subprocess.run(['wsl.exe','-d','Ubuntu-24.04','--exec','docker','stop','-t','3',
                                    'adtoolbox-real-rviz'],capture_output=True,timeout=8,
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            return '实车 RViz 已关闭'
        if action != 'start':
            raise ValueError('未知 RViz 操作')
        if active():
            return '实车 RViz 已运行'
        # 直连域控 Domain 0；禁止再启动旧数据桥。
        real_transport.operate('stop')
        stop = runtime / 'stop'
        stop.unlink(missing_ok=True)
        script = '''#!/bin/bash
set -e
docker run --rm --name adtoolbox-real-rviz --network host \
  --device=/dev/dxg -e DISPLAY -e ROS_DOMAIN_ID=0 -e ROS_LOCALHOST_ONLY=0 \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
  -e CYCLONEDDS_URI=file:///real/direct_cyclone.xml \
  -e GALLIUM_DRIVER=d3d12 -e MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA \
  -e LD_LIBRARY_PATH=/usr/lib/wsl/lib \
  -v /usr/lib/wsl:/usr/lib/wsl:ro -v /tmp/.X11-unix:/tmp/.X11-unix \
  -v /mnt/d/slam/slam_lig/autoware/real:/real:ro \
  --entrypoint bash \
  ghcr.io/autowarefoundation/autoware:universe-devel-humble-2.1.1 \
  -lc 'source /opt/ros/humble/setup.bash; source /opt/autoware/setup.bash; exec rviz2 -d /real/real.rviz' &
pid=$!
trap 'docker stop -t 3 adtoolbox-real-rviz >/dev/null 2>&1 || true; wait "$pid" || true' EXIT
while kill -0 "$pid" 2>/dev/null && [[ ! -f "$1/stop" ]]; do sleep .2; done
'''
        (runtime / 'run.sh').write_text(script, encoding='utf-8', newline='\n')
        with (runtime / 'rviz.log').open('wb') as output:
            process = subprocess.Popen(['wsl.exe', '-d', 'Ubuntu-24.04', '--exec', 'bash',
                linux(runtime / 'run.sh'), linux(runtime), linux(ROOT / 'autoware/real/real.rviz')],
                stdout=output, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return '已提交 RViz 启动；请确认图形窗口显示，进程运行不代表窗口可见'
