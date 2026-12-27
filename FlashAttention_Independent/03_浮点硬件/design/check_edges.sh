#!/usr/bin/env bash
# No arguments = RTL only. Pass an implementation archive directory
# (packaged physical/evidence or fresh physical/run.sh output) for XSim.
set -euo pipefail
base="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d "${TMPDIR:-/tmp}/fp8-edges.XXXXXXXX")"
echo "FP8_EDGES $work"
if (( $# > 0 )); then
    archive="$(realpath "$1")"
    command -v xsim xvlog xelab
fi
cd "$base"
cp design/tb_edges.sv "$work/"
sha256sum rtl/synth.f $(cat rtl/synth.f) design/tb_edges.sv design/check_edges.sh > "$work/source.sha256"
iverilog -g2012 -Wall -tnull -f rtl/synth.f
verilator --lint-only --top-module fp8_qk -Wall -f rtl/synth.f
for name in quant mul dot qk; do
    dut=fp8_"$name"
    testdir="$work/$dut"
    mkdir "$testdir"
    iverilog -g2012 -Wall -D"${name^^}" -s tb_edges -o "$testdir/test.vvp" -f rtl/synth.f design/tb_edges.sv
    vvp "$testdir/test.vvp" > "$testdir/rtl.log"
    grep -H '^PASS_EDGES' "$testdir/rtl.log"
    if [[ -n "${archive:-}" ]]; then
        (
            cd "$testdir"
            tar xzf "$archive/$dut.tar.gz" post_func.v exports.sha256
            grep '  post_func.v$' exports.sha256 | sha256sum -c -
            {
                xvlog post_func.v
                if ! grep -Eq '^module glbl\b' post_func.v; then
                    xvlog "${VIVADO_BIN:?}/../data/verilog/src/glbl.v"
                fi
                xvlog -sv -d "${name^^}" ../tb_edges.sv
                xelab tb_edges glbl -L unisims_ver -L unimacro_ver -L secureip -s edges_snapshot
                xsim edges_snapshot -runall
            } > gate.log 2>&1
            if grep -Ei 'fatal:|error:|failure:' gate.log; then exit 1; fi
            grep -H '^PASS_EDGES' gate.log
            grep -E '^(EDGE |PASS_EDGES)' rtl.log > rtl.txt
            grep -E '^(EDGE |PASS_EDGES)' gate.log > gate.txt
            cmp rtl.txt gate.txt
        )
    fi
done
echo "FP8_EDGES_COMPLETE $work"
