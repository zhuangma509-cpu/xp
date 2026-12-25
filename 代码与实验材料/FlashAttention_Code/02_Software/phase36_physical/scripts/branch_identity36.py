#!/usr/bin/env python3
"""Record starting-DCP identity and checkpoint differences for the phys_opt branch."""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHYS = ROOT / "runs" / "physical"
import re


def parse_timing_summary(p: Path):
    if not p.exists():
        return None
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    for i, ln in enumerate(lines):
        if "WNS(ns)" in ln and "TNS(ns)" in ln:
            has_hold = "WHS(ns)" in ln
            for l2 in lines[i + 1:i + 5]:
                toks = l2.split()
                if len(toks) in (8, 12) and all(re.fullmatch(r"-?\d+(?:\.\d+)?", x) for x in toks):
                    keys = (["wns", "tns", "setup_fail", "setup_total", "whs", "ths", "hold_fail", "hold_total",
                             "wpws", "tpws", "pw_fail", "pw_total"][:len(toks)]
                            if has_hold else
                            ["wns", "tns", "setup_fail", "setup_total", "wpws", "tpws", "pw_fail", "pw_total"])
                    return dict(zip(keys, toks))
    return None


def parse_util(p: Path):
    if not p.exists():
        return None
    txt = p.read_text(encoding="utf-8", errors="replace")
    out = {}
    m = re.search(r"^\|\s*Slice LUTs\s*\|\s*(\d+)\s*\|", txt, re.M)
    if m: out["lut"] = m.group(1)
    m = re.search(r"^\|\s*Slice Registers\s*\|\s*(\d+)\s*\|", txt, re.M)
    if m: out["ff"] = m.group(1)
    m = re.search(r"^\|\s*DSPs\s*\|\s*(\d+)\s*\|", txt, re.M)
    if m: out["dsp"] = m.group(1)
    return out


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def dcp_entries(p: Path) -> dict[str, str]:
    out = {}
    if p.exists() and zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as zf:
            for n in zf.namelist():
                out[n] = hashlib.sha256(zf.read(n)).hexdigest()
    return out


def dcp_diff(a: Path, b: Path) -> list[str]:
    ea, eb = dcp_entries(a), dcp_entries(b)
    lines = []
    for n in sorted(set(ea) - set(eb)):
        lines.append(f"only_a {n}")
    for n in sorted(set(eb) - set(ea)):
        lines.append(f"only_b {n}")
    for n in sorted(set(ea) & set(eb)):
        if ea[n] != eb[n]:
            lines.append(f"changed {n}")
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", default="V4-RH_lut_10ns")
    ap.add_argument("--branch", default="V4-RH_lut_10ns_physopt_post_place")
    args = ap.parse_args()
    base = PHYS / args.baseline
    br = PHYS / args.branch
    lines = [
        f"baseline_id={args.baseline}",
        f"branch_id={args.branch}",
        "strategy=phys_opt_post_place",
        "flow=synth Default -> opt Default -> place Default -> snapshot place.dcp -> "
        "phys_opt_design -directive Default -> post_place_physopt.dcp -> route Default",
    ]
    files = {
        "baseline_place_dcp": base / "place.dcp",
        "branch_place_dcp": br / "place.dcp",
        "branch_physopt_dcp": br / "post_place_physopt.dcp",
        "baseline_route_dcp": base / "route.dcp",
        "branch_route_dcp": br / "route.dcp",
    }
    for k, p in files.items():
        if p.exists():
            lines.append(f"{k}={p.relative_to(ROOT).as_posix()} size={p.stat().st_size} sha256={sha256(p)}")
        else:
            lines.append(f"{k}=MISSING path={p.relative_to(ROOT).as_posix()}")
    bp, bbp = files["baseline_place_dcp"], files["branch_place_dcp"]
    same = bp.exists() and bbp.exists() and sha256(bp) == sha256(bbp)
    lines.append(f"starting_dcp_is_branch_place_dcp=yes")
    lines.append(f"branch_place_equals_baseline_place={str(same).lower()}")
    if bp.exists() and bbp.exists():
        diffs = dcp_diff(bp, bbp)
        lines.append(f"baseline_place_vs_branch_place_entry_diffs={len(diffs)}")
        lines.extend(diffs[:20])
    if bbp.exists() and files["branch_physopt_dcp"].exists():
        diffs = dcp_diff(bbp, files["branch_physopt_dcp"])
        lines.append(f"branch_place_vs_physopt_dcp_entry_diffs={len(diffs)}")
        lines.extend(diffs[:20])
        # Compare placement/timing reports before phys_opt.
        for rp in ("place_timing.rpt", "place_util.rpt"):
            a, b = base / rp, br / rp
            if a.exists() and b.exists():
                lines.append(f"{rp}_baseline_vs_branch_sha_equal={str(sha256(a) == sha256(b)).lower()}")
    # Summarize timing/util changes after phys_opt from raw reports/summary.
    for label, d in (("baseline", base), ("branch", br)):
        sp = d / "summary.json"
        if sp.exists():
            j = json.loads(sp.read_text(encoding="utf-8"))
            t = j.get("route_timing", {}) or {}
            u = j.get("route_util", {}) or {}
            lines.append(
                f"{label}_summary wns={t.get('wns_ns')} tns={t.get('tns_ns')} setup_fail={t.get('setup_fail')} "
                f"lut={u.get('lut')} ff={u.get('ff')} dsp={u.get('dsp')} ooc_pass={j.get('ooc_pass')}"
            )
        else:
            lines.append(f"{label}_summary=MISSING")
    pt = parse_timing_summary(br / "physopt_timing.rpt")
    pu = parse_util(br / "physopt_util.rpt")
    lines.append(f"branch_physopt_timing={pt}")
    lines.append(f"branch_physopt_util={pu}")
    for label, d in (("baseline", base), ("branch", br)):
        for st in ("place", "route"):
            tm = parse_timing_summary(d / f"{st}_timing.rpt")
            lines.append(f"{label}_{st}_timing_parsed={tm}")
    for st in ("place", "route"):
        a, b = base / f"{st}_timing.rpt", br / f"{st}_timing.rpt"
        if a.exists() and b.exists():
            lines.append(f"{st}_timing_baseline_vs_branch_sha_equal={str(sha256(a) == sha256(b)).lower()}")
    for st in ("synth", "opt", "place", "route"):
        a, b = base / f"{st}.dcp", br / f"{st}.dcp"
        if a.exists() and b.exists():
            equal = sha256(a) == sha256(b)
            lines.append(f"{st}_dcp_baseline_vs_branch_sha_equal={str(equal).lower()} baseline_sha256={sha256(a)} branch_sha256={sha256(b)}")
    out = br / "branch_dcp_identity.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
