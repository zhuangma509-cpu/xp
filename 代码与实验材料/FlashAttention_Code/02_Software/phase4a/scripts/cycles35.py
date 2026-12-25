#!/usr/bin/env python3
"""Phase-3.5 cycle attribution from saved per-cycle CSV/trace/summary evidence.

Writes reports/cycles.csv (long form, CSV-aligned cycles) and reports/cycles35.md.
Trace.txt timestamps use the pre-increment tb_cycle value; they are normalized
by +1 here so they match the 1-based cycle numbers in cycles.csv/summary/bus.
"""
import csv
import hashlib
import sys
from collections import Counter, OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs" / "extra" / "cycles"
REPORTS = ROOT / "reports"

CONFIGS = [
    ("V0", 0, 1, 1), ("V0", 1, 1, 1),
    ("V1", 0, 1, 1), ("V1", 1, 1, 1),
    ("V2", 0, 1, 1), ("V2", 1, 1, 1),
    ("V3", 0, 0, 0), ("V3", 0, 0, 1), ("V3", 0, 1, 0), ("V3", 0, 1, 1),
    ("V3", 1, 0, 0), ("V3", 1, 0, 1), ("V3", 1, 1, 0), ("V3", 1, 1, 1),
]
QUERY_GROUPS = [
    ("Q0", 6, 37, 0, 0), ("K0_qb0", 39, 70, 1, 0), ("V0_qb0", 74, 105, 2, 0),
    ("K1_qb0", 153, 184, 1, 1), ("V1_qb0", 285, 316, 2, 1), ("Q1", 344, 375, 0, 1),
    ("K0_qb1", 377, 408, 1, 0), ("V0_qb1", 569, 600, 2, 0),
    ("K1_qb1", 648, 679, 1, 1), ("V1_qb1", 780, 811, 2, 1),
]
# Canonical loader episode labels are assigned in dispatch order; timing differs by version.
LOAD_LABELS = ["Q0", "K0_qb0", "V0_qb0", "K1_qb0", "V1_qb0",
               "Q1", "K0_qb1", "V0_qb1", "K1_qb1", "V1_qb1"]
LOAD_META = {
    "Q0": (0, 0, "qb0"), "K0_qb0": (0, 1, "qb0"), "V0_qb0": (0, 2, "qb0"),
    "K1_qb0": (1, 1, "qb0"), "V1_qb0": (1, 2, "qb0"),
    "Q1": (1, 0, "qb1"), "K0_qb1": (0, 1, "qb1"), "V0_qb1": (0, 2, "qb1"),
    "K1_qb1": (1, 1, "qb1"), "V1_qb1": (1, 2, "qb1"),
}
STATE_NAMES = {
    0: "IDLE", 1: "CLEAR", 2: "LSTART", 3: "GRP_START", 4: "WAIT_Q",
    5: "WAIT_A", 6: "QK_CMD", 7: "QK_STREAM", 8: "QK_COLLECT",
    9: "QK_FINISH", 10: "SM_START", 11: "SM_SEND", 12: "SM_WAIT",
    13: "SM_FINISH", 14: "PV_PREP", 15: "PV_CMD", 16: "PV_STREAM",
    17: "PV_COLLECT", 18: "PV_FINISH", 19: "GROUP_WAIT", 20: "FINAL_WAIT",
}
CSV_HEADER = [
    "version", "exp", "prefetch", "cross", "query_group", "block", "phase",
    "event", "first_cycle", "last_cycle", "inclusive_cycles", "count",
    "notes", "evidence_path",
]


def read_summary(path):
    kv = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    return kv


def read_cycles(path):
    rows = []
    with path.open(newline="", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows


def read_trace(path):
    ev = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        w = line.split()
        if not w or w[0].startswith("#"):
            continue
        tag = w[0]
        cyc = int(w[1]) + 1  # normalize to cycles.csv 1-based cycle numbers
        ev.setdefault(tag, []).append((cyc, w[2:]))
    return ev


def runs_of(rows, predicate):
    out = []
    cur = None
    for r in rows:
        c = int(r["cycle"])
        if predicate(r):
            if cur is not None and c == cur[1] + 1:
                cur[1] = c
                cur[2] += 1
            else:
                if cur is not None:
                    out.append(tuple(cur))
                cur = [c, c, 1]
        else:
            if cur is not None:
                out.append(tuple(cur))
                cur = None
    if cur is not None:
        out.append(tuple(cur))
    return out


def add_row(rows, meta, qb, blk, phase, event, first, last, count, notes, evpath):
    if first is None or last is None:
        return
    inclusive = last - first + 1
    rows.append({
        "version": meta["version"], "exp": meta["exp"],
        "prefetch": meta["prefetch"], "cross": meta["cross"],
        "query_group": qb, "block": blk, "phase": phase, "event": event,
        "first_cycle": first, "last_cycle": last,
        "inclusive_cycles": inclusive, "count": count,
        "notes": notes, "evidence_path": evpath,
    })


def analyze_config(version, exp, prefetch, cross):
    cid = f"{version}_e{exp}p{prefetch}c{cross}"
    base = RUNS / cid / "build"
    meta = {"id": cid, "version": version, "exp": exp,
            "prefetch": prefetch, "cross": cross}
    cyc_path = base / "cycles.csv"
    sum_path = base / "summary.txt"
    tr_path = base / "trace.txt"
    bus_path = base / "bus_trace.csv"
    rows = read_cycles(cyc_path)
    summary = read_summary(sum_path)
    trace = read_trace(tr_path)
    cyc_rel = f"runs/extra/cycles/{cid}/build/cycles.csv"
    tr_rel = f"runs/extra/cycles/{cid}/build/trace.txt"
    sum_rel = f"runs/extra/cycles/{cid}/build/summary.txt"
    out = []

    meta.update({
        "cycles": int(summary["cycles"]),
        "done_cycle": int(summary["done_cycle"]),
        "first_write": int(summary["first_write_cycle"]),
        "last_write": int(summary["last_write_cycle"]),
        "wait_cycles": int(summary["wait_cycles"]),
        "bank_wait_cycles": int(summary["bank_wait_cycles"]),
        "prefetch_overlap": int(summary["prefetch_overlap_cycles"]),
        "fifo_peak": int(summary["fifo_peak"]),
        "status": summary.get("status", ""),
        "rows": len(rows),
        "summary": summary,
    })

    # --- loader episodes and request/grant accounting ---
    episodes = []
    active = False
    for r in rows:
        c = int(r["cycle"])
        if r["loader_loading"] == "1":
            k = (int(r["loader_kind"]), int(r["loader_blk"]))
            if not active or episodes[-1]["key"] != k or c != episodes[-1]["last"] + 1:
                episodes.append({"key": k, "first": c, "last": c, "req": 0,
                                 "grant": 0, "blocked": 0, "overlap_array": 0,
                                 "states": Counter(), "loader_beats": []})
            ep = episodes[-1]
            ep["last"] = c
            ep["req"] += 1
            if r["loader_ext_en"] == "255":
                ep["grant"] += 1
                ep["loader_beats"].append(c)
            if r["loader_ext_en"] != "255":
                ep["blocked"] += 1
            if r["array_busy"] == "1":
                ep["overlap_array"] += 1
            ep["states"][STATE_NAMES.get(int(r["state"]), r["state"])] += 1
            active = True
        else:
            active = False
    if len(episodes) != 10:
        raise RuntimeError(f"{cid}: expected 10 loader episodes, got {len(episodes)}")
    meta["episodes"] = {}
    for i, ep in enumerate(episodes):
        label = LOAD_LABELS[i]
        kb, kind, qb = LOAD_META[label]
        if ep["key"] != (kind, kb):
            raise RuntimeError(f"{cid}: episode {i} key {ep['key']} != {label} {(kind, kb)}")
        ep["label"] = label
        meta["episodes"][label] = ep
        notes = (f"kind={kind};blk={kb};requests={ep['req']};grants={ep['grant']};"
                 f"blocked={ep['blocked']};overlap_array={ep['overlap_array']};"
                 f"states=" + "/".join(f"{k}:{v}" for k, v in sorted(ep["states"].items())))
        add_row(out, meta, qb, f"kb{kb}", "load", f"load_{label}",
                ep["first"], ep["last"], ep["grant"], notes, cyc_rel)
    total_req = sum(ep["req"] for ep in episodes)
    total_grant = sum(ep["grant"] for ep in episodes)
    total_blocked = sum(ep["blocked"] for ep in episodes)
    total_ov = sum(ep["overlap_array"] for ep in episodes)
    all_states = Counter()
    for ep in episodes:
        all_states.update(ep["states"])
    meta["loader_totals"] = (total_req, total_grant, total_blocked, total_ov)
    add_row(out, meta, "all", "all", "load", "loader_totals",
            min(ep["first"] for ep in episodes), max(ep["last"] for ep in episodes),
            total_grant,
            f"requests={total_req};grants={total_grant};blocked={total_blocked};"
            f"overlap_array={total_ov};states=" +
            "/".join(f"{k}:{v}" for k, v in sorted(all_states.items())), cyc_rel)

    # --- state spans per transaction/group/block ---
    state_runs = []
    prev_st = None
    for r in rows:
        st = int(r["state"])
        c = int(r["cycle"])
        qb = int(r["qb"])
        kb = int(r["kb"])
        if prev_st is None or st != prev_st[0] or qb != prev_st[1] or kb != prev_st[2] or c != prev_st[3] + 1:
            state_runs.append([st, qb, kb, c, c, 1])
        else:
            state_runs[-1][4] = c
            state_runs[-1][5] += 1
        prev_st = (st, qb, kb, c)
    meta["state_runs"] = state_runs

    def state_runs_of(st, qb=None, kb=None):
        res = []
        for st0, q0, k0, a, b, n in state_runs:
            if st0 == st and (qb is None or q0 == qb) and (kb is None or k0 == kb):
                res.append((a, b, n, q0, k0))
        return res

    for qb in (0, 1):
        gname = f"qb{qb}"
        # wait_q / group_wait / group start
        for a, b, n, q0, k0 in state_runs_of(4, qb):
            add_row(out, meta, gname, f"kb{k0}", "wait", "WAIT_Q", a, b, n,
                    f"state=WAIT_Q;kb={k0}", cyc_rel)
        for a, b, n, q0, k0 in state_runs_of(3, qb):
            add_row(out, meta, gname, f"kb{k0}", "fsm", "GRP_START", a, b, n,
                    "state=GRP_START", cyc_rel)
        for a, b, n, q0, k0 in state_runs_of(19, qb):
            add_row(out, meta, gname, "all", "wait", "GROUP_WAIT", a, b, n,
                    "state=GROUP_WAIT;counted_by_wait_cycles", cyc_rel)
        if state_runs_of(20, qb):
            for a, b, n, q0, k0 in state_runs_of(20, qb):
                add_row(out, meta, gname, "all", "wait", "FINAL_WAIT", a, b, n,
                        "state=FINAL_WAIT;counted_by_wait_cycles", cyc_rel)
        for kb in (0, 1):
            bname = f"kb{kb}"
            for a, b, n, q0, k0 in state_runs_of(5, qb, kb):
                add_row(out, meta, gname, bname, "wait", "WAIT_A", a, b, n,
                        f"state=WAIT_A;kb={kb}", cyc_rel)
            for a, b, n, q0, k0 in state_runs_of(14, qb, kb):
                add_row(out, meta, gname, bname, "wait", "PV_PREP", a, b, n,
                        f"state=PV_PREP;kb={kb}", cyc_rel)
            # QK block span QK_CMD..QK_FINISH
            qk = [x for x in state_runs if x[1] == qb and x[2] == kb and x[0] in (6, 7, 8, 9)]
            if qk:
                add_row(out, meta, gname, bname, "fsm", "QK_span", qk[0][3], qk[-1][4],
                        sum(x[5] for x in qk), "states=QK_CMD..QK_FINISH", cyc_rel)
            sm = [x for x in state_runs if x[1] == qb and x[2] == kb and x[0] in (10, 11, 12, 13)]
            if sm:
                add_row(out, meta, gname, bname, "fsm", "SM_block_span", sm[0][3], sm[-1][4],
                        sum(x[5] for x in sm), "states=SM_START..SM_FINISH", cyc_rel)
            pv = [x for x in state_runs if x[1] == qb and x[2] == kb and x[0] in (14, 15, 16, 17, 18)]
            if pv:
                add_row(out, meta, gname, bname, "fsm", "PV_block_span", pv[0][3], pv[-1][4],
                        sum(x[5] for x in pv), "states=PV_PREP..PV_FINISH", cyc_rel)

    # --- handshakes from cycles.csv ---
    qk_hs = [r for r in rows if r["state"] == "8" and r["array_row_valid"] == "1" and r["array_row_ready"] == "1"]
    for qb in (0, 1):
        for kb in (0, 1):
            cs = [int(r["cycle"]) for r in qk_hs if int(r["qb"]) == qb and int(r["kb"]) == kb]
            if cs:
                add_row(out, meta, f"qb{qb}", f"kb{kb}", "qk", "qk_row_accept",
                        cs[0], cs[-1], len(cs),
                        "handshake=array_row_valid&array_row_ready;rows=8", cyc_rel)
                add_row(out, meta, f"qb{qb}", f"kb{kb}", "reduce", "reduce_complete",
                        cs[-1], cs[-1], 1,
                        "last(qk_row_accept);early reduction tree max captured", cyc_rel)
    sm_hs = [r for r in rows if r["sm_out_valid"] == "1" and r["sm_out_ready"] == "1"]
    for qb in (0, 1):
        for kb in (0, 1):
            cs = [int(r["cycle"]) for r in sm_hs if int(r["qb"]) == qb and int(r["kb"]) == kb]
            if cs:
                add_row(out, meta, f"qb{qb}", f"kb{kb}", "sm", "alpha_P_commit",
                        cs[0], cs[-1], len(cs),
                        "handshake=sm_out_valid&sm_out_ready;rows=8", cyc_rel)

    # --- trace milestones ---
    for qb in (0, 1):
        gname = f"qb{qb}"
        for kb in (0, 1):
            bname = f"kb{kb}"
            pv = [c for c, f in trace.get("PV", []) if int(f[0]) == qb and int(f[1]) == kb]
            if pv:
                add_row(out, meta, gname, bname, "pv", "pv_result", pv[0], pv[-1],
                        len(pv), "trace PV;f0..3 x rows0..7;csv_aligned=trace+1", tr_rel)
        for tag, phase, event in (("D", "denom", "D_denominator"),
                                  ("INV", "recip", "INV_reciprocal")):
            cs = [c for c, f in trace.get(tag, []) if int(f[0]) == qb]
            if cs:
                add_row(out, meta, gname, "all", phase, event, cs[0], cs[-1], len(cs),
                        f"trace {tag};csv_aligned=trace+1", tr_rel)
        mg = [c for c, f in trace.get("MG", []) if int(f[0]) == qb]
        if mg:
            add_row(out, meta, gname, "all", "history", "history_merge_MG",
                    mg[0], mg[-1], len(mg), "trace MG;32 per qb;csv_aligned=trace+1", tr_rel)
        corr = [(c, int(f[1])) for c, f in trace.get("CORR", []) if int(f[0]) == qb]
        if corr:
            cc = [x[0] for x in corr]
            add_row(out, meta, gname, "all", "corr", "corr_event_CORR",
                    cc[0], cc[-1], len(cc),
                    "trace CORR;matches wr_grant cycles;csv_aligned=trace+1", tr_rel)
            for ff in range(4):
                fc = [c for c, f in corr if f == ff]
                if fc:
                    add_row(out, meta, gname, "all", "corr", f"corr_batch_f{ff}",
                            fc[0], fc[-1], len(fc),
                            f"f={ff};rows0..7;batch_span={fc[-1]-fc[0]}", tr_rel)
            starts = [min(c for c, f in corr if f == ff) for ff in range(4)]
            add_row(out, meta, gname, "all", "corr", "corr_batch_spacing",
                    starts[0], starts[-1], len(starts),
                    "first_cycle_per_f=" + "/".join(str(x) for x in starts) +
                    ";spacing=" + "/".join(str(b - a) for a, b in zip(starts, starts[1:])), tr_rel)
        # VPU result modes from cycles.csv, grouped by qb column
        for mode, phase, event in (("1", "vpu", "vpu_U_out_mode1"),
                                   ("2", "est", "est_out_mode2"),
                                   ("3", "corr", "corr_out_mode3")):
            cs = [int(r["cycle"]) for r in rows
                  if r["vpu_out_valid"] == "1" and r["vpu_out_mode"] == mode and int(r["qb"]) == qb]
            if cs:
                add_row(out, meta, gname, "all", phase, event, cs[0], cs[-1], len(cs),
                        f"vpu_out_valid&mode={mode}", cyc_rel)
        # writes per qb
        wcs = [int(r["cycle"]) for r in rows if r["wr_grant"] == "1" and int(r["wr_qb"]) == qb]
        if wcs:
            add_row(out, meta, gname, "all", "write", "first_write", wcs[0], wcs[0], 1,
                    "wr_grant;first of 32 beats", cyc_rel)
            add_row(out, meta, gname, "all", "write", "last_write", wcs[-1], wcs[-1], 1,
                    "wr_grant;last of 32 beats", cyc_rel)
    # overall transaction rows
    add_row(out, meta, "all", "all", "transaction", "start_accept", 1, 1, 1,
            "cycle1=posedge sampling start=1;state_sampled=IDLE", cyc_rel)
    add_row(out, meta, "all", "all", "transaction", "first_write_txn",
            meta["first_write"], meta["first_write"], 1, "summary.first_write_cycle", sum_rel)
    add_row(out, meta, "all", "all", "transaction", "last_write_txn",
            meta["last_write"], meta["last_write"], 1, "summary.last_write_cycle", sum_rel)
    add_row(out, meta, "all", "all", "transaction", "done", meta["cycles"], meta["cycles"], 1,
            "summary.cycles;done sampled at final cycle;state=FINAL_WAIT", sum_rel)

    # --- derived analysis helpers ---
    decomp = {}
    for qb in (0, 1):
        for kb in (0, 1):
            wq = state_runs_of(4, qb, kb)
            wa = state_runs_of(5, qb, kb)
            pp = state_runs_of(14, qb, kb)
            decomp[(qb, kb)] = {
                "wait_q": sum(x[2] for x in wq),
                "wait_a": sum(x[2] for x in wa),
                "pv_prep": sum(x[2] for x in pp),
            }
    meta["decomp"] = decomp
    meta["trace"] = trace
    meta["bus_path"] = bus_path
    return meta, out


def fmt_runs(runs):
    return ",".join(f"{a}-{b}({n})" for a, b, n, *_ in runs) if runs else "-"


def write_markdown(metas, all_rows):
    by_id = {m["id"]: m for m in metas}
    L = []
    L.append("# Phase 3.5 周期归因报告（实测逐拍证据）\n")
    L.append("本报告由 `scripts/cycles35.py` 从已保存的逐拍 `cycles.csv`、`trace.txt`、`summary.txt`、`bus_trace.csv` 自动生成；明细见 `reports/cycles.csv`。所有数字均为仿真实测，不对未运行配置外推。\n")
    L.append("## 1. 采样沿与周期编号口径\n")
    L.append("- 测试台在复位释放后、`start` 拉高前的负沿准备输入；**第 1 拍（cycle=1）对应 `start=1` 被采样、核心仍处 IDLE 的上升沿**。`cycles.csv` 在上升沿用非阻塞赋值前的信号并以 `tb_cycle+1` 记为 1 起始周期；因此行 `N` 是第 `N` 个采样上升沿结束后紧邻的状态/信号观察值。")
    L.append("- `trace.txt` 中的时间戳是 `tb_cycle`（比 CSV 小 1）；本报告与 `reports/cycles.csv` 统一按 `trace+1` 归一化，归一化后 CORR 时间戳与 `wr_grant`/总线写拍逐拍一致，可用于对照。QK 行接收采用 `cycles.csv` 中 `array_row_valid&&array_row_ready` 实际握手拍（`ev_qk`/trace 事件在下一采样沿寄存输出）。")
    L.append("- `done` 出现在最终行 `state=FINAL_WAIT`、`cycles=done_cycle` 的采样拍；每拍均按上升沿采样。关键窗口 VCD 由同一 TB 的 `+VCD_START/+VCD_END` 按 `tb_cycle` 窗口导出，文件与校验见第 7 节。\n")

    L.append("## 2. 四版本 P=C=1 总周期与旧 `wait_cycles` 口径\n")
    L.append("| 版本 | E0 cycles | E1 cycles | first_write | last_write | wait_cycles | GROUP_WAIT(两段) | FINAL_WAIT | bank_wait_cycles | prefetch_overlap |")
    L.append("|---|---:|---:|---:|---:|---:|---|---:|---:|---:|")
    for v in ("V0", "V1", "V2", "V3"):
        m0 = by_id[f"{v}_e0p1c1"]
        m1 = by_id[f"{v}_e1p1c1"]
        gw = [x for x in m0["state_runs"] if x[0] == 19]
        fw = [x for x in m0["state_runs"] if x[0] == 20]
        gws = "+".join(str(x[4] - x[3] + 1) for x in gw)
        L.append(f"| {v} | {m0['cycles']} | {m1['cycles']} | {m0['first_write']} | {m0['last_write']} | "
                 f"{m0['wait_cycles']} | {gws} | {sum(x[5] for x in fw)} | {m0['bank_wait_cycles']} | {m0['prefetch_overlap']} |")
    L.append("")
    L.append("- 实测 V0=1229 → V3=1059，减少 170 拍（13.83%），同频周期比 1229/1059≈1.1605。**任务书提到的历史 1360 拍不是本工作区 V0 的实测基线**；本报告只把实测 1229→1059 的 170 拍归因给 Phase 3.5（V1/V2 各段见第 4、5 节），不把 1360−1059=301 拍归因给本阶段。")
    L.append("- `wait_cycles` 的精确定义是 `state==ST_GROUP_WAIT || state==ST_FINAL_WAIT` 的拍数：V0=116+116+1=233；V1/V2/V3=71+71+1=143。**它不是纯访存等待**：两个 `ST_GROUP_WAIT` 区间主要是核心等待后端归一化/历史修正/输出写排空，区间内有大量 VPU/EST/CORR/外部写活动；且该区间内没有 loader 读请求。以 V0 第 0 组为例，`GROUP_WAIT` 533–648（116 拍）中历史修正 CORR/写拍 546–647 连续占 102 拍；V1 同窗 533–603（71 拍）中 CORR/写拍 547–602 占 56 拍。")
    L.append("- `bank_wait_cycles` 分解为 `WAIT_Q + WAIT_A + PV_PREP(非末步)`（计数器条件 `state==ST_WAIT_Q||WAIT_A||(PV_PREP && step!=2)`）。P1C1 四版均为 79 = 启动 Q0/K0 暴露等待（WAIT_Q 35 拍含末拍状态边界、WAIT_A 36 拍）+ 4 个块固定 PV_PREP 非末步 8 拍。\n")

    L.append("## 3. 两个 Query 组关键里程碑并排（E0，P=C=1；E1 周期与里程碑一致）\n")
    L.append("下表的周期均为 CSV 对齐周期；`a–b` 表示首末拍，`n` 为事件/握手次数。`load` 列出各输入矩阵真实读拍区间（每矩阵 32 拍）；`QK接` 为阵列行握手；`归约完` 为第 8 行归约最大捕获拍（等同 `reduce_complete`）；`α/P` 为 8 行 P 写回握手；`PV` 为 trace PV 结果；`D/INV` 为分母/倒数事件；`MG` 为历史合并 trace；`EST`/`CORR` 为 VPU mode2/mode3 输出；`写` 为外部输出写拍。")
    L.append("")
    L.append("| 版本 | 组 | QK接 | 归约完 | α/P | PV | D | INV | MG | EST | CORR | 首写 | 末写 | GROUP_WAIT | done |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for v in ("V0", "V1", "V2", "V3"):
        m = by_id[f"{v}_e0p1c1"]
        for qb in (0, 1):
            def tr_rng(tag):
                cs = [c for c, f in m["trace"].get(tag, []) if int(f[0]) == qb]
                return f"{cs[0]}–{cs[-1]}" if cs else "-"
            def ev_rng(phase, event):
                rr = [r for r in all_rows if str(r["version"]) == v and int(r["exp"]) == 0 and
                      int(r["prefetch"]) == 1 and int(r["cross"]) == 1 and
                      r["query_group"] == f"qb{qb}" and r["phase"] == phase and r["event"] == event]
                if not rr:
                    return "-"
                return f"{rr[0]['first_cycle']}–{rr[0]['last_cycle']}({rr[0]['count']})"
            gw = [x for x in m["state_runs"] if x[0] == 19 and x[1] == qb]
            gw_s = f"{gw[0][3]}–{gw[0][4]}={gw[0][5]}" if gw else "-"
            wr = [int(r["cycle"]) for r in read_cycles(RUNS / m["id"] / "build" / "cycles.csv")
                  if r["wr_grant"] == "1" and int(r["wr_qb"]) == qb]
            L.append(f"| {v} | qb{qb} | {ev_rng('qk','qk_row_accept')} | "
                     f"{ev_rng('reduce','reduce_complete')} | {ev_rng('sm','alpha_P_commit')} | "
                     f"{tr_rng('PV')} | {tr_rng('D')} | {tr_rng('INV')} | {tr_rng('MG')} | "
                     f"{ev_rng('est','est_out_mode2')} | {ev_rng('corr','corr_out_mode3')} | "
                     f"{wr[0] if wr else '-'} | {wr[-1] if wr else '-'} | {gw_s} | {m['cycles']} |")
    L.append("")
    L.append("每组的矩阵加载区间（CSV 周期，32 拍/矩阵，正常模式 320 请求=320 授权、阻塞 0）见 `reports/cycles.csv` 的 `phase=load` 行。V0/V1 的 loader 时序相同；V2/V3 P1C1 的 loader 时序也逐拍相同（V2/V3 仅 cache 存储实现不同，周期一致）。\n")

    L.append("## 4. V0→V1 的 −90 拍：全部来自后端历史修正/输出写排空（每组 −45）\n")
    L.append("V0 与 V1 在 cycle 4–532（第 0 组全部 QK/SM/PV 到第二次 `PV_FINISH`）逐状态同拍；差异出现在 `ST_GROUP_WAIT` 内 CORR 批次到外部写的排空。V1 只替换 `p3_backend.v` 为调度版 `p3_backend_sched.v`，把每个 `f` 的 8 行修正批次间隔从 29 拍压到 16 拍。\n")
    L.append("| 版本 | 组 | CORR/写首拍 | CORR/写末拍 | 4 个 f 批首拍 | 批间隔 | 组内写跨度(末−首) | GROUP_WAIT | 下一组 GRP_START |")
    L.append("|---|---|---:|---:|---|---:|---:|---:|---:|")
    for v, exp_v in (("V0", 0), ("V1", 1)):
        m = by_id[f"{v}_e0p1c1"]
        rows = read_cycles(RUNS / m["id"] / "build" / "cycles.csv")
        for qb in (0, 1):
            cr = [c for c, f in m["trace"]["CORR"] if int(f[0]) == qb]
            starts = [min(c for c, f in m["trace"]["CORR"] if int(f[0]) == qb and int(f[1]) == ff)
                      for ff in range(4)]
            gw = [x for x in m["state_runs"] if x[0] == 19 and x[1] == qb]
            nxt = [x[3] for x in m["state_runs"] if x[0] == 3 and x[1] == qb + 1]
            L.append(f"| {v} | qb{qb} | {cr[0]} | {cr[-1]} | {','.join(map(str, starts))} | "
                     f"{'/'.join(str(b-a) for a,b in zip(starts,starts[1:]))} | {cr[-1]-cr[0]} | "
                     f"{gw[0][3]}–{gw[0][4]}({gw[0][5]}) | {nxt[0] if nxt else '-'} |")
    L.append("")
    L.append("- 组 0：首写由 546→547（+1），末写由 647→602（−45），`GROUP_WAIT` 116→71（−45），组 1 的 `GRP_START` 649→604（−45）。组 1 内部同样从首写偏移起再缩短 45 拍（相对本组起点末写跨度 −45），使 `GROUP_WAIT` 仍 116→71。")
    L.append("- 两组共 −90 拍全部落在“最后一拍 CORR 输出写入完成”这一关键区间；V1 之后所有状态/波形与 V0 逐拍同构平移。V0→V1 不是通过重叠两个模块省拍相加，而是只压缩了这两段真实排空区间。\n")

    L.append("## 5. V1→V2 的 −80 拍：全部来自四个 8 行 Softmax 块区间的缩短\n")
    L.append("V1 与 V2 的 QK、PV、后端与等待状态时长一致；V2 用块级 `opt_sm`/`opt_exp_lane`（`P35_BLOCK_SM`）替换逐行 `softmax_frontend`/`exp8_row`。逐块 `SM_START..SM_FINISH` 实际缩短：\n")
    L.append("| 组 | 块 kb | V1 SM 区间 | V1 拍数 | V2 SM 区间 | V2 拍数 | 缩短 |")
    L.append("|---|---|---|---:|---|---:|---:|")
    tot = 0
    for qb in (0, 1):
        for kb in (0, 1):
            vals = []
            for v in ("V1", "V2"):
                m = by_id[f"{v}_e0p1c1"]
                sm = [x for x in m["state_runs"] if x[1] == qb and x[2] == kb and x[0] in (10, 11, 12, 13)]
                vals.append((sm[0][3], sm[-1][4], sum(x[5] for x in sm)))
            d = vals[0][2] - vals[1][2]
            tot += d
            L.append(f"| qb{qb} | {kb} | {vals[0][0]}–{vals[0][1]} | {vals[0][2]} | "
                     f"{vals[1][0]}–{vals[1][1]} | {vals[1][2]} | −{d} |")
    L.append(f"| **合计** | | | | | | **−{tot}** |")
    L.append("")
    L.append("- 第一/三块（kb=0）V1 为 34 拍（逐行 SM_SEND/SM_WAIT 8 次，其中 3 拍等待行），V2 为 17 拍（1 拍 go + 14 拍块级等待 + start/finish），各 −17；第二/四块（kb=1）V1 因行间等待加长到 40 拍（4 次 5 拍等待），V2 仍 17 拍，各 −23。四块合计 −17−23−17−23=−80，与总周期 1139→1059 完全一致。")
    L.append("- 其余状态（PV_PREP 固定 3 拍、PV 每块 134 拍、GROUP_WAIT 71 拍、后端 CORR 批间隔 16 拍）V1/V2 一致，未把重叠模块缩短量重复相加。\n")

    L.append("## 6. V3 的 P（预取）与 C（跨组 Q 预取）开关交互（E0；E1 数值一致）\n")
    L.append("P=1 表示在当前块 `ST_QK_CMD` 提前载入 V、在 `ST_PV_CMD` 第 0 个 f 提前载入下一块 K（与计算/写回后台重叠）；P=0 延迟到 `ST_QK_FINISH`/`ST_PV_FINISH` 才发起加载。C=1 表示在 qb0、kb1 的 `ST_QK_FINISH` 后提前发 Q1 与下一组 K0；C=0 在下一组 `ST_GRP_START` 才发。\n")
    L.append("| P | C | cycles | Δ vs P1C1 | bank_wait | prefetch_overlap | WAIT_Q 合计 | WAIT_A 合计 | PV_PREP 状态合计 | first_write | last_write | group1 GRP_START |")
    L.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    base = by_id["V3_e0p1c1"]
    for p, c in ((0, 0), (0, 1), (1, 0), (1, 1)):
        m = by_id[f"V3_e0p{p}c{c}"]
        wq = sum(x[5] for x in m["state_runs"] if x[0] == 4)
        wa = sum(x[5] for x in m["state_runs"] if x[0] == 5)
        pp = sum(x[5] for x in m["state_runs"] if x[0] == 14)
        g1 = [x[3] for x in m["state_runs"] if x[0] == 3 and x[1] == 1]
        L.append(f"| {p} | {c} | {m['cycles']} | {m['cycles']-base['cycles']:+d} | {m['bank_wait_cycles']} | "
                 f"{m['prefetch_overlap']} | {wq} | {wa} | {pp} | {m['first_write']} | {m['last_write']} | "
                 f"{g1[0] if g1 else '-'} |")
    L.append("")
    L.append("**P 的 −126 拍（P=0 相对 P=1，C 固定时恒为 +126；两组各 +63）**：")
    L.append("- P=0 使每块 V 加载（32 拍）从 `QK_CMD` 推迟到 `QK_FINISH` 后发起：它仍与 SM 块有重叠（每块 V 加载前段与 SM_SEND/SM_WAIT 并行，非关键），但 `PV_PREP` 需要等 V 缓存就绪，4 个块的 `PV_PREP` 均由 3 拍拉长为 18 拍，每块关键路径 +15 拍，共 +60 拍。")
    L.append("- P=0 使每个组的第二块（kb=1）K 加载从 `PV_CMD` f0 推迟到 `PV_FINISH` 后发起：该 32 拍加载落在第二块的 `WAIT_A` 中完全暴露，2 个组的 `WAIT_A` 从 1 拍变为 34 拍，每组 +33 拍，共 +66 拍。")
    L.append("- 小计 60+66=126 = V3 P0C1(1185)−P1C1(1059) = P0C0(1250)−P1C0(1124)。P=0 的 V 加载与 SM 有后台重叠，所以不能把“V 加载 32 拍×4”全算成新增暴露；真正新增的关键路径暴露是 PV_PREP 的 15×4 与第二块 WAIT_A 的 33×2。\n")
    L.append("**C 的 −65 拍（C=0 相对 C=1，P 固定时恒为 +65）**：")
    L.append("- C=0 时组 1 的 Q1 与下一组 K0 都在 `GRP_START` 后串行加载：Q1 32 拍导致组 1 `WAIT_Q` 从 1 拍变 34 拍（+33），随后 K0 32 拍导致组 1 `WAIT_A` 从 1 拍变 33 拍（+32，该块首次加载状态计 33 拍）。合计 +65。")
    L.append("- C=1 时这两次 32 拍加载在组 0 的 kb1 末段后台提前完成（例如 P1C1 加载 c344–375、c377–408，期间组 0 仍在 PV/写回），组 1 `WAIT_Q`/`WAIT_A` 均只占 1 拍状态边界，组 0 周期不受影响，组 1 及之后整体提前 65 拍。")
    L.append("- 开关交互：周期增量严格可加，126+65=191，1059+191=1250；在 C=0/1 两种情况下 P 增量均为 126，在 P=0/1 两种情况下 C 增量均为 65。`bank_wait_cycles` 也从 79 分别加到 205、144、270，同样可加。**但后台重叠计数 `prefetch_overlap` 不可加**：P0C0=0、P0C1=59、P1C0=188、P1C1=230（188+59=247≠230），因为 P/C 改变加载发起时刻后，loader 拍与 `array_busy` 的重叠位置不同；它是背景并行程度的观测量，不是可相加的周期节省量。\n")
    L.append("**请求/授权/阻塞/后台重叠/关键暴露汇总（V3 P/C，另含 V0/V1/V2 P1C1）**：")
    L.append("| 配置 | loader 请求拍 | 真实外部读授权拍 | 阻塞拍 | 与 array_busy 重叠拍 | 关键暴露增量 vs P1C1 |")
    L.append("|---|---:|---:|---:|---:|---|")
    for cid in ("V0_e0p1c1", "V1_e0p1c1", "V2_e0p1c1",
                "V3_e0p0c0", "V3_e0p0c1", "V3_e0p1c0", "V3_e0p1c1"):
        m = by_id[cid]
        req, grant, blocked, ov = m["loader_totals"]
        if cid == "V3_e0p0c0":
            note = "启动 Q/K 67 暴露 + P 126 + C 65"
        elif cid == "V3_e0p0c1":
            note = "启动 Q/K 暴露 + P 126"
        elif cid == "V3_e0p1c0":
            note = "启动 Q/K 暴露 + C 65"
        elif cid.startswith("V3"):
            note = "仅启动 Q/K 暴露 + 固定 PV_PREP 流水"
        else:
            note = "同基线的启动 Q/K 暴露；正常无阻塞"
        L.append(f"| {cid} | {req} | {grant} | {blocked} | {ov} | {note} |")
    L.append("")
    L.append("- 正常 sample 下所有配置 320 个 loader 请求拍均获 320 个外部读授权（64 Q +128 K +128 V，每拍 8 字），阻塞=0；`array_busy` 重叠只是后台并行，不等于关键路径缩短。V0/V1 的 overlap=210、V2/V3 P1C1=230 的差异来自 SM 块缩短使 K/V 预取相对 PV 的位置移动，并不表示 V1→V2 省了 20 拍（实际省 80 拍来自第 5 节四个 SM 块）。\n")

    L.append("## 7. 关键窗口波形与原始证据索引\n")
    L.append("| 窗口文件（相对 `runs/extra/cycles/windows/`） | 大小(B) | SHA-256(前16) | 用途 |")
    L.append("|---|---:|---|---|")
    desc = {
        "V0_e0p1c1_qk_sm_pv_early_200_380.vcd": "V0 早段 QK/SM/PV 交接与逐行 SM 握手",
        "V0_e0p1c1_corr_writes_540_620.vcd": "V0 组0 CORR 29拍批间隔与外部写",
        "V3_e0p1c1_load_qk_sm_pv_1_215.vcd": "V3 加载/QK/SM/PV 首块与预取重叠",
        "V3_e0p1c1_block1_d_inv_merge_corr_320_535.vcd": "V3 组0 第二块 D/INV/MG/CORR",
        "V3_e0p1c1_corr_start_writes_495_560.vcd": "V3 CORR 16拍批间隔与首写",
        "V3_e0p1c1_last_write_done_1000_1060.vcd": "V3 末写与 done",
    }
    wdir = RUNS / "windows"
    for p in sorted(wdir.glob("*.vcd")):
        h = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        L.append(f"| {p.name} | {p.stat().st_size} | {h} | {desc.get(p.name, '')} |")
    L.append("")
    L.append("- 每配置逐拍 CSV、trace、summary、bus_trace 均在 `runs/extra/cycles/<version>_e<exp>p<pref>c<cross>/build/`；14 个配置分别为 V0/V1/V2 的 E0/E1 P1C1 与 V3 的 E0/E1 全部 4 种 P/C 组合（与 `reports/cycles.csv` 一致）。")
    L.append("- 本报告与 `reports/cycles.csv` 的逐拍数据只来自 `runs/extra/cycles/` 中实际交付的仿真输出；`runs/extra/cycles/cycles_runs.json` 记录每项运行命令、返回码与日志路径。\n")
    return "\n".join(L) + "\n"


def main():
    all_rows = []
    metas = []
    for cfg in CONFIGS:
        meta, rows = analyze_config(*cfg)
        metas.append(meta)
        all_rows.extend(rows)
    REPORTS.mkdir(exist_ok=True)
    csv_path = REPORTS / "cycles.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_HEADER)
        w.writeheader()
        for r in all_rows:
            w.writerow(r)
    md = write_markdown(metas, all_rows)
    (REPORTS / "cycles35.md").write_text(md, encoding="utf-8", errors="replace")
    print(f"wrote {csv_path} rows={len(all_rows)} configs={len(metas)}")
    print(f"wrote {REPORTS / 'cycles35.md'}")
    # concise sanity check
    for m in metas:
        print(f"{m['id']}: cycles={m['cycles']} wait={m['wait_cycles']} bank={m['bank_wait_cycles']} "
              f"loader_req/grant/blocked/ov={m['loader_totals']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
