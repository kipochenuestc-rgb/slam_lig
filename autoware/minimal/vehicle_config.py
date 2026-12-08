"""Load the same JSON vehicle profile displayed by Web Viewer."""
import json
import math
from pathlib import Path


def load_vehicle_config():
    folder = Path(__file__).resolve().parent
    default = json.loads((folder / 'vehicle.sample.json').read_text(encoding='utf-8'))
    selected = folder / 'vehicle.selected.json'
    config = json.loads(selected.read_text(encoding='utf-8')) if selected.exists() else default
    if config.get('schema_version') != 1:
        raise ValueError('Unsupported vehicle configuration version')
    if config.get('units') != default['units']:
        raise ValueError('Vehicle parameter units must match the sample profile')
    for section in ('vehicle', 'simulator'):
        for key, value in default[section].items():
            candidate = config[section][key]
            if isinstance(value, bool):
                valid = isinstance(candidate, bool)
            elif isinstance(value, str):
                valid = candidate == value
            else:
                valid = type(candidate) in (int, float) and math.isfinite(candidate) and candidate >= 0
            if not valid:
                raise ValueError(f'Invalid vehicle parameter: {key}')
    vehicle = config['vehicle']
    if min(vehicle['wheel_base'], vehicle['wheel_tread'], vehicle['wheel_radius'], vehicle['max_steer_angle']) <= 0:
        raise ValueError('Vehicle dimensions and steering angle must be positive')
    return config
