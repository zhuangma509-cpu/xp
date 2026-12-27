#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
root=$(pwd)
mkdir "${1:?new_subdir}"
for key in guard6 fast B8; do
    case $key in
    guard6) C=323 NS=12 src=../../results/guard6/design raw=../../integration/impl ;;
    fast)   C=304 NS=14 src=../split/fast/design raw=../../integration/impl ;;
    B8)     C=350 NS=14 src=../../integration/basevl raw=../../integration/basevl ;;
    esac
    d="$1/$key"
    mkdir "$d"
    cp "$raw"/stream.bin "$d"
    (cd "$src" && sha256sum synth.f $(cat synth.f)) > "$d/nine.sha256"
    sed "s|^|../../$src/|" "$src"/synth.f > "$d/sources.f"
    (cd "$d"
     sha256sum stream.bin ../../shell.sv ../../smoke.sv sources.f > inputs.sha256
     for mode in 0 1; do
        iverilog -g2012 -s smoke -Psmoke.CYCLES=$C -Psmoke.NS=$NS -Psmoke.STRICT=$mode -o run.vvp -f sources.f ../../shell.sv ../../smoke.sv > smoke$mode.compile 2>&1
        vvp -N run.vvp | tee smoke$mode.log
        grep -q '^PASS ' smoke$mode.log
        rm run.vvp
     done)
done
