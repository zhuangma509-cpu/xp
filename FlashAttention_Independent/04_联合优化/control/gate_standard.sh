#!/bin/bash
# Historical two-switch run. Record independently from extra and paired.
set -eo pipefail
cd "$(dirname "$0")/.."
source ../../fpga/env.sh
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
set -u
cd physical
for opt in slow fast;do
  while true;do
    mem=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
    sections=$(ps -C vivado -o rss= |awk '$1>120000 {n++}END{print n+0}')
    count=$(ps -C xelab -o rss= |awk '$1>120000 {n++}END{print n+0}')
    if (( mem>10240 && sections<=5 && count<=1 )); then break; fi
    if (( mem>12600 && sections<=3 && count<=2 )); then break; fi
    sleep 11
  done
  date
  r=0
  python3 -B gate_guard.py --src ../results/guard6/design --models ../results/guard6/probe --out gate_g6_$opt --short --runs $opt >gate_g6_$opt.log 2>&1 || r=$?
  echo "$opt process exit $r"
  tail -2 gate_g6_$opt.log
  test -e gate_g6_$opt/summary.json
done
