"""Cross-check changed control cones, distinguishing a known wrong address from an X nibble."""
from incident import *
import trace_compare
def main():
    assert __debug__
    d=P/'pulse_link'
    rows=json.loads((d/'results.json').read_text())
    assert len(rows)==8
    for r in rows:
        group=r['candidate'];corner=r['corner'];edit='all' if r['removed'] else 'closed'
        trial=d/f'{group}_{corner}_{edit}'
        ref=P/f'gate{group}/rtl/samples.txt'
        a=P/f'address{group}/trace'
        from_sdf=a/('post_time.sdf' if corner=='slow' else 'post_time_fast.sdf')
        sdf=from_sdf.read_bytes()+b'\n)\n)\n)\n'
        if edit=='all':sdf=sdf.replace(b'(PATHPULSE (50.0))',b'')
        assert (trial/'cone.sdf').read_bytes()==sdf
        stop=(553000+305*14000) if group=='304' else (498000+308*12000)
        x=trace_compare.read(trial/'samples.txt',stop)
        y=trace_compare.read(ref,stop)
        assert len(x)==len(y)==r['n']
        diff=[(p,q) for p,q in zip(x,y) if p!=q]
        assert len(diff)==r['diff']
        if edit=='closed':
            for file in ['events.txt','samples.txt']:assert digest(trial/file)==digest(a/(corner+'-extra')/file)
            assert 'x' in diff[0][0][8]
        elif group=='307' and corner=='slow':
            assert len(diff)==30
            v,w=diff[0]
            assert v[1]=='604000' and int(v[8],16)^int(w[8],16)==(1<<12)|(1<<14)
            residual=json.loads((P/'residual/result.json').read_text())
            assert residual['cone_observed']==v[8] and residual['rtl']==w[8]
            assert residual['observed_O']=='0010' and residual['ideal_O']=='1000'
            assert residual['micro'][0].endswith('1000 1000 1000')
        else:assert not diff
        print(group,corner,edit,r['removed'],len(x),len(diff),sum('x' in p[8] for p,q in diff if len(p)>8))
if __name__=='__main__':main()
