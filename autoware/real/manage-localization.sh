#!/bin/bash
# 仅管理本入口启动的定位进程组，不影响容器内的其他任务。
set -eo pipefail
pidfile=/tmp/adtoolbox-localization.pid
running() {
  [[ -f "$pidfile" ]] || return 1
  read -r pid < "$pidfile"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  grep -zq 'manage-localization.sh' "/proc/$pid/cmdline"
}
case "${1:-}" in
  status)
    if running; then echo running; else echo stopped; fi
    ;;
  stop)
    if running; then
      kill -TERM -- "-$pid"
      for _ in {1..50}; do
        kill -0 -- "-$pid" 2>/dev/null || break
        sleep .1
      done
      kill -KILL -- "-$pid" 2>/dev/null || true
    fi
    rm -f "$pidfile"
    ;;
  run)
    exec 9>/tmp/adtoolbox-localization.lock
    flock -n 9 || exit 1
    echo "$$" > "$pidfile"
    trap 'rm -f "$pidfile"' EXIT
    trap 'exit 130' INT TERM
    out=/project/runs/real-localization
    mkdir -p "$out"
    rm -f "$out/quality.json" "$out/pose.json" "$out/input_error.json"
    bash /project/autoware/real/run-localization.sh &
    wait "$!"
    ;;
  *) echo 'Expected run, stop or status' >&2; exit 2 ;;
esac
