"""Cross-run ordinary specify-only microcircuits, separately from the timing-netlist evidence."""
from lib_address import *
def one(root,net,top,variants):
    root.mkdir()
    records={}
    for name in variants:
        case=root/name;case.mkdir()
        stamp(case,[net,Path(__file__),A/'lib_address.py'])
        if name.startswith('iverilog'):
            timed(case,'version',['iverilog','-V'])
            opts=['-gspecify','-Tmax'] if name=='iverilog_specify' else ['-gno-specify']
            comp=timed(case,'compile',['iverilog','-g2012',*opts,'-s',top,'-o','test',net])
            sim=timed(case,'sim',['vvp','-N','test'])
            (case/'test').unlink()
        else:
            comp=timed(case,'compile',['xvlog',net])
            opts=TRANSPORT+EXTRA
            if name=='paired':opts=opts+['-pulse_e','0']
            if name=='two':opts=TRANSPORT
            if name=='default':opts=[]
            elab=timed(case,'elab',['xelab','work.'+top,*opts,'-s','test','-mt','2'])
            sim=simulate(case,marker='END_STATE')
            assert 'SDF backannotation' not in elab
        assert sim.count('END_STATE')==1 and 'Fatal:' not in sim
        end=next(l.split()[1:] for l in sim.splitlines() if l.startswith('END_STATE '))
        log(name,end)
        records[name]=dict(observed=end,compiler_warnings=[l for l in comp.splitlines() if 'warn' in l.lower()])
        endcase(case)
        write(root/'results.json',records)
if __name__=='__main__':one(A/sys.argv[1],A/sys.argv[2],sys.argv[3],sys.argv[4:])
