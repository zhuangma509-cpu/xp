"""Development-only mutants. Each test changes exactly one token sequence in a local source copy."""
import json, sys
from pathlib import Path
import run as R

PRODUCT = "prod<=east[i][i+j]*south[j][i+j];"
BITFLIP = "prod<=(east[i][i+j]*south[j][i+j])^((i==6 && j==5) ? 32'd1:32'd0);"
CASES = [
    # name, candidate, frame ID, source, before, after, expected first rejection
    ("unknown_product","B8",0,"wave.sv",PRODUCT,"prod<=32'hxxxxxxxx;","PRODUCT"),
    ("high_impedance","tiny",0,"wave.sv","valid_q[15:0],fire","valid_q[15:0],(fire ? 1'bz:1'b0)","VALID"),
    ("bad_accumulator","slim",0,"wave.sv","?37'd0:acc[i][j]","?37'd1:acc[i][j]","ACC"),
    ("no_first","guard6",0,"wave.sv","first_q[15:0],launch","first_q[15:0],1'b0","BOUNDARY"),
    ("no_last","rapid",0,"wave.sv","last_q[15:0],finish","last_q[15:0],1'b0","BOUNDARY"),
    ("half_length","exact304",0,"wave.sv","5'd7:5'd15","5'd7:5'd31","ISSUE"),
    ("lost_carry","guard307",1236,"direct4.sv",
     "{1'b0,partial[qslot][36*j+:36]}+{1'b0,result[37*j+:36]}",
     "{1'b0,(partial[qslot][36*j+:36]+result[37*j+:36])}","SCORE"),
    ("no_forward","fast304",0,"direct4.sv","assign rhs=hit_k ? rd : kvread;","assign rhs=kvread;","OPERAND"),
    ("late_second_weight","guard309",0,"direct4.sv",
     "if(sr==7) pvalid[{sq,sk}]<=1;",
     "if(sr==7 && {sq,sk}!=2'b01) pvalid[{sq,sk}]<=1;","ISSUE"),
    ("odd_as_even","fast304",1239,"direct4.sv","tag,row,rhs_odd);","tag,row,rhs);","V_ODD"),
    ("skip_exchange","rapid",1239,"wave.sv","assign swap=(labels[d-2][4:3]==2'b11);","assign swap=1'b0;","OPERAND"),
    ("slice_map","guard6",1239,"direct4.sv",
     "{tag[3],tag[0],row[1],tag[1],row[2],row[0]}",
     "{tag[3],tag[0],row[1],tag[1],row[0],row[2]}","PV_OWNER"),
]


def main():
    rows=R.check_sources()
    raw=(R.RTL/'dev_input/qkv.u16be').read_bytes()
    R.require(R.I.sha(raw)==R.DEV_SHA,"development suite")
    root=Path(sys.argv[1]).resolve()
    root.mkdir()
    for i in sorted(set([0]+[case[2] for case in CASES])):
        d=root/str(i)
        d.mkdir()
        R.prepare(d,raw,[i])
    tests=[('product_'+name,name,0,"wave.sv",PRODUCT,BITFLIP,"PRODUCT") for name in rows]+CASES
    results=[]
    for case,name,i,file,source,mutant,expected in tests:
        d=root/case
        d.mkdir()
        row=rows[name]
        files=R.I.sources(row)
        idx=next(k for k,p in enumerate(files) if p.name==file)
        text=files[idx].read_text()
        R.require(text.count(source)==1,('mutation anchor',case))
        files[idx]=d/file
        files[idx].write_text(text.replace(source,mutant))
        R.build(d,name,row,[i],files,root/str(i)/row['model'])
        rc,log=R.execute(d,'vvp',[R.I.V,'-N','watch.vvp'],30)
        rejected=(rc==1 and log.count('FATAL:')==1 and 'PASS' not in log
                  and f': {expected} id={i} ' in log and '/watch.sv:' in log)
        if case.startswith('product_'):
            rejected = rejected and f"c={R.config(name,row)['F']+11} pe=53 " in log
        if (d/'mac.raw').exists():
            R.compress(d)
        R.cleanup_build(d)
        results.append(dict(case=case,core=name,id=i,source=file,original=source,mutation=mutant,
            expected=expected,exit=rc,rejected=rejected,first_line=log.splitlines()[0] if log else ''))
        print(case,rc,rejected,log.splitlines()[0].split('watch.sv:')[-1] if log else '',flush=True)
    R.save(root/'summary.json',results)
    R.manifest(root)
    R.require(all(r['rejected'] for r in results),'negative controls')
    print('PASS rejection tests',len(results))


if __name__=='__main__':
    main()
