"""Read-only internal trace of the original slow-paired diagnostic and RTL.
Probe modules and issued read/write conditions are identical. No stimulus or comparison edits.
"""
from pathlib import Path
import re,sys,json,shutil,tempfile
from audit import T,P,txt,sha,mark
sys.path.insert(0,str(P/'physical'))
from xrun import stamp,trim
from gate_guard import run_mode
def view(rtl):
    ss=['    integer intfd; initial intfd=$fopen("pipeline.txt","w");',
        '    always @(posedge clk) if ($time >= 553000 && $time <= 5061000) begin']
    def put(tag,args):
        ss.append('        $fdisplay(intfd,"'+tag+' %0d'+' %h'*len(args)+'",($time-539000)/14000,'+','.join(args)+');')
    put('Q',['dut.core.'+x for x in ['wr','commit_idx','save','load_idx','wd','saved']]+['wr','wd'])
    for n in range(4):
        def unit(nm):
            w=f'math[{n}].{nm}'
            return 'dut.core.'+(w if rtl else '\\'+w+' ')+'.'
        h=unit('history');a=unit('unit')
        put('M'+str(n),[h+x for x in ['b0','b1','alpha','c']]+[a+x for x in ['u[34:10]','d','y']])
        def snap(i,signal):
            w=f'step[{i}].{signal}'
            return a+(w if rtl else '\\'+w+' ')
        def trial(i):
            z=snap(i,'next_r')
            if rtl or i not in ends:return z
            return '{'+z+','+snap(i,'next_r__0')+'}'
        ends=[1,4,7,10,13,15]
        put('R'+str(n),[snap(i,'sampled.rr') for i in ends])
        put('D'+str(n),[snap(i,'sampled.dd') for i in ends])
        put('A'+str(n),[trial(i) for i in range(1,16)])
    ss.append('    end\n')
    return '\n'.join(ss)
def main(dest):
    dest.mkdir()
    net=T/'guard6/probe';src=T/'guard6/design';prev=P/'physical/gate_g6_slow-paired'
    assert txt(net/'input.sha256').split()[0]==sha(T/'guard6/ooc/result.dcp')
    assert mark(src)==json.loads(txt(src.parent/'config.json'))['sha256']
    for nm in ['sample.svh','plan.txt','input.mem','expected.mem','expected_bus.txt','annotations.json','config.json']:
        shutil.copyfile(prev/nm,dest/nm)
    bench=txt(prev/'bench.sv')
    assert bench.count('endmodule')==1
    code='`ifdef RTL\n'+view(True)+'`else\n'+view(False)+'`endif\n'
    post=txt(net/'post_time.v')
    for ident in re.findall(r'\\\S+ ',view(False)):
        assert ident in post,ident
    (dest/'bench.sv').write_text(bench.replace('endmodule',code+'endmodule'))
    stamp(dest,[Path(__file__),prev/'bench.sv',dest/'bench.sv',net/'post_time.v',net/'post_time.sdf'])
    for m in ['rtl','slow-paired']:
        result=run_mode(dest,src,net,m,4)
        if m=='rtl':assert result['status']=='PASS'
        p=dest/m
        assert (p/'pipeline.txt').is_file()
        print(m,'logs',len(txt(p/'pipeline.txt').splitlines()),'reproduced bus/output',
              [sha(p/n)==sha(prev/m/n) for n in ('bus.txt','output.mem')],flush=True)
        if m=='slow-paired':
            assert result['annotations']==1
            assert all(sha(p/n)==sha(prev/m/n) for n in ('bus.txt','output.mem'))
    print('Observed failure repeated. See per-stage differences.')
if __name__=='__main__':main(Path(sys.argv[1]).resolve())
