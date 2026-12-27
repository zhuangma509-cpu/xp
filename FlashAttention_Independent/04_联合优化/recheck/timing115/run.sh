#!/bin/bash
set -e
cd "$(dirname "$0")"
source setup.sh
test ! -e "$1.log"
{
  date -Ins
  printf '%q ' bash run.sh "$@"; printf '\n'
  set +e
  python3 -B -u suite.py "$1"
  r=$?
  date -Ins
  echo "EXIT $r"
  exit "$r"
} > "$1.log" 2>&1
