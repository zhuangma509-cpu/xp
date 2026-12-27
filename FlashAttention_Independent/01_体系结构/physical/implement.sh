#!/usr/bin/env bash
# From the project environment. Never reuse a Vivado work directory.
set -euo pipefail
test "$#" -eq 1 || { echo 'Usage: bash implement.sh NEW_DIRECTORY' >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
src=$(cd "$here/../softmax/rtl2" && pwd)
base=$(cd "$here/../../common/baseline/fa350" && pwd)
mkdir -- "$1"
cd "$1"
dest=$PWD
{
  date -Is
  df -h . /tmp
  free -h
  ps -C vivado -o comm,etime,pcpu,rss || true
  command -v vivado
  command -v python3
  python3 -B -V
  (
    cd "$src"
    echo '6bae54cfd2a2e7ecf1dfab86bc3e85af28f16facf8778a51512f81fd888124e5  manifest.sha256' | sha256sum -c -
    sha256sum -c manifest.sha256
    echo '0de39885d36d3086747fb509ab2c52774c9b6d877690b3cdd12e0ff61ce57cf4  rtl/opt_sm.v' | sha256sum -c -
    diff -r vivado "$base/vivado"
    cmp synth.f "$base/synth.f"
    cmp design.xdc "$base/design.xdc"
    while IFS= read -r f; do
      if [[ $f != rtl/opt_sm.v ]]; then cmp "$f" "$base/$f"; fi
    done < synth.f
    sha256sum $(cat synth.f) design.xdc synth.f manifest.sha256 vivado/*.tcl > "$dest/input.sha256"
    echo 'Verified 9-source configuration and identical Tcl, XDC, synth.f and 8 unchanged RTL files.'
  )
  python3 -B "$here/../../common/tools/verify.py"
  nproc
  uptime
  # Default is a fully idle machine. Opt-in permits an independent build
  # when exactly one other Vivado session is present and headroom was checked.
  if [[ ${FA01_CONCURRENT:-0} == 1 ]]; then
    echo 'FA01_CONCURRENT=1 (overlap with at most one pre-existing Vivado process)'
    test "$(ps -C vivado -o args= | grep -c '/unwrapped/.*/vivado' || true)" -le 1
    test "$(df --output=avail -k . | tail -1)" -ge 1048576
    test "$(awk '/MemAvailable/ {print $2}' /proc/meminfo)" -ge 8388608
    awk -v n="$(nproc)" '$1 > n*0.75 {exit 1}' /proc/loadavg
  else
    while pgrep -x 'vivado|parallel_synth_|xsim|xelab' > /dev/null; do
      echo "WAIT $(date -Is)"
      sleep 10
    done
  fi
  df -h . /tmp
  free -h
  ps -C vivado -o comm,etime,pcpu,rss || true
  echo "START $(date -Is)"
  echo "vivado -mode batch -source $src/vivado/ooc.tcl"
} | tee preflight.log
tmp=$(mktemp -d /tmp/fa01-ooc2.XXXXXXXX)
echo "$tmp" > temporary.path
echo "OUTPUT $dest WORK $tmp"
cd "$tmp"
save_reports() {
  shopt -s nullglob
  for entry in vivado.log vivado.jou *.tsv synth opt place route physopt reopen p14 result.dcp *.str *.dump; do
    if [[ -e $entry ]]; then cp -r -- "$entry" "$dest/"; fi
  done
  for f in *.dcp post*.v *.sdf; do sha256sum "$f"; done > "$dest/exports.sha256"
  date -Is > "$dest/ended.txt"
}
trap save_reports EXIT
vivado -mode batch -source "$src/vivado/ooc.tcl" > "$dest/console.log" 2>&1
grep -F 'COMPLETE reports only.' "$dest/console.log"
(cd "$src" && sha256sum -c "$dest/input.sha256") > "$dest/input_check_after.log"
python3 -B "$base/check_ooc.py" "$tmp" 2>&1 | tee "$dest/screen.log"
