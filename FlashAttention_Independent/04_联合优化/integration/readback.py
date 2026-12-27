"""Recompute mathematical errors from the observed host outputs and pair against bare core."""
import io,csv
import numpy as np
from compare import write_or_verify,CAND
from regress import B,vectors,model,plan

def raw(folder):
    return np.fromfile(folder/'actual.u16be','>u2').astype('int64').reshape(-1,16,32)

def replay(tool,x,y):
    # The observed link trace covers the first frame, the even tie, and all abort/restart pairs.
    d=B/tool
    entries=plan(tool)
    actual=raw(d)
    ids=[t[0] for t in entries]
    np.testing.assert_array_equal(actual,y[ids])
    windows={}
    for l in (d/'simulate.log').read_text().splitlines():
        if not l.startswith('RUN '):continue
        j,i,at,limit,adj,nr,nw,first,last=map(int,l.split()[1:])
        if j==0 or entries[j][1] or i==147:
            windows[at]=(i,nr,nw,first,last,[],[])
    for line in (d/'trace.log').read_text().splitlines():
        sj,si,st,sc,sw,sa,sd=line.split()
        row,i,at,c,w=map(int,(sj,si,st,sc,sw))
        assert entries[row][0]==i==windows[at][0] and w in (0,1)
        state=windows[at][5+w]
        for lane in range(8):
            a=(int(sa,16)>>(11*lane))&2047
            v=(int(sd,16)>>(16*lane))&65535
            assert (a%8 if a>=1024 else (a//32)%8)==lane
            assert v==(y[i].flat[a-1536] if w else x[i].flat[a])
            state.append((c,a))
    for i,nr,nw,first,last,r,w in windows.values():
        assert len(r)==len(set(a for _,a in r))==8*nr
        assert [t for t,_ in r]==np.repeat(np.arange(2,nr+2),8).tolist()
        assert [a for _,a in w]==list(range(1536,1536+8*nw))
        if nw:assert (w[0][0],w[-1][0])==(first,last)
    print(tool,'windows',len(windows),'verified host words',actual.size)
    return actual

def main():
    assert __debug__
    x,y=vectors()
    xb,b=vectors(True)
    assert np.array_equal(xb,x)
    a=replay('vl',x,y)[:1233]
    iv=replay('iv',x,y)
    b0=replay('basevl',x,b)[:1233]
    np.testing.assert_array_equal(a[[j[0] for j in plan('iv')]],iv)
    verified=0;seen=set()
    for d in sorted((CAND/'full').glob('s[0-9][0-9]')):
        ids=[int(r.split()[0]) for r in (d/'plan.txt').read_text().splitlines() if int(r.split()[5])==0]
        np.testing.assert_array_equal(a[ids],raw(d))
        verified+=len(ids)
        seen.update(ids)
    assert seen==set(range(1233))
    print('bare-core complete frames paired',verified,'source IDs',len(seen))
    real,target=model.ref.mathematical(x)
    records=[]
    for name,out in [('sync350',b0),('guard6',a)]:
        for group,indices in [('public',range(1200)),('stress',range(1200,1232)),('teacher',[0]),('even',[147]),('unequal',[1232])]:
            ids=np.array(indices)
            m=model.ref.metrics(out[ids],real[ids],target[ids],ids)
            records.append(dict(name=name,group=group,**m))
            print(name,group,'diff',m['diff'],'MAE',m['code_mae'],'max',m['code_maximum'],'id',m['code_id'])
    f=io.StringIO()
    w=csv.DictWriter(f,fieldnames=records[0],lineterminator='\n')
    w.writeheader();w.writerows(records)
    write_or_verify('host_errors.csv',f.getvalue())
if __name__=='__main__':main()
