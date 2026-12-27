"""Run open directed tests against the exact RTL files in the project catalog."""
import argparse
import csv
import itertools
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from source import ROOT, RTL, CORES, core_files, sha, write

sys.path.insert(0, str(ROOT / "02_数值计算/numeric"))
import pressure
# The two numeric packages use different modules called model.
sys.path.pop(0)
sys.modules.pop("model")
sys.path[:0] = [str(ROOT / "04_联合优化/numeric"), str(RTL)]
import model
from directed import directed
import public_bus as bus


def inputs(extended):
    raw = directed()
    if extended:
        stress, labels = pressure.make()
        with (ROOT / "02_数值计算/numeric/results/stress_inputs.csv").open() as f:
            entries = list(csv.DictReader(f))
        assert labels == [e["name"] for e in entries]
        stress = stress.astype(">u2")
        assert [sha(x.tobytes()) for x in stress] == [e["sha256"] for e in entries]
        raw += stress.tobytes()
    array = np.frombuffer(raw, dtype=">u2").reshape(-1,3,16,32).astype(np.int64)
    assert len(array) == (40 if extended else 8)
    base = model.ref.integer(array)
    assert np.array_equal(base, model.integer(array, "base2", 0))
    return {"qkv":raw, "base2":base.astype(">u2").tobytes(),
            **{mode:model.integer(array, mode, d).astype(">u2").tobytes()
               for mode, d in [("wide_eq",11), ("curve10",10)]}}


def plan(name, n):
    entries = []
    def append(i, bases, cut=0, phase=0):
        entries.append((len(entries), i, *bases, cut, phase))
    for i in range(n):
        append(i, bus.MAPS[i % 24])
    first = bus.writes(name)[0]
    for cut, phase in itertools.product([1, first-1, first, bus.C[name]-1], [0,1]):
        q,k,v,o = bus.MAPS[len(entries) % 24]
        append(0, (q,k,v,o), cut, phase)
        append(1, (k,v,q,o), 0, phase)
    return entries


def check(name, data, fault):
    row = CORES[name]
    with tempfile.TemporaryDirectory(prefix="fa-rtl-") as temp:
        d = Path(temp) / name
        write(d, core_files(name))
        entries = plan(name, len(data["qkv"]) // 3072)
        bus.prepare_bus(d, name, row, data, entries, bool(fault))
        args = ["vvp", "-N", "bus.vvp"]
        if fault:
            args.append("+FAULT=7")
        with (d/"bus.log").open("w") as log:
            r = subprocess.run(args, cwd=d, stdout=log, stderr=subprocess.STDOUT, timeout=180)
        tail = (d/"bus.log").read_text()[-800:]
        if fault:
            if r.returncode <= 0 or "payload entry=" not in tail or "PASS" in tail:
                raise ValueError(tail)
            print("PASS negative", name, "rejected injected bit flip")
            return
        try:
            stats = bus.assess(d, name, row, data, entries, r.returncode, "open")
        except Exception:
            print(tail, file=sys.stderr)
            raise
        assert (stats["cycles"],stats["interrupts"]) == (row["cycles"],8)
        print("PASS", name, json.dumps(stats, sort_keys=True), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", nargs="?", choices=["all", *CORES], default="guard307")
    p.add_argument("--extended", action="store_true", help="include 32 analytic stress cases")
    p.add_argument("--negative", action="store_true", help="require rejection of a write data fault")
    options = p.parse_args()
    data = inputs(options.extended)
    for name in CORES if options.name == "all" else [options.name]:
        check(name, data, options.negative)
