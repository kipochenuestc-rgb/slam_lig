#!/usr/bin/env bash
# Called by install.ps1 inside the selected WSL distribution.
set -eo pipefail
cd "$(dirname "$0")/.."
source /etc/os-release
if [[ $ID != ubuntu || $VERSION_ID != 24.04 || $(uname -m) != x86_64 ]]; then
    echo 'Expected Ubuntu 24.04 x86_64.' >&2
    exit 2
fi
packages=(build-essential cmake patch python3-colcon-common-extensions python3-rosdep
          python3-scipy python3-yaml libgtsam-dev libpcl-dev libopencv-dev
          ros-jazzy-robot-localization ros-jazzy-rosbag2-storage-mcap
          ros-jazzy-rviz2 ros-jazzy-pcl-conversions)
missing_packages() {
    local pkg
    for pkg in "${packages[@]}"; do
        [[ $(dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null) == "install ok installed" ]] || echo "$pkg"
    done
}
check() {
    local missing rc=0 exe
    missing=$(missing_packages)
    if [[ -n $missing ]]; then echo "Missing apt packages: ${missing//$'\n'/ }"; rc=1; fi
    if [[ -f /opt/ros/jazzy/setup.bash ]]; then
        source /opt/ros/jazzy/setup.bash
        python3 -B -c 'import rosbag2_py, rclpy, scipy, yaml, numpy' || rc=1
    else echo 'Missing ROS 2 Jazzy'; rc=1; fi
    if [[ -f $HOME/slam_lig_ws/install/setup.bash ]]; then source "$HOME/slam_lig_ws/install/setup.bash"; fi
    for exe in "$HOME"/slam_lig_ws/install/lio_sam/lib/lio_sam/lio_sam_{imageProjection,featureExtraction,imuPreintegration,mapOptimization} \
               "$HOME"/adtoolbox_ndt_ws/install/ndt_localization/lib/ndt_localization/{localization_frontend,ndt_localizer}; do
        if [[ ! -x $exe ]]; then echo "Missing node: $exe"; rc=1
        elif ldd "$exe" 2>&1 | grep 'not found'; then rc=1; fi
    done
    return "$rc"
}
if [[ ${1:-} == check ]]; then check; exit; fi
[[ ${1:-} == install ]] || exit 2
sudo -v
if ! apt-cache show ros-jazzy-ros-base >/dev/null 2>&1; then
    sudo apt-get update
    sudo apt-get install -y ca-certificates curl software-properties-common
    sudo add-apt-repository -y universe
    tmp=$(mktemp -d)
    trap 'rm -f "$tmp/ros2-apt-source.deb"; rmdir "$tmp"' EXIT
    tag=$(curl -fsSL https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | python3 -c 'import json,sys;print(json.load(sys.stdin)["tag_name"])')
    [[ $tag =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
    curl -fLsS "https://github.com/ros-infrastructure/ros-apt-source/releases/download/$tag/ros2-apt-source_${tag}.noble_all.deb" -o "$tmp/ros2-apt-source.deb"
    sudo dpkg -i "$tmp/ros2-apt-source.deb"
fi
sudo apt-get update
sudo apt-get install -y ros-jazzy-ros-base "${packages[@]}"
source /opt/ros/jazzy/setup.bash
[[ -f /etc/ros/rosdep/sources.list.d/20-default.list ]] || sudo rosdep init
rosdep update --rosdistro jazzy
rosdep install --from-paths src/LIO-SAM third_party/localization/src --ignore-src --rosdistro jazzy -y --skip-keys gtsam
bash scripts/build.sh
bash scripts/build_localization.sh
check
