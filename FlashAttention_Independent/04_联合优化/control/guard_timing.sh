#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")/.."
source ../../fpga/env.sh
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
set -u
until grep -q '^COMPLETE reports only' results/guard6/ooc/console.log && [ "$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" -gt 6100 ];do sleep 8;done
date
python3 -B control/probe.py both guard6
cd physical
for opt in slow-extra fast-extra;do
  until [ "$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" -gt 8500 ];do sleep 9;done
  date
  r=0
  python3 -B gate_guard.py --src ../results/guard6/design --models ../results/guard6/probe --out gate_g6_$opt --short --runs $opt >gate_g6_$opt.log 2>&1 || r=$?
  echo "$opt process exit $r"
  tail -3 gate_g6_$opt.log
  test -e gate_g6_$opt/summary.json
done
