"""Check the Vivado 2025.2 OOC summaries, direct DSP pins and route status."""
from pathlib import Path
import csv
import re
import sys

from generate import digest, require, verify


def check(root):
    def report(rel):
        return (root / rel).read_text(errors="replace")

    xdc = report("p14/active.xdc")
    require(xdc.count("create_clock ") == 1 and "create_clock -period 14.000 -name clk " in xdc,
            "different clock")
    for direction in ["input", "output"]:
        for bound in ["min", "max"]:
            require(f"set_{direction}_delay -clock clk -{bound} 2.000 " in xdc, "different boundary")
    require(not re.search(r"(?m)^\s*set_(false_path|multicycle_path|clock_groups|disable_timing)", xdc),
            "unexpected exception")
    for name in ["reopen/route_timing.rpt", "p14/extended.rpt"]:
        lines = report(name).splitlines()
        values = next(lines[i+2].split() for i, s in enumerate(lines) if s.strip().startswith("WNS(ns)"))
        require(len(values) == 12, f"unexpected timing table: {name}")
        print(name, "WNS", values[0], "WHS", values[4], "WPWS", values[8], "ns")
        for i in (0, 4, 8):
            require(float(values[i]) >= 0 and float(values[i+1]) == 0 and int(values[i+2]) == 0
                    and int(values[i+3]) > 0, f"timing failure: {name}")
    for name in ["reopen/route_check.rpt", "p14/checks.rpt"]:
        counts = re.findall(r"checking (\w+) \((\d+)\)", report(name))
        require(len(dict(counts)) >= 12 and all(int(n) == 0 for k, n in counts), f"review {name}")
    drc = report("reopen/expanded_drc.rpt")
    require("flash_attention_top" in drc and "xc7a35tcpg236-1" in drc, "unexpected design")
    require(not re.search(r"(?i)\|\s*(critical warning|error)\s*\|", drc), "DRC critical/error")
    print("DRC checks found", re.search(r"Checks found:\s*(\d+)", drc)[1], "review warnings")
    route = report("reopen/route_status.rpt")
    def count(label):
        return int(re.search(label + r"\.+\s*:\s*(\d+)", route)[1])
    routed = count("fully routed nets")
    require(count("routable nets") == routed > 0 and count("nets with routing errors") == 0,
            "routing incomplete")
    require(len(report("cascade.tsv").splitlines()) == 1, "unexpected DSP cascade")
    with (root / "direct.tsv").open() as f:
        pins = list(csv.DictReader(f, delimiter="\t"))
    require(len({r["name"] for r in pins}) == 64 and
            len({(r["name"], r["bus"], r["bit"]) for r in pins}) == len(pins) == 3072, "DSP count")
    active = 0
    for row in pins:
        require(row["a_input"] == row["b_input"] == "DIRECT", "indirect DSP input")
        if int(row["bit"]) >= 16:
            require(row["net_type"] == "GROUND", "expected zero extension")
            continue
        target = f"{row['name']}/{row['bus']}[{row['bit']}]"
        for side in ("min", "max"):
            require(row[f"{side}_end"] == target and float(row[f"{side}_slack"]) >= 0,
                    f"missing or failing {side} path to {target}")
        active += 1
    require(active == 2048, "active DSP bit count")
    print("routed_nets", routed, "array_DSP=64 checked_min_max_bits=2048")
    print("result.dcp", digest((root / "result.dcp").read_bytes()))
    print("OOC summary checks complete. Review all warnings and external SRAM paths separately.")


if __name__ == "__main__":
    verify()
    check(Path(sys.argv[1]))
