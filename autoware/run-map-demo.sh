#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
exec 9>"/tmp/autoware-planning-demo-$UID.lock"
flock -n 9 || { echo "Another simulation launch is already in progress." >&2; exit 1; }
# Map paths come from the local map catalog or the standalone launcher's default.
export SIM_MAP_DIR="${1:-../maps/map_20261128_164837}"
for file in pointcloud_map.pcd map_projector_info.yaml; do
  [[ -f "$SIM_MAP_DIR/$file" ]] || { echo "Missing $file in $SIM_MAP_DIR" >&2; exit 1; }
done
python3 ./prepare-map.py "$SIM_MAP_DIR"
docker compose up -d --force-recreate planning-simulator
docker compose exec -T -u aw planning-simulator bash -c 'source /opt/autoware/setup.bash && timeout 120 ros2 topic echo /map/vector_map autoware_map_msgs/msg/LaneletMapBin --qos-durability transient_local --once --field header.frame_id'
echo "Map loaded. Simulation ready in RViz."
