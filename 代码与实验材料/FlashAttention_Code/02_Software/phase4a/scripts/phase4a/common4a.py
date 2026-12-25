#!/usr/bin/env python3
"""Shared Phase 4A helpers: relative paths, hashing, process and CSV utilities."""
from __future__ import annotations

import csv
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = Path(__file__).resolve().parent
MODEL_DIR = ROOT / "model" / "phase4a"
QA = ROOT / "qa4a"
RUNS = ROOT / "runs" / "phase4a"
REPORTS = ROOT / "reports"
FIGURES = ROOT / "figures"
RTL = ROOT / "rtl" / "phase4a"
VERIF = ROOT / "verification" / "phase4a"
TCL = SCRIPTS / "tcl"
VIVADO_BIN = Path("D:/Xilinx/Vivado/2018.1/bin")
SHORT_ROOT = Path("C:/fa4a_work")

sys.path.insert(0, str(MODEL_DIR))


def now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with Path(p).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def rel(p: Path) -> str:
    p = Path(p).resolve()
    try:
        return p.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def read_csv(p: Path) -> list[dict]:
    with Path(p).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(p: Path, header: list[str], rows: list[list], lineterminator: str = "\n") -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator=lineterminator)
        w.writerow(header)
        for row in rows:
            w.writerow(row)


def write_json(p: Path, obj) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def words_from_mem(p: Path) -> list[int]:
    toks = Path(p).read_text(encoding="ascii").split()
    if len(toks) != 512 or not all(re.fullmatch(r"[0-9A-Fa-f]{4}", t) for t in toks):
        raise ValueError(f"invalid 512x16bit hex file: {p}")
    return [int(t, 16) for t in toks]


def mem_text(words) -> str:
    return "".join(f"{int(w) & 0xffff:04x}\n" for w in words)


def words_digest(path_or_bytes) -> str:
    if isinstance(path_or_bytes, (str, Path)):
        words = words_from_mem(Path(path_or_bytes))
    else:
        words = path_or_bytes
    return hashlib.sha256(bytes.fromhex("".join(f"{int(w) & 0xffff:04x}" for w in words))).hexdigest()


def wsl_abs(p: Path) -> str:
    s = Path(p).resolve().as_posix()
    if len(s) > 2 and s[1] == ":":
        return "/mnt/" + s[0].lower() + "/" + s[2:].lstrip("/")
    return s


def short_work(tag: str) -> Path:
    SHORT_ROOT.mkdir(parents=True, exist_ok=True)
    d = SHORT_ROOT / f"{tag}_{os.getpid()}"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    return d


def run_cmd(argv, cwd: Path | None = None, timeout: int = 300, log_path: Path | None = None,
            stdin_text: str | None = None, env: dict | None = None) -> dict:
    t0 = time.time()
    r = subprocess.run([str(a) for a in argv], cwd=str(cwd) if cwd else None,
                       input=stdin_text, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, env=env)
    e = {"argv": [str(a) for a in argv], "cwd": str(cwd) if cwd else None,
         "rc": r.returncode, "stdout": r.stdout, "stderr": r.stderr,
         "duration_s": round(time.time() - t0, 3), "started": now_iso()}
    if log_path:
        write_log(log_path, e)
    return e


def run_wsl(cmd: str, cwd: Path | None = None, timeout: int = 300, log_path: Path | None = None) -> dict:
    cdir = wsl_abs(ROOT) if cwd is None else wsl_abs(cwd)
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
    e = {"cmd": full, "rc": rc, "stdout": out, "stderr": err, "timed_out": timed_out,
         "duration_s": round(time.time() - t0, 3), "started": now_iso()}
    if log_path:
        write_log(log_path, e)
    return e


def write_log(path: Path, result: dict, extra: str = "") -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = (f"# started: {result.get('started', '')}\n"
            f"# argv: {result.get('argv', result.get('cmd', ''))}\n"
            f"# cwd: {result.get('cwd', '')}\n"
            f"# rc={result.get('rc')} duration_s={result.get('duration_s')} "
            f"timed_out={result.get('timed_out', False)}\n"
            f"--- stdout ---\n{result.get('stdout', '')}\n"
            f"--- stderr ---\n{result.get('stderr', '')}\n")
    if extra:
        body += extra
    path.write_text(body, encoding="utf-8", newline="\n")


def parse_summary(path: Path) -> dict:
    d = {}
    if Path(path).exists():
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
