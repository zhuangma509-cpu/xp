#!/usr/bin/env bash
# Default output is unique. A user-supplied root must not exist.
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
project=$(cd "$here/../.." && pwd)
mode=${1:-quick}
usage() { printf '%s\n' 'bash FlashAttention_Independent/01_体系结构/run.sh [quick|full|physical] [新输出目录]'; }
case "$mode" in
  -h|--help) usage; exit 0 ;;
  quick|full|physical) ;;
  *) usage >&2; exit 2 ;;
esac
if [[ $# -gt 2 ]]; then usage >&2; exit 2; fi
if [[ $# == 2 ]]; then
    mkdir -- "$2"
    out=$(cd "$2" && pwd)
else
    out=$(mktemp -d "${TMPDIR:-/tmp}/fa01-${mode}.XXXXXXXX")
    out=$(cd "$out" && pwd)
fi
echo "复现输出 $out"
cd "$project"
source fpga/env.sh
set -u
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR="$out/.mpl"
exec > >(tee "$out/run.log") 2>&1
echo "mode=$mode out=$out"
if [[ $mode == physical ]]; then
    bash "$here/physical/implement.sh" "$out/rtl2_ooc"
    exit 0
fi
check=()
sm=()
if [[ $mode == full ]]; then
    check+=(--full)
else
    sm+=(--quick)
fi
python3 -B "$here/trace/run.py" "$out/trace" "${check[@]}"
python3 -B "$here/scaling/run.py" --out "$out/scaling" --rtl "$out/trace/evidence/beats.csv"
python3 -B "$here/softmax/run.py" --out "$out/softmax" "${sm[@]}"
echo "PASS $mode $out"
