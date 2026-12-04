"""Stop this project's ROS jobs and descendants, including orphaned processes."""
import json
import os
from pathlib import Path
import signal
import time

from session_control import ROOT, all_processes, is_mapper, is_recorder, is_viewer, same_process, send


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
    print(json.dumps(stop_project()))
