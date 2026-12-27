"""No vendor model or SDF. Compare the calibration-derived boundary against every xsim sample."""
import datetime,sys,csv
from pathlib import Path
from micro import trial,stamp
P=Path(__file__).resolve().parent
def run(out):
    out.mkdir();src=P/'plain.v';stamp(out,[src,Path(__file__),P/'micro.py'])
    with (out/'summary.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('mode CASE delta_ps whole_end split_end scalar_end bad_init whole_wrong split_wrong scalar_wrong mismatched_triangle'.split())
        for case,delta in [('orig',66),('fasterS0',26),('noPP',66),('same',0)]:
            text=src.read_text()
            if case=='fasterS0':text=text.replace('(400,400)','(360,360)')
            if case=='noPP':text=text.replace('specparam PATHPULSE$=50;','')
            if case=='same':text=text.replace('(400,400)','(334,334)')
            v=out/(case+'.v');v.write_text(text)
            for mode in (['paired','ug900','two'] if case=='orig' else ['paired']):
                sim=trial(out/(case+'_'+mode),mode,'experiment',v,glbl=False)
                base=next(l.split()[2:] for l in sim.splitlines() if l.startswith('FIRST '))
                bad=[l.split() for l in sim.splitlines() if l.startswith('BAD_END ')]
                obs={(int(l[1]),int(l[2])) for l in bad if l[4]!='0100'}
                pred={(a,b) for a in range(1,101) for b in range(1,121) if a+b<delta}
                row=[mode,case,delta,*base,sim.count('BAD_INIT '),sum(l[3]!='0100' for l in bad),len(obs),sum(l[5]!='0' for l in bad),len(obs^pred)]
                print(row,flush=True); w.writerow(row);f.flush()
    print(datetime.datetime.now())
if __name__=='__main__':run(P/sys.argv[1])
