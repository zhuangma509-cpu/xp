"""Map the two-cell pulse probe to ordinary Verilog. All delays are generated from the archived cell, not a vendor model."""
from rescope import *
def logic(shift=False,simplified=False):
    a=(A/'pair_sweep/pair.v').read_text();sdf=(A/'pair_sweep/pair.sdf').read_text()
    sdf=sdf.replace('"CARRY4"','"adder_probe"').replace('"LUT6"','"edge_probe"').replace('(VENDOR "XILINX")','(VENDOR "diagnostic")')
    a=a.replace('CARRY4 add','adder_probe add').replace("LUT6 #(.INIT(64'h556AFFFF556A0000)) lut",'edge_probe lut')
    a+=r'''
module adder_probe(input CI,CYINIT,input [3:0] DI,S,output [3:0] CO,O);
    wire [3:0] previous={CO[2:0],CI|CYINIT};
    wire [3:0] data=DI, sel=S;
    assign O=sel ^ previous;
    assign CO=(~sel & data)|(sel & previous);
    specify
'''
    for pin in ['CI','CYINIT']+[q+f'[{i}]' for q in ['DI','S'] for i in range(4)]:
        for dest in ['CO','O']:
            for j in range(4):
                v=0 if not shift else {('S','CO'):508,('S','O'):582,('DI','CO'):526,('DI','O'):615}.get((pin.split('[')[0],dest),0)
                a+=f'      ({pin} => {dest}[{j}])=({v},{v});\n'
    a+='''    endspecify
endmodule
module edge_probe(input I0,I1,I2,I3,I4,I5,output O);
    assign O=I5;
    specify
'''
    for j in range(6):a+=f'      (I{j} => O)=(124,124);\n'
    a+='''    endspecify
endmodule
'''
    if simplified:
        a=a.replace('assign CO=(~sel & data)|(sel & previous);','assign CO={3\'b000, (~sel[0] & data[0])};')
    return a,sdf
def test(folder,style):
    out=folder/style;out.mkdir()
    no_sdf=style in ('static','icarus','logic')
    net,sdf=logic(no_sdf,style=='reduced')
    f=out/'map.v';s=out/'map.sdf'
    inputs=[Path(__file__),A/'lib_address.py',A/'rescope.py',A/'pair_sweep/pair.sdf',A/'pair_sweep/pair.v',A/'pair_sweep/sim.log',f]
    if not no_sdf:s.write_text(sdf);inputs.append(s)
    if style=='icarus':
        # Icarus cannot compile single bit destinations with a scalar source and a wide destination.
        net='\n'.join(l for l in net.splitlines() if 'CI =>' not in l and 'CYINIT =>' not in l)+'\n'
    f.write_text(net);stamp(out,inputs)
    if style in ['icarus','logic']:
        timed(out,'compile',['iverilog','-g2012','-gspecify' if style=='icarus' else '-gno-specify','-s','check_course','-o','test',f])
        raw=timed(out,'sim',['vvp','-N','test'])
        (out/'test').unlink()
    else:
        timed(out,'compile',['xvlog',f])
        opts=[] if no_sdf else ['-sdfmax','/check_course/dut='+str(s)]
        el=timed(out,'elab',['xelab','work.check_course',*opts,*TRANSPORT,*EXTRA,'-s','test','-mt','2'])
        assert el.count('SDF backannotation was successful')==int(not no_sdf)
        assert all('43-3431' in l for l in el.splitlines() if l.startswith('WARNING:'))
        raw=simulate(out)
    assert 'CONE_END' in raw
    endcase(out)
    comp=lambda sim:[l.split()[1:] for l in sim.splitlines() if l.startswith('POINT ')]
    u,w=comp(raw),comp((A/'pair_sweep/sim.log').read_text())
    assert len(u)==len(w)==2402
    wrong=[int(row[0]) for row in u[1:] if row[1]!='1000']
    controls=[int(row[0]) for row in u[1:] if row[2]!='1000']
    diffs=[t for t,b in zip(u,w) if t!=b]
    resets=[l for l in raw.splitlines() if l.startswith('RESET ') and any(q!='0111' for q in l.split()[2:])]
    r=dict(style=style,first=u[0],affected=len(wrong),affected_points=wrong,control_bad=len(controls),control_points=controls,
           six_modes_mismatch=len(diffs),initialization_anomalies=len(resets))
    write(out/'result.json',r);log(style,r['first'],len(wrong),len(controls),'ref_mismatch',len(diffs),'badreset',len(resets))
if __name__=='__main__':
    top=A/sys.argv[1];top.mkdir()
    for case in sys.argv[2:]:test(top,case)
