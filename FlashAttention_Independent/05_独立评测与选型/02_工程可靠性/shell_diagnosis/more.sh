#!/usr/bin/env bash
set -eu
cd "$(dirname "$(realpath "$0")")"
for v in 1:read 1:return 0:counters 1:counters 0:rest 1:rest 0:core 1:core; do
    if ./low.sh "trial-${v/:/-}" split.py "$v"; then
        echo "CLEAN $v"
    else
        echo "REJECT $v"
    fi
done
