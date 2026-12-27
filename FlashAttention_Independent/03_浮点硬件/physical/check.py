"""Read packaged Vivado reports in place. Validate identity, coverage and timing."""
import argparse
from collections import Counter
import csv
import hashlib
from pathlib import Path
import re
import sys
import tarfile

BASE = Path(__file__).resolve().parents[1]
DUTS = {"fp8_quant": (20, 10), "fp8_mul": (20, 39), "fp8_dot": (30, 53), "fp8_qk": (46, 54)}
STAGES = ("synth", "opt", "place", "route", "physopt", "reopen")
RES = ("LUT", "logic", "lutram", "srl", "FF", "RAMB36", "RAMB18", "DSP")
TIMING = ("WNS", "TNS", "setup_fail", "setup_end", "WHS", "THS", "hold_fail",
          "hold_end", "WPWS", "TPWS", "pulse_fail", "pulse_end")


def need(test, why):
    if not test:
        raise ValueError(why)


def capture(pattern, text):
    match = re.search(pattern, text, re.M)
    if not match:
        raise ValueError(f"Missing report field {pattern}")
    return match[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def files(checksum_text):
    return {f: h for h, f in (line.split(maxsplit=1) for line in checksum_text.splitlines())}


def inspect(archive, dut):
    if dut == "fp8_qk8":
        ins, outs = 270, 316
    else:
        ins, outs = DUTS[dut]

    def raw(file):
        with archive.extractfile(file) as f:
            return f.read()

    def read(file):
        return raw(file).decode("utf-8", errors="replace")

    exports = files(read("exports.sha256"))
    for item in ("result.dcp", "post_func.v"):
        need(exports[item] == digest(raw(item)), f"{dut} export {item}")
    log = read("console.log")
    need("SW Build 6299465 " in log and f"\nFP8_TOOL 2025.2 xc7a35tcpg236-1 {dut}" in log, "version/part")
    need(f"\nFP8_COMPLETE {dut}" in log and not re.search("^(CRITICAL WARNING|ERROR):", log, re.M), dut)
    need(" -mode out_of_context -flatten_hierarchy none" in log, "OOC hierarchy")
    need(log.count(f"\nFP8_BOUNDARY clk=14.000 in={ins} out={outs} src=BUFGCTRL_X0Y16") == 4, "boundary")
    xdc = read("reopen/active.xdc")
    # Vivado writes shared collections for large interfaces. Expand only
    # its literal aliases and compare against the exact input/output sets.
    for name, collection in re.findall(r"^set (_xlnx_shared_i[0-9]+) (\[.*\])$", xdc, re.M):
        need(xdc.count("set " + name + " ") == 1, "ambiguous collection")
        xdc = xdc.replace("$" + name, collection)
    active = {s.strip() for s in xdc.splitlines() if s.startswith("set_")}
    expected = {s.strip() for s in (BASE/"physical/design.xdc").read_text().splitlines() if s.startswith("set_")}
    expected.add("set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]")
    need(active == expected and xdc.count("create_clock -period 14.000 -name clk [get_ports clk]") == 1, "active XDC")
    need("Physopt postRoute" in read("reopen/route_util_hier.rpt"), "checkpoint state")
    methodology = read("reopen/methodology.rpt")
    need(methodology.count("XDCH-2#") == ins + outs - 1, "IO min/max differences")
    warnings = Counter(re.findall(r"^WARNING: \[([^\]]+)\]", log, re.M))
    print(dut, "console warnings", dict(warnings), file=sys.stderr)
    rows = []
    for stage in STAGES:
        def rpt(key):
            return read(f"{stage}/route_{key}.rpt")
        check = dict(re.findall(r"^\d+\. checking (\w+) \((\d+)\)", rpt("check"), re.M))
        need(len(check) == 12 and set(check.values()) == {"0"}, f"{dut} {stage} check_timing {check}")
        need("No valid timing exceptions found" in rpt("exceptions"), "timing exceptions")
        util = capture(rf"^\|\s*{dut}\s*\|\s*\(top\)\s*\|(.+)", rpt("util_hier"))
        row = dict(dut=dut, stage=stage)
        row.update(zip(RES, re.findall(r"\d+", util), strict=True))
        need(int(row["LUT"]) == sum(int(row[k]) for k in RES[1:4]), "LUT breakdown")
        data = capture(r"^\s*WNS\(ns\).*\n[^\n]+\n([^\n]+)", rpt("timing"))
        row.update(zip(TIMING, data.split(), strict=True))
        for key in ("setup_end", "hold_end", "pulse_end"):
            need(int(row[key]) > 0, f"empty timing {key}")
        for direction, ns in (("max", "WNS"), ("min", "WHS")):
            paths = rpt("paths_" + direction)
            slack = capture(r"^Slack \(\w+\)\s*:\s*([-\d.]+)ns", paths)
            need(abs(float(slack)-float(row[ns])) < 0.002, f"{dut} {stage} {ns}")
            row[direction+"_from"] = capture(r"^  Source:\s+(\S+)", paths)
            row[direction+"_to"] = capture(r"^  Destination:\s+(\S+)", paths)
        row.update(routable="", routed="", routing_errors="", drc_warnings="", xdch2="")
        if stage in STAGES[3:]:
            status = rpt("status")
            for key, label in (("routable", "routable nets"), ("routed", "fully routed nets"),
                               ("routing_errors", "nets with routing errors")):
                row[key] = capture(rf"# of {label}\.+\s*:\s*(\d+)", status)
            need(row["routable"] == row["routed"] and int(row["routed"]) > 0 and row["routing_errors"] == "0", "route")
            drc = rpt("drc")
            row["drc_warnings"] = capture(r"Checks found:\s+(\d+)", drc)
            need(drc.count("CFGBVS-1#1 Warning") == 1 and row["drc_warnings"] == "1", "unexpected DRC")
        if stage == "reopen":
            row["xdch2"] = capture(r"Checks found:\s+(\d+)", methodology)
            need(int(row["xdch2"]) == ins + outs - 1, "unexpected methodology")
            for key in ("WNS", "WHS", "WPWS"):
                need(float(row[key]) >= 0, f"failed {key}")
            for key in ("TNS", "THS", "TPWS", "setup_fail", "hold_fail", "pulse_fail"):
                need(float(row[key]) == 0, f"failed {key}")
            cells = list(csv.DictReader(read("reopen/primitives.tsv").splitlines(), delimiter="\t"))
            primitives = Counter(c["ref"] for c in cells)
            for prefix, field in (("LUT", "logic"), ("SRL", "srl")):
                # 7-series 5LUT and 6LUT BELs may share a physical LUT.
                used = Counter((c["loc"], c["bel"].split(".")[-1][0])
                               for c in cells if c["ref"].startswith(prefix))
                need(len(used) == int(row[field]), f"LUT packing {dut} {prefix}")
                print(dut, prefix, "primitives", sum(used.values()), "sites", len(used),
                      "pairs", sum(v == 2 for v in used.values()), file=sys.stderr)
            if dut == "fp8_qk8":
                roots = {c["name"].split("/")[0] for c in cells}
                for suffix, count in ((".q_enc", 8), (".k_enc", 8), (".mac", 64)):
                    need(sum(k.endswith(suffix) for k in roots) == count, "array instance count")

            need(sum(v for k, v in primitives.items() if k.startswith("DSP")) == int(row["DSP"]), "DSP primitives")
            need(sum(v for k, v in primitives.items() if k.startswith("FD")) == int(row["FF"]), "FF primitives")
            print(dut, "reopen", {k: row[k] for k in ("LUT", "FF", "DSP", "WNS", "WHS", "routed")}, file=sys.stderr)
        rows.append(row)
    for key in RES + TIMING:
        need(rows[-1][key] == rows[-2][key], f"physopt/reopen changed {key}")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", nargs="?", type=Path, default=BASE/"physical/evidence")
    ap.add_argument("--tops", nargs="+", choices=list(DUTS), default=list(DUTS))
    ap.add_argument("--array", action="store_true", help="inspect the separately implemented QK8 path")
    args = ap.parse_args()
    if args.array:
        manifest, sources, runner = "array_source.sha256", "rtl/array.f", "physical/run_array.sh"
        args.tops = ["fp8_qk8"]
    else:
        manifest, sources, runner = "source.sha256", "rtl/synth.f", "physical/run.sh"
    src = files((args.directory/manifest).read_text())
    expected = {sources, "physical/design.xdc", "physical/ooc.tcl", runner}
    expected.update((BASE/sources).read_text().splitlines())
    need(set(src) == expected, "source list")
    for item, h in src.items():
        need(digest((BASE/item).read_bytes()) == h, f"changed {item}")
    rows = []
    for dut in args.tops:
        with tarfile.open(args.directory/(dut+".tar.gz"), "r:gz") as archive:
            rows.extend(inspect(archive, dut))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    print("PASS_FP8_OOC", len(rows), "stage reports", file=sys.stderr)


if __name__ == "__main__":
    main()
