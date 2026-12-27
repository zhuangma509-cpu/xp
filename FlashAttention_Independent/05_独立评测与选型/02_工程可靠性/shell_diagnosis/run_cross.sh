#!/usr/bin/env bash
set -eu
cd "$(dirname "$(realpath "$0")")"
./low.sh prep-cross prepare_cross.py
./low.sh cases-cross experiment_cross.py slow_max:slow_max:0 slow_max:slow_max:1 base:base:0 base:base:1 fast_min:fast_min:0 fast_min:fast_min:1
