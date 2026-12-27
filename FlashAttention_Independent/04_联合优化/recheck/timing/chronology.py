"""Direct CARRY replay with complete observed pin history and exact packed/unpacked connection controls."""
from replay import *
import shutil
def history(out,d,shape,prior=162):
    lines=(P/'actual/micro.v').read_text().splitlines()
    limit=edge(323)
    lines[1]=lines[1].replace('5100000','5110000')
    for c,l in cases:
        i=lines.index(f'module cord{l};')
        k=next(j for j in range(i,len(lines)) if lines[j]=='endmodule')
        if shape in ('packed','loaded','split','sinks'):
            lines[i+2]=('wire [3:2] top; wire [21:20] low; '+lines[i+2].replace('.DI(di),.S(s),.O(o)',".DI({3'b0,di[0]}),.S({2'b0,s[1],s[0]}),.O({top,low})")+' assign o={top,low};')
        if shape in ('loaded','sinks'):
            lines[i+2]+=" wire y1,y0; LUT1 #(.INIT(2'h1)) sink1(.I0(low[21]),.O(y1)), sink0(.I0(low[20]),.O(y0));"
        if shape=='split':
            lines[i+2]=lines[i+2].replace("3'b0,di[0]","3'b0,dd").replace("2'b0,s[1],s[0]","2'b0,t1,t0")
            lines[i+1]+="wire dd=di[0],t1=s[1],t0=s[0];"
        p='\\'+PIN['last2'][0]+' .'
        v=','.join(p+n for n in ['CI','DI','S','CI_in','DI_in','S_in','CO_fb','O','CO'])
        lines[i+3]+=f'\nalways @({v}) if($time>{edge(c-1)} && $time<{edge(c)}) $display("INSIDE {l} %0t %b %b %b %b %b %b %b %b %b",$time,{v});'
        lines[i+3]=lines[i+3].replace('always @(ci,di,s,o,co) ',f'always @(ci,di,s,o,co) if($time>={edge(c-1)} && $time<={edge(c)}) ')
        clocks=[f'#{edge(prior)};']
        body=['initial begin']
        timeline=[]
        for t in range(prior+1,324):
            timeline+=window(d,t,l,'last2')
        t0=0
        for t,ci,cy,di,s in compress(timeline,[1,2,3,4]):
            assert cy=='0'
            value=ci+di+s
            assert len(value)==9
            body.append(f"#{t-t0}; {{ci,di,s}}=9'b{value};")
            t0=t
        body.append('end')
        body.append('integer cycle; initial begin #'+str(edge(prior))+';')
        body.append('for(cycle='+str(prior)+'; cycle<=323; cycle=cycle+1) begin')
        body.append(f'$display("SAMPLE {l} %0d %b %b %b %b %b",cycle,ci,di,s,o,co); #14000;end end')
        body.append(f'initial begin #{edge(c)}; $display("AT {l} raw %b %b %b %b %b",ci,di,s,o,co); end')
        lines[i+4:k]=body
    sdf=(P/'actual/cells.sdf').read_text()
    if shape in ('loaded','sinks'):
        lines_ic=[]
        for c,l in cases:
            k=f'core/math\\[{l}\\]\\.unit/'
            for bit in [0,1]:
                delay=0 if shape=='sinks' else 870
                lines_ic.append('      (INTERCONNECT '+k+'step\\[13\\]\\.sampled\\.bb_reg\\[4\\]_srl2_i_2/O['+str(bit)+'] '+k+f'sink{bit}/I0 ({delay}:{delay}:{delay}) ({delay}:{delay}:{delay}))')
        sdf=sdf.rsplit(')',1)[0]+'(CELL\n    (CELLTYPE "flash_attention_top")\n    (INSTANCE )\n    (DELAY\n      (ABSOLUTE\n'+'\n'.join(lines_ic)+'\n)\n)\n)\n)\n'
    (out/'micro.v').write_text('\n'.join(lines)+'\n')
    (out/'cells.sdf').write_text(sdf)
    stamp(out,[Path(__file__),P/'actual/micro.v',P/'actual/cells.sdf',P/'replay.py',P/'incident.py',M/'post_time.sdf',T/'events.txt',G/'pins.json',out/'micro.v',out/'cells.sdf'])
def check(d,out,sim):
    samples=[x.split() for x in sim.splitlines() if x.startswith('SAMPLE ')]
    diff=[];faults=[]
    for _,l,c,ci,di,s,o,co in samples:
        if int(c)<=162:continue
        a=snap(d,int(l),'last2',int(c))
        assert (ci,di,s)==(a[0],a[2],a[3])
        truth=carry(a)[0][-2:]
        if a[4][-2:]!=o[-2:]:diff.append([l,c,a[4],o])
        if truth!=o[-2:]:faults.append([l,c,truth,o])
    print('diff',diff[:10],'fail',faults[:10],flush=True)
    (out/'samplecheck.json').write_text(json.dumps(dict(sample_count=len(samples),diff=diff,faults=faults),indent=2))
if __name__=='__main__':
    o=P/sys.argv[1];o.mkdir()
    d=allpins()
    for shape in sys.argv[2:] or ['regular','packed','loaded','split','sinks']:
        out=o/shape;out.mkdir()
        history(out,d,shape)
        sim=trial(out/'paired','paired','micro',out/'micro.v',out/'cells.sdf')
        rows=compare(sim,d,out/'paired',shape,True)
        emit_csv(out,'summary','mode cycle lane window ideal full replay ci di s full_O_changes replay_O_changes all_O10_edges_same all_input_edges_same all_O_CO_edges_same',rows)
        check(d,out,sim)
    print(datetime.datetime.now())
