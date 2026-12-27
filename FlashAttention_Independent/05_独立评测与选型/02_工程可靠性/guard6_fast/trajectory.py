"""Recompute signed non-restoring division, isolated observed discrepancy, pack and SRAM order for four known words."""
from observe import *
def rne(n,d):
    b,r=divmod(n,d)
    return b+int(2*r>d or (2*r==d and b%2))
def hx(n):return f'{n:06x}'
def trajectory(corner,lane,p0,send,wr,loc,rtl,gate,summary):
    assert loc%4==lane
    mtag='m'+str(lane);atag='a'+str(lane);rtag='r'+str(lane);dtag='d'+str(lane)
    source=gate[mtag,p0-2][:3]
    assert source==rtl[mtag,p0-2][:3]
    x,y,alpha=[int(n,16) for n in source]
    merged=rne(x*alpha,65536)+y
    d=int(gate[mtag,p0][5],16)
    assert gate[mtag,p0][3:6]==rtl[mtag,p0][3:6]
    assert all(int(n,16)==merged for n in gate[mtag,p0][3:5])
    assert 0<d<1048560
    num=merged<<11
    data=[]
    def run(fault):
        a=num>>16; b=num&65535
        assert a<d
        stage=0; errors=[];vals=[]
        for step in range(16):
            c=p0+stage
            trial=2*a+(b>>15)+(d if a<0 else -d)
            expected=trial&0x3fffff
            actual=int(gate[atag,c][step-1],16) if step else None
            ref=int(rtl[atag,c][step-1],16) if step else None
            if step:
                if fault and actual!=expected:
                    errors.append((step,c,hx(expected),hx(actual)))
                    trial=actual-(4194304 if actual&(1<<21) else 0)
                if not fault:assert ref==expected
            a=(trial & 0x3fffff) - (4194304 if trial & 0x200000 else 0)
            b=(b<<1 | int(a>=0))&65535
            reg=int(gate[rtag,c+1][stage],16) if (0xa492>>step)&1 else None
            if reg is not None:
                if fault:
                    assert reg==a&0x3fffff,(reg,a,step)
                    assert int(gate[dtag,c+1][stage],16)==d
                stage+=1
            vals.append((c,step,hx(expected),hx(a&0x3fffff),f'{b:04x}',hx(reg) if reg is not None else ''))
        guard=2*a+(d if a<0 else -d)
        guard=(guard&0x3fffff)-(4194304 if guard&0x200000 else 0)
        out=b+int(guard>0 or (guard==0 and b%2))
        return out,vals,errors,guard
    target,ideal,_,guard0=run(False)
    wrong,trace,errs,guard1=run(True)
    assert target==rne(num,d)==int(rtl[mtag,p0+6][6],16)
    assert wrong==int(gate[mtag,p0+6][6],16)
    assert len(errs)==1,errs
    for a,b in zip(ideal,trace):
        data.append((corner,loc,lane,*a[:2],a[2],b[2],b[3],a[4],b[4],b[5],int(b[2]!=b[3])))
    pack_reg=gate['q',send]; pack_inside=gate['q',wr]
    q=loc//8;port=loc%8
    assert pack_reg[:3]==['1',f'{q:02x}','1'] and int(pack_inside[3],16)==q%32
    assert pack_reg[4]==pack_inside[5]==pack_inside[7]
    assert int(pack_reg[4],16)>>(16*port)&65535==wrong
    assert int(rtl['q',wr][7],16)>>(16*port)&65535==target
    for c in range(send+1,wr):
        fields=gate['q',c]
        assert not (fields[2]=='1' and int(fields[1],16)%32==q%32)
    summary.append(dict(corner=corner,lane=lane,loc=loc,merge_input_cycle=p0-2,merge_hex=source,merged=merged,d=d,n=num,ideal=target,wrong=wrong,discrepancy=errs,integer_guard=guard0,changed_guard=guard1,y_cycle=p0+6,commit_cycle=send,pack=q,stored_word=pack_reg[4],write_cycle=wr,port=port))
    return data
def run(root,out,slowonly=False):
    rtl=readpipe(root/'rtl/pipeline.txt')
    summary=[];rows=[]
    for name,source,sites in [('slow',OLD/'recheck/timing/g6probe/slow-paired',[(2,217,225,267,202),(1,231,239,264,177),(3,248,255,265,191)]),('fast',root/MODE,[(2,252,259,273,254)])]:
        if slowonly and name=='fast':continue
        gate=readpipe(source/'pipeline.txt')
        for site in sites:
            rows+=trajectory(name,*site,rtl,gate,summary)
            s=summary[-1]; pos=s['loc']
            lines=[l.split() for l in (source/'bus.txt').open() if l.startswith(f"0 0 {s['write_cycle']} 1 ff ")]
            assert len(lines)==1 and lines[0][6]==s['stored_word']
            assert ((int(lines[0][5],16)>>(s['port']*11))&2047)==1536+pos
            assert int((source/'output.mem').read_text().split()[pos],16)==s['wrong']
            assert int((root/'expected.mem').read_text().split()[pos],16)==s['ideal']
            print(s)
    if not slowonly:
        out.mkdir()
        table(out/'stages.csv','corner O lane cycle step ref_r gate_before_site gate_after_site ref_partial_q gate_partial_q next_registered_r independent_diff',rows)
        dump(out/'sites.json',summary)
if __name__=='__main__':run(P/sys.argv[1],P/sys.argv[2],len(sys.argv)>3)
