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
from vehicle_config import load_vehicle_config


def parameters(package, relative):
    """读取已安装 ROS 包的公共参数配置。"""
    filename = Path(get_package_share_directory(package)) / relative
    return yaml.safe_load(filename.read_text())["/**"]["ros__parameters"]


def create_map_projection_loader(vehicle, map_file, map_folder):
    """加载地图投影原点，为地图数据提供坐标参考。"""
    return Node(
        package="autoware_map_projection_loader",
        executable="autoware_map_projection_loader_node",
        name="map_projection_loader",
        namespace="map",
        parameters=[
            vehicle,
            {
                "map_projector_info_path": map_folder + "/map_projector_info.yaml",
                "lanelet2_map_path": map_file,
            },
        ],
        remappings=[],
        output="screen",
    )


def create_lanelet2_map_loader(vehicle, map_file):
    """加载 Lanelet2 地图，发布车道数据供规划和仿真使用。"""
    return Node(
        package="autoware_map_loader",
        executable="autoware_lanelet2_map_loader",
        name="lanelet2_map_loader",
        namespace="map",
        parameters=[
            vehicle,
            dict(
                parameters("autoware_map_loader", "config/lanelet2_map_loader.param.yaml"),
                lanelet2_map_path=map_file,
                lanelet2_map_metadata_path="",
                use_waypoints=True,
            ),
        ],
        remappings=[("output/lanelet2_map", "/map/vector_map")],
        output="screen",
    )


def create_pointcloud_map_loader(vehicle, map_folder):
    """加载点云并按 1 米体素降采样，提供 RViz 显示数据。"""
    return Node(
        package="autoware_map_loader",
        executable="autoware_pointcloud_map_loader",
        name="pointcloud_map_loader",
        namespace="map",
        parameters=[
            vehicle,
            dict(
                enable_whole_load=False,
                enable_downsampled_whole_load=True,
                enable_partial_load=False,
                enable_selected_load=False,
                leaf_size=1.0,
                pcd_paths_or_directory=[map_folder + "/pointcloud_map.pcd"],
                pcd_metadata_path=map_folder + "/pointcloud_map_metadata.yaml",
            ),
        ],
        remappings=[("output/debug/downsampled_pointcloud_map", "/map/pointcloud_map")],
        output="screen",
    )


def create_mission_planner(vehicle):
    """根据车辆位置和目标点生成连通的车道路由。"""
    return Node(
        package="autoware_mission_planner_universe",
        executable="mission_planner",
        name="mission_planner",
        namespace="planning",
        parameters=[
            vehicle,
            parameters("autoware_mission_planner_universe", "config/mission_planner.param.yaml"),
        ],
        remappings=[
            ("~/input/vector_map", "/map/vector_map"),
            ("~/input/odometry", "/localization/kinematic_state"),
            ("~/input/operation_mode_state", "/system/operation_mode/state"),
            ("~/route", "/planning/route"),
            ("~/debug/route_marker", "/planning/route_marker"),
        ],
        output="screen",
    )


def create_velocity_smoother(vehicle, nearest):
    """平滑目标速度、加速度和加加速度，输出控制器参考轨迹。"""
    smooth = {}
    for file in (
        "default_common.param.yaml",
        "default_velocity_smoother.param.yaml",
        "JerkFiltered.param.yaml",
    ):
        smooth.update(parameters("autoware_velocity_smoother", "config/" + file))
    smooth.update(nearest)
    smooth.update(algorithm_type="JerkFiltered", publish_debug_trajs=False)
    return Node(
        package="autoware_velocity_smoother",
        executable="velocity_smoother_node",
        name="velocity_smoother",
        namespace="planning",
        parameters=[vehicle, smooth],
        remappings=[
            ("~/input/trajectory", "/minimal/raw_trajectory"),
            ("~/output/trajectory", "/planning/trajectory"),
            ("~/input/acceleration", "/localization/acceleration"),
            ("~/input/operation_mode_state", "/system/operation_mode/state"),
        ],
        output="screen",
    )


def create_controller(vehicle, nearest):
    """使用 Pure Pursuit 横向控制和 PID 纵向控制，向适配器发送控制指令。"""
    controller = dict(nearest)
    for file in (
        "param/trajectory_follower_node.param.yaml",
        "param/longitudinal/pid.param.yaml",
        "param/lateral/pure_pursuit.param.yaml",
    ):
        controller.update(parameters("autoware_trajectory_follower_node", file))
    controller.update(
        lateral_controller_mode="pure_pursuit",
        longitudinal_controller_mode="pid",
        enable_slope_compensation=False,
        enable_keep_stopped_until_steer_convergence=False,
    )
    return Node(
        package="autoware_trajectory_follower_node",
        executable="controller_node_exe",
        name="controller_node",
        namespace="control",
        parameters=[vehicle, controller],
        remappings=[
            ("~/input/reference_trajectory", "/planning/trajectory"),
            ("~/input/current_odometry", "/localization/kinematic_state"),
            ("~/input/current_accel", "/localization/acceleration"),
            ("~/input/current_steering", "/vehicle/status/steering_status"),
            ("~/input/current_operation_mode", "/system/operation_mode/state"),
            ("~/output/control_cmd", "/minimal/controller_cmd"),
        ],
        output="screen",
    )


def create_planning_simulator(vehicle, simulator):
    """执行带转向和加速度延迟的车辆模型，反馈位姿及车辆状态。"""
    simulator = dict(simulator)
    return Node(
        package="autoware_simple_planning_simulator",
        executable="autoware_simple_planning_simulator_node",
        name="simple_planning_simulator",
        namespace="simulation",
        parameters=[vehicle, simulator],
        remappings=[
            ("input/vector_map", "/map/vector_map"),
            ("input/initialpose", "/initialpose3d"),
            ("input/ackermann_control_command", "/control/command/control_cmd"),
            ("input/gear_command", "/control/command/gear_cmd"),
            ("input/trajectory", "/planning/trajectory"),
            ("input/engage", "/vehicle/engage"),
            ("output/odometry", "/localization/kinematic_state"),
            ("output/acceleration", "/localization/acceleration"),
            ("output/steering", "/vehicle/status/steering_status"),
            ("output/twist", "/vehicle/status/velocity_status"),
        ],
        output="screen",
    )


def create_robot_state_publisher(vehicle):
    """根据最小车辆描述发布车体固定坐标变换。"""
    center_x = (vehicle['wheel_base'] + vehicle['front_overhang'] - vehicle['rear_overhang']) / 2
    center_y = (vehicle['left_overhang'] - vehicle['right_overhang']) / 2
    center_z = vehicle['vehicle_height'] / 2
    return Node(
        package="robot_state_publisher",
        executable="robot_state_publisher",
        name="robot_state_publisher",
        namespace="",
        parameters=[
            vehicle,
            {
                "robot_description": (
                    '<robot name="minimal_vehicle">'
                    '<link name="base_link"/>'
                    '<link name="vehicle_body"/>'
                    '<joint name="body" type="fixed">'
                    '<parent link="base_link"/>'
                    '<child link="vehicle_body"/>'
                    f'<origin xyz="{center_x} {center_y} {center_z}"/>'
                    '</joint>'
                    '</robot>'
                ),
            },
        ],
        remappings=[],
        output="screen",
    )


def create_lane_trajectory(here, map_file):
    """沿路由生成中心线轨迹，检查接头并设置终点停车速度。"""
    return Node(
        package=None,
        executable="/usr/bin/python3",
        name=None,
        arguments=[str(here / "trajectory.py")],
        parameters=[{"map_file": map_file, "status_file": "/minimal_runtime/status.json"}],
        output="screen",
    )


def create_sim_adapter(here, map_file):
    """处理起终点、开始和停车指令、可视化标记与网页状态。"""
    return Node(
        package=None,
        executable="/usr/bin/python3",
        name=None,
        arguments=[str(here / "adapter.py")],
        parameters=[{"map_file": map_file, "status_file": "/minimal_runtime/status.json"}],
        output="screen",
    )


def create_rviz(here, map_file):
    """根据地图范围生成初始视角，打开点云、车道、车辆与路线显示。"""
    geometry = MapGeometry(map_file)
    coordinates = list(geometry.nodes.values())
    low = [min((point[i] for point in coordinates)) for i in range(2)]
    high = [max((point[i] for point in coordinates)) for i in range(2)]
    config = yaml.safe_load((here / "minimal.rviz").read_text())
    view = config["Visualization Manager"]["Views"]["Current"]
    view.update(
        X=float((low[0] + high[0]) / 2),
        Y=float((low[1] + high[1]) / 2),
        Scale=float(min(900 / max(10, high[0] - low[0]), 600 / max(10, high[1] - low[1]))),
    )
    rviz_config = Path("/tmp/minimal.rviz")
    rviz_config.write_text(yaml.safe_dump(config, allow_unicode=True))
    return Node(
        package="rviz2",
        executable="rviz2",
        arguments=["-d", str(rviz_config)],
        output="screen",
    )


def generate_launch_description():
    """组装最小仿真节点，并在任一进程退出时关闭整套仿真。"""
    here = Path(__file__).resolve().parent
    map_file = "/home/aw/autoware_data/maps/selected/lanelet2_map.osm"
    map_folder = str(Path(map_file).parent)
    profile = load_vehicle_config()
    vehicle = profile['vehicle']
    nearest = parameters("autoware_trajectory_follower_node", "test/test_nearest_search.param.yaml")
    nodes = [
        create_map_projection_loader(vehicle, map_file, map_folder),
        create_lanelet2_map_loader(vehicle, map_file),
        create_pointcloud_map_loader(vehicle, map_folder),
        create_mission_planner(vehicle),
        create_velocity_smoother(vehicle, nearest),
        create_controller(vehicle, nearest),
        create_planning_simulator(vehicle, profile['simulator']),
        create_robot_state_publisher(vehicle),
        create_lane_trajectory(here, map_file),
        create_sim_adapter(here, map_file),
    ]
    if os.environ.get("MINIMAL_RVIZ", "true").lower() == "true":
        nodes.append(create_rviz(here, map_file))
    # 关闭 RViz 或任一关键节点退出时，统一结束其余进程。
    handlers = [
        RegisterEventHandler(
            OnProcessExit(
                target_action=node,
                on_exit=[EmitEvent(event=Shutdown(reason="Minimal simulation process exited"))],
            )
        )
        for node in nodes
    ]
    return LaunchDescription(nodes + handlers)
