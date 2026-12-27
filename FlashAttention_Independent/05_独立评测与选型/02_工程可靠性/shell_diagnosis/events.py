"""Correlate sampled control changes with the three instrumented LUTs on the two primary shells only."""
from inside import *
import csv
def read_events(p,k):
    return [(int(q[1]),q[3].lower()) for line in p.read_text().splitlines() if (q:=line.split())[2]==k]
def logic(init,v):
    assert not re.search('[xz]',v)
    return str((init>>int(v[::-1],2))&1)
def qualify(t,k,init):
    root=A/t
    v=(root/'cone.v').read_text()
    lut=k.split('/')[-1]
    mt=re.search(r'LUT([56])\s*#\(\s*\.INIT\(\d+\'h([A-F0-9a-f]+)\)\)\s+\\'+re.escape(lut)+r'\s+',v)
    assert mt and int(mt.group(2),16)==init
    blank=(root/'post_time.sdf').read_text().replace('\\','').split('(INSTANCE '+k+')',1)[1].split('(CELL ',1)[0]
    assert '(PATHPULSE (50.0))' in blank
    m=read(root/'map.json')
    for variant in ['slow_none','skip_abort','slow_read','slow_return','slow_both','slow_counters','slow_core','slow_all','slow_rest']:
        d=root/variant
        if not (d/'changes.txt').exists():continue
        events=read_events(d/'changes.txt',k)
        out=[(i,x,v) for i,(x,v) in enumerate(events) if x>=100000 and v[-1]=='x' and events[i-1][1][-1] in '01' and not re.search('[xz]',v[:-1])]
        firsts=[]
        for i,x,v in out:
            region=569 if x<20454000 else 0
            if any(q['frame']==region for q in firsts):continue
            prior=[(when,bits) for when,bits in events[:i] if 0<x-when<2000]
            j=next((j for j,(when,bits) in enumerate(prior) if 'x' not in bits and bits[-1]!=logic(init,bits[:-1])),None)
            if j is None:continue
            r=prior[j];e=next(((w,b) for w,b in prior[j+1:] if 'x' not in b and b[-1]==logic(init,b[:-1])),None)
            if not e:continue
            tick=(x-438000)//12000+1
            idx=m['drivers'].index(k+'/O')
            sample=(d/'state.txt').read_text().splitlines()
            q=dict(point=t,variant=variant,frame=region,LUT=k,init_hex=f'{init:x}',input_order='I0 first',begin_ps=r[0],begin_inputs=r[1][:-1],
                   return_ps=e[0],return_inputs=e[1][:-1],width_ps=e[0]-r[0],observed_x_ps=x,inputs_at_x=v[:-1],truth=logic(init,v[:-1]),
                   next_tick=tick,next_B_output=sample[2*tick][idx],next_E_output=sample[2*tick+1][idx])
            firsts.append(q)
        yield from firsts
if __name__=='__main__':
    st=[]
    for t,k,init in [(tags[0],'dut/core/reads[7]_i_3',0x7fffffffffffffff),(tags[1],'dut/core/reads[7]_i_2',0x8000000000000000),(tags[1],'dut/core/returned[4]_i_1',0x7fff8000)]:
        st+=list(qualify(t,k,init))
    assert all(any(s['LUT'].endswith(label) and s['variant']=='slow_none' and s['width_ps']==width for s in st) for label,width in [('reads[7]_i_3',19),('reads[7]_i_2',35),('returned[4]_i_1',33)])
    w=csv.DictWriter(sys.stdout,fieldnames=list(st[0]),lineterminator='\n');w.writeheader();w.writerows(st)
