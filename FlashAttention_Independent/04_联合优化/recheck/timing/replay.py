"""Reinstate original CELL text at original names, replay observed pin changes. All cases independent in time and hierarchy."""
from incident import *
from micro import trial
import argparse, csv, re
def seq(d,c,l,t):
    keys={'last2':4,'last3':2,'last4':3,'up2':4}
    return compress(window(d,c,l,t),list(range(1,1+keys[t])))
def prepare(out,d,wired=False):
    head,table,top=sdf_blocks()
    net=['`timescale 1ps/1ps','module micro; flash_attention_top dut(); initial begin #5100000; $display("MICRO_END");$finish;end endmodule','module flash_attention_top; coretype core(); endmodule','module coretype;']
    for c,l in cases:net.append(f'cord{l} \\math[{l}].unit ();')
    net.append('endmodule')
    chunks=[head];links=[];replay={}
    for c,l in cases:
        net.append(f'module cord{l};')
        names=['up2','last3','last4','last2'] if wired else ['last2']
        originals={joined(l,k) for k in names}
        if wired:
            for ln in top.splitlines():
                if '(INTERCONNECT ' in ln:
                    x,y=ln.replace('\\','').split()[1:3]
                    if x.rsplit('/',1)[0] in originals and y.rsplit('/',1)[0] in originals:links.append(ln)
        for k in names:
            chunks.append(table[joined(l,k)])
            name='\\'+PIN[k][0]+' '
            wires='i0,i1,i2' if k=='last4' else 'j0,j1' if k=='last3' else 'ci,di,s' if k=='last2' else 'uci,udi,us'
            if k=='last2':
                if wired:
                    net.append('wire ci=uco[3]; wire [3:0] s={2\'b0,s1,s0}; reg [3:0] di;')
                    wires='di'
                else: net.append('reg ci; reg [3:0] di,s;')
                net.append('wire [3:0] o,co; CARRY4 '+name+'(.CI(ci),.CYINIT(1\'b0),.DI(di),.S(s),.O(o),.CO(co));')
                net.append(f'always @(ci,di,s,o,co) $display("EDGE {l} %0t %b %b %b %b %b",$time,ci,di,s,o,co);')
            elif k=='up2':
                net.append('reg uci;reg [3:0] udi,us;wire [3:0] uo,uco; CARRY4 '+name+'(.CI(uci),.CYINIT(1\'b0),.DI(udi),.S(us),.O(uo),.CO(uco));')
            elif k=='last3':net.append('reg j0,j1; wire s1; LUT2 #(.INIT(4\'h9)) '+name+'(.I0(j0),.I1(j1),.O(s1));')
            else: net.append('reg i0,i1,i2; wire s0; LUT3 #(.INIT(8\'h69)) '+name+'(.I0(i0),.I1(i1),.I2(i2),.O(s0));')
            s0=seq(d,c,l,k);replay[str(l)+'_'+k]=s0
            prev_t=0
            net.append('initial begin')
            for t,*a in s0:
                if k in ('last2','up2'):
                    assert a[1]=='0'
                    a=[a[2]] if k=='last2' and wired else [a[0],a[2],a[3]]
                value=''.join(a)
                net.append(f'#{t-prev_t}; {{{wires}}}={len(value)}\'b{value};')
                prev_t=t
            net.append('end')
        # Second diagnostic window with guaranteed spacing per distinct timestamp.
        if not wired:
            steps=seq(d,c,l,'last2')
            net.append('initial begin #4500000;')
            for t,i,cy,di,s in steps:
                net.append(f'#2000; {{ci,di,s}}=9\'b{i}{di}{s};')
            net.append('end')
        net.append(f'initial begin #{edge(c)}; $display("AT {l} raw %b %b %b %b %b",ci,di,s,o,co); #'+str(5050000-edge(c))+f'; $display("AT {l} spaced %b %b %b %b %b",ci,di,s,o,co);end')
        net.append('endmodule')
    if wired:
        assert len(links)==9,len(links)
        chunks.append(top.split('      (INTERCONNECT',1)[0]+'\n'.join(links)+'\n)\n)\n)\n)')
    text='\n(CELL '.join(chunks)+'\n)\n'
    assert text.count('(')==text.count(')') and text.count('(PATHPULSE')==len(names)*3
    (out/'cells.sdf').write_text(text)
    (out/'no_pathpulse.sdf').write_text(text.replace('(PATHPULSE (50.0))',''))
    (out/'pin_stimulus.json').write_text(json.dumps(replay,indent=1))
    (out/'micro.v').write_text('\n'.join(net)+'\n')
    stamp(out,[Path(__file__),P/'micro.py',P/'incident.py',M/'post_time.sdf',T/'events.txt',G/'pins.json',out/'micro.v',out/'cells.sdf'])
def compare(sim,d,out,mode,wired):
    rows=[]
    for c,l in cases:
        basic=window(d,c,l,'last2')
        expected=carry(basic[-1][1:])[0][-2:]
        full=basic[-1][5][-2:]
        trans=compress(basic,[5,6])
        old=[(t,o,co) for t,o,co in trans[1:]]
        points=[x.split() for x in sim.splitlines() if x.startswith(f'EDGE {l} ')]
        screen=[(int(t),ci,di,s,o,co) for _,_,t,ci,di,s,o,co in points if edge(c-1)+600<int(t)<edge(c)]
        waves=[(edge(c-1),basic[0][1],basic[0][3],basic[0][4],basic[0][5],basic[0][6])]+screen
        new=compress(waves,[4,5])[1:]
        old_o=compress([(basic[0][0],basic[0][5][-2:])]+[(t,o[-2:]) for t,o,co in old],[1])[1:]
        new_o=compress([(basic[0][0],basic[0][5][-2:])]+[(t,o[-2:]) for t,o,co in new],[1])[1:]
        old_in=compress(basic,[1,3,4])[1:]
        new_in=compress(waves,[1,2,3])[1:]
        (out/f'lane{l}.json').write_text(json.dumps(dict(old_inputs=old_in,new_inputs=new_in,old=old,new=new,old_o=old_o,new_o=new_o),indent=1))
        for win in (['raw'] if wired else ['raw','spaced']):
            r=next(x.split()[3:] for x in sim.splitlines() if x.startswith(f'AT {l} {win} '))
            row=[mode,c,l,win,expected,full,r[3][-2:],r[0],r[1],r[2],len(old_o),len(new_o),int(old_o==new_o),int(old_in==new_in),int(old==new)] if win=='raw' else [mode,c,l,win,expected,'-',r[3][-2:],r[0],r[1],r[2]]
            rows.append(row)
            print(row,flush=True)
    return rows
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('out',type=Path);p.add_argument('--wired',action='store_true');a=p.parse_args()
    out=a.out.resolve();out.mkdir()
    d=allpins();prepare(out,d,a.wired)
    with (out/'summary.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow('mode cycle lane window ideal full replay ci di s full_O_changes replay_O_changes all_O10_edges_same all_input_edges_same all_O_CO_edges_same'.split())
        for shape,mode in [('cells','paired'),('cells','ug900'),('cells','two'),('no_pathpulse','paired'),('no_pathpulse','ug900'),('none','paired')]:
            target=out/(shape+'_'+mode)
            sim=trial(target,mode,'micro',out/'micro.v',out/(shape+'.sdf') if shape!='none' else None)
            for row in compare(sim,d,target,target.name,a.wired):w.writerow(row)
            f.flush()
    print(datetime.datetime.now())
