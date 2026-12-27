#!/usr/bin/env bash
# Only for a new, empty peer workspace containing these shell_diagnosis scripts.
set -eu
cd "$(dirname "$(realpath "$0")")"
test ! -e guard307_orig_12
test ! -e final
./low.sh prep3 prepare.py
./low.sh cases experiment.py slow_max:slow_max:0 slow_max:slow_max:1
./low.sh cases2 experiment.py base:base:0 base:base:1 fast_min:fast_min:0 fast_min:fast_min:1
./low.sh changes perturb.py 0:none 1:none 0:read 1:both 0:all
if ./low.sh negative perturb.py 1:all; then echo "unexpected absence of timing warning"; exit 1; fi
./low.sh hist history.py
./more.sh
for q in ready pending; do if ./low.sh "isolate-$q" isolate.py "$q"; then echo "unexpected absence of timing warning"; exit 1; fi; done
for q in last pair; do if ./low.sh "host-$q" host_guard.py "$q"; then echo "unexpected absence of timing warning"; exit 1; fi; done
./run_cross.sh
./low.sh sdfaudit verify_sdf.py
./low.sh events events.py
./low.sh finaltab final_tables.py final
