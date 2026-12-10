"""实车系统清单及域控只读检查。进入页面不启动任何 ROS 驱动。"""
import json
import asyncio
import shlex
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import real_rviz
import real_localization
import real_obstacle_docker
import real_stack
import real_transport
import real_time
import real_vehicle_config
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect

router = APIRouter(prefix="/api/real-system")
HERE = Path(__file__).resolve().parent
lock = threading.Lock()
snapshot = None
manual_lock = threading.Lock()
manual_channel = None
startup_lock = threading.Lock()
startup_job = {'state':'idle'}


@router.get('/startup')
def startup_status():
    return dict(startup_job)


@router.post('/startup')
def start_in_background(request: Request):
    same_origin(request)
    if manual_lock.locked():raise HTTPException(409,'请先断开手动控制')
    try:real_localization.check_direct_network()
    except Exception as exc:raise HTTPException(409,str(exc)) from exc
    if not startup_lock.acquire(blocking=False):return dict(startup_job)
    startup_job.clear()
    startup_job.update(state='starting',started_at=time.time(),message='启动请求已接收，正在启动各模块',results=[])
    def worker():
        started=time.monotonic()
        try:
            result=operate_all('start',request)
            rows=result['results']
            startup_job.update(result,state='failed' if any(r['state']=='failed' for r in rows) else 'submitted',
                               elapsed_s=round(time.monotonic()-started,2))
        except Exception as error:
            startup_job.update(state='failed',message=getattr(error,'detail',str(error)))
        finally:startup_lock.release()
    threading.Thread(target=worker,daemon=True).start()
    return dict(startup_job)

BASE = "/userdata/a1000_ws"
DRIVER = BASE + "/pvi_drver_autoware"
GUARD_DIR = BASE + '/adtoolbox_safety'
SETUP = (
    "source /opt/ros/humble/setup.bash; "
    f"source {DRIVER}/install/local_setup.bash; "
    "export ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=0 RMW_IMPLEMENTATION=rmw_cyclonedds_cpp; "
    f"export CYCLONEDDS_URI=file://{GUARD_DIR}/direct_cyclone.xml; "
    "unset FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_BUILTIN_TRANSPORTS; "
)
# 仅由页面按钮执行；不调用 run_car_native.sh，避免它 pkill 既有底盘节点。
COMMANDS = {
    "sensors": f"export ADTOOLBOX_SENSOR_RMW=rmw_cyclonedds_cpp CYCLONEDDS_URI=file://{GUARD_DIR}/direct_cyclone.xml; exec bash {BASE}/hasco/capture.sh sensors-run",
    "chassis": SETUP + "exec ros2 run chassis_ros chassis_ros_node --ros-args "
               "-r __node:=chassis_node -p max_x_vel:=0.8 -p yaw_scale:=0.845",
    "vehicle_interface": SETUP + "exec ros2 run chassis_autoware_driver chassis_autoware_node --ros-args "
               f"--params-file {DRIVER}/src/chassis_autoware_driver/config/vehicle_info.yaml "
               f"--params-file {DRIVER}/src/chassis_autoware_driver/config/chassis_autoware.param.yaml "
               "-p enable_cmd_output:=false "
               "-p odom_topic:=/sensing/odom "
               "-p cmd_vel_topic:=/vehicle/interface/disabled_cmd_vel "
               "-p kinematic_state_topic:=/vehicle/status/wheel_odometry",
}

MODULES = [
    dict(id="sensors", device="域控", name="传感器驱动", path="/userdata/a1000_ws/hasco",
         nodes=["/sensing/lidar_service_4lidars", "/sensing/data_cam", "/sensing/himu_service",
                "/sensing/hasco_native_tf", "/sensing/hasco_ntrip_client"]),
    dict(id="chassis", device="域控", name="底盘串口驱动", path="/userdata/a1000_ws/pvi_drver_autoware",
         nodes=["/chassis_node"]),
    dict(id="vehicle_interface", device="域控", name="Autoware 底盘接口", path="/userdata/a1000_ws/pvi_drver_autoware",
         nodes=["/chassis_autoware_node"]),
    dict(id='obstacle_stop', device='电脑 · Docker', name='激光雷达障碍停车', path='web_viewer/real_obstacle_guard.py',
         nodes=['/real_obstacle_guard']),
    dict(id="localization", device="电脑 · Docker", name="实时定位", path="third_party/localization → adtoolbox-localization",
         nodes=["/localization/real_localization_input", "/localization/localization_frontend", "/localization/ndt_map_localizer", "/localization/ekf_filter_node"]),
    dict(id="map", device="电脑 · Docker", name="地图加载", path="autoware/minimal",
         nodes=["/map/map_projection_loader", "/map/lanelet2_map_loader", "/map/pointcloud_map_loader", "/map/map_origin_tf", "/real_visualization"]),
    dict(id="planning", device="电脑 · Docker", name="规划与速度平滑", path="autoware/minimal",
         nodes=["/planning/mission_planner", "/minimal_lane_trajectory", "/planning/velocity_smoother", "/real_state_adapter"]),
    dict(id="control", device="电脑 · Docker", name="轨迹控制", path="autoware/minimal",
         nodes=["/control/controller_node", "/real_control_adapter"]),
    dict(id="rviz", device="电脑 · Docker", name="RViz", path="autoware/real/real.rviz",
         nodes=["/rviz2"]),
]

# 固定的只读命令，不接受浏览器提交 shell 文本。
PROBE = r'''import json, pathlib, subprocess, os
def run(args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=12)
    return {'code':p.returncode,'stdout':p.stdout[-25000:],'stderr':p.stderr[-2000:]}
processes=[]
for p in pathlib.Path('/proc').iterdir():
    if not p.name.isdigit():continue
    try:args=(p/'cmdline').read_bytes().split(bytes([0])); args=[a.decode(errors='replace') for a in args if a]
    except OSError:continue
    if not args:continue
    if any(x in args[0] for x in ('chassis_ros_node','lidar_service_4lidars','himu_service','data_cam_node')) or (len(args)>2 and args[1].endswith('/ros2') and args[2] in ('launch','run')):
        processes.append({'pid':int(p.name),'command':' '.join(args)[:500]})
print(json.dumps({'hostname':os.uname().nodename,'architecture':os.uname().machine,
 'processes':processes,'nodes':run(['bash','-lc','source /opt/ros/humble/setup.bash; ROS_DOMAIN_ID=0 ROS2CLI_NO_DAEMON=1 ros2 node list --no-daemon --spin-time 2']),
 'topics':run(['bash','-lc','source /opt/ros/humble/setup.bash; ROS_DOMAIN_ID=0 ROS2CLI_NO_DAEMON=1 ros2 topic list -t --no-daemon --spin-time 2']),
 'network':run(['ip','-br','addr'])}))
'''

# 启动防重复只需要节点图，不读取话题、网卡和进程清单。
NODE_PROBE = 'bash -lc ' + shlex.quote(
    SETUP + 'ROS2CLI_NO_DAEMON=1 timeout 6 ros2 node list --no-daemon --spin-time 2')


def remote(client, command):
    _, stdout, _ = client.exec_command(command, timeout=10)
    channel = stdout.channel
    output, errors = bytearray(), bytearray()
    deadline = time.monotonic() + 25
    try:
        while True:
            while channel.recv_ready():
                output.extend(channel.recv(16384))
                if len(output) > 1048576:
                    raise RuntimeError('远程输出超过限制')
            while channel.recv_stderr_ready():
                errors.extend(channel.recv_stderr(4096))
                if len(errors) > 65536:
                    raise RuntimeError('远程错误输出超过限制')
            if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                return channel.recv_exit_status(), output.decode('utf-8', errors='replace'), errors.decode('utf-8', errors='replace')
            if time.monotonic() > deadline:
                raise TimeoutError('域控操作超过 25 秒，结果未确认，请检查状态，勿重复启动')
            time.sleep(.02)
    finally:
        channel.close()


def run_agent(client, filename):
    source = (HERE / filename).read_text(encoding='utf-8')
    code, out, _ = remote(client, 'bash -lc ' + shlex.quote(
        SETUP + 'python3 -c ' + shlex.quote(source)))
    if code:
        raise RuntimeError('域控检查程序退出')
    return json.loads(out)


def deploy_guard(client):
    """部署版本化源文件，不启动节点或改变已有驱动。"""
    code, _, _ = remote(client, 'mkdir -p ' + shlex.quote(GUARD_DIR))
    if code:
        raise RuntimeError('无法创建障碍停车目录')
    with client.open_sftp() as sftp:
        for filename in ('real_obstacle_guard.py', 'obstacle_geometry.py'):
            target = GUARD_DIR + '/' + filename
            with sftp.open(target + '.tmp', 'wb') as file:
                file.write((HERE / filename).read_bytes())
            sftp.posix_rename(target + '.tmp', target)


def unit_name(module):
    if module not in COMMANDS:
        raise HTTPException(400, "该模块的实车启动配置尚未接入")
    return "adtoolbox-real-" + module.replace("_", "-") + ".service"


def service_start_command(module):
    unit = unit_name(module)
    directory = unit.removesuffix('.service')
    return (
        f'systemd-run --collect --unit={unit}'
        f' --property=RuntimeDirectory={directory}'
        f' --setenv=ROS_LOG_DIR=/run/{directory}'
        ' --property=KillSignal=SIGINT --property=KillMode=control-group'
        ' --property=TimeoutStopSec=15 -- /bin/bash -lc ' + shlex.quote(COMMANDS[module])
    )


def same_origin(request):
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "请从本机界面操作")


def connect():
    import paramiko
    profile = json.loads((HERE / "config/vehicle.local.json").read_text(encoding="utf-8-sig"))
    client = paramiko.SSHClient()
    client.load_system_host_keys()
    # 首次使用的内网域控；已记录的主机密钥变化仍由 Paramiko 拒绝。
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(profile["host"], username=profile.get("username", "root"),
                       password=profile.get("sshPassword"), look_for_keys=False,
                       allow_agent=False, timeout=8, auth_timeout=8, banner_timeout=8)
    except Exception:
        client.close()
        raise
    return client


@router.get("")
def status():
    return {"modules": MODULES, "board": snapshot, "commissioned": False,
            "managed_modules": list(COMMANDS) + ['localization', 'obstacle_stop', 'map', 'planning', 'control', 'rviz'], 'rviz_running': real_rviz.active(),
            'stack': real_stack.status(),
            'obstacle': real_obstacle_docker.status(),
            'localization': real_localization.status(),
            'transport_running': real_transport.active(),
            'transport_health': real_transport.health(),
            "note": "地图、规划、控制、定位、障碍停车均使用 Humble Docker；自动行驶默认关闭，节点运行不代表定位和数据就绪。"}


@router.get('/planning-status')
def planning_status():
    """只读取遥测文件，页面轮询不触发 Docker 或域控查询。"""
    try:
        data=json.loads((real_localization.ROOT/'runs/real-stack/planning.json').read_text(encoding='utf-8'))
        age=time.time()-data['received_at']
        if not -1<=age<3:
            return {'state':'unknown','message':'规划状态已超过 3 秒未更新，节点可能停止或通信中断，不能确认规划结果'}
        return {**data.get('planning',{'state':'unknown','message':'规划节点尚未加载状态反馈更新，请重新启动规划模块'}),
                'autonomous_enabled':bool(data.get('enabled')),'inputs_ready':bool(data.get('ready'))}
    except (OSError,ValueError,KeyError):
        return {'state':'unknown','message':'尚未收到规划状态，请确认规划模块已启动'}


@router.post('/autonomous/{action}')
def autonomous_action(action: str, request: Request):
    same_origin(request)
    if action not in {'start','stop'}:raise HTTPException(400,'未知自动行驶操作')
    if action=='start':
        if manual_lock.locked():raise HTTPException(409,'请先断开手动控制')
        state=planning_status()
        if state.get('state')!='success':raise HTTPException(409,'尚无已确认成功的规划轨迹：'+state.get('message','状态未知'))
        if not state.get('inputs_ready'):raise HTTPException(409,'定位或底盘反馈未就绪')
    try:
        output=real_localization.docker('exec','-e','ADTOOLBOX_PROFILE=localization',
            'adtoolbox-real-planning','bash','/project/docker/entrypoint.sh',
            'python3','/project/autoware/real/set_autonomous.py',action)
        if output:
            result=json.loads(output.splitlines()[-1])
        else:
            state=planning_status()
            expected=action=='start'
            if state.get('autonomous_enabled') is expected:
                result={'success':True,'message':'自动行驶已启用（实时状态确认）' if expected else '自动行驶已停止（实时状态确认）'}
            else:
                raise RuntimeError('命令未返回结果，实时状态也未确认，请检查自动行驶状态')
    except Exception as exc:
        raise HTTPException(502,'自动行驶操作未确认：'+str(exc)[:500]) from exc
    if not result.get('success'):raise HTTPException(409,result.get('message','自动控制服务拒绝请求'))
    return result


@router.get('/time/status')
def time_status():
    return dict(real_time.job)


@router.get('/vehicle-config')
def vehicle_config():
    return {'config':real_vehicle_config.read(),'path':'autoware/real/vehicle.json',
            'absolute_path':str(real_vehicle_config.FILE)}


@router.post('/vehicle-config')
async def save_vehicle_config(request: Request):
    same_origin(request)
    if manual_lock.locked():raise HTTPException(409,'请先断开手动控制')
    if not lock.acquire(blocking=False):raise HTTPException(409,'另一个实车操作正在进行')
    try:
        if any(item['running'] for item in real_stack.status().values()):
            raise HTTPException(409,'请先停止地图、规划和控制模块，再更换车辆参数')
        body=await request.body()
        if len(body)>16000:raise HTTPException(413,'配置文件过大')
        try:data=real_vehicle_config.validate(json.loads(body))
        except (ValueError,TypeError) as error:raise HTTPException(400,str(error)) from error
        destination=real_vehicle_config.FILE
        temp=destination.with_suffix('.json.tmp')
        temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        temp.replace(destination)
        return {'config':data,'path':'autoware/real/vehicle.json'}
    finally:lock.release()


@router.post('/time/{action}')
def time_action(action: str, request: Request):
    same_origin(request)
    if action == 'check':return real_time.inspect()
    if action != 'sync':raise HTTPException(400,'未知时间操作')
    if manual_lock.locked():raise HTTPException(409,'请先断开手动控制并停车，再同步时间')
    if real_stack.status().get('control',{}).get('active'):
        raise HTTPException(409,'自动控制正在输出，请先停车并禁用自动控制')
    return real_time.start()


@router.post("/probe")
def probe(request: Request):
    global snapshot
    same_origin(request)
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "正在检查域控，请稍候")
    try:
        client = connect()
        try:
            code, result, _ = remote(client, 'python3 -c ' + shlex.quote(PROBE))
            if code:
                raise RuntimeError("域控只读检查失败")
            snapshot = json.loads(result)
            health = run_agent(client, 'real_health_agent.py')
            snapshot['nodes']['stdout'] = '\n'.join(health['nodes']) + '\n'
            snapshot['health'] = health['samples']
            snapshot['obstacle_stop'] = health.get('obstacle_stop')
            snapshot['checked_at'] = time.time()
            snapshot["managed"] = {}
            for module in COMMANDS:
                code, out, _ = remote(client, "systemctl is-active " + unit_name(module))
                snapshot["managed"][module] = code == 0 and out.strip() == "active"
            return status()
        finally:
            client.close()
    except HTTPException:
        raise
    except Exception as error:
        # 不将连接凭据、环境或未知远程异常原文传回页面。
        raise HTTPException(502, "域控检查失败，请检查网络、登录配置和 ROS 环境") from error
    finally:
        lock.release()


@router.post('/all/{action}')
def operate_all(action: str, request: Request):
    """顺序处理已接入模块，并逐项报告未接入、跳过及失败。"""
    same_origin(request)
    if action not in {'start', 'stop'}:
        raise HTTPException(400, '未知操作')
    if manual_lock.locked():
        raise HTTPException(409, '请先断开手动控制，再启停节点')
    if action == 'stop' and startup_lock.locked():
        raise HTTPException(409,'启动请求正在处理，请等逐项结果返回后关闭，避免启动与关闭交叉')
    results = []
    order = list(COMMANDS) if action == 'start' else list(reversed(COMMANDS))
    client = None
    if not lock.acquire(blocking=False):
        raise HTTPException(409, '另一项实车操作正在进行')
    # 电脑模块互相通过 ROS 等待输入，无需串行等待进程创建。
    pool = ThreadPoolExecutor(max_workers=4) if action == 'start' else None
    pending = {name:pool.submit(operate,name,action,request)
               for name in ('map','planning','control','localization')} if pool else {}
    try:
        client = connect()
        nodes = None
        if action == 'start':
            code, out, _ = remote(client, NODE_PROBE)
            if code:
                raise RuntimeError('节点检查失败，未执行批量启动')
            nodes = set(out.splitlines())
        for module in order:
            started = time.monotonic()
            try:
                result = operate(module, action, request, _client=client, _nodes=nodes)
                results.append({'module': module, 'state': 'submitted', 'message': result['message'],
                                'elapsed_s': round(time.monotonic()-started, 2)})
            except HTTPException as error:
                results.append({'module': module, 'state': 'skipped' if error.status_code == 409 else 'failed',
                                'message': error.detail, 'elapsed_s': round(time.monotonic()-started, 2)})
    except Exception:
        # 连接或统一检查失败后不对每个模块重试同一次超时。
        results.extend({'module': module, 'state': 'failed',
                        'message': '域控连接或节点检查失败，未执行；请检查网络'}
                       for module in order if not any(r['module']==module for r in results))
    finally:
        if client:
            client.close()
        lock.release()
    for module in MODULES:
        if module['id'] not in COMMANDS:
            if module['id'] in {'localization', 'obstacle_stop', 'map', 'planning', 'control'}:
                if module['id'] == 'obstacle_stop' and action == 'start' and any(
                        row['module'] in COMMANDS and row['state'] == 'failed' for row in results):
                    results.append({'module': 'obstacle_stop', 'state': 'skipped',
                                    'message': '域控检查失败，无法确认旧障碍节点已停止'})
                    continue
                try:
                    result = pending[module['id']].result() if module['id'] in pending else operate(module['id'], action, request)
                    results.append({'module': module['id'], 'state': 'submitted', 'message': result['message']})
                except HTTPException as error:
                    results.append({'module': module['id'], 'state': 'failed', 'message': error.detail})
                continue
            if module['id'] == 'transport':
                try:
                    results.append({'module':'transport','state':'submitted','message':real_transport.operate(action)})
                except Exception:
                    results.append({'module':'transport','state':'failed','message':'实时数据桥操作失败'})
                continue
            if module['id'] == 'rviz':
                if action == 'stop':
                    try:
                        results.append({'module': 'rviz', 'state': 'submitted', 'message': real_rviz.operate('stop')})
                    except Exception:
                        results.append({'module': 'rviz', 'state': 'failed', 'message': 'RViz 关闭未确认'})
                else:
                    results.append({'module': 'rviz', 'state': 'skipped', 'message': 'RViz 请单独点击打开'})
                continue
            results.append({'module': module['id'], 'state': 'unconfigured', 'message': '电脑实车启动尚未接入'})
    if action == 'stop':
        # 用户明确要求全部关闭，包含已确认的旧传感器服务和底盘二进制。
        # 只匹配白名单绝对路径，不停止 inspection 等其他会话。
        source = '''import pathlib, os, signal, time, json, subprocess
subprocess.run(['systemctl','stop','hasco-native-sensors.service'],timeout=190)
allowed={
 '/root/ros2_ws/install/chassis_ros/lib/chassis_ros/chassis_ros_node',
 '/userdata/a1000_ws/pvi_drver_autoware/install/chassis_ros/lib/chassis_ros/chassis_ros_node'}
targets=[]
for p in pathlib.Path('/proc').iterdir():
 try:
  if not p.name.isdigit():continue
  exe=os.readlink(p/'exe')
  if exe in allowed:targets.append((int(p.name),exe))
 except OSError:pass
for pid,exe in targets:
 try:os.kill(pid,signal.SIGINT)
 except ProcessLookupError:pass
print(json.dumps({'stopped_chassis_pids':[pid for pid,_ in targets]}))
'''
        client = None
        try:
            client = connect()
            code, _, _ = remote(client, 'python3 -c ' + shlex.quote(source))
            results.append({'module': 'external_drivers', 'state': 'submitted' if code == 0 else 'failed',
                            'message': '已请求停止旧传感器服务及已识别底盘进程，请刷新验证'})
        except Exception:
            results.append({'module': 'external_drivers', 'state': 'failed', 'message': '旧驱动停止未确认，请刷新检查'})
        finally:
            if client:
                client.close()
    if pool:pool.shutdown(wait=True)
    return {'message': '启动请求已逐项处理；进程启动不等于传感器、定位和控制已就绪。' if action=='start' else '批量关闭完成，请查看逐项结果。', 'results': results}


@router.websocket('/manual')
async def manual(ws: WebSocket):
    """单会话控制，经 SSH stdin 转发，域控负责独立心跳超时归零。"""
    global manual_channel
    if ws.headers.get('origin') != f'http://{ws.url.netloc}' or ws.url.hostname not in {'localhost', '127.0.0.1'}:
        await ws.close(code=1008)
        return
    await ws.accept()
    if startup_lock.locked():
        await ws.send_json({'error':'正在启动系统，请等待启动结果'})
        await ws.close(code=1008)
        return
    if not manual_lock.acquire(blocking=False):
        await ws.send_json({'error': '已有手动控制会话'})
        await ws.close(code=1008)
        return
    client = channel = None
    try:
        from real_manual_agent import command
        client = await asyncio.to_thread(connect)
        source = (HERE / 'real_manual_agent.py').read_text(encoding='utf-8')
        def open_channel():
            ch = client.get_transport().open_session(timeout=8)
            ch.exec_command('bash -lc ' + shlex.quote(SETUP + 'python3 -u -c ' + shlex.quote(source)))
            ch.settimeout(6)
            return ch
        channel = await asyncio.to_thread(open_channel)
        manual_channel = channel
        ready = await asyncio.to_thread(channel.recv, 1024)
        if b'"ready"' not in ready:
            detail = ready.decode('utf-8', errors='replace').strip()
            try:
                detail = json.loads(detail).get('error', detail)
            except ValueError:
                pass
            raise RuntimeError(detail or '域控控制程序未就绪，请检查反馈话题和障碍节点')
        await ws.send_json({'state': 'ready'})
        while True:
            values = await asyncio.wait_for(ws.receive_json(), timeout=0.7)
            if channel.exit_status_ready():
                raise RuntimeError('域控反馈丢失或存在其他控制发布器')
            command(values)
            await asyncio.to_thread(channel.sendall, json.dumps(values) + '\n')
    except WebSocketDisconnect:
        pass
    except Exception as error:
        try:
            await ws.send_json({'error': '控制会话已停止：' + str(error)[:300]})
        except Exception:
            pass
    finally:
        if channel:
            try:
                await asyncio.to_thread(channel.sendall, '{"velocity":0,"steering":0}\n')
                channel.shutdown_write()
            except Exception:
                pass
            channel.close()
        if client:
            client.close()
        manual_channel = None
        manual_lock.release()
        try:
            await ws.close()
        except Exception:
            pass


@router.post("/{module}/{action}")
def operate_endpoint(module: str, action: str, request: Request):
    return operate(module, action, request)


def operate(module: str, action: str, request: Request, *, _client=None, _nodes=None):
    """启停本页面命名的 systemd 单元；不接管或终止旧目录中的进程。"""
    global snapshot
    same_origin(request)
    if module in real_stack.GROUPS:
        if action not in {'start','stop','logs'}:
            raise HTTPException(400, '未知实车模块操作')
        if action != 'logs' and manual_lock.locked():
            raise HTTPException(409, '请先断开手动控制')
        try:return {'message':real_stack.operate(module,action)}
        except Exception as error:raise HTTPException(502,str(error)[:1200]) from error
    if module == 'obstacle_stop':
        if action not in {'start', 'stop', 'logs', 'resume'}:
            raise HTTPException(400, '未知障碍停车操作')
        if action not in {'logs', 'resume'} and manual_lock.locked():
            raise HTTPException(409, '请先断开手动控制')
        try:
            if action == 'start':
                # 先退出域控旧实例，避免两个 /cmd_vel 发布器同时运行。
                client = connect()
                try:
                    code, _, detail = remote(client, '''
unit=adtoolbox-real-obstacle-stop.service
state=$(systemctl show "$unit" -p LoadState --value) || exit 1
if [ "$state" != not-found ]; then
    systemctl stop "$unit" || exit 1
fi
if pgrep -f '[r]eal_obstacle_guard.py' >/dev/null; then
    echo '域控仍有障碍停车进程运行' >&2
    exit 1
fi
''')
                    if code:
                        raise RuntimeError('无法确认域控旧障碍节点已停止，未启动 Docker 实例：'+detail[:500])
                finally:
                    client.close()
            return {'message': real_obstacle_docker.operate(action)}
        except Exception as error:
            raise HTTPException(502, 'Docker 障碍停车操作失败：'+str(error)[:1000]) from error
    if module == 'localization':
        if action != 'logs' and manual_lock.locked():
            raise HTTPException(409, '请先断开手动控制，再启停节点')
        if action not in {'start', 'stop', 'logs'}:
            raise HTTPException(400, '未知定位操作')
        try:
            return {'message': real_localization.operate(action)}
        except Exception as error:
            raise HTTPException(502, 'Docker 定位操作失败：' + str(error)[:1500]) from error
    if module in {'rviz','transport'}:
        try:
            return {'message': (real_rviz if module=='rviz' else real_transport).operate(action)}
        except Exception as error:
            raise HTTPException(502, 'RViz 操作失败，请检查实车 RViz 日志') from error
    if action not in {'logs', 'resume'} and manual_lock.locked():
        raise HTTPException(409, '请先断开手动控制，再启停节点')
    unit = unit_name(module)
    if action not in {"start", "stop", "logs", "resume"} or (action == 'resume' and module != 'obstacle_stop'):
        raise HTTPException(400, "未知操作")
    own_client = _client is None
    if own_client and not lock.acquire(blocking=False):
        raise HTTPException(409, "另一项实车操作正在进行")
    try:
        client = connect() if own_client else _client
        try:
            if action == "logs":
                code, out, _ = remote(client, f"journalctl -u {unit} -n 80 --no-pager -o cat")
                return {"message": out or "暂无本页面启动日志"}
            if module == 'obstacle_stop' and action == 'resume':
                code, out, _ = remote(client, 'bash -lc ' + shlex.quote(SETUP +
                    'timeout 5 ros2 service call /safety/obstacle_stop/resume std_srvs/srv/Trigger "{}"'))
                if code or 'success=True' not in out:
                    raise HTTPException(409, '恢复未成功：请确认点云正常、障碍移除、控制松开且车辆停稳')
                return {'message': '障碍停车已恢复，等待新的控制指令'}
            if action == "start":
                # 启动前重新查询真实节点，不能使用页面缓存判断。
                nodes = _nodes
                if nodes is None:
                    code, result, _ = remote(client, NODE_PROBE)
                    if code:
                        raise HTTPException(409, "节点检查失败，未执行启动")
                    nodes = set(result.splitlines())
                expected = next(m["nodes"] for m in MODULES if m["id"] == module)
                if nodes.intersection(expected):
                    raise HTTPException(409, "该模块已有节点运行，未重复启动；外部进程不会被本页面停止")
                if module == 'obstacle_stop':
                    deploy_guard(client)
                command = service_start_command(module)
            else:
                command = f"systemctl stop {unit}"
            code, out, errors = remote(client, command)
            if code:
                raise HTTPException(502, "域控执行失败，请检查服务日志")
            if action == 'start':
                active_code, _, _ = remote(client, 'systemctl is-active ' + unit)
                if active_code:
                    _, log, _ = remote(client, f'journalctl -u {unit} -n 12 --no-pager -o cat')
                    raise HTTPException(502, '服务启动后退出：\n' + log[-3000:])
            snapshot = None
            return {"message": "服务进程已运行，请检查节点和数据健康" if action == "start" else "已停止本页面的启动单元"}
        finally:
            if own_client:
                client.close()
    except HTTPException:
        raise
    except TimeoutError as error:
        raise HTTPException(504, str(error)) from error
    except Exception as error:
        raise HTTPException(502, "域控操作失败，请检查连接") from error
    finally:
        if own_client:
            lock.release()
