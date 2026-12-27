"""Net-level coverage. In-memory parser adaptation only. No netlist/SDF rewriting."""
import inspect
from common_native import *
from gate304 import graph
from annotations import parser
Counter=collections.Counter
def top_classes(kind):
    if kind=='bare':return graph.Graph, parser.File
    def adapt(cls,mod):
        s=inspect.getsource(cls).replace('flash_attention_top','fa_sram_top').replace('==175 and len(self.ports_out)==227','==32 and len(self.ports_out)==19')
        scope=dict(vars(mod))
        exec(compile(s,str(mod.__file__)+':shell','exec'),scope)
        return scope[cls.__name__]
    return adapt(graph.Graph,graph),adapt(parser.File,parser)
def inspect_models(m,kind):
    Graph,File=top_classes(kind)
    g=Graph(str(m))
    loc={}
    if (m/'ff.tsv').exists():
        for l in (m/'ff.tsv').read_text().splitlines():
            name,cell,site,bel=l.split('\t')
            loc[name]=(cell,site,bel)
    result=dict(netlist=digest(m/'post_time.v'),leaf_cells=len(g.cells),internal_wires=len(g.wires),models=dict(Counter(g.cells.values())),
        top_clock_loads=sum(v=='clk' for v in g.pins.values()),other_input_loads=sum(v in g.ports_in-{'clk'} for v in g.pins.values()),
        top_outputs=len(g.ports_out),dynamic_arc_coverage='UNPROVEN')
    for side in ['slow','fast']:
        sdf=File(str(m),side,'native',full=True)
        mismatches=g.compare(sdf)
        fields={k:v for k,v in sdf.struct.items() if k not in ('design','corner','export')}
        result[side]=fields
        text=sdf.path.read_text()
        fields.update(syntax='OPEN_EOF' if sdf.levels else 'BALANCED',pathpulse=sdf.cnt['PATHPULSE'],
             netlist_extra=len(mismatches[0]),netlist_absent=len(mismatches[1]),source_differences=len(mismatches[2]),
             last_two_nonempty=text.rstrip().splitlines()[-2:])
        reg=parser.register(sdf)
        fields['register']={k:v for k,v in reg.items() if isinstance(v,int)}
        dsps=[n for n,k in g.cells.items() if k=='DSP48E1' and ('/'+n).find('/core/array/')!=-1]
        pins=[(n,f'{q}[{i}]') for n in dsps for q in ('A','B') for i in range(16)]
        fields['array']=dict(dsps=len(dsps),AB_low_pins=len(pins),
            missing_wires=sum(f'{n}/{q}' not in sdf.wire for n,q in pins),
            missing_both_edges=sum(not sdf.both(n,q,'CLK') for n,q in pins))
        ff={n:k for n,k in g.cells.items() if k.startswith('FD')}
        cnt=Counter();missing=[]
        for d,source in g.pins.items():
            if '/' not in d or source in ("1'b0","1'b1"):continue
            name,pin=d.rsplit('/',1)
            if name not in ff or pin=='C':continue
            ok=(name,pin,'neg','C','pos','RECREM') in sdf.check if pin in ('CLR','PRE') else sdf.both(name,pin,'C')
            cnt[pin+'_nonconstant']+=1
            cnt[pin+'_checked']+=int(ok)
            if not ok:missing.append(d)
        fields['FF_data_and_control']=dict(counts=dict(cnt),missing=len(missing),examples=missing[:3])
        entries={}
        for block in text.split('\n(CELL ')[1:]:
            cell=block.split('"',2)[1]
            if cell.startswith('FD'):
                name=block.split('(INSTANCE ',1)[1].split(')',1)[0].replace(chr(92),'')
                entries[name]=(block.count('(PERIOD '),block.count('(WIDTH '),block.count('(SETUPHOLD '))
        assert set(ff)==set(entries)
        fields['FF_clock_record_histogram']={f'{p} PERIOD {w} WIDTH {s} SETUPHOLD':cnt for (p,w,s),cnt in Counter(entries.values()).items()}
        if loc:
            cells={k for k in loc if k in ff and loc[k][0]==ff[k]}
            sites=collections.defaultdict(list)
            for name in cells:sites[loc[name][1]].append(entries[name])
            def count(x):return sum(p==1 and w==2 for p,w,_ in x)
            fields['FF_sites']=dict(placed_rows=len(loc),matched=len(cells),unmatched_names=sorted(set(ff)-cells)[:5],locations=len(sites),
                records_per_occupied_site=dict(Counter(count(x) for x in sites.values())),
                FF_omitted_but_same_site_has_record=sum(len(x)-count(x) for x in sites.values() if count(x)))
        fields['direct_outputs']={}
        for name in ['busy','done']:
            driver=g.pins[name];cell,pin=driver.rsplit('/',1)
            fields['direct_outputs'][name]=dict(driver=driver,primitive=g.cells[cell],clock=g.pins.get(cell+'/C'),
                  c_to_q_in_0p1ps=sdf.arc.get((cell,'C',pin)))
        del sdf
    return result
if __name__=='__main__':
    tag=sys.argv[1];d=N/'runs'/tag
    m=d/'models'
    log=d/'audit'
    log.mkdir()
    stamp(log,[N/'audit.py',N/'common_native.py',Path(graph.__file__),Path(parser.__file__),RC/'timing/gate304.py',d/'export.json',*sorted(m.glob('post_*')),m/'ff.tsv'])
    try:
        r=inspect_models(m,part(tag)[1])
        save(log/'annotations.json',r)
        print('audit',tag,[(s,r[s]['unclosed'],r[s]['direct_outputs']) for s in ('slow','fast')])
    except Exception:
        (log/'diagnosis.log').write_text(traceback.format_exc())
        raise
    finally:snapshot(log)
