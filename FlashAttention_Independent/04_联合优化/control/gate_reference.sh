#!/bin/bash
# Reference conditions kept separate from the three-switch stress run.
set -eo pipefail
cd "$(dirname "$0")/.."
source ../../fpga/env.sh
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
set -u
until grep -q '^DONE both ' control/gate6.log;do sleep 10;done
cd physical
for opt in func slow-paired fast-paired;do
  until [ "$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" -gt 10300 ];do sleep 10;done
  date
  r=0
  python3 -B gate_guard.py --src ../results/guard6/design --models ../results/guard6/probe --out gate_g6_$opt --short --runs $opt >gate_g6_$opt.log 2>&1 || r=$?
  echo "$opt process exit $r"
  tail -2 gate_g6_$opt.log
  test -e gate_g6_$opt/summary.json
done
