#!/usr/bin/env bash
# Each child runs against the project tree read-only. All output goes to new /tmp dirs.
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../.."
source fpga/env.sh
set -u
cd "$here"
mode=${1:-quick}
case "$mode" in
    quick|full|audit|gate) ;;
    *) echo "usage: bash run.sh [quick|audit|full|gate]" >&2; exit 2 ;;
esac
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 TMPDIR=/tmp
dir=$(mktemp -d /tmp/fa03-accept.XXXXXXXX)
echo "FA03 $mode logs $dir"
python3 -B - <<'PY'
import sys, numpy
if not __debug__:
    raise SystemExit("Python assertions disabled")
print("Python", sys.version.split()[0], "NumPy", numpy.__version__)
PY
python3 -B ../common/tools/verify.py

run_test() {
    local name=$1
    shift
    echo "+ $*"
    "$@" > "$dir/$name.log" 2>&1 || {
        tail -n 24 "$dir/$name.log" >&2
        echo "FAIL $dir/$name.log" >&2
        exit 1
    }
    tail -n 3 "$dir/$name.log"
}

if [[ "$mode" == quick || "$mode" == full ]]; then
    run_test rtl bash verify/run.sh "$mode"
    run_test edges bash design/check_edges.sh
    run_test array bash design/check_array.sh
fi
if [[ "$mode" == full ]]; then
    run_test sweep bash model/run.sh
fi
if [[ "$mode" == gate ]]; then
    run_test edges_gate bash design/check_edges.sh physical/evidence
    run_test array_gate bash design/check_array.sh physical/evidence
fi
if [[ "$mode" == audit || "$mode" == full ]]; then
    (cd .. && sha256sum --quiet -c 00_总控/验收证据/教师原件.sha256)
    sha256sum --quiet -c design/evidence/references.sha256
    run_test replay bash verify/run.sh audit
    run_test model python3 -B model/audit.py model/evidence
    run_test layout python3 -B system/account.py "$dir/layout.csv"
    cmp "$dir/layout.csv" system/layout.csv
    for phase in phases array; do
        arg=()
        if [[ "$phase" == array ]]; then arg=(--array); fi
        python3 -B physical/check.py "${arg[@]}" > "$dir/$phase.csv" 2> "$dir/$phase.err" || {
            tail -n 20 "$dir/$phase.err" >&2
            exit 1
        }
        cmp "$dir/$phase.csv" "physical/evidence/$phase.csv"
        tail -n 1 "$dir/$phase.err"
    done
    python3 -B system/inspect_evidence.py > "$dir/inspect.log"
    cmp "$dir/inspect.log" system/inspect.log
    echo "PASS teacher, baseline and five implementation archives"
    python3 -B crosscheck.py | tee "$dir/crosscheck.log"
fi
echo "PASS FA03 $mode"
