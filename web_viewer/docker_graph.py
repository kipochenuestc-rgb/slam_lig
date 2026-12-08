"""图形工具窗口的显式启停，不启动算法。"""
import json
import subprocess
import threading
import time
from real_localization import docker, ROOT

lock=threading.Lock()
NAME='adtoolbox-rqt-graph'


def status():
    try:
        info=json.loads(docker('inspect',NAME))[0]
        env=info['Config'].get('Env',[])
        profile=next((s.split('=',1)[1] for s in env if s.startswith('ADTOOLBOX_PROFILE=')),None)
        return {'running':info['State']['Running'],'profile':profile}
    except RuntimeError:return {'running':False,'profile':None}


def operate(action,profile):
    if profile not in {'mapping','localization'}:raise ValueError('未知 ROS 环境')
    with lock:
        state=status()
        if action=='stop':
            if state['running']:docker('stop','-t','3',NAME)
            return {'message':'节点关系图已关闭',**status()}
        if action!='start':raise ValueError('未知操作')
        if state['running']:
            if state['profile']==profile:return {'message':'节点关系图已运行',**state}
            docker('stop','-t','3',NAME)
        directory='/mnt/'+ROOT.drive[0].lower()+'/'+'/'.join(ROOT.parts[1:])
        logs=ROOT/'runs/rqt-graph';logs.mkdir(parents=True,exist_ok=True)
        with (logs/'launch.log').open('wb') as output:
            child=subprocess.Popen(['wsl.exe','-d','Ubuntu-24.04','--exec','bash',
                directory+'/docker/rqt-graph.sh',profile],stdin=subprocess.DEVNULL,
                stdout=output,stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        time.sleep(.8)
        if child.poll() is not None and child.returncode:
            raise RuntimeError((logs/'launch.log').read_text(errors='replace')[-1500:])
        return {'message':'已启动节点关系图窗口',**status()}
