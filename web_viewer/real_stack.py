"""实车地图、规划、轨迹控制的独立 Docker 生命周期。"""
import json
import time
from real_localization import docker, ROOT, check_direct_network

GROUPS={'map','planning','control'}


def status():
    result={}
    for group in sorted(GROUPS):
        try:running=docker('inspect','-f','{{.State.Running}}','adtoolbox-real-'+group)=='true'
        except Exception:running=False
        item={'running':running,'message':'进程运行，等待数据确认' if running else '未启动'}
        if running:
            try:
                data=json.loads((ROOT/'runs/real-stack'/(group+'.json')).read_text())
                if time.time()-data['received_at']<2:item.update(data)
            except (OSError,ValueError,KeyError):pass
        result[group]=item
    return result


def is_running(group):
    try:return docker('inspect','-f','{{.State.Running}}','adtoolbox-real-'+group)=='true'
    except RuntimeError:return False


def operate(group,action):
    if group not in GROUPS:raise ValueError('未知实车模块')
    name='adtoolbox-real-'+group
    if action=='logs':return docker('logs','--tail','100',name)
    if action=='stop':
        if is_running(group):docker('stop','-t','3',name)
        return group+' 已关闭'
    if action!='start':raise ValueError('未知操作')
    check_direct_network()
    if is_running(group):return group+' 已经运行'
    try:docker('container','inspect',name)
    except RuntimeError:pass
    else:docker('rm',name)
    (ROOT/'runs/real-stack').mkdir(parents=True,exist_ok=True)
    (ROOT/'runs/real-stack'/(group+'.json')).unlink(missing_ok=True)
    source='/mnt/'+ROOT.drive[0].lower()+'/'+'/'.join(ROOT.parts[1:])
    docker('run','-d','--pull','never','--name',name,'--network','host',
           '-e','ADTOOLBOX_PROFILE=localization','-e','REAL_GROUP='+group,
           '-e','ADTOOLBOX_PROJECT_DIR=/project','-e','PYTHONUNBUFFERED=1',
           '-v',source+':/project','--entrypoint','bash','adtoolbox/autoware-humble:local',
           '/project/docker/entrypoint.sh','ros2','launch','/project/autoware/real/stack.launch.py')
    return group+' 已提交到 Humble Docker；自动行驶默认关闭'
