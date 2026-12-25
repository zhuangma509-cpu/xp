#!/bin/bash
set -eu
mkdir -p map
for i in 0 1 2 enc8 w16 w8; do
 case "$i" in
 w*) top=dot32_4a; param="chparam -set W ${i#w} dot32_4a;" ;;
 enc8) top=enc8; param="" ;;
 *) top=dot8; param="chparam -set MODE $i dot8;" ;;
 esac
 yowasp-yosys -p "read_verilog fp8.v dot32_4a.v; $param synth_xilinx -family xc7 -top $top -noiopad -noclkbuf; stat; write_json map/$i.json" >map/$i.log
 tail -24 map/$i.log >map/$i.txt
done
