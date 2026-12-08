#!/usr/bin/env bash
set -eo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
profile=${1:-mapping}
running() { [[ "$(docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null || true)" == true ]]; }
if [[ "$profile" == auto ]]; then
  profile=mapping
fi
case "$profile" in
  mapping) container=adtoolbox-mapping; project="$root" ;;
  localization) container=adtoolbox-localization; project=/project ;;
  *) echo 'Usage: enter-docker.sh [auto|mapping|localization] [--check]' >&2; exit 2 ;;
esac
if [[ "$profile" == mapping ]] && ! running "$container" && running adtoolbox-localization; then
  container=adtoolbox-localization
  project=/project
  echo '建图任务未运行，复用现有容器打开本地 ROS 工具终端（Domain 50）。'
fi
running "$container" || { echo "容器 $container 未运行，请先在界面启动对应任务。" >&2; exit 1; }
echo "进入 $container，环境：$profile；exit 返回主机。"
args=(exec -e "ADTOOLBOX_PROFILE=$profile" -e "ADTOOLBOX_PROJECT_DIR=$project")
if [[ "${2:-}" == --check ]]; then
  exec docker "${args[@]}" "$container" bash "$project/docker/entrypoint.sh" \
    bash -c 'printf "ROS_DISTRO=%s ROS_DOMAIN_ID=%s\n" "$ROS_DISTRO" "$ROS_DOMAIN_ID"; command -v ros2'
fi
exec docker "${args[@]}" -it "$container" bash "$project/docker/entrypoint.sh" bash --noprofile --norc -i
