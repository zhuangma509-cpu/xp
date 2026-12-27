#!/usr/bin/env bash
# Read the complete admission code once. Do not read offsets from a changing script.
set -euo pipefail
base=$(cd "$(dirname "$0")" && pwd)
program=$(cat "$base/reserve.sh")
bash -c "$program" "$base/reserve.sh" "$@"
