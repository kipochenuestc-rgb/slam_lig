#!/usr/bin/env bash
# 在独立终端访问 ADToolBox 定位域，避免继承其他 ROS domain 的 CLI daemon。
set -eo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=86 ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export FASTRTPS_DEFAULT_PROFILES_FILE="$root/config/localization_dds.xml"
exec "$@"
