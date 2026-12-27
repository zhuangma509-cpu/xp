"""Prospective differential controls. Alter only a selected PATHPULSE entry, leave OPEN_EOF unchanged."""
from origins import *
def cases(top,p,mode,which='all'):
    d=top/str(p);side,field=mode.split('_')
    r=read(top/'analysis'/f'{p}_{mode}_BASE.json');sdf=d/'trace'/src_sdf(side)
    original=sdf.read_text(); chunks=original.split('\n(CELL ')
    change=[]
    if which=='one':change=[next(iter(r['roots']))]
    if which=='all':change=sorted(r['roots'])
    if which=='decoy':
        change=[next(v.replace('\\','').split('(INSTANCE ')[1].split(')')[0] for v in chunks[1:-1] if
                'CELLTYPE "CARRY4"' in v and '(PATHPULSE (50.0))' in v and v.replace('\\','').split('(INSTANCE ')[1].split(')')[0] not in r['roots'])]
    assert change
    for i,c in enumerate(chunks[1:],1):
        inst=c.replace('\\','').split('(INSTANCE ')[1].split(')')[0]
        if inst in change:chunks[i]=c.replace('(PATHPULSE (50.0))','')
    body='\n(CELL '.join(chunks)
    assert body.count('(')-body.count(')')==3 and original.count('(PATHPULSE (50.0))')-body.count('(PATHPULSE (50.0))')==len(change)
    out=top/'controls'/f'{p}_{mode}_{which}';out.mkdir(parents=True)
    f=out/'selective.sdf';f.write_text(body)
    pred=sorted({i for k,v in r['roots'].items() if k not in change for i in v['addr_bits']})
    rtl=(fixture if p==11500 else T/'gate307')/'rtl/samples.txt'
    E=next(row for row in rows(rtl) if row[1]==r['E'][1])
    expected=''.join('x' if i in pred else b for i,b in zip(range(87,-1,-1),format(int(E[8],16),'088b')))
    write(out/'prediction.json',dict(replace=change,expected_x=pred,expected_addr=expected))
    log('prediction',out.name,change,pred)
    net=d/'trace/cone.v';bench=d/'trace/scope.sv'
    stamp(out,[Path(__file__),A/'lib_address.py',A/'origins.py',top/'analysis'/f'{p}_{mode}_BASE.json',sdf,f,net,bench,SRC/'glbl.v',rtl,out/'prediction.json'])
    elaborate(out,net,bench,f,field)
    simulate(out)
    endcase(out)
    s=rows(out/'samples.txt');B,E=next((a,b) for a,b in zip(s,s[1:]) if a[7]=='ff')
    actual=[i for i,b in enumerate(E[-1][::-1]) if b=='x']
    new=history(out/'events.txt',int(E[1]))
    delta={cell:[vector(new,cell+'/O',int(E[1]),4,']'),v['O_truth']] for cell,v in r['roots'].items() if v['kind']=='CARRY4'}
    result=dict(predicted=pred,actual=actual,matched=B[-1]==E[-1]==expected,after_O_and_truth=delta,first_B=B,first_E=E)
    write(out/'result.json',result)
    log('result',out.name,result)
if __name__=='__main__':
    top=A/sys.argv[1]
    if not (top/'analysis').is_dir():main(top,top/'analysis')
    for arg in sys.argv[2:]:
        p,mode,kind=arg.split(':')
        cases(top,int(p),mode,kind)
