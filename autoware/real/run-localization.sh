#!/bin/bash
set -eo pipefail
source /opt/ros/humble/setup.bash
source /workspace/install/setup.bash
export ROS_DOMAIN_ID=0 RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export CYCLONEDDS_URI=file:///project/autoware/real/direct_cyclone.xml
export OMP_NUM_THREADS=2
out=/project/runs/real-localization
mkdir -p "$out"
python3 /project/autoware/real/localization_live.py prepare >"$out/prepare.log" 2>&1
pids=()
launch() { local name=$1; shift; "$@" >"$out/$name.log" 2>&1 & pids+=("$!"); }
cleanup() { for pid in "${pids[@]}"; do kill -INT "$pid" 2>/dev/null || true; done; wait || true; }
trap cleanup EXIT
trap 'exit 130' INT TERM
launch support python3 /project/autoware/real/localization_live.py
launch frontend /workspace/install/ndt_localization/lib/ndt_localization/localization_frontend --ros-args -r __ns:=/localization --params-file "$out/frontend.yaml"
launch ndt /workspace/install/ndt_localization/lib/ndt_localization/ndt_localizer --ros-args -r __ns:=/localization --params-file "$out/ndt.yaml"
launch ekf /opt/ros/humble/lib/robot_localization/ekf_node --ros-args -r __ns:=/localization -r __node:=ekf_filter_node -r odometry/filtered:=/localization/ekf --params-file "$out/ekf.yaml"
while true; do for pid in "${pids[@]}"; do kill -0 "$pid" || exit 1; done; sleep 1; done
