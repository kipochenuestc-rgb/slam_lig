#!/usr/bin/env bash
set -eo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
source /opt/ros/jazzy/setup.bash
ws=${ADTOOLBOX_NDT_WS:-$HOME/adtoolbox_ndt_ws}
mkdir -p "$ws/src/ndt_localization"
cd "$ws"
cp "$root"/third_party/localization/src/ndt_localization/* src/ndt_localization/
sed -i 's/\r$//' src/ndt_localization/*.cpp src/ndt_localization/*.hpp
(cd src/ndt_localization && patch -p1 < "$root/scripts/localization_tf.patch")
CMAKE_BUILD_PARALLEL_LEVEL=2 colcon build --packages-select ndt_localization --cmake-args -DBUILD_TESTING=OFF -DCMAKE_BUILD_TYPE=Release
