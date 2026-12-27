#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../../../fpga/env.sh
set -u
python3 -B compare_rapid.py --verify
for tool in iv vl; do python3 -B regress.py "$tool" --verify; done
python3 -B throughput.py --verify
python3 -B resets.py --verify
python3 -B readback.py --verify
echo 'PASS rapid integration audit'
