"""FA06 guard307. 独立复核、整数期望、功能测试与 OOC 综合。"""
import argparse
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path
import re
import shlex
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
CORE, RTL_SHA, ID_SHA = "guard307", "d3d8a917cd98f2d67eed0fe5351156ad52368e0f458e009be903f0180d0de3c7", "005dbc34bd69457be2a910e07c26c546d79744fb01ca1f55d5af665ac2b0ecc5"
C, FIRST, SPLIT = 307, 194, True
BAD = re.compile(r"FAIL|FATAL|ERROR|WARN|\$stop|TIMEOUT|ASSERT|MISMATCH", re.I)
MEMORY = "tb/simple_sram_8port.v"
TEACHER = "tb/tb_flash_attention.v"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify():
    check(not (ROOT / "identity.json").is_symlink(), "identity.json 符号链接")
    raw = (ROOT / "identity.json").read_bytes()
    check(sha(raw) == ID_SHA, "版本清单不符")
    info = json.loads(raw)
    check(info["core"] == CORE and info["top"] == "flash_attention_top" and
          info["exp_mode"] == info["default_exp_mode"] == 1 and
          info["cycles"] == C and info["first_write"] == FIRST, "候选绑定不符")
    expected = dict(info["files"], **{"identity.json": ID_SHA,
                                     "run.py": sha((ROOT / "run.py").read_bytes())})
    for fn, digest in expected.items():
        path = ROOT / fn
        check(path.resolve() == path and path.is_file() and
              sha(path.read_bytes()) == digest, f"文件身份不符 {fn}")
    ledger = "".join(f"{expected[fn]}  {fn}\n" for fn in sorted(expected))
    sums = ROOT / "SHA256SUMS"
    check(sums.resolve() == sums and sums.read_bytes() == ledger.encode(), "SHA256SUMS 不符")
    # Include the sample and test fixtures. Nothing else enters the compiler.
    for folder in ("rtl", "tb", "sample"):
        actual = {f"{folder}/{f.name}" for f in (ROOT / folder).iterdir()}
        check(actual == {f for f in expected if f.startswith(folder + "/")},
              f"目录混入额外文件 {folder}/")
    for path in ROOT.iterdir():
        check(path.suffix.lower() not in {".v", ".sv", ".vh", ".svh"}, f"多余 HDL {path.name}")
    names = (ROOT / "synth.f").read_text().splitlines()
    check(names == info["order"] and len(set(names)) == len(names) == 9, "九源顺序不符")
    check(sha(b"".join(bytes.fromhex(expected[n]) for n in names)) ==
          info["rtl_sha256"] == RTL_SHA, "九源合并摘要不符")
    return info


def run(d, name, argv, limit=90):
    argv = list(map(str, argv))
    cmd = shlex.join(argv)
    print(cmd, flush=True)
    with (d / "commands.log").open("a", encoding="utf-8") as rec:
        rec.write(cmd + "\n")
        rec.flush()
        with (d / (name + ".log")).open("xb") as out:
            result = subprocess.run(argv, cwd=d, stdout=out, stderr=subprocess.STDOUT,
                                    timeout=limit, check=False)
        rec.write(f"exit={result.returncode}\n")
    log = (d / (name + ".log")).read_text(encoding="utf-8", errors="replace")
    check(result.returncode == 0, f"{name} 退出 {result.returncode}，见 {d}\n{log[-1200:]}")
    return log


def save_json(path, payload):
    with path.open("x", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


def stage(d, info, extra=()):
    for name in [*info["order"], "synth.f", *extra]:
        src, dst = ROOT / name, d / name
        data = src.read_bytes()
        check(sha(data) == info["files"][name], "输入发生变化 " + name)
        dst.parent.mkdir(exist_ok=True)
        with dst.open("xb") as f:
            f.write(data)


def simulate(d, tag, top, bench, success, opts=()):
    cc = run(d, tag + ".compile", ["iverilog", "-g2012", "-s", top, *opts,
                                   "-o", tag + ".vvp", "-f", "synth.f", MEMORY, bench])
    check(not cc.strip(), f"{tag} 编译产生诊断\n{cc[:800]}")
    msg = run(d, tag, ["vvp", "-N", tag + ".vvp"])
    check(not BAD.search(msg) and msg.count("PASS") == 1 and
          msg.splitlines().count(success) == 1, f"{tag} 仿真判据失败\n{msg[-800:]}")
    print(success)
    return msg


def teacher(d, want, model):
    simulate(d, "teacher", "tb_flash_attention", TEACHER,
             f"PASS: all 512 output words match golden ({C} compute cycles)")
    raw = (d / "build/rtl_output.mem").read_bytes()
    check(raw == model.mem(want), "原台 512 字读回或格式不符")
    return {"cycles": C, "words": 512, "readback_file_sha256": sha(raw)}


def write_cycles():
    # Derive the ordered retirement schedule from consecutive producer offers.
    # The dual-V tail interleaves two slices on alternating row pairs.
    arrivals = {}
    for g, s, r in itertools.product(range(2), range(4), range(8)):
        z = 32 * g + 4 * r + s
        if g and SPLIT:
            z = 32 + 16 * (s // 2) + 2 * (s % 2) + 4 * (r // 2) + r % 2
        arrivals[z] = (181 if SPLIT else 197) + 2 * len(arrivals)
    schedule = []
    for z in range(64):
        schedule.append(max(arrivals[z], schedule[-1] + 1 if schedule else 194))
    check(len(arrivals) == 64 and schedule[0] == FIRST and schedule[-1] == C, "排程不符")
    return schedule


def protocol(d, frame, want, model):
    # Keep a distinct second frame even if all inputs and/or outputs coincide
    # in the supplied case. Distinct O is guaranteed by inverting the first
    # target row and making that vector the exact, equal-score mean.
    recovery = bytes(2048) + struct.pack(">32H", *(65535 - x for x in want[:32])) * 16
    frames = [frame, recovery]
    outputs = [struct.pack(">512H", *y) for y in (want, model.compute(recovery))]
    check(outputs[0][:64] != outputs[1][:64], "恢复帧未区分")
    writes = write_cycles()
    maps = list(itertools.permutations(range(0, 2048, 512)))
    plan = [(0, *bases, 0, 0) for bases in maps]
    cuts = (1, 192, FIRST - 1, FIRST, C - 1)
    for cut in cuts:
        for phase in (0, 1):
            q, k, v, o = maps[len(plan) % 24]
            plan.append((0, q, k, v, o, cut, phase))
            plan.append((1, k, v, q, o, 0, phase))
    (d / "plan.txt").write_text("".join(
        " ".join(map(str, (i, *entry))) + "\n" for i, entry in enumerate(plan)))
    (d / "writes.txt").write_text("".join(f"{c}\n" for c in writes))
    (d / "qkv.u16be").write_bytes(b"".join(frames))
    (d / "expected.u16be").write_bytes(b"".join(outputs))
    complete = sum(not row[-2] for row in plan)
    interrupted = len(plan) - complete
    msg = simulate(d, "protocol", "protocol", "tb/protocol.sv",
                   f"PASS complete={complete} interrupted={interrupted}",
                   [f"-Pprotocol.C={C}", "-Pprotocol.N=2", f"-Pprotocol.RUNS={len(plan)}",
                    f"-Pprotocol.SPLIT={int(SPLIT)}"])
    records = [tuple(map(int, line.split()[1:])) for line in msg.splitlines()
               if line.startswith("FRAME ")]
    snapshots = (d / "snapshot.hex").read_text().splitlines()
    check(len(records) == len(snapshots) == len(plan), "增强台缺记录")
    tick, total = 5, 0
    for i, (fid, q, k, v, o, cut, phase) in enumerate(plan):
        stop = cut or C
        reads = min(192, stop - 1)
        nw = sum(t <= stop for t in writes)
        pulses = sum(t <= stop for t in (2, 65, FIRST, C))
        check(records[i] == (i, fid, tick, q, k, v, o, stop, cut, phase, reads, nw, pulses),
              f"增强台计数不符，第 {i} 段")
        tick += stop + ((3 if phase else 1) if cut else 0)
        total += reads + nw
        prefix = 16 * nw
        ref = outputs[fid][:prefix] + bytes(b ^ 255 for b in outputs[fid][prefix:])
        check(snapshots[i] == ref.hex(), f"增强台输出快照不符，第 {i} 段")
    with (d / "beats.log").open() as f:
        check(sum(1 for _ in f) == total, "增强台外口日志缺失")
    return {"complete": complete, "interrupt_restart": interrupted, "cuts_after": cuts,
            "base_permutations": len(maps), "first_write": FIRST, "last_write": C,
            "read_beats_per_full": 192, "write_beats_per_full": 64, "words_per_full": 512,
            "all_beats_including_aborted": total, "snapshots_sha256":
            sha((d / "snapshot.hex").read_bytes())}


def synth(d, info, period):
    stage(d, info, ["synth.tcl", f"period-{period}.xdc"])
    log = run(d, "synth", ["vivado", "-mode", "batch", "-source", "synth.tcl",
                           "-tclargs", period], 1800)
    marker = f"FA06_OOC {CORE} EXP_MODE=1 period={period}"
    check(log.splitlines().count(marker) == 1 and
          not re.search(r"^(?:ERROR|FATAL|CRITICAL WARNING):", log, re.M),
          f"综合未满足判据，请检查 {d}/synth.log")
    products = {}
    for fn in ["synth.dcp", "utilization.rpt", "hierarchy.rpt", "clocks.rpt",
               "timing.rpt", "check_timing.rpt", "tool_version.txt"]:
        p = d / fn
        check(p.stat().st_size > 0, "缺失综合输出 " + fn)
        products[fn] = sha(p.read_bytes())
    return {"period_ns": period, "products": products,
            "warnings": len(re.findall("^WARNING:", log, re.M))}


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("verify", allow_abbrev=False, help="只读核验版本及文件")
    for name in ("golden", "teacher", "protocol", "all", "synth"):
        cmd = sub.add_parser(name, allow_abbrev=False)
        cmd.add_argument("--out", type=Path, required=True, help="不存在的新目录")
        if name == "synth":
            cmd.add_argument("--period", choices=['11.5', '12'], default="11.5")
        else:
            cmd.add_argument("--input", type=Path, default=ROOT / "sample", help="含 q/k/v.mem")
            cmd.add_argument("--math", action="store_true", help="同时生成高精度数学目标与码差")
    args = p.parse_args()
    info = verify()
    print(info["version"], "EXP_MODE=1", "rtl_sha256=" + RTL_SHA,
          "SHA256SUMS=" + sha((ROOT / "SHA256SUMS").read_bytes()), flush=True)
    if args.action == "verify":
        return
    d = args.out.resolve()
    check(d != ROOT and ROOT not in d.parents, "输出目录须位于候选工程之外")
    check(not args.out.is_symlink(), "输出目录不可为链接")
    report = {"version": info["version"], "action": args.action, "python": sys.version,
              "rtl_sha256": RTL_SHA, "identity_sha256": ID_SHA, "exp_mode": 1}
    if args.action == "synth":
        d.mkdir()
        report["synth"] = synth(d, info, args.period)
    else:
        spec = importlib.util.spec_from_file_location("golden", ROOT / "golden.py")
        model = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(model)
        frame, raw = model.read_frame(args.input)
        want = model.compute(frame)
        d.mkdir()
        build = d / "build"
        build.mkdir()
        for key, data in raw.items():
            (build / (key + ".mem")).write_bytes(data)
        (build / "expected.mem").write_bytes(model.mem(want))
        report["qkv_u16be"] = sha(frame)
        report["expected_u16be"] = sha(struct.pack(">512H", *want))
        if args.math:
            target, ties = model.ideal(frame)
            (build / "ideal.mem").write_bytes(model.mem(target))
            errors = [x - y for x, y in zip(want, target)]
            (build / "error.csv").write_text("token,feature,integer,ideal,error\n" + "".join(
                f"{i//32},{i%32},{want[i]},{target[i]},{z}\n" for i, z in enumerate(errors)))
            report["math"] = {"word_count": len(errors), "exact_half_codes": ties,
                              "different": sum(bool(x) for x in errors),
                              "mae_codes": sum(map(abs, errors)) / 512,
                              "max_abs_codes": max(map(abs, errors))}
        if args.action != "golden":
            stage(d, info, [MEMORY, TEACHER, "tb/protocol.sv"])
            for tool in ("iverilog", "vvp"):
                report[tool] = run(d, tool + ".version", [tool, "-V"]).splitlines()[0]
            if args.action in ("teacher", "all"):
                report["teacher"] = teacher(d, want, model)
            if args.action in ("protocol", "all"):
                report["protocol"] = protocol(d, frame, want, model)
    verify()
    save_json(d / "result.json", report)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ArithmeticError, subprocess.TimeoutExpired) as problem:
        sys.exit("拒绝或失败 " + str(problem))
