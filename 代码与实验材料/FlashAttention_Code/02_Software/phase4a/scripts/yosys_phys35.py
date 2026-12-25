#!/usr/bin/env python3
"""Yosys 0.33 cross-check for Stage F/D: full-top and loader Xilinx mapping."""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common35 as C  # noqa: E402

OUT = ROOT / "runs" / "physical" / "yosys_crosscheck"


def clean(text: str) -> str:
    text = text.replace("\x00", "")
    return "\n".join(ln for ln in text.splitlines() if not ("localhost" in ln and "wsl" in ln.lower()))


def parse_stats(text: str) -> dict:
    # Last "=== <design> ===" statistics block after synth_xilinx.
    blocks = re.findall(r"=== ([^=]+) ===\n(.*?)(?=\n=== |\nEnd of script\.|\Z)", text, re.S)
    d: dict = {"blocks": len(blocks)}
    if not blocks:
        return d
    name, body = blocks[-1]
    d["last_block"] = name.strip()
    for m in re.finditer(r"^\s{2,}([A-Za-z0-9_$]+)\s+(\d+)\s*$", body, re.M):
        d.setdefault(m.group(1), int(m.group(2)))
    return d


def run_yosys(tag: str, srcs: list[str], top: str, params: dict, timeout: int = 1800) -> dict:
    t0 = time.time()
    srcarg = " ".join(f'"{s}"' for s in srcs)
    chp = " ".join(f"-chparam {k} {v}" for k, v in params.items())
    # pre-map: proc/check/opt/flatten/check, división/mod check and stat;
    # post-map: synth_xilinx without I/O pads, final latch/div/mod assertions and stat.
    cmd = (
        f'yosys -p "read_verilog -sv {srcarg}; '
        f'hierarchy -check -top {top} {chp}; '
        f'proc; check; opt; flatten; opt_clean; check; '
        f'select -assert-none t:$dlatch t:$adlatch; '
        f'log P35_PREMAP_DIVMOD_BEGIN; select -list t:$div t:$mod t:$divfloor t:$modfloor; log P35_PREMAP_DIVMOD_END; '
        f'stat; '
        f'synth_xilinx -family xc7 -top {top} -flatten -noiopad -noclkbuf; '
        f'log P35_POSTMAP_CHECK_BEGIN; select -assert-none t:$dlatch t:$adlatch t:$div t:$mod t:$divfloor t:$modfloor; '
        f'select -list t:$dlatch t:$adlatch t:$div t:$mod t:$divfloor t:$modfloor; log P35_POSTMAP_CHECK_END; '
        f'stat"'
    )
    # For loader, top has ENABLE_PREFETCH parameter, no EXP_MODE; remove chparam line that doesn't apply.
    if "EXP_MODE" not in params:
        cmd = (
            f'yosys -p "read_verilog -sv {srcarg}; '
            f'hierarchy -check -top {top} {chp}; '
            f'proc; check; opt; flatten; opt_clean; check; '
            f'select -assert-none t:$dlatch t:$adlatch; '
            f'log P35_PREMAP_DIVMOD_BEGIN; select -list t:$div t:$mod t:$divfloor t:$modfloor; log P35_PREMAP_DIVMOD_END; '
            f'stat; '
            f'synth_xilinx -family xc7 -top {top} -flatten -noiopad -noclkbuf; '
            f'log P35_POSTMAP_CHECK_BEGIN; select -assert-none t:$dlatch t:$adlatch t:$div t:$mod t:$divfloor t:$modfloor; '
            f'select -list t:$dlatch t:$adlatch t:$div t:$mod t:$divfloor t:$modfloor; log P35_POSTMAP_CHECK_END; '
            f'stat"'
        )
    r = C.run_wsl(cmd, cwd=ROOT, timeout=timeout)
    text = clean(r["stdout"] + "\n" + r["stderr"])
    d = OUT / tag
    d.mkdir(parents=True, exist_ok=True)
    (d / "yosys_synth_xilinx.log").write_text(
        f"# tag={tag} top={top} params={params}\n# cmd: {cmd}\n# rc={r['rc']} timed_out={r['timed_out']} duration_s={r['duration_s']}\n"
        f"--- yosys output ---\n{text}\n", encoding="utf-8")
    stats = parse_stats(text)
    pre_mapection = re.search(r"P35_PREMAP_DIVMOD_BEGIN(.*?)P35_PREMAP_DIVMOD_END", text, re.S)
    post_mapection = re.search(r"P35_POSTMAP_CHECK_BEGIN(.*?)P35_POSTMAP_CHECK_END", text, re.S)
    # Count occurrences in all pre-map stats block (pick block after pre-map check, before synth_xilinx).
    pre_idx = text.find("=== flash_attention_top ===") if top == "flash_attention_top" else text.find(f"=== {top} ===")
    pre_text = text[:text.find("Executing SYNTH_XILINX", pre_idx)] if pre_idx >= 0 else text
    # last stat before synth_xilinx start
    pre_blocks = re.findall(r"=== ([^=]+) ===\n(.*?)(?=\n=== |\nEnd of script\.|\Z)", pre_text, re.S)
    pre_stats = {}
    if pre_blocks:
        for m in re.finditer(r"^\s{2,}([A-Za-z0-9_$]+)\s+(\d+)\s*$", pre_blocks[-1][1], re.M):
            pre_stats.setdefault(m.group(1), int(m.group(2)))
    res = {
        "tag": tag, "top": top, "params": params, "rc": r["rc"], "timed_out": r["timed_out"],
        "duration_s": r["duration_s"],
        "premap_check_ok": "ERROR:" not in pre_mapection.group(1) if pre_mapection else False,
        "premap_divmod_lines": [x.strip() for x in (pre_mapection.group(1).splitlines() if pre_mapection else []) if x.strip()],
        "postmap_check_ok": ("ERROR:" not in post_mapection.group(1) and "Found and reported 0 problems" in text) if post_mapection else False,
        "postmap_check_lines": [x.strip() for x in (post_mapection.group(1).splitlines() if post_mapection else []) if x.strip()],
        "pre_stats": pre_stats,
        "post_stats": stats,
    }
    (d / "summary.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"[{tag}] rc={r['rc']} dur={round(time.time()-t0,1)}s pre={res['premap_check_ok']} post={res['postmap_check_ok']} "
          f"DSP={stats.get('DSP48E1')} RAM32M={stats.get('RAM32M')} FDRE={stats.get('FDRE')} FDCE={stats.get('FDCE')}", flush=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    jobs = []
    full_tags = []
    for ver in ("V0", "V1", "V2", "V3"):
        m = C.load_manifest(ver)
        for e in (0, 1):
            tag = f"{ver}_e{e}p1c1"
            full_tags.append(tag)
            jobs.append((tag, m["synthesis_sources"], "flash_attention_top",
                         {"EXP_MODE": e, "ENABLE_PREFETCH": 1, "ENABLE_CROSS_Q": 1}))
    # Standalone loaders: V2 old loader vs V3 distributed-RAM loader.
    jobs.append(("loader_v2", ["rtl/phase2/phase2_loader.v"], "phase2_loader", {"ENABLE_PREFETCH": 1}))
    jobs.append(("loader_v3", ["rtl/phase35/phase2_loader_ram.v"], "phase2_loader", {"ENABLE_PREFETCH": 1}))
    if args.only:
        wanted = set(x.strip() for x in args.only.split(",") if x.strip())
        jobs = [j for j in jobs if j[0] in wanted]
    results = []
    if args.workers <= 1:
        for tag, srcs, top, params in jobs:
            results.append(run_yosys(tag, srcs, top, params))
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(run_yosys, tag, srcs, top, params): tag for tag, srcs, top, params in jobs}
            for f in concurrent.futures.as_completed(futs):
                try:
                    results.append(f.result())
                except Exception as exc:
                    print(f"[error] {futs[f]}: {exc}", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "all_summary.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
