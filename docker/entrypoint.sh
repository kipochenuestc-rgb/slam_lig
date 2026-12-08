#!/usr/bin/env bash
# 环境入口保存在工程中；可通过 bind mount 使用，也可 COPY 到镜像。
set -eo pipefail
script_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
project=${ADTOOLBOX_PROJECT_DIR:-$script_root}
if [[ ! -d "$project/scripts" ]]; then project=/project; fi
profile=${ADTOOLBOX_PROFILE:-mapping}
export SLAM_WORKSPACE=${SLAM_WORKSPACE:-/workspace}
# 交互终端的节点查询不经过可能失效的 CLI daemon，并限制等待时间。
ros2() {
  if [[ "${1:-}" == node && "${2:-}" == list ]]; then
    shift 2
    case " $* " in
      *' --no-daemon '*) timeout 10s /opt/ros/humble/bin/ros2 node list "$@" ;;
      *) timeout 10s /opt/ros/humble/bin/ros2 node list --no-daemon --spin-time 2 "$@" ;;
    esac
  else
    command ros2 "$@"
  fi
}
export -f ros2
case "$profile" in
  mapping)
    export SLAM_IN_DOCKER=1 SLAM_ROS_DOMAIN=50
    exec bash "$project/scripts/ros_env.sh" "${@:-bash}"
    ;;
  localization)
    source /opt/ros/humble/setup.bash
    [[ ! -f /opt/autoware/setup.bash ]] || source /opt/autoware/setup.bash
    [[ ! -f "$SLAM_WORKSPACE/install/setup.bash" ]] || source "$SLAM_WORKSPACE/install/setup.bash"
    export ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=0 RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
    export CYCLONEDDS_URI="file://$project/autoware/real/direct_cyclone.xml"
    unset FASTRTPS_DEFAULT_PROFILES_FILE
    exec "${@:-bash}"
    ;;
  *) echo 'Unknown profile: expected mapping or localization' >&2; exit 2 ;;
esac
