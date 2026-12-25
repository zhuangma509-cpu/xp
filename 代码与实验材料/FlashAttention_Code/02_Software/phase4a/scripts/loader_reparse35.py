#!/usr/bin/env python3
"""Re-parse existing loader OOC report directories without rerunning Vivado."""
from __future__ import annotations
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import physical35 as P  # noqa: E402

def main() -> None:
    root = ROOT / "runs" / "physical_loader"
    for d in sorted(root.iterdir() if root.exists() else []):
        sp = d / "summary.json"
        if not sp.exists():
            continue
        s = json.loads(sp.read_text(encoding="utf-8"))
        rt = P.parse_timing_summary(d / "route_timing.rpt")
        chk = P.parse_check(d / "route_check.rpt")
        drc = P.parse_drc(d / "route_drc.rpt")
        rs = P.parse_route_status(d / "route_status.rpt")
        rt_ok = bool(rt.get("wns_ns") is not None and rt.get("whs_ns") is not None
                     and rt["wns_ns"] >= 0 and rt["whs_ns"] >= 0 and rt.get("tns_ns") == 0
                     and rt.get("ths_ns") == 0 and rt.get("setup_fail") == 0 and rt.get("hold_fail") == 0
                     and rt.get("wpws_ns") is not None and rt["wpws_ns"] >= 0 and rt.get("tpws_ns") == 0
                     and rt.get("pw_fail") == 0 and rt.get("timing_constraints_text", "").lower() == "timing constraints are met"
                     and rt.get("unconstrained_table_rows") == 0)
        rc = bool(s.get("stage_status", {}).get("route") == "OK" and rs.get("routable_nets") is not None
                  and rs.get("fully_routed_nets") == rs.get("routable_nets") and rs.get("routing_errors") == 0)
        ck_ok, ck_issues = P.check_timing_clean(chk)
        drcb = drc.get("drc_blocking")
        s.update({"route_status": rs, "route_timing": rt, "route_check": chk, "route_drc": drc,
                  "route_complete": rc, "route_timing_met": rt_ok, "route_check_clean": ck_ok,
                  "route_check_issues": ck_issues, "route_drc_blocking": drcb,
                  "ooc_pass": bool(rc and rt_ok and ck_ok and drcb == 0)})
        sp.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
        print(f"{d.name}: route_complete={rc} timing_met={rt_ok} check={ck_ok} drc_blocking={drcb} ooc_pass={s['ooc_pass']}")

if __name__ == "__main__":
    main()
