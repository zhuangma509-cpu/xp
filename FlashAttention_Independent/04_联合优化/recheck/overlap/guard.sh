#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
src=../split/guard/design
d="${1:?new_subdir}/guard"
mkdir "$1" "$d"
cp ../../integration/impl/stream.bin "$d"
(cd "$src" && sha256sum synth.f $(cat synth.f)) > "$d/nine.sha256"
sed "s|^|../../$src/|" "$src"/synth.f > "$d/sources.f"
(cd "$d"
 sha256sum stream.bin ../../shell.sv ../../smoke.sv sources.f > inputs.sha256
 for ns in 12 14; do
    for mode in 0 1; do
        name="smoke${mode}_${ns}"
        iverilog -g2012 -s smoke -Psmoke.CYCLES=307 -Psmoke.NS=$ns -Psmoke.STRICT=$mode -o run.vvp -f sources.f ../../shell.sv ../../smoke.sv > "$name.compile" 2>&1
        vvp -N run.vvp | tee "$name.log"
        grep -q '^PASS ' "$name.log"
        rm run.vvp
    done
 done)
