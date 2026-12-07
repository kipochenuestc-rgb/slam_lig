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
mkdir -p runtime
rm -f runtime/status.json
compose=(docker compose)
if [[ "${2:-full}" == "minimal" ]]; then
  compose+=(-f compose.yaml -f minimal.compose.yaml)
elif [[ "${2:-full}" != "full" ]]; then
  echo "Unknown simulation mode" >&2
  exit 1
fi
"${compose[@]}" up -d --force-recreate planning-simulator
if [[ "${2:-full}" == "minimal" ]]; then
  if ! python3 - <<'PY'
import json
from pathlib import Path
import time
deadline = time.monotonic() + 45
while time.monotonic() < deadline:
    try:
        state = json.loads(Path('runtime/status.json').read_text())
        if time.time() - state['updated'] < 4 and state.get('map_ready') and len(state['nodes']) >= 9:
            break
    except (OSError, ValueError, KeyError):
        pass
    time.sleep(0.5)
else:
    raise SystemExit('Minimal simulation nodes did not become ready')
PY
  then
    "${compose[@]}" logs --no-color --tail 60 planning-simulator >&2
    exit 1
  fi
else
  "${compose[@]}" exec -T -u aw planning-simulator bash -c 'source /opt/autoware/setup.bash && timeout 120 ros2 topic echo /map/vector_map autoware_map_msgs/msg/LaneletMapBin --qos-durability transient_local --once --field header.frame_id'
fi
echo "Map loaded. Simulation ready in RViz."
