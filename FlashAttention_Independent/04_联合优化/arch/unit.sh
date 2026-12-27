#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source ../../../fpga/env.sh
dst=${1:?new output directory}
mkdir -p "$dst"
function check_division() {
    local name=$1 depth=$2 file=$3
    shift 3
    iverilog -g2012 -s unit -Punit.DEPTH="$depth" "$@" -o "$dst/$name.vvp" unit.sv "$file"
    vvp -N "$dst/$name.vvp" | tee "$dst/$name.log"
    grep -q "^PASS depth=$depth " "$dst/$name.log"
    rm "$dst/$name.vvp"
}
check_division recip 4 reciprocal.sv -DRECIP -DALL_D &
pid=$!
for d in 4 6 8 12; do
    args=()
    if ((d<=8)); then args=(--late-clamp); fi
    python3 -B build.py --out "$dst/d$d" --stages "$d" "${args[@]}"
    check_division "d$d" "$d" "$dst/d$d/rtl/div.sv"
done
check_division d16 16 ../../common/baseline/fa350/rtl/div.sv
# A wrong parity branch must be caught even when all ordinary rows match.
sed 's/(twice==triple4) \&\& !q4\[0\]/(twice==triple4) \&\& q4[0]/' reciprocal.sv > "$dst/wrong.sv"
iverilog -g2012 -s unit -DRECIP -o "$dst/fault.vvp" unit.sv "$dst/wrong.sv"
if vvp -N "$dst/fault.vvp" > "$dst/fault.log"; then echo "fault unexpectedly passed"; exit 1; fi
grep -q 'D=66264 U=2171255922' "$dst/fault.log"
rm "$dst/fault.vvp"
wait "$pid"
