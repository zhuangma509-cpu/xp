#!/usr/bin/env python3
"""Parse the 16 V4-RH per-cycle traces into cycle flags, accounting, and critical windows.

All counts are derived only from the raw cycles.csv / bus_trace.csv / trace.txt
files.  The V4-RH manifest and phase36 matrix are used only for cross-checks.
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
PKG = Path(__file__).resolve().parents[2]
TRACES = PKG / "evidence" / "traces"
MATRIX = PKG / "evidence" / "phase36" / "phase36_matrix.csv"
RESULTS = PKG / "results"

STATE_NAMES = {
    0: "ST_IDLE", 1: "ST_CLEAR", 2: "ST_LSTART", 3: "ST_GRP_START",
    4: "ST_WAIT_Q", 5: "ST_WAIT_A", 6: "ST_QK_CMD", 7: "ST_QK_STREAM",
    8: "ST_QK_COLLECT", 9: "ST_QK_FINISH", 10: "ST_SM_START",
    11: "ST_SM_SEND", 12: "ST_SM_WAIT", 13: "ST_SM_FINISH",
    14: "ST_PV_PREP", 15: "ST_PV_CMD", 16: "ST_PV_STREAM",
    17: "ST_PV_COLLECT", 18: "ST_PV_FINISH", 19: "ST_GROUP_WAIT",
    20: "ST_FINAL_WAIT",
}
QK_STATES = {6, 7, 8, 9}
SM_STATES = {10, 11, 12, 13}
PV_STATES = {14, 15, 16, 17, 18}
REGION = {0: "q", 1: "k", 2: "v", 3: "o"}


def I(v, base=10):
    return int(v, base)


def collect_runs():
    runs = []
    for d in sorted((TRACES / "existing").iterdir()):
        if (d / "cycles.csv").exists():
            runs.append((d, "phase36_existing_diff_pair"))
    for d in sorted((TRACES / "supp").iterdir()):
        b = d / "build"
        if (b / "cycles.csv").exists():
            runs.append((b, "phase5_supplemental_icarus"))
    out = []
    for d, origin in runs:
        name = d.parent.name if d.name == "build" else d.name
        import re
        m = re.search(r"e(\d)p(\d)c(\d)_(normal|stress)", name)
        if not m:
            raise SystemExit("bad run name " + name)
        e, p, c, profile = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
        out.append(dict(dir=d, origin=origin, exp=e, prefetch=p, cross=c, profile=profile,
                        stress=1 if profile == "stress" else 0,
                        run_id=f"V4-RH_e{e}p{p}c{c}_{profile}"))
    out.sort(key=lambda r: (r["exp"], r["prefetch"], r["cross"], r["profile"]))
    if len(out) != 16:
        raise SystemExit(f"expected 16 runs, found {len(out)}")
    return out


def load_matrix():
    rows = list(csv.DictReader(MATRIX.open(newline="")))
    m = {}
    for r in rows:
        if r["version"] == "V4-RH" and r["sim"] == "icarus" and r["case"] == "sample":
            key = (int(r["exp"]), int(r["prefetch"]), int(r["cross"]), r["profile"])
            m[key] = r
    return m


def parse_run(run, matrix):
    d = run["dir"]
    cycles = list(csv.DictReader((d / "cycles.csv").open(newline="")))
    bus = list(csv.DictReader((d / "bus_trace.csv").open(newline="")))
    T = len(cycles)
    if [I(r["cycle"]) for r in cycles] != list(range(1, T + 1)):
        raise SystemExit(f"non-sequential cycles in {run['run_id']}")
    if [I(r["cycle"]) for r in bus] != list(range(1, T + 1)):
        raise SystemExit(f"bus cycles mismatch in {run['run_id']}")

    bus_by_cyc = {}
    for b in bus:
        cyc = I(b["cycle"])
        en = I(b["en"], 16) != 0
        wr = I(b["wr_mode"]) if b["wr_mode"] in ("0", "1") else 0
        addr0 = I(b["addr0"]) if en else -1
        if en:
            region = REGION[addr0 // 512]
            # lanes should each carry one 16-bit word in the beat; validate 8 lanes
            if not (I(b["en"], 16) == 0xFF):
                raise SystemExit(f"partial bus enable in {run['run_id']} cycle {cyc}")
            if wr == 0 and region == "o":
                raise SystemExit("read from O region")
            if wr == 1 and region != "o":
                raise SystemExit("write outside O region")
        else:
            region = ""
        bus_by_cyc[cyc] = dict(active=en, read=(en and wr == 0), write=(en and wr == 1),
                               region=region, addr0=addr0)

    # per-cycle flags and totals
    totals = Counter()
    flags = []
    errors = Counter()
    max_fifo = max_reserved = max_corr = 0
    sm_active_cyc = 0
    vpu_active_cyc = 0
    inter = Counter()
    state_cycles = Counter()
    prev_window = None

    for row in cycles:
        cyc = I(row["cycle"])
        b = bus_by_cyc[cyc]
        st = I(row["state"])
        state_cycles[st] += 1
        v = {k: I(row[k]) for k in [
            "qb", "kb", "pv_f", "array_busy", "array_in_valid", "array_in_ready",
            "array_row_valid", "array_row_ready", "loader_loading", "loader_ext_en",
            "loader_beat", "loader_kind", "loader_blk", "wr_grant", "wr_mode", "wr_qb",
            "wr_f", "wr_row", "wr_addr", "fifo_count", "fifo_reserved", "corr_inflight",
            "out_valid", "out_ready", "sm_start", "sm_ready", "sm_out_valid",
            "sm_out_ready", "vpu_in_valid", "vpu_in_ready", "vpu_out_valid",
            "vpu_out_mode", "array_pause", "stress_row_hold", "stress_sm_hold",
            "stress_wh_block", "ev_qk", "ev_sm", "ev_pv", "ev_d", "ev_inv", "ev_merge",
            "ev_corr"]}
        A = bool(v["array_busy"])
        M = b["active"]
        in_fire = bool(v["array_in_valid"] and v["array_in_ready"])
        row_fire = bool(v["array_row_valid"] and v["array_row_ready"])
        out_fire = bool(v["out_valid"] and v["out_ready"])
        sm_start_fire = bool(v["sm_start"] and v["sm_ready"])
        sm_out_fire = bool(v["sm_out_valid"] and v["sm_out_ready"])
        vpu_in_fire = bool(v["vpu_in_valid"] and v["vpu_in_ready"])
        SM = bool(v["sm_start"] or v["sm_out_valid"])
        VPU = bool(v["vpu_in_valid"] or v["vpu_out_valid"])
        cell = ("A_M" if A and M else "A_notM" if A else "notA_M" if M else "notA_notM")
        if A:
            totals["array_busy_cycles"] += 1
        for c in ["array_in_valid", "array_in_ready", "array_row_valid", "array_row_ready",
                  "loader_loading", "loader_ext_en", "loader_beat", "wr_grant",
                  "out_valid", "out_ready", "sm_start", "sm_ready", "sm_out_valid",
                  "sm_out_ready", "vpu_in_valid", "vpu_in_ready", "vpu_out_valid",
                  "array_pause", "stress_row_hold", "stress_sm_hold", "stress_wh_block",
                  "ev_qk", "ev_sm", "ev_pv", "ev_d", "ev_inv", "ev_merge", "ev_corr"]:
            if v[c]:
                totals[c + "_cycles"] += 1
        for nm, val in [("array_in_fire", in_fire), ("array_row_fire", row_fire),
                        ("out_fire", out_fire), ("sm_start_fire", sm_start_fire),
                        ("sm_out_fire", sm_out_fire), ("vpu_in_fire", vpu_in_fire)]:
            if val:
                totals[nm] += 1
        totals[cell] += 1
        if b["read"]:
            totals["bus_read_beats"] += 1
            totals["bus_read_" + b["region"] + "_beats"] += 1
        if b["write"]:
            totals["bus_write_beats"] += 1
            totals["bus_write_" + b["region"] + "_beats"] += 1
        if b["active"]:
            totals["bus_beats_total"] += 1
        if v["loader_ext_en"] and b["read"]:
            totals["loader_ext_with_busread_cycles"] += 1
        if v["loader_ext_en"] and not b["read"]:
            totals["loader_ext_ty_without_busread_cycles"] += 1
        if v["loader_loading"] and not v["loader_ext_en"]:
            totals["loader_loading_without_ext_cycles"] += 1
        if v["wr_grant"] and b["write"]:
            totals["wr_grant_with_buswrite_cycles"] += 1
        if v["wr_grant"] and not b["write"]:
            totals["wr_grant_ty_without_buswrite_cycles"] += 1
        if v["loader_ext_en"] and v["wr_grant"]:
            totals["loader_and_write_request_same_cycle"] += 1
        if v["array_in_valid"] and not v["array_in_ready"]:
            totals["array_in_valid_not_ready_cycles"] += 1
        if v["array_row_valid"] and not v["array_row_ready"]:
            totals["array_row_valid_not_ready_cycles"] += 1
        if v["out_valid"] and not v["out_ready"]:
            totals["out_valid_not_ready_cycles"] += 1
        if SM:
            sm_active_cyc += 1
        if VPU:
            vpu_active_cyc += 1
        for nm, val in [("A_SM", A and SM), ("A_VPU", A and VPU), ("M_SM", M and SM),
                        ("M_VPU", M and VPU), ("SM_VPU", SM and VPU),
                        ("A_M_SM", A and M and SM), ("A_M_VPU", A and M and VPU),
                        ("array_busy_and_sm_out_valid", A and bool(v["sm_out_valid"])),
                        ("array_busy_and_vpu_in_valid", A and bool(v["vpu_in_valid"]))]:
            if val:
                inter[nm] += 1
        max_fifo = max(max_fifo, v["fifo_count"])
        max_reserved = max(max_reserved, v["fifo_reserved"])
        max_corr = max(max_corr, v["corr_inflight"])
        for k in row:
            if k.startswith("err_") and I(row[k]):
                errors[k] += 1
        flags.append(dict(
            source_id=f"P5_TRACE_{run['run_id']}", run_id=run["run_id"],
            version="V4-RH", exp=run["exp"], prefetch=run["prefetch"], cross=run["cross"],
            profile=run["profile"], cycle=cyc, state=st, state_name=STATE_NAMES[st],
            qb=v["qb"], kb=v["kb"], pv_f=v["pv_f"], array_busy=int(A), bus_active=int(M),
            bus_read=int(bool(b["read"])), bus_write=int(bool(b["write"])),
            bus_region=b["region"], array_in_valid=v["array_in_valid"],
            array_in_ready=v["array_in_ready"], array_in_fire=int(in_fire),
            array_row_valid=v["array_row_valid"], array_row_ready=v["array_row_ready"],
            array_row_fire=int(row_fire), out_valid=v["out_valid"], out_ready=v["out_ready"],
            out_fire=int(out_fire), sm_start=v["sm_start"], sm_ready=v["sm_ready"],
            sm_start_fire=int(sm_start_fire), sm_out_valid=v["sm_out_valid"],
            sm_out_ready=v["sm_out_ready"], sm_out_fire=int(sm_out_fire),
            sm_active=int(SM), vpu_in_valid=v["vpu_in_valid"],
            vpu_in_ready=v["vpu_in_ready"], vpu_in_fire=int(vpu_in_fire),
            vpu_out_valid=v["vpu_out_valid"], vpu_out_mode=v["vpu_out_mode"],
            vpu_active=int(VPU), loader_loading=v["loader_loading"],
            loader_ext_en=v["loader_ext_en"], wr_grant=v["wr_grant"], wr_mode=v["wr_mode"],
            fifo_count=v["fifo_count"], fifo_reserved=v["fifo_reserved"],
            corr_inflight=v["corr_inflight"], array_pause=v["array_pause"],
            stress_row_hold=v["stress_row_hold"], stress_sm_hold=v["stress_sm_hold"],
            stress_wh_block=v["stress_wh_block"], ev_qk=v["ev_qk"], ev_sm=v["ev_sm"],
            ev_pv=v["ev_pv"], ev_d=v["ev_d"], ev_inv=v["ev_inv"], ev_merge=v["ev_merge"],
            ev_corr=v["ev_corr"], A_M=int(cell == "A_M"),
            A_notM=int(cell == "A_notM"), notA_M=int(cell == "notA_M"),
            notA_notM=int(cell == "notA_notM"), any_error=int(any(
                I(row[k]) for k in row if k.startswith("err_")))))

    # matrix cross-check
    mx = matrix[(run["exp"], run["prefetch"], run["cross"], run["profile"])]
    checks = {
        "matrix_status": mx["status"],
        "matrix_cycles": I(mx["cycles"]),
        "cycles_match_matrix": T == I(mx["cycles"]),
        "read_q_match": totals["bus_read_q_beats"] == I(mx["read_q"]),
        "read_k_match": totals["bus_read_k_beats"] == I(mx["read_k"]),
        "read_v_match": totals["bus_read_v_beats"] == I(mx["read_v"]),
        "writes_match": totals["bus_write_o_beats"] == I(mx["writes"]),
        "logic_unique_words": 4 * 512,
        "logic_unique_bytes": 4 * 512 * 2,
        "physical_beats": totals["bus_beats_total"],
        "physical_bytes": totals["bus_beats_total"] * 16,
        "physical_read_bytes": totals["bus_read_beats"] * 16,
        "physical_write_bytes": totals["bus_write_beats"] * 16,
        "mac_valid": 16384,
        "valid_mac_per_cycle": 16384.0 / T,
        "end_to_end_mac_util_vs_8x8_peak": 16384.0 / (64.0 * T),
        "array_busy_normalized_mac_per_cycle": 16384.0 / totals["array_busy_cycles"]
        if totals["array_busy_cycles"] else None,
        "array_busy_normalized_ratio_vs_8x8_peak": 16384.0 / (64.0 * totals["array_busy_cycles"])
        if totals["array_busy_cycles"] else None,
        "clock_period_ns_reference": 10.0,
        "time_us_at_10ns_reference": T * 10.0 / 1000.0,
        "note_time": "10ns is the passed V4-RH OOC period; time is not a board measurement",
    }
    acc = dict(
        source_id=f"P5_TRACE_{run['run_id']}", model_id="", run_id=run["run_id"],
        version="V4-RH", exp=run["exp"], prefetch=run["prefetch"], cross=run["cross"],
        profile=run["profile"], stress=run["stress"], T_cycles=T,
        cycle_first=1, cycle_last=T,
        bus_beats_total=totals["bus_beats_total"],
        bus_read_beats=totals["bus_read_beats"],
        bus_write_beats=totals["bus_write_beats"],
        bus_read_q_beats=totals["bus_read_q_beats"],
        bus_read_k_beats=totals["bus_read_k_beats"],
        bus_read_v_beats=totals["bus_read_v_beats"],
        bus_write_o_beats=totals["bus_write_o_beats"],
        logical_unique_words=4 * 512, logical_unique_bytes=4 * 512 * 2,
        physical_bytes=totals["bus_beats_total"] * 16,
        array_busy_cycles=totals["array_busy_cycles"],
        array_in_valid_cycles=totals["array_in_valid_cycles"],
        array_in_handshakes=totals["array_in_fire"],
        array_row_valid_cycles=totals["array_row_valid_cycles"],
        array_row_handshakes=totals["array_row_fire"],
        array_in_valid_not_ready_cycles=totals["array_in_valid_not_ready_cycles"],
        array_row_valid_not_ready_cycles=totals["array_row_valid_not_ready_cycles"],
        out_valid_cycles=totals["out_valid_cycles"],
        out_handshakes=totals["out_fire"],
        out_valid_not_ready_cycles=totals["out_valid_not_ready_cycles"],
        sm_start_handshakes=totals["sm_start_fire"],
        sm_start_cycles=totals["sm_start_cycles"],
        sm_ready_cycles=totals["sm_ready_cycles"],
        sm_out_valid_cycles=totals["sm_out_valid_cycles"],
        sm_out_ready_cycles=totals["sm_out_ready_cycles"],
        sm_out_handshakes=totals["sm_out_fire"],
        sm_active_cycles=sm_active_cyc,
        vpu_in_valid_cycles=totals["vpu_in_valid_cycles"],
        vpu_in_handshakes=totals["vpu_in_fire"],
        vpu_out_valid_cycles=totals["vpu_out_valid_cycles"],
        vpu_active_cycles=vpu_active_cyc,
        loader_loading_cycles=totals["loader_loading_cycles"],
        loader_ext_request_cycles=totals["loader_ext_en_cycles"],
        loader_ext_with_busread_cycles=totals["loader_ext_with_busread_cycles"],
        loader_ext_without_busread_cycles=totals["loader_ext_ty_without_busread_cycles"],
        loader_loading_without_ext_cycles=totals["loader_loading_without_ext_cycles"],
        wr_grant_cycles=totals["wr_grant_cycles"],
        wr_grant_with_buswrite_cycles=totals["wr_grant_with_buswrite_cycles"],
        wr_grant_without_buswrite_cycles=totals["wr_grant_ty_without_buswrite_cycles"],
        loader_and_write_request_same_cycle=totals["loader_and_write_request_same_cycle"],
        ev_qk_count=totals["ev_qk_cycles"], ev_sm_count=totals["ev_sm_cycles"],
        ev_pv_count=totals["ev_pv_cycles"], ev_d_count=totals["ev_d_cycles"],
        ev_inv_count=totals["ev_inv_cycles"], ev_merge_count=totals["ev_merge_cycles"],
        ev_corr_count=totals["ev_corr_cycles"],
        A_M=totals["A_M"], A_notM=totals["A_notM"], notA_M=totals["notA_M"],
        notA_notM=totals["notA_notM"],
        partition_sum=totals["A_M"] + totals["A_notM"] + totals["notA_M"] + totals["notA_notM"],
        A_SM=inter["A_SM"], A_VPU=inter["A_VPU"], M_SM=inter["M_SM"], M_VPU=inter["M_VPU"],
        SM_VPU=inter["SM_VPU"], A_M_SM=inter["A_M_SM"], A_M_VPU=inter["A_M_VPU"],
        A_and_sm_out_valid=inter["array_busy_and_sm_out_valid"],
        A_and_vpu_in_valid=inter["array_busy_and_vpu_in_valid"],
        array_pause_cycles=totals["array_pause_cycles"],
        stress_row_hold_cycles=totals["stress_row_hold_cycles"],
        stress_sm_hold_cycles=totals["stress_sm_hold_cycles"],
        stress_wh_block_cycles=totals["stress_wh_block_cycles"],
        max_fifo_count=max_fifo, max_fifo_reserved=max_reserved,
        max_corr_inflight=max_corr,
        error_cycles=sum(errors.values()),
        wait_q_cycles=state_cycles[4], wait_a_cycles=state_cycles[5],
        qk_state_cycles=sum(state_cycles[s] for s in QK_STATES),
        sm_state_cycles=sum(state_cycles[s] for s in SM_STATES),
        pv_state_cycles=sum(state_cycles[s] for s in PV_STATES),
        group_wait_cycles=state_cycles[19], final_wait_cycles=state_cycles[20],
        valid_mac=16384,
        valid_mac_per_cycle=16384.0 / T,
        end_to_end_mac_util=16384.0 / (64.0 * T),
        array_busy_normalized_mac_per_cycle=16384.0 / totals["array_busy_cycles"],
        array_busy_normalized_mac_ratio=16384.0 / (64.0 * totals["array_busy_cycles"]),
        time_us_at_10ns=T * 10.0 / 1000.0,
        source_origin=run["origin"],
    )
    acc.update(checks)
    return acc, flags, state_cycles, errors, bus_by_cyc


def build_windows(run, cycles, bus_by_cyc):
    by_cyc = {I(r["cycle"]): r for r in cycles}
    T = len(cycles)
    windows = []

    def find_span(pred):
        spans = []
        cur = []
        for r in cycles:
            if pred(r):
                cur.append(r)
            else:
                if cur:
                    spans.append(cur)
                    cur = []
        if cur:
            spans.append(cur)
        return spans

    # QK spans grouped by (qb,kb) from state set
    for wtype, states in [("qk_block", QK_STATES), ("sm_block", SM_STATES)]:
        for span in find_span(lambda r: I(r["state"]) in states):
            qb = I(span[0]["qb"]); kb = I(span[0]["kb"])
            if any(I(r["qb"]) != qb or I(r["kb"]) != kb for r in span):
                raise SystemExit("mixed qb/kb in span")
            windows.append(dict(type=wtype, qb=qb, kb=kb, f="",
                                start=I(span[0]["cycle"]), end=I(span[-1]["cycle"]),
                                states=sorted(set(I(r["state"]) for r in span))))
    # PV spans per (qb,kb,f), using only states 14..18; pv_f column is stable inside a block
    for span in find_span(lambda r: I(r["state"]) in PV_STATES):
        for f in sorted(set(I(r["pv_f"]) for r in span)):
            sub = [r for r in span if I(r["pv_f"]) == f]
            qb = I(sub[0]["qb"]); kb = I(sub[0]["kb"])
            windows.append(dict(type="pv_feature", qb=qb, kb=kb, f=f,
                                start=I(sub[0]["cycle"]), end=I(sub[-1]["cycle"]),
                                states=sorted(set(I(r["state"]) for r in sub))))
    windows.sort(key=lambda w: w["start"])
    # sanity: 4 QK + 4 SM + 16 PV windows, disjoint, covering qb/kb/f
    assert sum(w["type"] == "qk_block" for w in windows) == 4
    assert sum(w["type"] == "sm_block" for w in windows) == 4
    assert sum(w["type"] == "pv_feature" for w in windows) == 16

    out = []
    prev_end = 0
    prev = None
    for w in windows:
        gap = list(range(prev_end + 1, w["start"]))
        stc = Counter(I(by_cyc[c]["state"]) for c in gap)
        b_read = sum(1 for c in gap if bus_by_cyc[c]["read"])
        b_write = sum(1 for c in gap if bus_by_cyc[c]["write"])
        gap_out = sum(1 for c in gap if I(by_cyc[c]["out_valid"]) and I(by_cyc[c]["out_ready"]))
        gap_corr = sum(1 for c in gap if I(by_cyc[c]["ev_corr"]))
        gap_loader = sum(1 for c in gap if I(by_cyc[c]["loader_loading"]))
        gap_pause = sum(1 for c in gap if I(by_cyc[c]["array_pause"]))
        gap_hold = sum(1 for c in gap if I(by_cyc[c]["stress_row_hold"])
                       or I(by_cyc[c]["stress_sm_hold"]))
        if not gap:
            reason = "no_gap_dependency_ready_back_to_back"
        else:
            parts = []
            if stc[4] or stc[5]:
                parts.append(f"wait_q={stc[4]},wait_a={stc[5]}")
            if stc[19]:
                parts.append(f"group_wait={stc[19]}")
            if stc[20]:
                parts.append(f"final_wait={stc[20]}")
            if stc[3]:
                parts.append(f"grp_start={stc[3]}")
            if stc[0] or stc[1] or stc[2]:
                parts.append(f"startup_idle_clear_lstart={stc[0]+stc[1]+stc[2]}")
            other = {STATE_NAMES[s]: n for s, n in stc.items()
                     if s not in (0, 1, 2, 3, 4, 5, 19, 20)}
            if other:
                parts.append("other=" + ",".join(f"{k}:{v}" for k, v in sorted(other.items())))
            parts.append(f"gap_loader_loading={gap_loader},gap_bus_read={b_read},"
                         f"gap_bus_write={b_write},gap_out_fire={gap_out},gap_ev_corr={gap_corr}")
            if gap_pause:
                parts.append(f"array_pause={gap_pause}")
            if gap_hold:
                parts.append(f"stress_hold={gap_hold}")
            if stc[19] and not (stc[4] or stc[5]):
                reason = "backend_drain:" + ";".join(parts)
            elif stc[4] or stc[5]:
                reason = "wait_load_or_a:" + ";".join(parts)
            else:
                reason = "transition:" + ";".join(parts)
        # activity inside the window
        cyc_rows = [by_cyc[c] for c in range(w["start"], w["end"] + 1)]
        out.append(dict(
            source_id=f"P5_TRACE_{run['run_id']}", run_id=run["run_id"],
            version="V4-RH", exp=run["exp"], prefetch=run["prefetch"], cross=run["cross"],
            profile=run["profile"], window_type=w["type"], qb=w["qb"], kb=w["kb"],
            f=w["f"], start_cycle=w["start"], end_cycle=w["end"],
            inclusive_cycles=w["end"] - w["start"] + 1,
            state_sequence=">".join(
                STATE_NAMES[s] for s in sorted(w["states"])),
            prev_window_type=prev["type"] if prev else "start",
            prev_end_cycle=prev_end,
            gap_cycles=len(gap),
            gap_wait_q_cycles=stc[4], gap_wait_a_cycles=stc[5],
            gap_group_wait_cycles=stc[19], gap_final_wait_cycles=stc[20],
            gap_grp_start_cycles=stc[3],
            gap_loader_loading_cycles=gap_loader,
            gap_bus_read_beats=b_read, gap_bus_write_beats=b_write,
            gap_out_fire_cycles=gap_out, gap_ev_corr_cycles=gap_corr,
            gap_array_pause_cycles=gap_pause, gap_stress_hold_cycles=gap_hold,
            block_reason=reason,
            array_busy_cycles=sum(I(r["array_busy"]) for r in cyc_rows),
            array_in_handshakes=sum(1 for r in cyc_rows if I(r["array_in_valid"]) and I(r["array_in_ready"])),
            array_row_handshakes=sum(1 for r in cyc_rows if I(r["array_row_valid"]) and I(r["array_row_ready"])),
            bus_read_beats=sum(1 for c in range(w["start"], w["end"] + 1) if bus_by_cyc[c]["read"]),
            bus_write_beats=sum(1 for c in range(w["start"], w["end"] + 1) if bus_by_cyc[c]["write"]),
            sm_out_handshakes=sum(1 for r in cyc_rows if I(r["sm_out_valid"]) and I(r["sm_out_ready"])),
            ev_qk=sum(I(r["ev_qk"]) for r in cyc_rows),
            ev_sm=sum(I(r["ev_sm"]) for r in cyc_rows),
            ev_pv=sum(I(r["ev_pv"]) for r in cyc_rows),
        ))
        prev_end = w["end"]
        prev = w
    return out


def main():
    RESULTS.mkdir(parents=True, exist_ok=True)
    matrix = load_matrix()
    runs = collect_runs()
    accounting = []
    all_flags = []
    all_windows = []
    summary = {}
    for run in runs:
        d = run["dir"]
        cycles = list(csv.DictReader((d / "cycles.csv").open(newline="")))
        acc, flags, state_cycles, errors, bus_by_cyc = parse_run(run, matrix)
        wins = build_windows(run, cycles, bus_by_cyc)
        accounting.append(acc)
        all_flags.extend(flags)
        all_windows.extend(wins)
        summary[run["run_id"]] = dict(
            origin=run["origin"], T=acc["T_cycles"], bus_beats=acc["bus_beats_total"],
            read=acc["bus_read_beats"], write=acc["bus_write_beats"],
            array_busy=acc["array_busy_cycles"], input_hs=acc["array_in_handshakes"],
            row_hs=acc["array_row_handshakes"], ev_qk=acc["ev_qk_count"],
            ev_sm=acc["ev_sm_count"], ev_pv=acc["ev_pv_count"],
            cells=[acc["A_M"], acc["A_notM"], acc["notA_M"], acc["notA_notM"]],
            partition_ok=acc["partition_sum"] == acc["T_cycles"],
            matrix_cycles_ok=acc["cycles_match_matrix"],
            quarter_checks_ok=all([acc["read_q_match"], acc["read_k_match"],
                                   acc["read_v_match"], acc["writes_match"]]),
            errors=sum(errors.values()),
        )
    names_rows = list(accounting[0].keys())
    with (RESULTS / "cycle_accounting.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=names_rows)
        w.writeheader(); w.writerows(accounting)
    flag_fields = list(all_flags[0].keys())
    with (RESULTS / "cycle_flags.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=flag_fields)
        w.writeheader(); w.writerows(all_flags)
    win_fields = list(all_windows[0].keys())
    with (RESULTS / "critical_windows.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=win_fields)
        w.writeheader(); w.writerows(all_windows)

    # Checkpoint checks against taskbook section 2
    b = summary["V4-RH_e0p1c1_normal"]
    s = summary["V4-RH_e0p1c1_stress"]
    checkpoints = {
        "baseline_T_1059": b["T"] == 1059,
        "baseline_bus_beats_384": b["bus_beats"] == 384,
        "baseline_read_320_write_64": (b["read"], b["write"]) == (320, 64),
        "baseline_array_busy_696": b["array_busy"] == 696,
        "baseline_input_hs_256": b["input_hs"] == 256,
        "baseline_row_hs_160": b["row_hs"] == 160,
        "baseline_ev_qk_32_sm_32_pv_128": (b["ev_qk"], b["ev_sm"], b["ev_pv"]) == (32, 32, 128),
        "stress_T_1233": s["T"] == 1233,
        "stress_bus_beats_384": s["bus_beats"] == 384,
        "stress_read_320_write_64": (s["read"], s["write"]) == (320, 64),
        "stress_input_hs_256": s["input_hs"] == 256,
        "all16_quarter_checks": all(x["quarter_checks_ok"] for x in summary.values()),
        "all16_partitions": all(x["partition_ok"] for x in summary.values()),
        "all16_no_errors": all(x["errors"] == 0 for x in summary.values()),
    }
    if not all(checkpoints.values()):
        failed = [k for k, v in checkpoints.items() if not v]
        raise SystemExit("checkpoint failures: " + ",".join(failed))
    summary_doc = dict(
        tool="scripts/phase5/parse_traces.py",
        python=sys.version.split()[0],
        runs=summary, checkpoints=checkpoints,
        baseline_cells_explanation={
            "A_M": "array_busy=1 and physical bus beat (en=0xff) in same cycle",
            "A_notM": "array_busy=1, no physical bus beat",
            "notA_M": "array_busy=0, physical bus beat present",
            "notA_notM": "array_busy=0, no physical bus beat",
        },
        row_counts={"cycle_accounting": len(accounting),
                    "cycle_flags": len(all_flags),
                    "critical_windows": len(all_windows)},
    )
    (RESULTS / "trace_parse_summary.json").write_text(json.dumps(summary_doc, indent=2))
    print(json.dumps(checkpoints, indent=2))
    print("rows", summary_doc["row_counts"])
    for k in ["V4-RH_e0p1c1_normal", "V4-RH_e0p1c1_stress"]:
        a = [x for x in accounting if x["run_id"] == k][0]
        print(k, "T", a["T_cycles"], "bus", a["bus_beats_total"], "busy", a["array_busy_cycles"],
              "in", a["array_in_handshakes"], "row", a["array_row_handshakes"],
              "cells", a["A_M"], a["A_notM"], a["notA_M"], a["notA_notM"],
              "A_SM", a["A_SM"], "A_VPU", a["A_VPU"], "M_VPU", a["M_VPU"])


if __name__ == "__main__":
    main()
