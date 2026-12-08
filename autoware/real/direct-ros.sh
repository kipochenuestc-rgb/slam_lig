#!/usr/bin/env bash
# 主机 ROS 2 Humble 工具：与域控 Domain 0 直接 DDS 通信，不启动数据桥。
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
exec docker run --rm --network host \
  -e ROS_DOMAIN_ID=0 -e ROS_LOCALHOST_ONLY=0 \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
  -e CYCLONEDDS_URI=file:///real/direct_cyclone.xml \
  -v "$root/autoware/real:/real:ro" \
  ghcr.io/autowarefoundation/autoware:universe-devel-humble-2.1.1 "$@"
