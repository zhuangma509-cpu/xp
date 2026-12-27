#!/usr/bin/env bash
# 新建空目录，所有流水线只向该目录写入。check 仅复核归档，不要求 Vivado。
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source "$here/../../fpga/env.sh"
set -u
mode=${1:-check}
if (( $# > 2 )) || [[ ! "$mode" =~ ^(check|quick|rtl|full)$ ]]; then
    echo "usage: bash replay.sh [check|quick|rtl|full] [EMPTY_DIRECTORY]" >&2
    exit 2
fi
work=${2:-$(mktemp -d "${TMPDIR:-/tmp}/fa02.XXXXXXXX")}
mkdir -p "$work"
work=$(realpath "$work")
if [[ -n $(find "$work" -mindepth 1 -maxdepth 1 -print -quit) ]]; then
    echo "请指定新的空目录 $work" >&2
    exit 2
fi
echo "results $work"
cd "$here"
mkdir "$work/tmp"
export TMPDIR="$work/tmp" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
exec > >(tee "$work/replay.log") 2>&1
trap 'echo "FAILED ($mode) line $LINENO. See $work" >&2' ERR
echo "mode=$mode"
python3 -B -c 'import numpy, sys; print(sys.executable, sys.version.split()[0], "NumPy", numpy.__version__); assert __debug__'
python3 -B ../common/tools/verify.py
(cd .. && sha256sum --quiet -c 00_总控/验收证据/教师原件.sha256)
if [[ $mode == check ]]; then
    num="$here/numeric/results"
    exp="$here/exp/results"
    fixed="$here/fixed/results"
    (cd ../.. && sha256sum --quiet -c "$num/sources.sha256")
    (cd numeric && sha256sum --quiet -c AUDIT.sha256)
    sha256sum --quiet -c audit/inputs.sha256
    (cd fixed && sha256sum --quiet -c SHA256SUMS)
    (cd exp && sha256sum --quiet -c SHA256SUMS && python3 -B integrity.py)
else
    num="$work/numeric"
    exp="$work/exp"
    fixed="$work/fixed"
    python3 -B numeric/run.py --out "$num" | tee "$work/numeric.log"
    bash exp/reproduce.sh "$exp" "$mode"
    lane="$exp/design/rtl/opt_exp_lane.v"
    if [[ $mode == quick ]]; then
        python3 -B exp/unit.py "$exp"
        python3 -B exp/negative.py "$exp"
        python3 -B exp/stall.py "$exp"
        bash fixed/replay.sh "$fixed" "$num" "$lane" smoke
        python3 -B sim/check.py "$fixed/curve10_u10/design" "$num/curve10_u10.public.u16be" \
          "$fixed/curve10_u10/rtl" --jobs 2 --protocol short --count 8 \
          --stress "$num/stress.qkv.u16be" "$num/curve10_u10.stress.u16be"
    else
        choice=rtl
        if [[ $mode == full ]]; then choice=all; fi
        bash fixed/replay.sh "$fixed" "$num" "$lane" "$choice"
    fi
fi
(cd "$num" && sha256sum --quiet -c SHA256SUMS)
if [[ $mode != quick ]]; then python3 -B fixed/audit.py "$fixed" "$num"; fi
python3 -B review.py "$mode" "$num" "$exp" "$fixed" "$work"
if [[ $mode == check ]]; then
    for table in metrics rtl physical unequal; do cmp "$work/$table.csv" "audit/$table.csv"; done
fi
echo "PASS $mode — $work"
