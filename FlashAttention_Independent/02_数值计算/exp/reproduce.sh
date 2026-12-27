#!/usr/bin/env bash
# Fresh results only. One Vivado process at a time. Paths are resolved before cd.
set -euo pipefail
if [[ $# -ne 2 || ! $2 =~ ^(quick|rtl|full)$ ]]; then
    echo "bash reproduce.sh EMPTY_DIRECTORY quick|rtl|full" >&2
    exit 2
fi
mkdir -p "$1"
out=$(realpath "$1")
if [[ -n $(find "$out" -mindepth 1 -maxdepth 1 -print -quit) ]]; then echo "Use an empty directory" >&2; exit 2; fi
mode=$2
cd "$(dirname "$0")"
source ../../../fpga/env.sh
exec > >(tee "$out/reproduce.log") 2>&1
echo "output=$out mode=$mode"
python3 -B ../../common/tools/verify.py
python3 -B prepare.py "$out"
python3 -B standalone.py "$out" | tee "$out/independent.log"
python3 -B accuracy.py "$out" | tee "$out/accuracy.log"
python3 -B ../sim/check.py "$out/design" "$out/curve10.public.u16be" "$out/smoke" --count 8 --protocol short --jobs 4
if [[ "$mode" == quick ]]; then
    python3 -B compare.py "$out" 2 --quick | tee "$out/compare.log"
else
    python3 -B unit.py "$out" | tee "$out/unit_runner.log"
    python3 -B negative.py "$out" | tee "$out/negative.log"
    python3 -B stall.py "$out" | tee "$out/stall.log"
    python3 -B ../sim/check.py "$out/design" "$out/curve10.public.u16be" "$out/rtl" --jobs 6 --protocol full \
        --stress "$out/stress.qkv.u16be" "$out/curve10.stress.u16be" | tee "$out/rtl.log"
    python3 -B compare.py "$out" 8 | tee "$out/compare.log"
    python3 -B tail.py "$out" | tee "$out/tails.log"
    python3 -B unequal.py "$out" | tee "$out/unequal.log"
fi
if [[ "$mode" == full ]]; then
    python3 -B xc7.py "$out" | tee "$out/xc7.log"
    bash ooc.sh "$out"
    python3 -B physical.py "$out"
    bash lut_synth.sh "$out"
    python3 -B physical.py "$out"
fi
echo "PASS $mode"
