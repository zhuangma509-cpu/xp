from runner import *
check()
shutil.copyfile(A/'mux.v',B/'mux.v')
for corner,loc in [('slow_max','post_time.sdf'),('fast_min','post_time_fast.sdf')]:
    raw=(M/loc).read_text()
    body=raw.split('(CELL \n')
    ident=r'(INSTANCE sram_addr\[4\]_INST_0)'
    orig='(CELL \n'+next(v for v in body if ident in v)
    assert '(CELLTYPE "LUT3")' in orig and '(PATHPULSE (50.0))' in orig
    for pulse in [50,20,0,None]:
        cell=orig.replace('    (PATHPULSE (50.0))\n','') if pulse is None else orig.replace('PATHPULSE (50.0)',f'PATHPULSE ({pulse}.0)')
        plain=cell.replace(ident,'(INSTANCE pcell)').replace('"LUT3"','"plainmux"')
        for engine in ('iv','x'):
            if engine=='iv' and corner!='slow_max':continue
            d=B/f'{engine}_{corner}_{pulse}';d.mkdir()
            shutil.copyfile(B/'mux.v',d/'bench.v')
            (d/'sample.sdf').write_text(body[0]+(cell if engine=='x' else '')+plain+')\n')
            if engine=='iv':
                r={'compile':call(d,'compile','iverilog','-g2012','-gspecify','-Tmax','-DIV','-s','check','-o','runner','bench.v')}
                if not r['compile']:
                    r['sim']=call(d,'sim','vvp','-N','runner','-sdf-verbose')
                    (d/'runner').unlink()
                dump(d/'return.json',r);print(d.name,r)
            else:xrun(d,corner.split('_')[1])
