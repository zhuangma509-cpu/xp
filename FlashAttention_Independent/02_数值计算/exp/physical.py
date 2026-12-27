"""Compare the candidate with the archived sync350 implementation at each stage."""
import csv, json, re, sys
from prepare import HOME, BASE, Path, checksum
from unit import table
ARCHIVE=HOME.parents[2]/"work/nz/fa_verify/physical/sync350"

def timing(path):
    report=path.read_text()
    lines=report.split("Design Timing Summary\n")[-1].splitlines()
    tokens=next(s.split() for s in lines if re.fullmatch(r"\s*-?\d+\.\d+\s+[-0-9. ]+",s) and len(s.split())==12)
    return dict(zip("wns tns bad_setup total_setup whs ths bad_hold total_hold wpws tpws bad_pw total_pw".split(),tokens))

def area(path):
    result={}
    for line in path.read_text().splitlines():
        cols=[s.strip() for s in line.split("|")]
        if len(cols)!=12 or not cols[3].isdigit(): continue
        if cols[1] not in ("flash_attention_top","sm","array") and not re.fullmatch(r"g_lane\[\d\]\.u_lane",cols[1]): continue
        result[cols[1]]=dict(zip("lut logic lutram srl ff ramb36 ramb18 dsp".split(),map(int,cols[3:11])))
    lanes=[v for k,v in result.items() if k.startswith("g_lane")]
    assert len(lanes)==8 and result["array"]["dsp"]==64
    result["8 lanes"]={field:sum(row[field] for row in lanes) for field in lanes[0]}
    return result

def probe(root):
    text=(root/"console.log").read_text()
    for marker in ("COMPLETE reports only","PRE_OR_CLR_PINS=0","CHECK_COMPLETE","LINKED=0","DIRECT_PROBE 64 "):
        assert marker in text, marker
    for line in (root/"checkpoints.sha256").read_text().splitlines():
        sha,name=line.split()
        assert checksum(root/name)==sha
    r=root/"reopen"
    summary=timing(r/"route_timing.rpt")
    assert summary==timing(root/"physopt/route_timing.rpt")==timing(root/"p14/extended.rpt")
    for check in (r/"route_check.rpt",root/"p14/checks.rpt"):
        issues=re.findall(r"checking \w+ \((\d+)\)",check.read_text())
        assert len(issues)>=12 and set(issues)=={"0"}
    assert "No valid timing exceptions" in (r/"route_exceptions.rpt").read_text()
    xdc=(r/"active.xdc").read_text()
    for marker in ("create_clock -period 14.000 -name clk","HD.CLK_SRC BUFGCTRL_X0Y16",
                   "DIRECTION == IN && NAME != clk","[all_outputs]"):
        assert marker in xdc
    for side in ("input","output"):
        for bound in ("min","max"):
            assert f"set_{side}_delay -clock clk -{bound} 2.000" in xdc
    status=(r/"route_status.rpt").read_text()
    nets=[int(re.search(r"# of "+key+r"\.+\s*:\s*(\d+)",status)[1]) for key in
          ("routable nets","fully routed nets","nets with routing errors")]
    assert nets[0]==nets[1]>0 and nets[2]==0
    info=dict(nets=nets,setup_met=float(summary["wns"])>=0,hold_met=float(summary["whs"])>=0,**summary)
    for name in ("route_drc","expanded_drc","methodology"):
        lines=(r/(name+".rpt")).read_text().splitlines()
        info[name]={}
        for line in lines:
            col=[s.strip() for s in line.split("|")]
            if len(col)==6 and col[4].isdigit():
                info[name][col[1]]={"severity":col[2],"count":int(col[4])}
        assert sum(k["count"] for k in info[name].values())==int(
            next(s for s in lines if "Checks found:" in s).split(":")[-1])
    records=list(csv.DictReader((root/"direct.tsv").open(),delimiter="\t"))
    data=[x for x in records if int(x["bit"])<16]
    assert len(records)==3072 and len(data)==2048
    assert all(x["a_input"]==x["b_input"]=="DIRECT" for x in data)
    for side in ("min","max"):
        info["direct_"+side]=dict(checked=len(data),missing=sum(x[side+"_slack"]=="NA" for x in data),
            worst=min(float(x[side+"_slack"]) for x in data if x[side+"_slack"]!="NA"))
    return info

def main(out):
    phases=[]
    costs=[]
    for name,tree in [("base2_archive",ARCHIVE),("curve10",out/"ooc"),("lut",out/"lut_ooc")]:
        if name=="lut" and not tree.is_dir(): continue
        for stage in (["synth"] if name=="lut" else ["synth","opt","place","route","physopt","reopen"]):
            folder=tree/stage
            setup=(folder/"route_paths_max.rpt").read_text()
            paths=[re.search(r"\s+"+word+r":\s+(\S+)",setup)[1] for word in ("Source","Destination")]
            phases.append(dict(mode=name,stage=stage,**timing(folder/"route_timing.rpt"),
                               source=paths[0],endpoint=paths[1]))
            for part,stats in area(folder/"route_util_hier.rpt").items():
                costs.append(dict(mode=name,stage=stage,part=part,**stats))
    evidence=probe(out/"ooc")
    prefix="vivado_" if (out/"lut_ooc").is_dir() else ""
    for name,records in ((prefix+"timing",phases),(prefix+"cost",costs)):
        table(out/(name+".csv"),records)
    (out/"coverage.json").write_text(json.dumps(evidence,indent=2)+"\n")
    print("PASS reports cross-checked",evidence)

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
