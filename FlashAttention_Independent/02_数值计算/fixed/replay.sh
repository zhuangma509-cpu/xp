#!/usr/bin/env bash
# source fpga/env.sh in the calling shell first. Outputs must be separate from source trees.
set -euo pipefail
if (( $#<3 || $#>4 )); then
    echo "usage: bash replay.sh OUT NUMERIC_RESULTS CURVE_LANE [rtl|physical|all|smoke]" >&2
    exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
root=$(realpath -m "$1")
oracle=$(realpath "$2")
curve=$(realpath "$3")
mode=${4:-rtl}
case "$mode" in rtl|physical|all|smoke) ;; *) echo 'bad mode' >&2; exit 2;; esac
if [[ ! -f "$oracle/stress.qkv.u16be" || ! -f "$curve" ]]; then
    echo "missing numeric results or curve10 RTL" >&2
    exit 2
fi
if [[ "$mode" != physical ]]; then
    mkdir -p "$root"
    if [[ -n $(find "$root" -mindepth 1 -maxdepth 1 -print -quit) ]]; then echo 'use an empty directory' >&2; exit 2; fi
    python3 -B "$here/model.py" "$root/model" "$oracle" | tee "$root/model.log"
    modes=(u10 u5 u14 curve10_u10)
    for name in "${modes[@]}"; do
        python3 -B "$here/build.py" "$name" "$root/$name/design" --curve "$curve"
    done
    python3 -B "$here/unit.py" "$root" | tee "$root/unit.log"
    python3 -B "$here/boundary.py" "$root" "$oracle" | tee "$root/boundary.log"
    python3 -B "$here/fault.py" "$root" "$oracle"
    if [[ "$mode" == smoke ]]; then
        python3 -B "$here/../sim/check.py" "$root/u10/design" "$oracle/u10.public.u16be" "$root/u10/rtl" \
            --jobs 4 --protocol short --count 8 --stress "$oracle/stress.qkv.u16be" "$oracle/u10.stress.u16be"
        exit 0
    fi
    python3 -B "$here/map_units.py" "$root"
    bash "$here/regress.sh" "$root" "$oracle" "${modes[@]}"
    python3 -B "$here/trace.py" "$root" "$oracle" | tee "$root/trace.log"
    python3 -B "$here/audit.py" "$root" "$oracle" | tee "$root/audit.log"
fi
if [[ "$mode" == physical || "$mode" == all ]]; then
    python3 -B "$here/audit.py" "$root" "$oracle"
    for name in u10 curve10_u10; do
        if [[ ! -d "$root/$name/ooc" ]]; then
            bash "$here/ooc.sh" "$root/$name"
        fi
        python3 -B "$here/physical.py" "$root/$name/ooc" "$root/$name/physical"
    done
fi
