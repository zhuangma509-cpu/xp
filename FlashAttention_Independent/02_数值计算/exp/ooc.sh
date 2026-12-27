#!/usr/bin/env bash
# Called from project Python/Vivado environment, only in a new output directory.
set -euo pipefail
root=$(realpath "$1")
ooc="$root/ooc"
if pgrep -x vivado >/dev/null; then echo "Vivado already active" >&2; exit 1; fi
mkdir "$ooc"
cd "$ooc"
{
  date -Iseconds
  df -h . /tmp
  free -h
  ps -eo pid,comm,pcpu,pmem --sort=-pcpu | sed -n '1,20p'
  vivado -version
  (cd "$root/design"; sha256sum -b $(cat synth.f) synth.f design.xdc vivado/*.tcl)
} > preflight.log
vivado -mode batch -source "$root/design/vivado/ooc.tcl" > console.log 2>&1
grep '^COMPLETE reports only' console.log
sha256sum *.dcp > checkpoints.sha256
date -Iseconds >> preflight.log
