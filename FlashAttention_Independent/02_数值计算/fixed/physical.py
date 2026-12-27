"""Summarize physical stages and inspect coverage. Negative slack is retained as data."""
import argparse
import csv
from pathlib import Path
from hashlib import sha256
import json
import re

FIELDS="WNS TNS setup_fail setup_total WHS THS hold_fail hold_total WPWS TPWS pulse_fail pulse_total".split()
COSTS="LUT logic LUTRAM SRL FF RAMB36 RAMB18 DSP".split()


def require(test,detail):
    if not test:
        raise ValueError(detail)


def timing(path):
    text=path.read_text()
    group=text.split("WNS(ns)",1)[1].splitlines()[2].split()
    require(len(group)==12,path)
    return {k:(float(v) if "." in v else int(v)) for k,v in zip(FIELDS,group)}


def resources(path):
    text=path.read_text()
    require("xc7a35tcpg236-1" in text and "Vivado v.2025.2" in text,path)
    rows={}
    parents=[]
    for line in text.splitlines():
        cols=[s.strip() for s in line.split("|")[1:-1]]
        if len(cols)==10 and cols[-1].isdigit():
            raw=line.split("|")[1]
            depth=(len(raw)-len(raw.lstrip())-1)//2
            parents=parents[:depth]+[cols[0]]
            key="/".join(parents)
            require(key not in rows, key)
            rows[key]=dict(zip(COSTS,map(int,cols[2:])))
    require(rows["flash_attention_top/core/array"]["DSP"]==64,path)
    return rows


def coverage(path):
    tests=dict(re.findall(r"checking (\w+) \((\d+)\)",path.read_text()))
    require(len(tests)==12,path)
    return {k:int(v) for k,v in tests.items()}


def rules(path):
    text=path.read_text()
    found=int(re.search(r"Checks found:\s+(\d+)",text)[1])
    hits={}
    for line in text.splitlines():
        cols=[s.strip() for s in line.split("|")[1:-1]]
        if len(cols)==4 and cols[-1].isdigit():
            hits[cols[0]]=(cols[1],int(cols[-1]))
    require(found==sum(v for _,v in hits.values()),path)
    return hits


def route(path):
    txt=path.read_text()
    return {label:int(re.search(name+r"\.+\s*:\s*(\d+)",txt)[1]) for label,name in
            [("routable","of routable nets"),("routed","of fully routed nets"),("route_errors","of nets with routing errors")]}


def direct(root):
    with (root/"direct.tsv").open() as f:
        rows=list(csv.DictReader(f,delimiter="\t"))
    require(len(rows)==3072 and len({(r["name"],r["bus"],r["bit"]) for r in rows})==3072,"array pins")
    require(all(r["a_input"]==r["b_input"]=="DIRECT" for r in rows),"uncovered DSP input")
    info={}
    for bus in ("A","B"):
        live=[r for r in rows if r["bus"]==bus and int(r["bit"])<16]
        const=[r for r in rows if r["bus"]==bus and int(r["bit"])>=16]
        require(len(live)==1024 and all(r["net_type"]=="GROUND" for r in const),bus)
        info[bus]=dict(active_bits=len(live),ground_bits=len(const))
        for side in ("min","max"):
            info[bus][side+"_slack"]=min(float(r[side+"_slack"]) for r in live)
    return info


def write_csv(path,rows):
    with path.open("x",newline="") as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def summarize(root,dest):
    dest.mkdir(exist_ok=True,parents=True)
    for line in (root/"checkpoints.sha256").read_text().splitlines():
        digest,name=line.split()
        require(sha256((root/name).read_bytes()).hexdigest()==digest,name)
    log=(root/"console.log").read_text()
    for marker in ("COMPLETE reports only.","CHECK_COMPLETE","PRE_OR_CLR_PINS=0","LINKED=0"):
        require("\n"+marker in log,marker)
    require(not re.search(r"^(ERROR|CRITICAL WARNING):",log,re.M),"check console")
    stages=[]
    for name in ("synth","opt","place","route","physopt","reopen"):
        folder=root/name
        values=resources(folder/"route_util_hier.rpt")
        data=dict(stage=name,**values["flash_attention_top"],**timing(folder/"route_timing.rpt"))
        data["checks"]=sum(coverage(folder/"route_check.rpt").values())
        sr=folder/"route_status.rpt"
        if sr.exists():
            data.update(route(sr))
            drc=rules(folder/"route_drc.rpt")
            data["drc"]=sum(n for _,n in drc.values())
        else:
            data.update(routed="",routable="",route_errors="",drc="")
        stages.append(data)
    write_csv(dest/"stages.csv",stages)
    write_csv(dest/"hier.csv",[dict(instance=k,**v) for k,v in values.items()])
    post=stages[-1]
    require(post["routable"]==post["routed"] and not post["route_errors"],post)
    xdc=(root/"reopen/active.xdc").read_text()
    for part in ("create_clock -period 14.000 -name clk [get_ports clk]",
                 "[get_ports -filter {DIRECTION == IN && NAME != clk}]","[all_outputs]"):
        require(part in xdc,part)
    for direction in ("input","output"):
        for bound in ("min","max"):
            require(xdc.count(f"set_{direction}_delay -clock clk -{bound} 2.000 ")==1, direction)
    require(not re.search(r"^set_(false_path|multicycle_path|clock_groups|disable_timing)",xdc,re.M),"exception")
    extended=timing(root/"p14/extended.rpt")
    checks=coverage(root/"p14/checks.rpt")
    drc=rules(root/"reopen/expanded_drc.rpt")
    for rule,(severity,_) in drc.items():
        require(severity=="Warning",(rule,severity))
    critical={}
    for side in ("max","min"):
        path=(root/f"reopen/route_paths_{side}.rpt").read_text()
        critical[side]={k:re.search(r"^\s*"+k+r":\s+([^\n]+)",path,re.M)[1].strip()
                        for k in ("Source","Destination","Data Path Delay")}
    status=all(item[k]>=0 for item in (post,extended) for k in ("WNS","WHS","WPWS")) and not sum(checks.values())
    record=dict(sta="PASS" if status else "FAIL",reopen=post,extended=extended,checks=checks,drc=drc,
                methodology=rules(root/"reopen/methodology.rpt"),array_direct=direct(root),
                async_pre_clr=0,cascade=0,critical=critical)
    (dest/"physical.json").write_text(json.dumps(record,indent=2)+"\n")
    print("Completed reports",root,"STA",record["sta"],post)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ooc",type=Path)
    parser.add_argument("dest",type=Path)
    args=parser.parse_args()
    summarize(args.ooc,args.dest)
