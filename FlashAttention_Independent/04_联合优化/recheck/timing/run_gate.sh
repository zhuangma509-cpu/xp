#!/bin/bash
set -e
cd "$(dirname "$0")"
source setup.sh
tag=$1; shift
test ! -e "$tag.log"
{
  date -Ins
  printf '%q ' bash run_gate.sh "$tag" "$@"; printf '\n'
  set +e
  python3 -B -u probe.py --out "$tag" --short "$@"
  result=$?
  date -Ins
  echo "EXIT $result"
  exit "$result"
} > "$tag.log" 2>&1
