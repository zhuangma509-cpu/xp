#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"/../..
set +u
source ../fpga/env.sh
set -u
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
D="$PWD/04_联合优化/control/reread"
export TMPDIR="$PWD/04_联合优化/control/tmp"
mkdir -p "$D" "$TMPDIR"
(cd .. && sha256sum --quiet -c FlashAttention_Independent/01_体系结构/{scaling/evidence/inputs.sha256,physical/audit/sources.sha256})
python3 -B common/tools/verify.py --history >"$D/manifest.log"
python3 -B 00_总控/交接复核.py >"$D/handoff.log"
python3 -B 00_总控/理论研究/scripts/cross_check.py >"$D/cross.log"
cmp "$D/cross.log" 00_总控/理论研究/data/cross_check.log
python3 -B 01_体系结构/checks/review.py > "$D/arch.log"
bash 02_数值计算/replay.sh check "$D/numeric" > "$D/num.log"
bash 03_浮点硬件/run.sh audit > "$D/fp.log"
echo HistoryCheckPASS
