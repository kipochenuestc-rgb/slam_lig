"""Minimal forward-only lane-following simulation, isolated from the full stack."""
from pathlib import Path
import os
import sys

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import RegisterEventHandler, EmitEvent
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch_ros.actions import Node
import yaml
sys.path.insert(0, str(Path(__file__).resolve().parent))
from geometry import MapGeometry


def parameters(package, relative):
    filename = Path(get_package_share_directory(package)) / relative
    return yaml.safe_load(filename.read_text())['/**']['ros__parameters']


def generate_launch_description():
    here = Path(__file__).resolve().parent
    map_file = '/home/aw/autoware_data/maps/selected/lanelet2_map.osm'
    map_folder = str(Path(map_file).parent)
    vehicle = dict(wheel_radius=0.383, wheel_width=0.235, wheel_base=2.79, wheel_tread=1.64,
                   front_overhang=1.0, rear_overhang=1.1, left_overhang=0.128,
                   right_overhang=0.128, vehicle_height=2.5, max_steer_angle=0.7)
    nodes = []
    def add(package, executable, name, params=None, remaps=None, namespace=''):
        node = Node(package=package, executable=executable, name=name, namespace=namespace,
                    parameters=[vehicle, params or {}], remappings=remaps or [], output='screen')
        nodes.append(node)
        return node

    add('autoware_map_projection_loader', 'autoware_map_projection_loader_node', 'map_projection_loader',
        {'map_projector_info_path': map_folder + '/map_projector_info.yaml', 'lanelet2_map_path': map_file}, namespace='map')
    add('autoware_map_loader', 'autoware_lanelet2_map_loader', 'lanelet2_map_loader',
        dict(parameters('autoware_map_loader', 'config/lanelet2_map_loader.param.yaml'), lanelet2_map_path=map_file,
             lanelet2_map_metadata_path='', use_waypoints=True), [('output/lanelet2_map', '/map/vector_map')], 'map')
    add('autoware_map_loader', 'autoware_pointcloud_map_loader', 'pointcloud_map_loader',
        dict(enable_whole_load=False, enable_downsampled_whole_load=True, enable_partial_load=False,
             enable_selected_load=False, leaf_size=1.0, pcd_paths_or_directory=[map_folder + '/pointcloud_map.pcd'],
             pcd_metadata_path=map_folder + '/pointcloud_map_metadata.yaml'),
        [('output/debug/downsampled_pointcloud_map', '/map/pointcloud_map')], 'map')
    add('autoware_mission_planner_universe', 'mission_planner', 'mission_planner',
        parameters('autoware_mission_planner_universe', 'config/mission_planner.param.yaml'), [
            ('~/input/vector_map', '/map/vector_map'), ('~/input/odometry', '/localization/kinematic_state'),
            ('~/input/operation_mode_state', '/system/operation_mode/state'), ('~/route', '/planning/route'),
            ('~/debug/route_marker', '/planning/route_marker')], 'planning')

    nearest = parameters('autoware_trajectory_follower_node', 'test/test_nearest_search.param.yaml')
    smooth = {}
    for file in ('default_common.param.yaml', 'default_velocity_smoother.param.yaml', 'JerkFiltered.param.yaml'):
        smooth.update(parameters('autoware_velocity_smoother', 'config/' + file))
    smooth.update(nearest)
    smooth.update(algorithm_type='JerkFiltered', publish_debug_trajs=False)
    add('autoware_velocity_smoother', 'velocity_smoother_node', 'velocity_smoother', smooth, [
        ('~/input/trajectory', '/minimal/raw_trajectory'), ('~/output/trajectory', '/planning/trajectory'),
        ('~/input/acceleration', '/localization/acceleration'), ('~/input/operation_mode_state', '/system/operation_mode/state')], 'planning')

    controller = dict(nearest)
    for file in ('param/trajectory_follower_node.param.yaml', 'param/longitudinal/pid.param.yaml', 'param/lateral/pure_pursuit.param.yaml'):
        controller.update(parameters('autoware_trajectory_follower_node', file))
    controller.update(lateral_controller_mode='pure_pursuit', longitudinal_controller_mode='pid',
                      enable_slope_compensation=False, enable_keep_stopped_until_steer_convergence=False)
    add('autoware_trajectory_follower_node', 'controller_node_exe', 'controller_node', controller, [
        ('~/input/reference_trajectory', '/planning/trajectory'), ('~/input/current_odometry', '/localization/kinematic_state'),
        ('~/input/current_accel', '/localization/acceleration'), ('~/input/current_steering', '/vehicle/status/steering_status'),
        ('~/input/current_operation_mode', '/system/operation_mode/state'), ('~/output/control_cmd', '/minimal/controller_cmd')], 'control')

    simulator = dict(simulated_frame_id='base_link', origin_frame_id='map', vehicle_model_type='DELAY_STEER_ACC_GEARED',
                     initialize_source='INITIAL_POSE_TOPIC', timer_sampling_time_ms=25, add_measurement_noise=False,
                     vel_lim=10.0, vel_rate_lim=3.0, steer_lim=0.7, steer_rate_lim=1.0,
                     acc_time_delay=0.1, acc_time_constant=0.1, steer_time_delay=0.24, steer_time_constant=0.27,
                     steer_dead_band=0.0, x_stddev=0.0001, y_stddev=0.0001,
                     enable_road_slope_simulation=False, initial_engage_state=True)
    add('autoware_simple_planning_simulator', 'autoware_simple_planning_simulator_node', 'simple_planning_simulator', simulator, [
        ('input/vector_map', '/map/vector_map'), ('input/initialpose', '/initialpose3d'),
        ('input/ackermann_control_command', '/control/command/control_cmd'), ('input/gear_command', '/control/command/gear_cmd'),
        ('input/trajectory', '/planning/trajectory'), ('input/engage', '/vehicle/engage'),
        ('output/odometry', '/localization/kinematic_state'), ('output/acceleration', '/localization/acceleration'),
        ('output/steering', '/vehicle/status/steering_status'), ('output/twist', '/vehicle/status/velocity_status')], 'simulation')

    add('robot_state_publisher', 'robot_state_publisher', 'robot_state_publisher', {
        'robot_description': '<robot name="minimal_vehicle"><link name="base_link"/><link name="vehicle_body"/><joint name="body" type="fixed"><parent link="base_link"/><child link="vehicle_body"/><origin xyz="1.3 0 0.7"/></joint></robot>'})
    for file in ('trajectory.py', 'adapter.py'):
        nodes.append(Node(package=None, executable='/usr/bin/python3', name=None,
                          arguments=[str(here / file)], parameters=[{'map_file': map_file,
                          'status_file': '/minimal_runtime/status.json'}], output='screen'))

    if os.environ.get('MINIMAL_RVIZ', 'true').lower() == 'true':
        geometry = MapGeometry(map_file)
        coordinates = list(geometry.nodes.values())
        low = [min(point[i] for point in coordinates) for i in range(2)]
        high = [max(point[i] for point in coordinates) for i in range(2)]
        config = yaml.safe_load((here / 'minimal.rviz').read_text())
        view = config['Visualization Manager']['Views']['Current']
        view.update(X=float((low[0] + high[0]) / 2), Y=float((low[1] + high[1]) / 2),
                    Scale=float(min(900 / max(10, high[0] - low[0]), 600 / max(10, high[1] - low[1]))))
        rviz_config = Path('/tmp/minimal.rviz')
        rviz_config.write_text(yaml.safe_dump(config, allow_unicode=True))
        nodes.append(Node(package='rviz2', executable='rviz2', arguments=['-d', str(rviz_config)], output='screen'))

    # Closing RViz ends the launch, while a critical node crash stops the whole stack.
    handlers = [RegisterEventHandler(OnProcessExit(target_action=node,
                on_exit=[EmitEvent(event=Shutdown(reason='Minimal simulation process exited'))])) for node in nodes]
    return LaunchDescription(nodes + handlers)
