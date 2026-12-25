#!/bin/bash
set -euo pipefail
V=${V:-verilator-cli}
"$V" --cc --exe --build -j 4 --top-module bench bench.v fp8.v check.cpp
obj_dir/Vbench |tee test.txt
"$V" --cc --exe --build -j 4 --Mdir obj4 -GN=4 --top-module tile tile.v fp8.v tile4.cpp
obj4/Vtile |tee ttest4.txt
"$V" --cc --exe --build -j 4 --top-module tile tile.v fp8.v tile.cpp
obj_dir/Vtile |tee ttest.txt
