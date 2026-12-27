#!/bin/bash
set -e
cd "$(dirname "$0")"
source setup.sh
test ! -e "$1.log"
{
  date -Ins
  printf '%q ' bash run307.sh "$@"; printf '\n'
  set +e
  python3 -B -u gate307.py "$@"
  result=$?
  date -Ins
  echo "EXIT $result"
  exit "$result"
} > "$1.log" 2>&1
