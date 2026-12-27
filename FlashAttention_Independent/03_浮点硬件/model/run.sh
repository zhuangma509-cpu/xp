#!/usr/bin/env bash
# Run from any location. Only writes fresh files under /tmp.
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../../.."
source fpga/env.sh
set -u
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
out=$(mktemp -d /tmp/fa03-model.XXXXXXXX)
echo "results $out"
cd FlashAttention_Independent
python3 -B common/tools/verify.py | tee "$out/verify.log"
TMPDIR="$out" bash common/tools/replay.sh sample 2>&1 | tee "$out/replay.log"
python3 -B "$here/../system/account.py" "$out/layout.csv" --bus "$out"/fa-replay.*/sample/teacher_0/sim.log | tee "$out/account.log"
cmp "$out/layout.csv" "$here/../system/layout.csv"
python3 -B "$here/public_qk.py" "$out" | tee "$out/qk.log"
python3 -B "$here/sweep.py" "$out" 2>&1 | tee "$out/sweep.log"
python3 -B "$here/handoff.py" "$out" | tee "$out/handoff.log"
python3 -B "$here/audit.py" "$out" --against "$here/evidence" | tee "$out/audit.log"
