"""Read the first frame of identical RTL stimuli and capture all valid divider operands."""
from pathlib import Path
import shutil,sys,json
from xrun import HERE,BASE,run,stamp
G6=HERE.parent/'results/guard6'
SRC=G6/'design'
GATE=HERE/'gate_g6_slow-paired'
def prepare(out):
    out.mkdir(parents=True)
    for name in ['input.mem','sample.svh','plan.txt']:
        shutil.copyfile(GATE/name,out/name)
    original=(GATE/'bench.sv').read_text()
    assert original.count('seqno<n')==1
    bench=original.replace('seqno<n','seqno<1')
    passive=r'''
    integer xf;
    initial xf=$fopen("inside.txt","w");
    always @(posedge clk) if ($time>=553000 && $time<=5061000) begin
     $fdisplay(xf,"%0t %b %016h %b %06h %025h %b %02h %032h %b %02h %032h %b %b %b %02h %h %h %h",$time,
      dut.core.live[7],dut.core.norm,dut.core.live[1],dut.core.d2,
      {dut.core.math[3].c,dut.core.math[2].c,dut.core.math[1].c,dut.core.math[0].c},
      dut.wr,dut.incoming,dut.wd,dut.store,dut.head,dut.saved,dut.core.take,dut.core.part,dut.core.pop,dut.core.tag,
      dut.core.compact,dut.core.slot,dut.core.result);
    end
'''
    (out/'bench.sv').write_text(bench.replace('endmodule',passive+'endmodule'))
    sources=[SRC/k for k in (SRC/'synth.f').read_text().splitlines()]+[BASE/'tb/simple_sram_8port.v']
    stamp(out,[Path(__file__),*sources,GATE/'bench.sv',out/'bench.sv',out/'sample.svh',out/'input.mem',out/'plan.txt'])
    run(out,'compile',['iverilog','-g2012','-DRTL','-DEXP=1','-s','check_course','-o','sim',*sources,'bench.sv'])
    sim=run(out,'simulate',['vvp','-N','sim'])
    (out/'sim').unlink()
    rows=[l.split() for l in (out/'inside.txt').read_text().splitlines()]
    assert 'FINISHED completed=1 aborted=0' in sim and len(rows)==323
    assert (out/'bus.txt').read_text().lower().splitlines()==(GATE/'expected_bus.txt').read_text().splitlines()[:256]
    assert sum(int(l[1]) for l in rows)==128 and sum(int(l[3]) for l in rows)==128
    print('RTL 323 cycles, 256 transfers, 128 valid divider inputs and outputs')
    for i,l in enumerate(rows):
        if l[6]=='1' and l[7] in ('16','17','19'):
            print(i+1,l[7:10],rows[i-2][2],rows[i-1][2],rows[i-8][4:6],rows[i-7][4:6])
if __name__=='__main__':prepare(Path(sys.argv[1]).resolve())
