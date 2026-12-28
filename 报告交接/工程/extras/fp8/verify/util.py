"""验证共享文件和命令，禁止将编译产物放进源目录。"""
import csv
import gzip
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "spec"))
if not __debug__:
    raise RuntimeError("请取消 -O")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def command(cmd, cwd, expected_failure=False, timeout=1200):
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, timeout=timeout)
    print("CMD", cwd, cmd, "rc", p.returncode, flush=True)
    s = p.stdout
    if expected_failure:
        if p.returncode <= 0 or "FATAL:" not in s:
            raise AssertionError(f"未按预期报错 {cmd} rc={p.returncode}\n{s[:1000]}")
    elif p.returncode or any(term in s for term in ("ERROR", "FAIL", "FATAL", "WARNING")):
        raise RuntimeError(f"{cmd} rc={p.returncode}\n{s[:1600]}")
    return s


def tools():
    return dict(python=platform.python_version(), numpy=np.__version__, **{
        name: command([name, "-V"], ROOT).splitlines()[0] for name in ("iverilog", "vvp")})


def build(temp, tb, extra=()):
    exe = temp / tb
    cmd = ["iverilog", "-g2012", "-Wall", "-s", tb, "-o", str(exe),
           *extra, "-f", "rtl/synth.f", "verify/" + tb + ".sv"]
    log = command(cmd, ROOT)
    if log:
        raise RuntimeError("编译需要检查\n" + log[:1000])
    return exe


def write_gz(path, raw):
    with gzip.GzipFile(path, "wb", compresslevel=6, mtime=0) as f:
        f.write(raw)


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def table(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def seal(out, sources):
    names = ["rtl/synth.f", *(ROOT / "rtl/synth.f").read_text().split(), *sources]
    audit = {name: sha((ROOT / name).read_bytes()) for name in sorted(set(names))}
    dump(out / "source_sha256.json", audit)
    paths = sorted(p for p in out.iterdir() if p.is_file() and p.name != "SHA256SUMS")
    (out / "SHA256SUMS").write_text("".join(f"{sha(p.read_bytes())}  {p.name}\n" for p in paths))
