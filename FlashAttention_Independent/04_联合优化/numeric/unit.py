"""Icarus four-stage full-domain tests and a separate XC7 logic-only lane estimate."""
import collections
import csv
import json
import re
from pathlib import Path
import sys
import subprocess
import tempfile
import gzip
import shlex

from build import BASE, HERE, CURVE
from model import np, ref, exponent


def csvfile(path, rows):
    with path.open("x") as stream:
        w = csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def run(folder, cmds, log, require=True):
    with log.open("x") as fp:
        for cmd in cmds:
            cmd = list(map(str,cmd))
            print(shlex.join(cmd),file=fp,flush=True)
            subprocess.run(cmd,cwd=folder,check=True,stdout=fp,stderr=subprocess.STDOUT)
    text = log.read_text()
    if re.search(r"(?mi)\b(error|fatal|fail):",text) or (require and "PASS " not in text):
        raise RuntimeError(text[-1500:])
    return text


def unit(out, lanes):
    seed = 260422
    rng = np.random.default_rng(seed)
    probe = [(1<<bit)+offset for bit in range(20,37) for offset in (-1,0,1)]
    probe += [32*65535**2,(1<<37)-1]
    points = np.r_[np.arange(1048577),probe,rng.integers(1<<20,1<<37,8192)]
    rec = np.zeros((len(points),9),np.uint8)
    rec[:,:5] = points.astype(">u8").view("u1").reshape(-1,8)[:,3:]
    stats = []
    for name in lanes:
        gain = 65535 if name == "wide" else 32768
        y = exponent(points,name)
        assert not y[1048577:].any()
        assert y[0]==gain and y[-1]==0 and np.all(np.diff(y[:1048577])<=0)
        y = y[:1048577]
        d = points[:len(y)]
        ideal = gain*np.exp(-d/65536)
        delta = y-ideal
        abs_err = abs(delta)
        mask = ideal >= gain/256
        stats.append(dict(name=name,gain=gain,points=len(y),first_zero=y.argmin(),
            diff_RNE_ideal=np.count_nonzero(y!=np.rint(ideal)),mae=abs_err.mean(),
            max_code=abs_err.max(),arg=abs_err.argmax(),max_weight=abs_err.max()/gain,
            max_relative_ge_1over256=np.max(abs_err[mask]/ideal[mask]),
            sha256=ref.sha(y.astype(">u2").tobytes())))
        if name in ("fine","wide"):
            k = 5 if name=="fine" else 7
            rec[:len(y),k:k+2] = y.astype(">u2").view("u1").reshape(-1,2)
    csvfile(out/"lane.csv",stats)
    (out/"unit.json").write_text(json.dumps(dict(points=len(points),seed=seed,sha256=ref.sha(rec.tobytes())),indent=2)+"\n")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp = Path(tmp)
        rec.tofile(tmp/"unit.bin")
        for name in ("fine","wide"):
            text = lanes[name].read_text().replace("module opt_exp_lane ","module "+name+"_lane ")
            (tmp/f"{name}.v").write_text(text)
        print(run(tmp,[["iverilog","-g2012","-s","unit","-o","test","fine.v","wide.v",HERE/"unit.sv"],
                       ["vvp","-N","test",f"+N={len(points)}"]],out/"unit.log").split("vvp -N test +N=")[-1],flush=True)


def mapping(out, lanes):
    rows = []
    for name,path in lanes.items():
        # All lanes use logic-only multiplication, no matrix ops, no I/O, same directives.
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            tmp = Path(tmp)
            (tmp/"lane.v").write_bytes(path.read_bytes())
            sources = (BASE/"rtl/exp_rom_base2.v",BASE/"rtl/exp_rom_lut.v")
            script = "read_verilog -sv lane.v " + " ".join(f'"{p}"' for p in sources) + """
chparam -set E 1 opt_exp_lane
synth_xilinx -family xc7 -top opt_exp_lane -nodsp -noclkbuf -noiopad -flatten
write_json mapped.json
"""
            (tmp/"map.ys").write_text(script)
            log = out/f"{name}.log"
            run(tmp,[["yosys","-V"],["yosys","-s","map.ys"]],log,False)
            (out/f"{name}.log.gz").write_bytes(gzip.compress(log.read_bytes(),mtime=0))
            log.unlink()
            cells = json.loads((tmp/"mapped.json").read_text())["modules"]["opt_exp_lane"]["cells"]
            bytype = collections.Counter(c["type"] for c in cells.values())
            def count(pat):
                return sum(n for k,n in bytype.items() if re.fullmatch(pat,k))
            rows.append(dict(name=name,lut=count("LUT[1-6]"),ff=count("FD.*"),carry4=count("CARRY4"),
                             muxf=count("MUXF[78]"),dsp=count("DSP.*"),ram=count("RAM.*"),
                             types=json.dumps(dict(bytype),sort_keys=True),sha256=ref.sha(path.read_bytes())))
            print("mapped",rows[-1],flush=True)
    csvfile(out/"xc7_lane.csv",rows)


if __name__ == "__main__":
    dest = Path(sys.argv[1]).resolve()
    dest.mkdir(parents=True)
    src = Path(sys.argv[2]).resolve()
    lanes = {"base2":BASE/"rtl/opt_exp_lane.v","curve10":CURVE}
    for mode in ("fine","wide"):
        origin = src/mode
        if (origin/"design").is_dir():
            origin = origin/"design"
        lanes[mode] = origin/"rtl/opt_exp_lane.v"
    unit(dest,lanes)
    mapping(dest,lanes)
