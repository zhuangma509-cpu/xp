# Source this in recheck/timing115 before invoking the scripts.
source ../../../../fpga/env.sh || return 1
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$(realpath ../../physical):$(realpath ../timing)"
export LC_ALL=C.UTF-8 LANG=C.UTF-8
