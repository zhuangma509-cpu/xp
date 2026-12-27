"""Repeat passive first-frame monitoring. Read named internal nets of the compiled SIMPRIM model."""
from probe import *
from incident import PIN
def inside(out,info):
    ref(out,info)
    base=P/'g6probe'
    for f in ('sample.svh','input.mem','expected.mem','expected_bus.txt','plan.txt','config.json'):
        assert (out/f).read_bytes()==(base/f).read_bytes(),f
    source=(base/'bench.sv').read_text()
    extra=['`ifndef RTL','integer infd; initial infd=$fopen("inside.txt","w");']
    names=[]
    for lane in range(4):
        for tag in ['last2','up2']:
            p=f'dut.core.\\math[{lane}].unit .\\{PIN[tag][0]} .'
            names.append((str(lane),tag,p))
    names.append(('ctrl','fast','dut.core.\\addr[79]_INST_0_i_2 .'))
    names.append(('ctrl','slow','dut.\\sram_addr[4]_INST_0 .'))
    keys='CI CYINIT DI S CI_in CYINIT_in DI_in S_in CO_fb O CO'.split()
    for l,k,p in names:
        read=keys if k!='slow' else 'I0 I1 I2 INIT_REG O'.split()
        params=','.join(p+x for x in read)
        fmt=' %b'*len(read)
        limit=650000 if l=='ctrl' else 5061000
        txt=f'$fdisplay(infd,"%0t {l} {k}{fmt}",$time,{params});'
        extra.append(f'always @({params}) if($time<={limit}) '+txt)
        extra.append(f'always @(posedge clk) if($time<={limit}) '+txt.replace(l+' '+k,l+' @'+k))
    extra.append('`endif')
    (out/'bench.sv').write_text(source.replace('endmodule','\n'.join(extra)+'\nendmodule'))
    (out/'pin_order.txt').write_text('CARRY4 '+' '.join(keys)+'\nLUT3 I0 I1 I2 INIT_REG O\n')
    files=[Path(__file__),P/'probe.py',P/'incident.py',base/'bench.sv',base/'pins.json',out/'bench.sv',xrun.SRC/'unisims/CARRY4.v',xrun.SRC/'unisims/LUT3.v']
    (out/'probe.sha256').write_text(''.join(xrun.digest(p)+'  '+str(p.resolve())+'\n' for p in files))
if __name__=='__main__':
    g.timed=timed
    g.reference=inside
    g.main()
