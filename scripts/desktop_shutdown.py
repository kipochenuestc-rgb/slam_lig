"""Stop this project's ROS jobs and descendants, including orphaned processes."""
import json
import os
from pathlib import Path
import signal
import subprocess
import time

from session_control import ROOT, all_processes, is_mapper, is_recorder, is_viewer, same_process, send


def docker_command(*args, timeout=15):
    result = subprocess.run(['docker', *args], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or 'Docker 清理失败')
    return result.stdout


def stop_docker_tasks():
    """仅清理挂载当前工程的固定容器，保留镜像和编译数据卷。"""
    result = subprocess.run(['docker', 'ps', '--format', '{{.Names}}'],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or '无法确认 Docker 节点状态')
    names = set(result.stdout.splitlines())
    stopped = []
    for name in ('adtoolbox-mapping', 'adtoolbox-localization', 'adtoolbox-real-rviz', 'adtoolbox-obstacle-stop', 'adtoolbox-real-map', 'adtoolbox-real-planning', 'adtoolbox-real-control', 'adtoolbox-rqt-graph'):
        if name not in names:
            continue
        info = json.loads(docker_command('inspect', name))[0]
        mounts = info.get('Mounts', [])
        if not any(Path(m.get('Source', '')).resolve() in (ROOT.resolve(), (ROOT/'autoware/real').resolve())
                   for m in mounts if m.get('Type') == 'bind'):
            raise RuntimeError(f'{name} 未挂载当前工程，未接管该容器')
        if name == 'adtoolbox-mapping':
            # 在同一容器和同一用户中保存地图并清理节点，避免跨 PID 命名空间操作。
            try:
                docker_command('exec', '--user', 'aw', name, 'bash', str(ROOT/'scripts/ros_env.sh'),
                               'python3', str(ROOT/'scripts/session_control.py'), 'stop', timeout=220)
            except RuntimeError:
                # 主程序结束时 --rm 容器会退出，连带结束 exec 客户端。
                if name in set(docker_command('ps', '--format', '{{.Names}}').splitlines()):
                    raise
        elif name == 'adtoolbox-localization':
            docker_command('exec', name, 'bash', '/project/autoware/real/manage-localization.sh', 'stop')
            # 定位容器保留待下次使用，但核实受管理的算法已退出。
            state = docker_command('exec', name, 'bash', '/project/autoware/real/manage-localization.sh', 'status')
            if state.strip() != 'stopped':
                raise RuntimeError('定位节点尚未退出')
            stopped.append(name + ': nodes stopped')
            continue
        # 建图容器可能已随主程序正常退出而被 --rm 删除。
        remaining = set(docker_command('ps', '--format', '{{.Names}}').splitlines())
        if name in remaining:
            docker_command('stop', '-t', '3', name)
        if name in set(docker_command('ps', '--format', '{{.Names}}').splitlines()):
            raise RuntimeError(f'{name} 尚未退出')
        stopped.append(name)
    # 规划仿真的关闭脚本也负责取消尚未完成的启动任务。
    subprocess.run(['python3', str(ROOT/'autoware/stop-simulation.py')],
                   cwd=ROOT/'autoware', stdin=subprocess.DEVNULL,
                   capture_output=True, text=True, timeout=50, check=True)
    return stopped


def owned(info):
    if info['pid'] == os.getpid():
        return False
    command = info['command']
    if info.get('app_root') == str(ROOT) or info.get('localization_profile') == str(ROOT/'config/localization_dds.xml'):
        return True
    scripts = ['run_web_localization.sh', 'web_mapping.py', 'run_slam.py', 'localization_record.py']
    if any(str(ROOT/'scripts'/name) in command for name in scripts):
        return True
    if is_mapper(info) or is_recorder(info) or is_viewer(info):
        return True
    run = info.get('run')
    if run:
        try:
            return Path(run).resolve().is_relative_to(ROOT/'runs')
        except ValueError:
            pass
    return any(str(ROOT/'runs')+'/' in arg or str(ROOT/'config')+'/' in arg for arg in command)


def members(processes):
    result = {p['pid']:p for p in processes if owned(p)}
    while True:
        children = [p for p in processes if p['ppid'] in result and p['pid'] not in result]
        if not children:
            return list(result.values())
        result.update((p['pid'],p) for p in children)


def stop_project(timeout=30):
    targets = members(all_processes())
    # Ask controllers to finish normally before terminating remaining members.
    for job in (ROOT/'runs/localization').glob('*'):
        if job.is_dir() and any(str(job) in p['command'] for p in targets):
            (job/'stop').touch()
    for p in targets:
        if str(ROOT/'scripts/web_mapping.py') in p['command'] or str(ROOT/'scripts/run_slam.py') in p['command']:
            send(p,signal.SIGINT)
    grace=min(25,timeout) if any(is_mapper(p) or str(ROOT/'scripts/web_mapping.py') in p['command'] for p in targets) else min(5,timeout)
    deadline = time.monotonic()+grace
    while any(same_process(p) for p in targets) and time.monotonic()<deadline:
        time.sleep(.1)
    # Re-scan captures children started during shutdown.
    targets = list({p['pid']:p for p in targets+members(all_processes())}.values())
    for p in targets:
        send(p,signal.SIGTERM)
    deadline = time.monotonic()+max(1,timeout-grace)
    while any(same_process(p) for p in targets) and time.monotonic()<deadline:
        time.sleep(.1)
    for p in targets:
        send(p,signal.SIGKILL)
    deadline = time.monotonic()+2
    while any(same_process(p) for p in targets) and time.monotonic()<deadline:
        time.sleep(.05)
    remaining = [p['pid'] for p in members(all_processes())]
    if remaining:
        raise RuntimeError(f'节点尚未退出：{remaining}')
    return dict(stopped=[p['pid'] for p in targets], remaining=remaining)


if __name__ == '__main__':
    containers = stop_docker_tasks()
    print(json.dumps({**stop_project(), 'containers': containers}))
