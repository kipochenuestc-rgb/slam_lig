"""Atomic ROS snapshots on a Windows-mounted filesystem."""
from pathlib import Path
import time


def write_snapshot(path, text):
    """Keep the previous snapshot if a Windows reader temporarily blocks rename."""
    path = Path(path)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(text, encoding='utf-8')
    for attempt in range(5):
        try:
            temporary.replace(path)
            return True
        except PermissionError:
            if attempt == 4:
                return False
            time.sleep(.005 * (attempt + 1))
