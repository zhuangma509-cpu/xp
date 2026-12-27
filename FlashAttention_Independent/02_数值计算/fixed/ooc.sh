#!/usr/bin/env bash
# A single OOC run from an existing design tree; no changes in the release.
set -euo pipefail
root=$(realpath "$1")
design="$root/design"
(cd "$design" && sha256sum -c candidate.sha256)
if pgrep -x vivado >/dev/null; then
    # Only used for independently scheduled work outside this topic. Keep
    # the default exclusive. Do not interfere with any pre-existing process.
    if [[ "${ALLOW_EXTERNAL_VIVADO:-0}" != 1 ]]; then echo 'Vivado already active' >&2; exit 1; fi
    topic=$(cd "$(dirname "$0")/.." && pwd)
    for pid in $(pgrep -x vivado); do
        other=$(readlink "/proc/$pid/cwd" || true)
        if [[ -z "$other" || "$other" == "$topic/"* ]]; then echo 'Wait for current topic job' >&2; exit 1; fi
    done
    [[ $(df --output=avail -k "$root" | tail -1) -gt 1048576 ]]
    [[ $(awk '/MemAvailable/ {print $2}' /proc/meminfo) -gt 12582912 ]]
fi
mkdir "$root/ooc"
cd "$root/ooc"
{
  date -Iseconds
  df -h . /tmp
  free -h
  ps -eo pid,comm,pcpu,rss --sort=-rss | head -n 15 || true
  vivado -version
  printf 'vivado -mode batch -source %q\n' "$design/vivado/ooc.tcl"
  (cd "$design" && sha256sum -c candidate.sha256)
} > preflight.log 2>&1
vivado -mode batch -source "$design/vivado/ooc.tcl" > console.log 2>&1
grep '^COMPLETE reports only' console.log
grep '^CHECK_COMPLETE' console.log
grep '^PRE_OR_CLR_PINS=0' console.log
sha256sum result.dcp route.dcp synth.dcp > checkpoints.sha256
date -Iseconds >> preflight.log
