#!/bin/bash
set -eu
cd "$(dirname "$0")"
source setup.sh
until grep -q '^EXIT ' g6probe.log; do sleep 4; done
test -f g6probe/slow-paired/events.txt
python3 -B -u incident.py incident >incident.log 2>&1 || printf '%s\n' 'inspect incident.log'
python3 -B -u replay.py actual >actual.log 2>&1 || printf '%s\n' 'inspect actual.log'
python3 -B -u replay.py wired --wired >wired.log 2>&1 || printf '%s\n' 'inspect wired.log'
