#!/usr/bin/env bash
# No argument = RTL only. Pass the archive dir to include the XSim netlist.
set -euo pipefail
base="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d "${TMPDIR:-/tmp}/fp8-array-edges.XXXXXXXX")"
echo "FP8_ARRAY_EDGES $work"
if (( $# > 0 )); then
    archive="$(realpath "$1")"
    command -v xsim xvlog xelab
fi
cd "$base"
cp design/tb_array_edges.sv "$work/"
sha256sum rtl/array.f $(cat rtl/array.f) design/tb_array_edges.sv design/check_array.sh > "$work/source.sha256"
iverilog -g2012 -Wall -s tb_array_edges -o "$work/test.vvp" -f rtl/array.f design/tb_array_edges.sv
verilator --lint-only --top-module fp8_qk8 -Wall -f rtl/array.f
cd "$work"
vvp test.vvp > rtl.log
grep -H '^PASS_ARRAY_EDGES' rtl.log
if [[ -n "${archive:-}" ]]; then
    tar xzf "$archive/fp8_qk8.tar.gz" post_func.v exports.sha256
    grep '  post_func.v$' exports.sha256 | sha256sum -c -
    {
        xvlog post_func.v
        if ! grep -Eq '^module glbl\b' post_func.v; then
            xvlog "${VIVADO_BIN:?}/../data/verilog/src/glbl.v"
        fi
        xvlog -sv tb_array_edges.sv
        xelab tb_array_edges glbl -L unisims_ver -L unimacro_ver -L secureip -s edges_snapshot
        xsim edges_snapshot -runall
    } > gate.log 2>&1
    if grep -Ei 'fatal:|error:|failure:' gate.log; then exit 1; fi
    grep -H '^PASS_ARRAY_EDGES' gate.log
    grep -E '^(ROW |PASS_ARRAY_EDGES)' rtl.log > rtl.txt
    grep -E '^(ROW |PASS_ARRAY_EDGES)' gate.log > gate.txt
    cmp rtl.txt gate.txt
fi
echo "FP8_ARRAY_EDGES_COMPLETE $work"
