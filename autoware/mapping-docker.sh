#!/bin/bash
# 所有建图算法、bag 播放、检查与地图保存都在 Humble 中执行。
set -eo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
image=adtoolbox/autoware-humble:local
container=adtoolbox-mapping
action=${1:?Expected run, inspect, export or rate}
shift
env_script="$ROOT/docker/entrypoint.sh"
if [[ "$action" == rate ]]; then
  exec docker exec --user aw "$container" bash "$env_script" ros2 service call \
    /rosbag2_player/set_rate rosbag2_interfaces/srv/SetRate "$1"
fi
if [[ "$action" == export ]] && [[ "$(docker inspect -f '{{.State.Running}}' "$container" 2>/dev/null || true)" == true ]]; then
  exec docker exec --user aw "$container" bash "$env_script" python3 "$ROOT/scripts/export_web_map.py" -- "$@"
fi
docker image inspect "$image" >/dev/null || {
  echo 'Humble 算法镜像不存在，请先按 autoware/MAPPING.md 准备镜像。' >&2; exit 1;
}
args=(run --rm --init --pull never --cap-add NET_ADMIN --cap-add NET_RAW
  -e SLAM_IN_DOCKER=1 -e SLAM_WORKSPACE=/workspace
  -e SLAM_ROS_DOMAIN=50 -e ROS_DOMAIN_ID=50 -e PYTHONUNBUFFERED=1
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
  -e "CYCLONEDDS_URI=file://$ROOT/autoware/cyclonedds.xml"
  -v "$ROOT:$ROOT" -v adtoolbox-localization-humble:/workspace:ro
  --entrypoint /docker-entrypoint.sh)
case "$action" in
  inspect|run)
    bag=$(realpath -- "${1:?Expected bag directory}")
    [[ -f "$bag/metadata.yaml" ]] || { echo 'Bag metadata.yaml missing' >&2; exit 1; }
    args+=(-v "$bag:$bag:ro")
    ;;
  export) ;;
  *) echo 'Unknown action' >&2; exit 2 ;;
esac
if [[ "$action" == run ]]; then
  args+=(--name "$container" --shm-size 1g --device /dev/dxg
    -e DISPLAY -e GALLIUM_DRIVER=d3d12 -e MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA
    -e LD_LIBRARY_PATH=/opt/acados/lib:/usr/lib/wsl/lib
    -v /usr/lib/wsl:/usr/lib/wsl:ro -v /tmp/.X11-unix:/tmp/.X11-unix
    -v /mnt/wslg:/mnt/wslg:ro)
  exec docker "${args[@]}" "$image" bash "$env_script" python3 -u "$ROOT/scripts/web_mapping.py" "$@"
elif [[ "$action" == inspect ]]; then
  exec docker "${args[@]}" "$image" bash "$env_script" python3 "$ROOT/scripts/web_mapping.py" --inspect "$bag"
else
  exec docker "${args[@]}" "$image" bash "$env_script" python3 "$ROOT/scripts/export_web_map.py" -- "$@"
fi
