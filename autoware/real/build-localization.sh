#!/bin/bash
# 在 Humble Autoware 容器中运行；源文件只读复制到专用工作区。
set -eo pipefail
source /opt/ros/humble/setup.bash
mkdir -p /workspace/src/ndt_localization
cp /project/third_party/localization/src/ndt_localization/* /workspace/src/ndt_localization/
sed -i 's/\r$//' /workspace/src/ndt_localization/*.cpp /workspace/src/ndt_localization/*.hpp
cd /workspace/src/ndt_localization
patch -p1 < /project/scripts/localization_tf.patch
cd /workspace
CMAKE_BUILD_PARALLEL_LEVEL=2 colcon build --packages-select ndt_localization \
  --cmake-args -DBUILD_TESTING=OFF -DCMAKE_BUILD_TYPE=Release
