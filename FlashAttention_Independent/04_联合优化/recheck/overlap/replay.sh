#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../../../fpga/env.sh
set -u
export OPENBLAS_NUM_THREADS=1
d=${1:?new_direct_subdirectory}
test "$d" = "$(basename "$d")"
mkdir "$d"
for key in guard6 fast guard B8; do
    bash compile.sh "$d" "$key"
    rm "$d/$key"/obj/Vaudit__pch.h.{fast,slow}.gch
    for kind in quick full at_risk reserve; do
        python3 -B run.py "$d" "$key" "$kind"
    done
    rm -r "$d/$key/obj" "$d/$key/audit.vvp"
done
python3 -B verify.py "$d"
for name in metrics counts negative deadlines; do diff -u "check/$name.csv" "$d/$name.csv"; done
