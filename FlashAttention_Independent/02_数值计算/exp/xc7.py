"""Complementary open-source XC7 mapping. No timing or packing implied."""
import gzip, sys, subprocess, tempfile, collections, json, re
from model import Path, BASE
from unit import table

def run(out, mode):
    root=out/"yosys"/mode
    root.mkdir(parents=True)
    design=out/"design" if mode=="curve10" else BASE
    sources=[design/src for src in (design/"synth.f").read_text().splitlines()]
    script=root/"map.ys"
    script.write_text("read_verilog -sv "+" ".join('"'+str(src)+'"' for src in sources)+"\n"+
        f"chparam -set EXP_MODE {int(mode!='lut')} flash_attention_top\n"+r"""synth_xilinx -family xc7 -top flash_attention_top -noclkbuf -noiopad -run begin:map_dsp
# Preserve the Exp lane's logic-only multiplier. Restore it after mapping other DSPs.
select -list *opt_exp_lane*/t:$mul
chtype -set $__soft_mul *opt_exp_lane*/t:$mul
synth_xilinx -family xc7 -top flash_attention_top -noclkbuf -noiopad -run map_dsp:
write_json map.json
""")
    with tempfile.TemporaryDirectory(prefix="exp-xc7-") as tmp:
        log=root/"map.log"
        with log.open("x") as f:
            subprocess.run(["yosys","-s",script],cwd=tmp,stdout=f,stderr=subprocess.STDOUT,check=True)
        mods=json.loads((Path(tmp)/"map.json").read_text())["modules"]
        records=[]
        def count(name):
            result=collections.Counter()
            for cell in mods[name]["cells"].values():
                t=cell["type"]
                if t in mods and not int(mods[t]["attributes"].get("blackbox","0"),2):
                    result.update(count(t))
                else: result[t]+=1
            return result
        for module in ("opt_exp_lane","opt_sm","flash_attention_top"):
            matches=[s for s in mods if module in s]
            assert len(matches)==1, matches
            costs=count(matches[0])
            if module!="flash_attention_top": assert not costs["DSP48E1"]
            def subtotal(pattern): return sum(n for cell,n in costs.items() if re.fullmatch(pattern,cell))
            records.append(dict(mode=mode,level=module,lut_1_to_6=subtotal("LUT[1-6]"),ff=subtotal("FD.*"),
                                dsp=costs["DSP48E1"],srl=subtotal("SRL.*"),distributed_ram_cells=subtotal("RAM[0-9].*"),
                                bram=subtotal("RAMB.*"),carry4=costs["CARRY4"],muxf78=subtotal("MUXF[78]")))
            (root/(module+".json")).write_text(json.dumps(costs,sort_keys=True,indent=2)+"\n")
        (root/"map.log.gz").write_bytes(gzip.compress(log.read_bytes(),mtime=0))
        log.unlink()
    print(mode,records,flush=True)
    return records

if __name__=="__main__":
    out=Path(sys.argv[1]).resolve()
    table(out/"xc7.csv",[row for m in ("curve10","base2","lut") for row in run(out,m)])
