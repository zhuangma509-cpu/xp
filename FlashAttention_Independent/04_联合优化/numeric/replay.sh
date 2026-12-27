#!/usr/bin/env bash
# Rebuild complete two-lane sync350 experiments in a new directory.
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(realpath -m "${1:?usage: bash replay.sh NEW_DIR [legacy|fine|all]}")
cd "$here"
source ../../../fpga/env.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
set -u
[[ ${JOBS:-5} =~ ^[1-6]$ ]]
mkdir -p "$root"
test -z "$(ls -A "$root")"
old=../../02_数值计算
gold=$old/numeric/results
function simulate_numeric_core() {
    local tag=$1 exp=$2 drop=$3 vectors=$4
    local dest="$root/$tag"
    mkdir -p "$dest/tmp"
    python3 -B build.py --out "$dest/design" --lanes 2 --exp "$exp" --drop "$drop" | tee "$dest/build.log"
    TMPDIR="$dest/tmp" python3 -B "$old/sim/check.py" "$dest/design" "$vectors/$tag.public.u16be" "$dest/check" \
        --jobs "${JOBS:-5}" --protocol full --stress "$gold/stress.qkv.u16be" "$vectors/$tag.stress.u16be" \
        2>&1 | tee "$dest/check.log"
    # course.sh stores a second copy of the teacher log and executable.
    # check.py already kept inputs and teacher readback as standalone files.
    rm -r "$dest/tmp"
}
mode=${2:-all}
case "$mode" in
    all)
        bash "$here/replay.sh" "$root/legacy" legacy
        bash "$here/replay.sh" "$root/full" fine
        python3 -B unit.py "$root/unit" "$root/full"
        python3 -B bound.py > "$root/bound.json"
        python3 -B tails.py "$root/tails" | tee "$root/tails.log"
        python3 -B witness.py "$root/witness"
        python3 -B internal.py "$root/internal" --results "$root" --jobs "${JOBS:-5}" \
            --names eco wide curve10 u10 curve10_u10 fine fine_u10 base2 eco4 eco6 exact321 | tee "$root/internal.log"
        python3 -B internal.py "$root/witness/rtl" --results "$root" --jobs "${JOBS:-5}" --witness \
            --names eco wide curve10_u10 base2 eco4 eco6 exact321 | tee "$root/witness/rtl.log"
        python3 -B equal.py "$root/equal"
        python3 -B equal_compare.py "$root/equal"
        python3 -B guard.py "$root/equal"
        python3 -B guard_rtl.py "$root"
        python3 -B sensitivity.py "$root/sensitivity"
        python3 -B study.py "$root" "$root/study" | tee "$root/study.log"
        python3 -B verify.py "$root"
        exit 0;;
    legacy)
        simulate_numeric_core curve10 curve10 0 "$gold"
        simulate_numeric_core u10 base2 10 "$gold"
        simulate_numeric_core curve10_u10 curve10 10 "$gold";;
    fine) ;;
    *) exit 2;;
esac
if [[ $mode == fine ]]; then
   vec="$root/vectors"
   python3 -B vectors.py "$vec" | tee "$root/vectors.log"
   simulate_numeric_core wide wide 11 "$vec"
   simulate_numeric_core fine fine 0 "$vec"
   simulate_numeric_core fine_u10 fine 10 "$vec"
fi
