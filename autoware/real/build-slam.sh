#!/bin/bash
# 在现有 Humble Autoware 容器内编译仓库中的 LIO-SAM。
set -eo pipefail
source /opt/ros/humble/setup.bash

# 仅使用容器已有依赖；缺少依赖时由 CMake 报错，不自动安装。
# 不复用主机 Jazzy 的 GTSAM CMake 导出文件。

mkdir -p /workspace/src/LIO-SAM
cp -a /project/src/LIO-SAM/. /workspace/src/LIO-SAM/
cd /workspace
CMAKE_BUILD_PARALLEL_LEVEL=2 colcon build --packages-select lio_sam \
  --executor sequential \
  --cmake-args -DBUILD_TESTING=OFF -DCMAKE_BUILD_TYPE=Release
