"""Check a timing-order crossover in one real 87th address CARRY4 independently of the startup counter."""
from rescope import *
def run_case(top,out):
    key='core/addr[87]_INST_0_i_4'
    tr=top/'11500/trace';file=tr/'post_time.sdf'
    head,cells=records(file.read_text())
    data=read(top/'analysis/11500_slow_max_BASE.json')['roots'][key]
    assert [data['pin_history'][q][-1] for q in ['DI[0]','S[1]','S[2]','S[0]','CI']]==[[t,'0'] for t in [1531,1704,2131,2268,2290]]
    out.mkdir()
    code=['`timescale 1ps/1ps','module check_course; flash_attention_top dut(); endmodule',
          'module flash_attention_top; sample core(); endmodule','module sample;reg s0,s1,s2,ci,d0; integer d;']
    variants={'original':(520,239),'absent':(520,239),'sword':(539,239),'ciword':(520,255),'single':(520,239),'whole':(520,239)}
    pred={};parts=[head]
    for name,(s_delay,c_delay) in variants.items():
        formula=s_delay-c_delay-137;pred[name]=dict(first=1,stop_exclusive=formula)
        p=cells[key];p=re.sub(r'\(INSTANCE .*',f'(INSTANCE core/{name})',p)
        if name=='absent':p=p.replace('(PATHPULSE (50.0))','')
        if name=='single':p=p.replace(':228.0:228.0',':249.0:249.0')
        p=p.replace(':520.0:520.0',f':{s_delay}.0:{s_delay}.0').replace(':239.0:239.0',f':{c_delay}.0:{c_delay}.0')
        parts.append(p)
        code.append(f'wire [3:0] {name}_c,{name}_o;wire {name}_hi;wire [2:0]{name}_lo;')
        o='{'+name+'_hi,'+name+'_lo}' if name!='whole' else name+'_o'
        code.append(f"CARRY4 {name}(.CI(ci),.CYINIT(1'b0),.DI({{3'b0,d0}}),.S({{1'b0,s2,s1,s0}}),.CO({name}_c),.O({o}));")
        code.append(f'always @({name}.O) if ($time<5000) $display("OBS {name} %0t %b",$time,{name}.O);')
    fmt=' '.join(['%b']*len(variants));args=','.join(q+'.O' for q in variants)
    code.extend(['initial begin',
        '#1531;d0=0;#173;s1=0;#427;s2=0;#137;s0=0;#22;ci=0;#1500;',
        f'$display("FIRST {fmt}",{args});',
        'for(d=0;d<=320;d=d+1) begin',
        "  d0=1'bx;s0=1'bx;s1=1'bx;s2=1'bx;ci=1'bx;#2300;",
        f'  $display("RESET %0d {fmt}",d,{args});',
        '  d0=0;#173;s1=0;#427;s2=0;#137;s0=0;#(d);ci=0;#1500;',
        f'  $display("POINT %0d {fmt}",d,{args});',
        'end','$display("CONE_END");$finish;end endmodule'])
    v=out/'sample.v';sdf=out/'sample.sdf';v.write_text('\n'.join(code)+'\n');sdf.write_text('\n(CELL '.join(parts)+'\n)\n')
    write(out/'prediction.json',pred)
    stamp(out,[Path(__file__),A/'lib_address.py',A/'rescope.py',top/'analysis/11500_slow_max_BASE.json',out/'prediction.json',v,sdf,file,SRC/'glbl.v'])
    elaborate(out,v,None,sdf,'max');sim=simulate(out);endcase(out)
    result={}
    for idx,name in enumerate(variants,2):
        resets=collections.Counter(l.split()[idx] for l in sim.splitlines() if l.startswith('RESET '))
        points=[(int(l.split()[1]),l.split()[idx]) for l in sim.splitlines() if l.startswith('POINT ')]
        assert len(points)==321 and [i for i,_ in points]==list(range(321))
        blocks=[]
        for value,run in itertools.groupby(points,key=lambda t:t[1]):
            x=list(run);blocks.append([x[0][0],x[-1][0],value])
        errors=[d for d,x in points if (x!='0000')!=(0<d<pred[name]['stop_exclusive'])]
        result[name]=dict(reset_states=resets,ranges=blocks,forecasts_different=errors,first=next(l.split()[idx-1] for l in sim.splitlines() if l.startswith('FIRST ')))
        log(name,blocks,'prediction_errors',len(errors),'reset',dict(resets))
    write(out/'result.json',result)
if __name__=='__main__':run_case(A/sys.argv[1],A/sys.argv[2])
