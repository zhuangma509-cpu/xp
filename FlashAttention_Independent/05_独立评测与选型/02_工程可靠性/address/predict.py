"""Prospective tests of the independent fifth-bit time window on a plain Verilog circuit."""
from plain_check import one
from lib_address import *
def experiment(out):
    out.mkdir()
    # delta S3, last D -> carry change, auxiliary delay change, S -> y change
    variants={'start_early':(-37,0,0,0),'start_late':(29,0,0,0),'end_early':(0,-22,0,0),
              'both':(-14,19,-13,0),'narrow':(26,-17,9,0),'shift_arc':(11,9,-11,13)}
    pred={n:dict(shift=d,lo=2539+d[0]+1,hi=2628+d[1]-1) for n,d in variants.items()}
    write(out/'frozen_prediction.json',pred)
    data={}
    for name,(ds,dc,da,do) in variants.items():
        text=(A/'focus_bits.v').read_text()
        assert text.count('#343;')==text.count('#213;')==1 and text.count('(526,526)')==16
        text=text.replace('#343;',f'#{343+ds};').replace('#213;',f'#{213-ds};')
        for a,b in [(526,526+dc),(124,124+da),(582,582+do)]:text=text.replace(f'({a},{a})',f'({b},{b})')
        v=out/(name+'.v');v.write_text(text)
        one(out/name,v,'check',['three'])
        sim=(out/name/'three/sim.log').read_text()
        assert 'BAD_RESET' not in sim
        pts=[l.split()[1:] for l in sim.splitlines() if l.startswith('POINT ')]
        assert len(pts)==2402 and [int(i) for i,q,c in pts[1:]]==list(range(1400,3801))
        diff=[p for p in pts[1:] if p[1]!=('0010' if pred[name]['lo']<=int(p[0])<=pred[name]['hi'] else '1000')]
        badref=[p for p in pts if p[2]!='1000']
        data[name]=dict(prediction=pred[name],mismatches=diff,bad_flat=badref,count_bad=sum(x!='1000' for t,x,y in pts[1:]))
        log(name,pred[name],'mismatches',len(diff),'control',len(badref))
        write(out/'results.json',data)
    stamp(out,[Path(__file__),A/'lib_address.py',A/'plain_check.py',A/'focus_bits.v',out/'frozen_prediction.json'])
if __name__=='__main__':experiment(A/sys.argv[1])
