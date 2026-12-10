"""电脑 Docker 中的障碍停车节点管理；不自动解除停车锁定。"""
import json
import time
from real_localization import docker, ROOT

NAME = 'adtoolbox-obstacle-stop'


def status():
    try:
        running = docker('inspect', '-f', '{{.State.Running}}', NAME) == 'true'
    except Exception:
        running = False
    result = {'running': running, 'message': '等待障碍状态' if running else '未启动'}
    try:
        value = json.loads((ROOT/'runs/real-obstacle/status.json').read_text(encoding='utf-8'))
        if running and time.time()-value['received_at'] < 2:
            result['health'] = value
            result['message'] = ('停车锁定 · ' if value['blocked'] else '通行 · ') + value['reason']
    except (OSError, ValueError, KeyError):
        pass
    return result


def operate(action):
    if action == 'logs':
        return docker('logs', '--tail', '80', NAME)
    if action == 'stop':
        if status()['running']:
            docker('stop', '-t', '3', NAME)
        return 'Docker 障碍停车节点已停止'
    if action == 'resume':
        output = docker('exec', NAME, 'bash', '/project/docker/entrypoint.sh',
                        'timeout', '5', 'ros2', 'service', 'call',
                        '/safety/obstacle_stop/resume', 'std_srvs/srv/Trigger', '{}')
        if 'success=True' not in output:
            raise RuntimeError(output)
        return output
    if action != 'start':
        raise ValueError('未知操作')
    if status()['running']:
        return 'Docker 障碍停车节点已经运行'
    # 保留停止容器的日志，但每次启动使用当前脚本和配置。
    try:
        docker('container', 'inspect', NAME)
    except RuntimeError:
        pass
    else:
        docker('rm', NAME)
    folder = ROOT/'runs/real-obstacle'
    folder.mkdir(parents=True, exist_ok=True)
    (folder/'status.json').unlink(missing_ok=True)
    source = '/mnt/' + ROOT.drive[0].lower() + '/' + '/'.join(ROOT.parts[1:])
    docker('run', '-d', '--pull', 'never', '--name', NAME, '--network', 'host',
           '-e', 'ADTOOLBOX_PROFILE=localization', '-e', 'ADTOOLBOX_PROJECT_DIR=/project',
           '-e', 'OBSTACLE_STATUS_FILE=/project/runs/real-obstacle/status.json',
           '-v', source+':/project', '--entrypoint', 'bash',
           'adtoolbox/autoware-humble:local', '/project/docker/entrypoint.sh',
           'python3', '-u', '/project/web_viewer/real_obstacle_guard.py')
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        current = status()
        if not current['running']:
            raise RuntimeError('障碍停车容器启动后退出：' + docker('logs', '--tail', '30', NAME))
        if current.get('health'):
            return 'Docker 障碍停车节点已运行；' + current['message']
        time.sleep(.2)
    raise RuntimeError('障碍停车容器已启动，但尚未收到节点健康状态；请查看日志')
