#!/usr/bin/env python3
"""Generate human-readable physical-implementation summaries from raw/parsed runs."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHYS = ROOT / "runs" / "physical"
LOADER = ROOT / "runs" / "physical_loader"
YOSYS = ROOT / "runs" / "physical" / "yosys_crosscheck"
BUDGETS = {"lut": 20800, "ff": 41600, "bram36_equiv": 50, "dsp": 90}


def val(v, empty="—"):
    if v is None or v == "":
        return empty
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def load_formal():
    out = []
    for sp in sorted(PHYS.glob("*/summary.json")):
        try:
            s = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if s.get("top") == "flash_attention_top" and "version" in s:
            out.append(s)
    return out


def load_loader():
    out = []
    for sp in sorted(LOADER.glob("*/summary.json")):
        try:
            s = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if s.get("top") == "phase2_loader":
            out.append(s)
    return out


def load_yosys():
    out = {}
    for sp in sorted(YOSYS.glob("*/summary.json")):
        try:
            s = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        out[s.get("tag", sp.parent.name)] = s
    return out


def stage_metrics(s, st):
    u = s.get(f"{st}_util", {}) or {}
    t = s.get(f"{st}_timing", {}) or {}
    ck = s.get(f"{st}_check", {}) or {}
    drc = s.get(f"{st}_drc", {}) or {}
    return u, t, ck, drc


def best_stage(s):
    for st in ("route", "place", "opt", "synth"):
        if s.get("stage_status_raw", {}).get(st) == "OK":
            return st
    return None


def mapping_row(s, st):
    return s.get(f"{st}_design_checks", {}) or {}


def yosys_lut_sum(post):
    return sum(int(post.get(f"LUT{i}", 0) or 0) for i in range(1, 7))


def make_physical_md(formal):
    lines = ["# Vivado 2018.1 OOC 物理实现汇总", "",
             "- 器件：`xc7a35tcpg236-1`，顶层：`flash_attention_top`，模式：`out_of_context`，固定层次 `-flatten_hierarchy none`，"
             "`opt_design/place_design/route_design -directive Default`，`general.maxThreads=4`。",
             "- 约束：单时钟 `clk`，周期按实验配置；全部非时钟输入与全部输出均设置 max/min 2.000 ns 边界延迟；未使用 false_path/multicycle/删端点。"
             "XDC 在 `synth_design` 前由 `read_xdc` 读入，综合后设置 `HD.CLK_SRC=BUFGCTRL_X0Y16`（32 个可用 BUFGCTRL 站点中固定选择，所有配置相同）。",
             "- 口径：OOC 把 402 位正式接口视作芯片内部边界；**不解决 xc7a35t cpg236 封装可用用户 IOB 不足的问题，也不代表上板成功或实测 Fmax**。",
             "- 通过判定：工具完成、`route_status` 显示所有 routable nets 全部布通且 routing_errors=0、"
             "setup/hold/pulse-width 的 WNS/WHS/WPWS≥0 且 TNS/THS/TPWS=0、`check_timing` 无未约束/无时钟等异常、DRC 无阻断项、无未解释未约束路径；"
             "本表将工具完成/布线完成/时序达标/OOC 口径通过分开记录。", ""]
    if not formal:
        lines += ["当前尚未有完成的正式整机物理实验摘要。", ""]
        return "\n".join(lines)
    lines += ["## 1. 各实验阶段结果（route 报告）", "",
              "| 实验 | 模式 | 周期(ns) | 阶段状态 | 工具完成 | 布线完成 | 时序达标 | OOC口径通过 | WNS(ns) | TNS(ns) | WHS(ns) | THS(ns) | WPWS(ns) | PW fail | 未约束端口检查 | DRC 阻断/告警 |",
              "|---|---|---:|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|"]
    for s in formal:
        st = "route" if s.get("stage_status_raw", {}).get("route") == "OK" else (best_stage(s) or "synth")
        u, t, ck, drc = stage_metrics(s, st)
        rc = s.get("stage_status_raw", {})
        tool_done = "是" if rc.get("route") == "OK" else ("阶段=" + st if best_stage(s) else "否")
        drc_b = drc.get("drc_blocking")
        drc_w = drc.get("drc_warning_total")
        drc_txt = f"{val(drc_b)}/{val(drc_w)}" if drc.get("drc_rules") else "—"
        lines.append(
            f"| {s.get('id')} | {'LUT' if s.get('exp') == 0 else 'BASE2'} | {val(s.get('period_ns'))} | {rc.get(st, 'NOT_RUN')} | {tool_done} | "
            f"{'是' if s.get('route_complete') else ('否' if rc.get('route') == 'OK' else '未到 route')} | "
            f"{'是' if s.get('route_timing_met') else ('否' if rc.get('route') == 'OK' else '未到 route')} | "
            f"{'是' if s.get('ooc_pass') else '否'} | {val(t.get('wns_ns'))} | {val(t.get('tns_ns'))} | {val(t.get('whs_ns'))} | "
            f"{val(t.get('ths_ns'))} | {val(t.get('wpws_ns'))} | {val(t.get('pw_fail'))} | {val(ck.get('unconstrained_max'))} | {drc_txt} |")
    lines += ["", "阶段状态列取自 `tcl_stage_result.txt`（synth/opt/place/route 与 NOT_RUN）；数值缺失保持空白/—，不填 0。"
              "DRC 中的 `CFGBVS-1`（缺配置 bank 电压属性）与 `RTSTAT-10`（无 routable load 的线网提示）在本 OOC 边界为 Warning；"
              "具体规则按各 run 的 `<stage>_drc.rpt` 分类记录。", ""]

    lines += ["## 2. 资源用量与预算余量（route，未布通则最后成功阶段）", "",
              "| 实验 | 统计阶段 | LUT | LUT 余量(20800) | LUTRAM | FF | FF 余量(41600) | BRAM36等效 | BRAM余量(50) | DSP | DSP余量(90) |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for s in formal:
        st = "route" if s.get("stage_status_raw", {}).get("route") == "OK" else (best_stage(s) or "synth")
        u, _, _, _ = stage_metrics(s, st)
        def m(k):
            v = u.get(k)
            return val(v), val(BUDGETS[k] - v) if v is not None else "—"
        lut, lm = m("lut"); ff, fm = m("ff"); br, bm = m("bram36_equiv"); dsp, dm = m("dsp")
        lines.append(f"| {s.get('id')} | {st} | {lut} | {lm} | {val(u.get('lutram'))} | {ff} | {fm} | {br} | {bm} | {dsp} | {dm} |")
    lines += ["", "Vivado 的 `LUT as Logic` 与 `LUT as Distributed RAM` 分开列在原始 `*_util.rpt`；上表 `lut` 为 `Slice LUTs`（含 LUT as Memory），"
              "`lutram` 为 `LUT as Distributed RAM`。超出预算的差值会显示为负数。", ""]

    lines += ["## 3. 综合/实现配置与结构复核（来自每个 run 的 `*_design_checks.txt`）", "",
              "| 实验 | 读取阶段 | 顶层端口数 | 输出位 | 输入位(非clk) | IOB buffer 单元 | clk 数/周期 | HD.CLK_SRC | systolic_array 实例 | mul35 实例 | DSP 总/阵列/VPU | RAM32M/RAM64M/RAM128X1D | RAMB18/36 | FDRE/FDCE | ROM LUT 单元(含非零 INIT) |",
              "|---|---|---:|---:|---:|---:|---|---|---:|---:|---|---:|---|---|---|"]
    for s in formal:
        for st in ("synth", "route"):
            mr = mapping_row(s, st)
            if not mr:
                continue
            if st == "route":
                mr0 = mapping_row(s, "synth")
                keys_cmp = ["dsp_total", "dsp_array", "dsp_vpu", "ram32m", "ramb18", "ramb36", "fdre", "fdce", "rom_lut_cells"]
                if mr0 and all(mr0.get(k) == mr.get(k) for k in keys_cmp):
                    continue
            lines.append(
                f"| {mr.get('tag') and s.get('id') or s.get('id')} | {st} | {val(mr.get('top_ports'))} | {val(mr.get('top_output_bits'))} | {val(mr.get('top_nonclk_input_bits'))} | {val(mr.get('io_buffer_cells'))} | "
                f"{val(mr.get('clk_count'))}/{val(mr.get('clk_period_ns'))} ns | {val(mr.get('hd_clk_src'))} | {val(mr.get('systolic_array_instances'))} | {val(mr.get('mul35_instances'))} | "
                f"{val(mr.get('dsp_total'))}/{val(mr.get('dsp_array'))}/{val(mr.get('dsp_vpu'))} | {val(mr.get('prim_RAM32M'))}/{val(mr.get('prim_RAM64M'))}/{val(mr.get('prim_RAM128X1D'))} | "
                f"{val(mr.get('prim_RAMB18E1'))}/{val(mr.get('prim_RAMB36E1'))} | {val(mr.get('prim_FDRE'))}/{val(mr.get('prim_FDCE'))} | {val(mr.get('rom_lut_cells'))} ({val((s.get(st + '_rom_init') or {}).get('rom_init_nonzero'))}) |")
    lines += ["", "所有 run 的 `io_buffer_cells` 应为 0（OOC 未插入 IBUF/OBUF），顶层业务端口保留；`params_bound` 由 `vivado.log` 中综合参数绑定行解析后写入 `reports/physical.csv` 的 notes。"
              "ROM 的 `INIT` 逐 LUT 记录在各 run 的 `<stage>_rom_init.tsv`，上表括号内为非零 INIT 的 LUT 数。", ""]

    loaders = load_loader()
    if loaders:
        lines += ["## 4. 独立 loader Vivado OOC 复核（Stage D/F 交叉核对）", "",
                  "| 实验 | 源文件 | 周期(ns) | 阶段 | 布线完成 | 时序达标 | OOC口径通过 | WNS/WHS/WPWS(ns) | LUT/LUTRAM/FF | RAM32M(util/check) | FDRE/FDCE | 说明 |",
                  "|---|---|---:|---|---|---|---|---|---|---|---|---|---|"]
        for s in loaders:
            rt = s.get("route_timing", {}) or {}
            ru = s.get("route_util", {}) or {}
            dc = ((s.get("stages") or {}).get("route") or {}).get("design_checks", {}) or {}
            lines.append(
                f"| {s.get('id')} | `{s.get('source')}` | {val(s.get('period_ns'))} | {s.get('stage_status', {}).get('route', 'NOT_RUN')} | "
                f"{'是' if s.get('route_complete') else '否'} | {'是' if s.get('route_timing_met') else '否'} | {'是' if s.get('ooc_pass') else '否'} | "
                f"{val(rt.get('wns_ns'))}/{val(rt.get('whs_ns'))}/{val(rt.get('wpws_ns'))} | {val(ru.get('lut'))}/{val(ru.get('lutram'))}/{val(ru.get('ff'))} | "
                f"{val(ru.get('ram32m'))}/{val(dc.get('prim_RAM32M'))} | {val(ru.get('raw_rows', {}).get('FDRE'))}/{val(ru.get('raw_rows', {}).get('FDCE'))} | "
                f"prim_RAM32M={val(dc.get('prim_RAM32M'))}, LUT_as_Distributed_RAM={val(ru.get('lutram'))} |")
        lines += ["", "loader 实验使用同一器件/时钟站点/2 ns 边界 XDC 口径，但顶层为 `phase2_loader`，仅作 V2 vs V3 cache 存储映射与资源交叉核对，不计入 12 个整机主实验，也不写入 25 列 `reports/physical.csv`。", ""]

    lines += ["## 5. 最差路径摘要（route，来自 `route_timing.rpt`/`route_paths_*.rpt`）", "",
              "| 实验 | WNS(ns) | Setup 起点 → 终点 | 逻辑级数 | 数据路径(ns) | 逻辑(ns/%) | 布线(ns/%) | Hold 起点 → 终点 | WHS(ns) |",
              "|---|---:|---|---:|---:|---|---|---:|---:|"]
    for s in formal:
        t = s.get("route_timing", {}) or {}
        if not t:
            continue
        p = f"{val(t.get('setup_from'))} → {val(t.get('setup_to'))}"
        hp = f"{val(t.get('hold_from'))} → {val(t.get('hold_to'))}"
        lines.append(f"| {s.get('id')} | {val(t.get('wns_ns'))} | {p} | {val(t.get('setup_levels'))} | {val(t.get('setup_data_delay_ns'))} | "
                     f"{val(t.get('setup_logic_delay_ns'))}/{val(t.get('setup_logic_pct'))}% | {val(t.get('setup_route_delay_ns'))}/{val(t.get('setup_route_pct'))}% | {hp} | {val(t.get('whs_ns'))} |")
    lines += ["", "完整各阶段（synth/opt/place/route）见 `reports/key_paths.csv` 与 `reports/key_path_comparison.md`；15 条最差 setup/hold 路径在各自 run 的 `<stage>_paths_max.rpt`/`<stage>_paths_min.rpt`。", ""]
    return "\n".join(lines)


def make_yosys_md(yosys, formal, loaders):
    lines = ["# Yosys 与 Vivado 映射交叉核对", "",
             "- Yosys 版本：0.33（WSL）；Vivado：2018.1。两者映射与 LUT 计数口径不同：Yosys `synth_xilinx -family xc7 -noiopad -noclkbuf` 输出 LUT1..LUT6 原语数量之和与 RAM32M/FF/DSP 原语数；"
             "Vivado `report_utilization` 的 Slice LUTs 等为打包后的利用率统计。**两工具结果分别报告，不取较小值合并**。",
             "- 所有 Yosys run 在 `flatten` 前做 `check` 与锁存/除法/取模断言；映射后再做 `check` 与 `$dlatch/$adlatch/$div/$mod/$divfloor/$modfloor` 断言。", ""]
    lines += ["## 1. 整机 P=C=1 映射（Yosys E0/E1，含 BASE2）", "",
              "| 配置 | rc | 预映射检查 | 映射后检查 | DSP48E1 | RAM32M | FDRE | FDCE | FDPE | LUT1..6 合计 | MUXF7/MUXF8 | CARRY4 | 日志 |",
              "|---|---:|---|---|---:|---:|---:|---:|---:|---:|---|---:|---|"]
    for tag in sorted(k for k in yosys if k.startswith("V")):
        s = yosys[tag]
        post = s.get("post_stats", {}) or {}
        lines.append(f"| {tag} | {s.get('rc')} | {'PASS' if s.get('premap_check_ok') else 'FAIL'} | {'PASS' if s.get('postmap_check_ok') else 'FAIL'} | "
                     f"{val(post.get('DSP48E1'), '0')} | {val(post.get('RAM32M'), '0')} | {val(post.get('FDRE'), '0')} | {val(post.get('FDCE'), '0')} | {val(post.get('FDPE'), '0')} | "
                     f"{yosys_lut_sum(post)} | {val(post.get('MUXF7'), '0')}/{val(post.get('MUXF8'), '0')} | {val(post.get('CARRY4'), '0')} | `runs/physical/yosys_crosscheck/{tag}/yosys_synth_xilinx.log` |")
    lines += ["", "注意 E1（BASE2）下 Yosys DSP：V0/V1 为 96，V2/V3 为 88（原 `phase2/exp_rom_base2.v` 与阶段 3.5 的 `exp_lane_base2` 映射不同）；E0 均为 80。Vivado 的实际映射见下表与 `reports/physical.csv`，两者不一致时并列说明。", ""]

    lines += ["## 2. Yosys 与 Vivado 对照（整机）", "",
              "| 配置(Yosys) | Vivado 实验 | Yosys DSP | Vivado DSP | Yosys RAM32M | Vivado RAM32M(check) | Yosys FDRE/FDCE | Vivado FF | Yosys LUT 合计 | Vivado LUT | Vivado BRAM36 等效 | Vivado WNS(ns) |",
              "|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|"]
    for tag in sorted(k for k in yosys if k.startswith("V")):
        y = yosys[tag]; post = y.get("post_stats", {}) or {}
        ver = tag.split("_")[0]; e = 1 if "_e1" in tag else 0
        cands = [s for s in formal if s.get("version") == ver and s.get("exp") == e]
        cands.sort(key=lambda s: (0 if s.get("route_timing_met") else 1, 0 if s.get("stage_status_raw", {}).get("route") == "OK" else 1, s.get("period_ns") or 0))
        if cands:
            s = cands[0]
            st = "route" if s.get("stage_status_raw", {}).get("route") == "OK" else (best_stage(s) or "synth")
            ru = s.get(f"{st}_util", {}) or {}
            dc = s.get(f"{st}_design_checks", {}) or {}
            vt = s.get(f"{st}_timing", {}) or {}
            lines.append(f"| {tag} | {s.get('id')} ({st}) | {val(post.get('DSP48E1'), '0')} | {val(ru.get('dsp'), '—')} | {val(post.get('RAM32M'), '0')} | {val(dc.get('prim_RAM32M'), '—')} | "
                         f"{val(post.get('FDRE'), '0')}/{val(post.get('FDCE'), '0')} | {val(ru.get('ff'), '—')} | {yosys_lut_sum(post)} | {val(ru.get('lut'), '—')} | {val(ru.get('bram36_equiv'), '—')} | {val(vt.get('wns_ns'), '—')} |")
        else:
            lines.append(f"| {tag} | — | {val(post.get('DSP48E1'), '0')} | — | {val(post.get('RAM32M'), '0')} | — | {val(post.get('FDRE'), '0')}/{val(post.get('FDCE'), '0')} | — | {yosys_lut_sum(post)} | — | — | — |")
    lines += ["", "表中 Vivado 取自对应版式和 EXP_MODE 的已完成/最接近完成的整机实验（优先通过周期）；更细的周期与阶段见 `reports/physical.csv`。"
              "任务书提到的 Phase-3 BASE2 Yosys 96 DSP 在本轮 V0/V1 E1 复现；V2/V3 的新 BASE2 路径在 Yosys 为 88 DSP，需以各自工具日志为准。", ""]

    lines += ["## 3. 独立 loader 映射（V2 旧 loader vs V3 RAM loader）", "",
              "| 来源 | 工具 | 检查/状态 | DSP | RAM32M | FDRE | FDCE | LUT 逻辑/记忆 | 说明 |",
              "|---|---|---|---:|---:|---:|---:|---|---|"]
    for tag in ("loader_v2", "loader_v3"):
        if tag in yosys:
            s = yosys[tag]; p = s.get("post_stats", {}) or {}
            lines.append(f"| `{tag}` | Yosys | rc={s.get('rc')} pre={'PASS' if s.get('premap_check_ok') else 'FAIL'} post={'PASS' if s.get('postmap_check_ok') else 'FAIL'} | "
                         f"{val(p.get('DSP48E1'), '0')} | {val(p.get('RAM32M'), '0')} | {val(p.get('FDRE'), '0')} | {val(p.get('FDCE'), '0')} | LUT1..6={yosys_lut_sum(p)} | "
                         f"`runs/physical/yosys_crosscheck/{tag}/yosys_synth_xilinx.log` |")
    for s in loaders:
        ru = s.get("route_util", {}) or {}
        dc = ((s.get("stages") or {}).get("route") or {}).get("design_checks", {}) or {}
        lines.append(f"| `{s.get('id')}` | Vivado 2018.1 | route={s.get('stage_status', {}).get('route')} OOC={'PASS' if s.get('ooc_pass') else 'FAIL'} | "
                     f"{val(ru.get('dsp'), '0')} | {val(dc.get('prim_RAM32M'), '0')} | {val(ru.get('raw_rows', {}).get('FDRE'), '0')} | {val(ru.get('raw_rows', {}).get('FDCE'), '0')} | "
                     f"LUT={val(ru.get('lut'))} (Logic={val(ru.get('lut_logic'))}, Memory={val(ru.get('lut_memory'))}, DistributedRAM={val(ru.get('lutram'))}) | `runs/physical_loader/{s.get('id')}` |")
    lines += ["", "两工具均观察到 V3 loader 把三块 cache 映射为 66 个 RAM32M 且 FDRE 从 12288 降为 0/仅余控制寄存器；V2 loader 为 12288 FDRE + 150 FDCE、无 RAM32M。Vivado 的 `LUT as Distributed RAM` 统计（264）与 RAM32M 原语数属于不同报告口径，均保留原始报告。", ""]
    return "\n".join(lines)


def main():
    formal = load_formal()
    loaders = load_loader()
    yosys = load_yosys()
    (ROOT / "reports" / "physical_summary.md").write_text(make_physical_md(formal), encoding="utf-8")
    (ROOT / "reports" / "yosys_vivado.md").write_text(make_yosys_md(yosys, formal, loaders), encoding="utf-8")
    print(f"wrote reports/physical_summary.md (formal={len(formal)})")
    print(f"wrote reports/yosys_vivado.md (yosys={len(yosys)}, loaders={len(loaders)})")


if __name__ == "__main__":
    main()
