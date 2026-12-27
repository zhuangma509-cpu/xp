#!/usr/bin/env bash
# Rebuild in a fresh subdirectory of this project. The previous results, teacher
# and references remain read-only. No Vivado processes are launched.
set -euo pipefail
base=$(cd "$(dirname "$0")" && pwd)
mode=${1:-smoke}
case "$mode" in smoke|full) ;; *) echo 'use smoke or full' >&2; exit 2;; esac
source "$base/../../../../fpga/env.sh"
stage=$(mktemp -d "$base/replay-XXXXXXXX")
dest="$stage/recheck/split"
mkdir -p "$dest/fast"
echo "$dest"
for old in control results numeric; do ln -s "$base/../../$old" "$stage/$old"; done
cp "$base"/*.py "$base"/{window.svh,timing.sv} "$dest/"
cp -r "$base/fast/design" "$dest/fast/"
cd "$dest"
python3 -B model.py >model.log
python3 -B guard.py
python3 -B exact.py
for n in fast guard exact; do
    python3 -B run.py "$n" smoke -j 2 | tee "$n/smoke.log"
    cmp "$n/config.json" "$base/$n/config.json"
    (cd "$n/design" && verilator --lint-only --top-module flash_attention_top -Wno-fatal -f synth.f >../lint.log 2>&1)
done
if [[ "$mode" == full ]]; then
    python3 -B oracle.py
    python3 -B oracle.py exact
    for n in fast guard exact; do
        python3 -B run.py "$n" full -j 4 | tee "$n/full.log"
        python3 -B run.py "$n" teacher -j 4 | tee "$n/teacher.log"
        python3 -B reset.py "$n" -j 3 | tee "$n/sweep.log"
    done
    python3 -B run.py fast stress -j 3 | tee fast/stress.log
    python3 -B reset.py fast --quick -j 3 | tee fast/directed.log
    python3 -B challenge.py mutants | tee mutants.log
    python3 -B challenge.py fast guard exact | tee bare.log
    python3 -B timing.py | tee timing.log
    python3 -B verify.py | tee verify.log
    for table in comparison coverage accuracy timing; do
        cmp "$table.csv" "$base/$table.csv"
    done
fi
echo "PASS $mode $dest"
