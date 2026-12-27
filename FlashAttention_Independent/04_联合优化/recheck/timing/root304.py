"""Find first address-unknown paths in the independently extracted control cone, replay the three terminal CARRY cells."""
from incident import P,Path,datetime,sys,stamp,json,csv,re
from micro import trial
A=P/'address304/trace'
M=P/'export_fast304/models'
def main(out):
    out.mkdir();files=[Path(__file__),P/'micro.py',A/'cone.v',A/'pins.json']
    s=json.loads((A/'pins.json').read_text())
    with (out/'summary.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow('side mode cell CI DI S O_ideal O_cone O_replay'.split())
        for side,locations in [('slow',[10]),('fast',[36,77])]:
            simdir=A/(side+'-extra');e=simdir/'events.txt'
            prediction=P/'address304/predictions'/(side+'-extra')/'prediction.json'
            target=json.loads(prediction.read_text());t=target['t_ps']
            assert t==565000
            state={};steps=[]
            for row in e.open():
                tag,ps,pin,v=row.split();ps=int(ps)
                if ps>t:break
                if tag=='V': steps.append((ps,pin,v))
                state[pin]=v
            roots=set();walks=[]
            def walk(path):
                key=path[-1].rsplit('/',1)[0]
                active=[(key+'/'+k,v) for k,v in s[key]['inputs'].items() if state.get(key+'/'+k)=='x']
                if active:
                    for sink,v in active:
                        assert state.get(v)=='x'
                        walk(path+[sink,v])
                else:roots.add(key);walks.append(path)
            for j in target['unknown_positions']:
                source=f'sram_addr[{j}]_INST_0/O'
                assert state[source]=='x'
                walk([source])
            assert roots=={f'core/addr[{j}]_INST_0_i_1' for j in locations}
            drive=[x for x in steps if x[1].rsplit('/',1)[0] in roots]
            (out/(side+'_origins.json')).write_text(json.dumps(dict(paths=walks,events=drive),indent=2))
            sdf=M/('post_time.sdf' if side=='slow' else 'post_time_fast.sdf');files.extend([sdf,e,prediction])
            chunks=sdf.read_text().split('\n(CELL ')
            keep=[b for b in chunks[1:-1] if b.split('(INSTANCE ')[1].split(')')[0].replace('\\','') in roots]
            assert len(keep)==len(roots)
            text='\n(CELL '.join([chunks[0]]+keep)+'\n)\n'
            assert text.count('(')==text.count(')')
            net=['`timescale 1ps/1ps','module test; flash_attention_top dut(); initial begin #565010;$display("MICRO_END");$finish;end endmodule',
                 'module flash_attention_top; cone core(); endmodule','module cone;']
            for j in locations:
                k=f'core/addr[{j}]_INST_0_i_1'
                p='\\'+k.split('/')[1]+' '
                net.append(f'reg ci{j}; reg [3:0] di{j},s{j}; wire [3:0] o{j},c{j};')
                if j==10:
                    net.append(f'wire high{j}; wire [2:0] low{j}; assign o{j}={{high{j},low{j}}};')
                    net.append(f"CARRY4 {p}(.CI(ci{j}),.CYINIT(1'b0),.DI({{3'b0,di{j}[0]}}),.S({{1'b0,s{j}[2],s{j}[1],s{j}[0]}}),.O({{high{j},low{j}}}),.CO(c{j}));")
                else:
                    net.append(f'wire [3:1] high{j}; wire low{j},co{j};wire [2:0] col{j}; assign o{j}={{high{j},low{j}}};assign c{j}={{co{j},col{j}}};')
                    net.append(f"CARRY4 {p}(.CI(1'b0),.CYINIT(1'b0),.DI(di{j}),.S({{s{j}[3],s{j}[2],s{j}[1],s{j}[0]}}),.O({{high{j},low{j}}}),.CO({{co{j},col{j}}}));")
                net.append('initial begin')
                t0=0
                for t,kp,v in drive:
                    part,port=kp.rsplit('/',1)
                    if part!=k or not port.startswith(('S','DI','CI')) or t==0:continue
                    dst=port.replace('DI',f'di{j}').replace('S',f's{j}').replace('CI',f'ci{j}')
                    net.append(f"#{t-t0};{dst}=1'b{v};");t0=t
                net.append('end')
                net.append(f'initial begin #565000;$display("SITE {j} %b %b %b %b",{p}.CI,{p}.DI,{p}.S,{p}.O);end')
                params=','.join(p+'.'+v for v in ['CI','DI','S','O','CO'])
                net.append(f'always @({params}) $display("EVENT {j} %0t %b %b %b %b %b",$time,{params});')
            net.append('endmodule')
            v=out/(side+'.v');v.write_text('\n'.join(net)+'\n');files.append(v)
            for mode,body in [('ug900',text),('paired',text),('separate',text.replace('(PATHPULSE (50.0))','(PATHPULSE (0.0))'))]:
                tag=side+'_'+mode
                sfile=out/(tag+'.sdf');sfile.write_text(body);files.append(sfile)
                sim=trial(out/tag,'ug900' if mode=='separate' else mode,'test',v,sfile,field='max' if side=='slow' else 'min')
                for r in (l.split() for l in sim.splitlines() if l.startswith('SITE ')):
                    _,j,ci,di,sel,o=r
                    k=f'core/addr[{j}]_INST_0_i_1'
                    orig=''.join(state[k+f'/O[{z}]'] for z in [3,2,1,0])
                    assert ci=='0' and di==sel=='0000'
                    row=[side,mode,k,ci,di,sel,'0000',orig,o]
                    w.writerow(row);f.flush();print(row,flush=True)
    stamp(out,files);print(datetime.datetime.now())
if __name__=='__main__':main(P/sys.argv[1])
