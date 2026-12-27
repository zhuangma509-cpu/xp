#!/usr/bin/env bash
# Frozen RTL, explicit EXP_MODE=0. Only the first stage of ooc.tcl is executed.
set -euo pipefail
root=$(realpath "$1")
home=$(cd "$(dirname "$0")" && pwd)
base=$(realpath "$home/../../common/baseline/fa350")
if pgrep -x vivado >/dev/null; then echo "Vivado already active" >&2; exit 1; fi
mkdir "$root/lut_ooc"
cd "$root/lut_ooc"
mkdir -p design/vivado
cp -r "$base/rtl" "$base/synth.f" "$base/design.xdc" design/
chmod -R u+w design
(cd design && sha256sum -c "$base/rtl.sha256")
sed 's/{EXP_MODE=1}/{EXP_MODE=0}/' "$base/vivado/files.tcl" > design/vivado/files.tcl
cp "$base/vivado/post.tcl" design/vivado/post.tcl
sed '/^    write_checkpoint synth.dcp/,$d' "$base/vivado/ooc.tcl" > design/vivado/ooc.tcl
cat >>design/vivado/ooc.tcl <<'TCL'
    write_xdc synth/active.xdc
    puts "LUT_SYNTH_ONLY_COMPLETE"
}
if {[catch {run 0} message]} {
    puts stderr $::errorInfo
    exit 1
}
exit 0
TCL
{
  date -Iseconds
  df -h . /tmp
  free -h
  ps -eo pid,comm,pcpu,pmem --sort=-pcpu | sed -n '1,20p'
  vivado -version
  (cd design && sha256sum -b $(cat synth.f) synth.f design.xdc vivado/*.tcl)
} >preflight.log
vivado -mode batch -source "$PWD/design/vivado/ooc.tcl" >console.log 2>&1
grep '^FA350 .*generics=EXP_MODE=0 sources=9' console.log
grep '^LUT_SYNTH_ONLY_COMPLETE' console.log
date -Iseconds >>preflight.log
