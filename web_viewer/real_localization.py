"""实车定位的 Humble Docker 入口，不安装依赖或启动其他模块。"""
import json
from pathlib import Path
import subprocess
import threading
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'runs/real-localization'
CONTAINER = 'adtoolbox-localization'
MANAGER = '/project/autoware/real/manage-localization.sh'
lock = threading.Lock()
host_lock = threading.Lock()
host_session = None


def keep_host_alive():
    """应用持有 stdin 管道；应用退出关闭管道后，WSL 会话自动结束。"""
    global host_session
    with host_lock:
        if host_session is None or host_session.poll() is not None:
            host_session = subprocess.Popen(
                ['wsl.exe','-d','Ubuntu-24.04','--exec','bash','-c','cat >/dev/null'],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


def docker(*args):
    keep_host_alive()
    result = subprocess.run(
        ['wsl.exe', '-d', 'Ubuntu-24.04', '--exec', 'docker', *args],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or 'Docker 命令执行失败，未返回错误详情').strip()[-1500:])
    return (result.stdout or '').strip()


def check_direct_network():
    """启动前核对 DDS 绑定地址，不改动网卡或自动切换到其他网络。"""
    configured=ET.parse(ROOT/'autoware/real/direct_cyclone.xml').find('.//NetworkInterface').get('address')
    result=subprocess.run(['wsl.exe','-d','Ubuntu-24.04','--exec','ip','-j','-4','address'],
        stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=8,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode:raise RuntimeError('无法检查 WSL 网络地址')
    addresses={a['local'] for row in json.loads(result.stdout or '[]') for a in row.get('addr_info',[])}
    if configured not in addresses:
        current='、'.join(sorted(a for a in addresses if not a.startswith('127.'))) or '无'
        raise RuntimeError(f'域控网络未连接：DDS 绑定 {configured}，WSL 当前地址为 {current}。请连接域控网线并恢复对应 IP 后重试。')


def status():
    try:
        running = docker('exec', CONTAINER, 'bash', MANAGER, 'status') == 'running'
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return {'running': False, 'message': '定位容器不可用，请检查 Docker'}
    result = {'running': running, 'message': '定位进程运行，等待有效定位' if running else '定位未启动'}
    if running:
        for filename in ('pose', 'quality', 'input_error', 'gnss_status'):
            try:
                value = json.loads((RUNTIME / (filename + '.json')).read_text(encoding='utf-8'))
                if time.time() - value.get('received_at', 0) < 5:
                    result[filename] = value
            except (OSError, ValueError):
                pass
        quality = result.get('quality', {})
        if 'waiting_current_prior' in quality.get('rejection_reasons',[]):
            gnss=result.get('gnss_status',{})
            result['message'] = ('GNSS 已自动触发定位，等待 NDT 匹配确认' if gnss.get('valid') else
                '等待有效 GNSS 自动初始化：'+gnss.get('reason','尚未收到有效 GNSS 数据'))
        if result.get('pose') and quality.get('accepted') and quality.get('initialized'):
            result['message'] = '定位输出更新中，NDT 已接受匹配'
        if result.get('input_error'):
            result['message'] = result['input_error']['error']
    return result


def operate(action):
    with lock:
        if action == 'logs':
            sections = []
            for name in ('launcher', 'prepare', 'frontend', 'ndt', 'ekf', 'support'):
                path = RUNTIME / (name + '.log')
                if path.exists():
                    sections.append(f'[{name}]\n' + path.read_text(encoding='utf-8', errors='replace')[-2500:])
            return '\n\n'.join(sections) or '暂无定位日志'
        if action == 'stop':
            docker('exec', CONTAINER, 'bash', MANAGER, 'stop')
            return 'Docker 内定位进程已关闭'
        if action != 'start':
            raise ValueError('未知定位操作')
        check_direct_network()
        if status()['running']:
            return 'Docker 内定位已经运行'
        if docker('inspect', '-f', '{{.State.Running}}', CONTAINER) != 'true':
            docker('start', CONTAINER)
        # 在现有容器中确认编译产物和依赖；不安装、不拉取镜像。
        docker('exec', CONTAINER, 'bash', '-c',
               'test -x /workspace/install/ndt_localization/lib/ndt_localization/localization_frontend && '
               'test -x /workspace/install/ndt_localization/lib/ndt_localization/ndt_localizer && '
               'test -x /opt/ros/humble/lib/robot_localization/ekf_node')
        docker('exec', '-d', CONTAINER, 'setsid', 'bash', '-c',
               'mkdir -p /project/runs/real-localization; exec bash ' + MANAGER + ' run > /project/runs/real-localization/launcher.log 2>&1')
        return '已提交 Docker 定位启动；先检查实时传感器和 TF，输入齐全后运行定位。请查看状态与日志。'
