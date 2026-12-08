"""实车地图、规划或控制分组启动；不创建车辆仿真、初始位置或 RViz。"""
import importlib.util
import json
import os
from pathlib import Path
import sys
from launch import LaunchDescription
from launch.actions import RegisterEventHandler, EmitEvent
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch_ros.actions import Node

HERE = Path(__file__).resolve().parent
MINIMAL = HERE.parent/'minimal'
sys.path.insert(0, str(MINIMAL))
spec = importlib.util.spec_from_file_location('minimal_launch', MINIMAL/'minimal.launch.py')
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)


def generate_launch_description():
    group = os.environ['REAL_GROUP']
    folder = '/project/maps/map_20261128_164837'
    map_file = folder+'/lanelet2_map.osm'
    config = json.loads((HERE/'vehicle.json').read_text())
    vehicle = {k:v for k,v in config.items() if k not in ('source','units','max_speed','max_yaw_rate','kinematic_model','dimensions_verified','drawing_verified_fields')}
    if group == 'map':
        nodes = [common.create_map_projection_loader(vehicle,map_file,folder),
                 common.create_lanelet2_map_loader(vehicle,map_file),
                 common.create_pointcloud_map_loader(vehicle,folder),
                 # 地图坐标独立存在；不得伪造 map→base_link 来替代真实定位。
                 Node(package='tf2_ros',executable='static_transform_publisher',
                      name='map_origin_tf',namespace='map',
                      arguments=['--frame-id','map','--child-frame-id','hd_map_origin'],output='screen'),
                 Node(package=None,executable='/usr/bin/python3',arguments=[str(HERE/'visualization.py')],output='screen')]
    elif group == 'planning':
        nearest = common.parameters('autoware_trajectory_follower_node','test/test_nearest_search.param.yaml')
        nodes = [common.create_mission_planner(vehicle), common.create_velocity_smoother(vehicle,nearest),
                 Node(package=None, executable='/usr/bin/python3', arguments=[str(MINIMAL/'trajectory.py')],
                      parameters=[{'map_file':map_file,'real_vehicle_file':str(HERE/'vehicle.json')}], output='screen'),
                 Node(package=None, executable='/usr/bin/python3', arguments=[str(HERE/'state_adapter.py')], output='screen')]
    elif group == 'control':
        nearest = common.parameters('autoware_trajectory_follower_node','test/test_nearest_search.param.yaml')
        nodes = [common.create_controller(vehicle,nearest),
                 Node(package=None, executable='/usr/bin/python3', arguments=[str(HERE/'control_adapter.py')], output='screen')]
    else:
        raise ValueError('Unknown real stack group')
    return LaunchDescription(nodes + [RegisterEventHandler(OnProcessExit(
        target_action=node, on_exit=[EmitEvent(event=Shutdown(reason='Real stack process exited'))])) for node in nodes])
