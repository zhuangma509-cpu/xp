#!/usr/bin/env bash
# Keep the released four-DUT script and manifest immutable. The array
# differs in top, pin counts, and the four-source list only.
set -euo pipefail
base="$(cd "$(dirname "$0")/.." && pwd)"
cd "$base"
command -v vivado python3 iverilog
work="$(mktemp -d "${TMPDIR:-/tmp}/fp8-array.XXXXXXXX")"
echo "FP8_ARRAY_WORK $work"
mkdir -p "$work"/{rtl/array,physical,fp8_qk8}
cp rtl/array.f "$work/rtl/"
while read -r file; do cp "$file" "$work/$file"; done < rtl/array.f
cp physical/{design.xdc,ooc.tcl,run_array.sh} "$work/physical/"
tr -d '\r' < ../common/baseline/fa350/design.xdc | grep -v '^#' > "$work/ref.xdc"
grep -v '^#' physical/design.xdc | cmp - "$work/ref.xdc"
cd "$work"
sha256sum rtl/array.f $(cat rtl/array.f) physical/* > array_source.sha256
sed -e 's/fp8_qk {46 54}/fp8_qk {46 54} fp8_qk8 {270 316}/' \
    -e 's/rtl synth.f/rtl array.f/' physical/ooc.tcl > physical/array.tcl
cd fp8_qk8
cp ../physical/array.tcl .
{ date -Is; df -h .; free -h; ps -eo comm,pcpu,rss --sort=-rss | head -14 || true; } > host.log
if (( $(df -Pk . | awk 'NR==2 {print $4}') < 1024000 )); then echo 'low disk space'; exit 3; fi
if (( $(awk '/MemAvailable:/ {print $2}' /proc/meminfo) < 6291456 )); then echo 'low free memory'; exit 3; fi
if ! vivado -mode batch -source "$work/physical/array.tcl" -tclargs fp8_qk8 > console.log 2>&1; then
    tail -25 console.log
    exit 1
fi
grep '^FP8_COMPLETE fp8_qk8' console.log
sha256sum *.dcp post_func.v > exports.sha256
tar czf ../fp8_qk8.tar.gz synth opt place route physopt reopen host.log exports.sha256 console.log vivado.log vivado.jou post_func.v result.dcp array.tcl
echo "Reports and netlist under $work"
