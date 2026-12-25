#!/usr/bin/env python3
"""Shared Phase 3.6 helpers: manifests, vectors, Icarus compile/run, log capture."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_DIR = ROOT / "manifests"
SHARED = ROOT / "runs" / "shared"
VER_TO_KEY = {"V3": "V3", "V4-R": "V4-R", "V4-H": "V4-H", "V4-RH": "V4-RH",
              "ram": "V3", "ram_addr": "V4-R", "head": "V4-H", "joint": "V4-RH",
              "v3": "V3", "v4-r": "V4-R", "v4-h": "V4-H", "v4-rh": "V4-RH",
              "V4R": "V4-R", "V4H": "V4-H", "V4RH": "V4-RH"}
VER_NAME = {"V3": "ram", "V4-R": "ram_addr", "V4-H": "head", "V4-RH": "joint"}
PHASE35_REF = ROOT / "reports" / "phase35_reference"


def norm_version(v: str) -> str:
    v = str(v).strip()
    if v not in VER_TO_KEY:
        raise ValueError(f"unknown version {v!r}")
    return VER_TO_KEY[v]


def load_manifest(ver: str) -> dict:
    v = norm_version(ver)
    return json.loads((MANIFEST_DIR / f"{v}.json").read_text(encoding="utf-8"))


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with Path(p).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def words_digest(path: Path) -> str:
    toks = Path(path).read_text(encoding="ascii").split()
    if len(toks) != 512 or not all(re.fullmatch(r"[0-9A-Fa-f]{4}", t) for t in toks):
        raise ValueError(f"invalid 512x4hex memory file: {path}")
    return hashlib.sha256(bytes.fromhex("".join(toks))).hexdigest()


def parse_summary(path: Path) -> dict:
    d = {}
    if not Path(path).exists():
        return d
    for ln in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in ln:
            k, v = ln.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def parse_monitor_pass(text: str):
    m = re.search(r"^PASS: exp=(\d+) prefetch=(\d+) cross=(\d+) stress=(\d+) cycles=(\d+)\s*$",
                  text, re.M)
    return None if not m else tuple(int(x) for x in m.groups())


def parse_official_pass(text: str):
    m = re.search(r"PASS: all 512 output words match golden \((\d+) compute cycles\)", text)
    return None if not m else int(m.group(1))


def _root_wsl() -> str:
    s = ROOT.as_posix()
    if len(s) > 2 and s[1] == ":":
        return "/mnt/" + s[0].lower() + "/" + s[2:].lstrip("/")
    return s


def wsl_abs(p: Path) -> str:
    s = Path(p).resolve().as_posix()
    if len(s) > 2 and s[1] == ":":
        return "/mnt/" + s[0].lower() + "/" + s[2:].lstrip("/")
    return s


def run_wsl(cmd: str, cwd: Path | None = None, timeout: int = 300) -> dict:
    cdir = _root_wsl() if cwd is None else wsl_abs(cwd)
    full = f'cd "{cdir}" && {cmd}'
    t0 = time.time()
    timed_out = False
    try:
        r = subprocess.run(["wsl", "-e", "bash", "-lc", full],
                           capture_output=True, timeout=timeout)
        rc = r.returncode
        out = r.stdout.decode("utf-8", "replace")
        err = r.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        rc = -999
        out = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = (exc.stderr or b"").decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
    return {"cmd": full, "rc": rc, "stdout": out, "stderr": err,
            "timed_out": timed_out, "duration_s": round(time.time() - t0, 3)}


def compile_icarus(vvp: Path, sources: list[str], top: str, defines: list[str] | None = None) -> dict:
    vvp.parent.mkdir(parents=True, exist_ok=True)
    srcs = " ".join(f'"{s}"' for s in sources)
    defs = " ".join(f"-D{d}" for d in (defines or []))
    cmd = f"iverilog -g2012 {defs} -s {top} -o \"{wsl_abs(vvp)}\" {srcs}"
    r = run_wsl(cmd, cwd=ROOT, timeout=300)
    r["cmd_echo"] = cmd
    return r


def run_icarus(vvp: Path, cwd: Path, plusargs: str = "", timeout: int = 600) -> dict:
    cmd = f'vvp "{wsl_abs(vvp)}" {plusargs}'
    return run_wsl(cmd, cwd=cwd, timeout=timeout)


def write_sim_log(path: Path, header: str, result: dict, extra: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = (f"# {header}\n"
            f"# cmd: {result.get('cmd', '')}\n"
            f"# rc={result.get('rc')} duration_s={result.get('duration_s')} "
            f"timed_out={result.get('timed_out')}\n"
            f"--- stdout ---\n{result.get('stdout', '')}\n"
            f"--- stderr ---\n{result.get('stderr', '')}\n")
    if extra:
        body += extra
    path.write_text(body, encoding="utf-8", newline="\n")


def inputs_for_case(case: str, exp: int, dest_build: Path) -> None:
    dest_build.mkdir(parents=True, exist_ok=True)
    src = SHARED / case
    if not src.is_dir():
        raise FileNotFoundError(f"missing shared vectors {src}; run scripts/gen_inputs.py")
    for nm in ("q", "k", "v"):
        shutil.copy2(src / f"{nm}.mem", dest_build / f"{nm}.mem")
    shutil.copy2(src / f"expected_e{exp}.mem", dest_build / "expected.mem")


def words_sha_from_vectors(case: str, field: str) -> str:
    with (ROOT / "qa36" / "vectors.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["case"] == case:
                return r[field]
    raise KeyError(case)


def manifest_source_list(manifest: dict, include_formal_top: bool = True,
                         include_official_sram: bool = False) -> list[str]:
    src = list(manifest["rtl_sources"])
    formal = manifest["formal_top"]
    if not include_formal_top:
        src = [s for s in src if s != formal]
    if include_official_sram and manifest["official_sram"] not in src:
        src.append(manifest["official_sram"])
    return src
