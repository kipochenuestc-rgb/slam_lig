#!/usr/bin/env bash
# 独立 GUI 工具容器，不启动或停止算法节点。
set -eo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
profile=${1:-localization}
case "$profile" in mapping|localization) ;; *) echo 'Expected mapping or localization' >&2; exit 2;; esac
exec docker run --rm --pull never --name adtoolbox-rqt-graph --network host \
  -e DISPLAY="${DISPLAY:-:0}" -e QT_QPA_PLATFORM=xcb -e QT_X11_NO_MITSHM=1 \
  -e "ADTOOLBOX_PROFILE=$profile" -e ADTOOLBOX_PROJECT_DIR=/project \
  -v /tmp/.X11-unix:/tmp/.X11-unix:ro -v "$root:/project" \
  -v adtoolbox-localization-humble:/workspace:ro \
  --entrypoint bash adtoolbox/ros-tools-humble:local \
  /project/docker/entrypoint.sh python3 /project/docker/rqt_graph_full.py
