"""Prepare Autoware filenames and coordinates inside the selected map directory."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import yaml


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        output.write(data)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def prepare(directory):
    directory = directory.resolve()
    root = (Path(__file__).resolve().parent.parent / "maps").resolve()
    if directory.parent != root:
        raise ValueError("Select a map directly inside the project maps directory")
    source = directory / "new_lanelet2_maps.osm"
    target = directory / "lanelet2_map.osm"
    if not source.is_file():
        source = target
    tree = ET.parse(source)
    nodes = tree.findall("node")
    missing = [node for node in nodes if not node.get("lat") or not node.get("lon")]
    if missing:
        projector = yaml.safe_load((directory / "map_projector_info.yaml").read_text())
        if projector.get("projector_type") != "LocalCartesian":
            raise ValueError("Empty coordinates require a LocalCartesian projection")
        origin = projector["map_origin"]
        rows = []
        for node in missing:
            tags = {tag.get("k"): tag.get("v") for tag in node.findall("tag")}
            rows.append(" ".join(tags[key] for key in ("local_x", "local_y", "ele")))
        command = ["cct", "-I", "-d", "12", "+proj=pipeline", "+step", "+proj=cart",
                   "+ellps=WGS84", "+step", "+proj=topocentric", "+ellps=WGS84",
                   f"+lat_0={origin['latitude']}", f"+lon_0={origin['longitude']}",
                   f"+h_0={origin.get('altitude', 0)}"]
        result = subprocess.run(command, input="\n".join(rows) + "\n", text=True,
                                capture_output=True, check=True)
        for node, line in zip(missing, result.stdout.splitlines(), strict=True):
            longitude, latitude, *_ = map(float, line.split())
            node.set("lat", str(latitude))
            node.set("lon", str(longitude))
    # JOSM requires the OSM format version and versions for existing primitives.
    changed = False
    if not tree.getroot().get("version"):
        tree.getroot().set("version", "0.6")
        changed = True
    for primitive in tree.getroot():
        if primitive.tag in ("node", "way", "relation") and not primitive.get("version"):
            primitive.set("version", "1")
            changed = True
    if missing or source != target or changed:
        save(target, ET.tostring(tree.getroot(), encoding="utf-8", xml_declaration=True))
    metadata_path = directory / "pointcloud_map_metadata.yaml"
    if metadata_path.is_file():
        metadata = yaml.safe_load(metadata_path.read_text())
        # The Autoware metadata reader expects integer grid coordinates.
        for key, value in metadata.items():
            values = [value] if key in ("x_resolution", "y_resolution") else value
            if not isinstance(values, list):
                raise ValueError(f"Invalid pointcloud metadata: {key}")
            if any(float(number) != int(number) for number in values):
                raise ValueError(f"Non-integer pointcloud metadata: {key}")
            metadata[key] = int(value) if key in ("x_resolution", "y_resolution") else list(map(int, values))
        save(metadata_path, yaml.safe_dump(metadata).encode())
    print(f"Map source: {directory}")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
