#!/usr/bin/env bash
set -eo pipefail
out=$1
bag=$2
run=$3
start=$4
duration=$5
shift 5
root=$(cd "$(dirname "$0")/.." && pwd)
export SLAM_APP_ROOT="$root"
ws=${ADTOOLBOX_NDT_WS:-$HOME/adtoolbox_ndt_ws}
bin="$ws/install/ndt_localization/lib/ndt_localization"
[[ -x "$bin/localization_frontend" ]] || { echo "请先执行 bash scripts/build_localization.sh"; exit 1; }
source /opt/ros/jazzy/setup.bash
source "$ws/install/setup.bash"
export ROS_DOMAIN_ID=86 ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT OMP_NUM_THREADS=4
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp FASTRTPS_DEFAULT_PROFILES_FILE="$root/config/localization_dds.xml"
exec 9>"/tmp/adtoolbox-ndt-$UID.lock"
flock -n 9 || { echo '已有定位任务正在运行'; exit 1; }
topics=("$@")
imu=${topics[${#topics[@]}-2]}
gnss=${topics[${#topics[@]}-1]}
python3 "$root/scripts/localization_record.py" prepare "$out" "$bag" "${topics[@]}"
pids=()
launch() {
    local name=$1
    shift
    "$@" >"$out/$name.log" 2>&1 &
    pids+=("$!")
}
cleanup() {
    if [[ -n ${player:-} ]]; then kill "$player" 2>/dev/null || true; fi
    for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
    wait || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
ros=(--ros-args -r __ns:=/localization -p use_sim_time:=true)
launch tf "$(ros2 pkg prefix tf2_ros)/lib/tf2_ros/static_transform_publisher" --frame-id map --child-frame-id localization_odom --ros-args -r __ns:=/localization -r __node:=map_to_odom
launch frontend "$bin/localization_frontend" "${ros[@]}" --params-file "$out/frontend.yaml" -r "/imu/data:=$imu" -r "/gnss/fix_fixed:=$gnss"
launch ekf "$(ros2 pkg prefix robot_localization)/lib/robot_localization/ekf_node" "${ros[@]}" --params-file "$root/third_party/localization/config/ndt_ekf.yaml" -p disabled_at_startup:=true -r /localization/ndt:=/localization/ndt_fusion -r odometry/filtered:=/localization/ekf -r set_pose:=/localization/reset_pose -r toggle:=/localization/toggle_filter -r enable:=/localization/enable_filter
launch ndt "$bin/ndt_localizer" "${ros[@]}" --params-file "$root/third_party/localization/config/ndt_initial_search.yaml" --params-file "$out/ndt.yaml" -p "map_file:=$run/map/SurfMap.pcd"
launch recorder python3 "$root/scripts/localization_record.py" record "$out" "$bag" "$run"
check_nodes() {
    for pid in "${pids[@]}"; do kill -0 "$pid" 2>/dev/null || { echo "定位节点退出，请查看 $out 中的日志"; exit 1; }; done
}
for ((i=0;i<120;i++)); do
    check_nodes
    [[ -f "$out/stop" ]] && exit 0
    [[ -f "$out/ready" ]] && break
    sleep .5
done
[[ -f "$out/ready" ]] || { echo '定位节点启动超时'; exit 1; }
phase() { echo "$1" >"$out/phase.tmp"; mv "$out/phase.tmp" "$out/phase"; }
args=()
if [[ "$duration" == interactive ]]; then
    phase ready
    until [[ -f "$out/play" ]]; do
        [[ -f "$out/stop" ]] && exit 0
        check_nodes
        sleep .2
    done
    [[ ! -f "$out/offset" ]] || start=$(cat "$out/offset")
    rm "$out/play"
else
    args=(--playback-duration "$duration")
fi
phase playing
ros2 bag play -i "$bag" --remap __ns:=/localization /clock:=/clock --disable-keyboard-controls --delay 1 --start-offset "$start" "${args[@]}" --rate 0.5 --clock-topics-all --qos-profile-overrides-path "$out/qos.yaml" --topics "$@" >"$out/bag.log" 2>&1 &
player=$!
last_clock=
last_tick=$SECONDS
while kill -0 "$player" 2>/dev/null; do
    [[ -f "$out/stop" ]] && exit 0
    if [[ -f "$out/pause" ]]; then
        timeout 12 ros2 service call /localization/rosbag2_player/pause rosbag2_interfaces/srv/Pause '{}' >/dev/null
        rm "$out/pause"
        phase paused
    elif [[ -f "$out/play" ]]; then
        timeout 12 ros2 service call /localization/rosbag2_player/resume rosbag2_interfaces/srv/Resume '{}' >/dev/null
        rm "$out/play"
        phase playing
    fi
    if [[ $(cat "$out/phase") == paused ]]; then
        last_tick=$SECONDS
    else
        clock=$(cat "$out/clock" 2>/dev/null || true)
        if [[ "$clock" != "$last_clock" ]]; then
            last_tick=$SECONDS
            last_clock=$clock
        elif (( SECONDS - last_tick > 30 )); then
            echo "bag 播放器运行中，但定位记录器已超过 30 秒未收到 /clock" >&2
            exit 1
        fi
    fi
    for pid in "${pids[@]}"; do
        if ! kill -0 "$pid" 2>/dev/null; then kill "$player" || true; check_nodes; fi
    done
    sleep .5
done
wait "$player"
sleep 2
check_nodes
