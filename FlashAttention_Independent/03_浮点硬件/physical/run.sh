#!/usr/bin/env bash
# Run from the topic root after sourcing the project environment.
set -euo pipefail
base="$(cd "$(dirname "$0")/.." && pwd)"
cd "$base"
command -v vivado python3 iverilog vvp
work="$(mktemp -d "${TMPDIR:-/tmp}/fp8-impl.XXXXXXXX")"
echo "FP8_WORK $work"
mkdir "$work/rtl" "$work/physical"
cp rtl/*.sv rtl/synth.f "$work/rtl"
cp physical/{design.xdc,ooc.tcl,run.sh} "$work/physical"
tr -d '\r' < ../common/baseline/fa350/design.xdc | grep -v '^#' > "$work/ref.xdc"
grep -v '^#' physical/design.xdc | cmp - "$work/ref.xdc"
cd "$work"
sha256sum rtl/* physical/* > source.sha256
if (( $# == 0 )); then set -- fp8_qk fp8_dot fp8_quant fp8_mul; fi
for dut in "$@"; do
    case "$dut" in fp8_quant|fp8_mul|fp8_dot|fp8_qk) ;; *) echo "bad top $dut"; exit 2 ;; esac
    mkdir "$dut"
    (
        cd "$dut"
        { date -Is; df -h .; free -h; ps -eo comm,pcpu,rss --sort=-rss | head -14 || true; } > host.log
        if (( $(df -Pk . | awk 'NR==2 {print $4}') < 512000 )); then echo 'low disk space'; exit 3; fi
        if (( $(awk '/MemAvailable:/ {print $2}' /proc/meminfo) < 5242880 )); then echo 'low free memory'; exit 3; fi
        echo "Implementing $dut"
        if ! vivado -mode batch -source "$work/physical/ooc.tcl" -tclargs "$dut" > console.log 2>&1; then
            tail -25 console.log
            exit 1
        fi
        grep "^FP8_COMPLETE $dut" console.log
        sha256sum *.dcp post_func.v > exports.sha256
        tar czf ../"$dut".tar.gz synth opt place route physopt reopen host.log exports.sha256 console.log vivado.log vivado.jou post_func.v result.dcp
    )
done
echo "Reports and netlists under $work"
