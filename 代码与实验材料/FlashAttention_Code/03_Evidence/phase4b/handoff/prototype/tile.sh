#!/bin/bash
set -eu
mkdir -p map
for n in 4 8; do
 yowasp-yosys -p "read_verilog fp8.v tile.v; chparam -set N $n tile; synth_xilinx -flatten -family xc7 -top tile -noiopad -noclkbuf; stat; write_json map/tile$n.json" >map/tile$n.log
done
