"""Cancel pending demo launchers and remove this project's simulation containers."""
import os
from pathlib import Path
import signal
import subprocess
import time


processes = {}
launchers = []
for entry in Path('/proc').iterdir():
    if not entry.name.isdigit():
        continue
    try:
        args = (entry / 'cmdline').read_bytes().split(b'\0')
        status = (entry / 'stat').read_text().rsplit(')', 1)[1].split()
        pid = int(entry.name)
        processes[pid] = int(status[1])
        if len(args) > 1 and Path(os.fsdecode(args[0])).name == 'bash' and args[1] == b'./run-map-demo.sh':
            launchers.append(pid)
    except (OSError, ValueError):
        continue

# Cancel the launcher first, then its children, before removing containers.
pending = list(launchers)
targets = set(launchers)
while pending:
    parent = pending.pop()
    for pid, ppid in processes.items():
        if ppid == parent and pid not in targets:
            targets.add(pid)
            pending.append(pid)
for pid in targets:
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
if targets:
    time.sleep(0.5)
    for pid in targets:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

subprocess.run(['docker', 'compose', 'down', '--timeout', '3'],
               cwd=Path(__file__).resolve().parent, check=True, timeout=45)
(Path(__file__).resolve().parent / 'runtime/status.json').unlink(missing_ok=True)
print('Simulation closed. Containers and RViz stopped.')
