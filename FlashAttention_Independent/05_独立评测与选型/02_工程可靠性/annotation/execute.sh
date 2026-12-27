#!/usr/bin/env bash
set -euo pipefail
source ../../../../fpga/env.sh
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 LC_ALL=C.UTF-8 LANG=C.UTF-8
unset PYTHONPATH
exec 9>.serial
flock -n 9 || { echo 'An experiment is running'; exit 8; }
export BATCH="$PWD/$1"
shift
mkdir "$BATCH/tmp" "$BATCH/home"
export TMPDIR="$BATCH/tmp" FA_VIVADO_WORK="$BATCH" HOME="$BATCH/home"
printf 'command = '; printf '%q ' "$@"; echo
date -Is
grep -E 'MemAvailable:|SwapFree:' /proc/meminfo
grep -F pswpout /proc/vmstat
df -h .
cgroup="/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)"
for q in memory.max memory.swap.max cpu.max; do echo "$q $(cat "$cgroup/$q")"; done
trap 'echo "peak $(cat "$cgroup/memory.peak")"; echo "swap_peak $(cat "$cgroup/memory.swap.peak")"; grep -F pswpout /proc/vmstat; date -Is' EXIT
sha256sum -c ../native/libraries.sha256
sha256sum "$1" ./go.sh ./execute.sh > "$BATCH/scripts.sha256"
if [[ "$1" == *.py ]]; then python -Bu "$@"; else bash "$@"; fi
