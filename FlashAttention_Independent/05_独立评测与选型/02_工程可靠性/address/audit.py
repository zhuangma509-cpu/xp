"""Read archived traces, retest timing/optimizer assertions, regenerate compact tables in a NEW destination."""
from verify import *
from optcheck import rows_for

class CompleteAudit(Audit):
    def proof(self):
        super().proof()
        self.sources.update([Path(__file__),A/'optcheck.py',A/'run.sh'])
        for rel,orig in [(name,T/'address307/trace'/name) for name in ['cone.v','post_time.sdf','post_time_fast.sdf','pins.json']]+[('diag.sdf',T/'pulse_link/307_slow_all/cone.sdf')]:
            assert self.load(top/'12000/trace'/rel)==self.load(orig)
        assert re.search(r"LUT3 #\(\s*\.INIT\(8'hB8\)\)\s*\\addr\[11\]_INST_0_i_3\s",self.load(top/'11500/trace/cone.v'))
        f=self.hist(top/'11500/fast_max/BASE/events.txt',495750)
        lut='core/addr[11]_INST_0_i_3/'
        assert all(f[lut+'I'+str(i)]==[(0,'x'),(t,'0')] for i,t in enumerate([515,961,975]))
        assert f[lut+'O']==[(0,'x')]
        f=self.hist(top/'11500/slow_max/BASE/events.txt',495750)
        assert all(f['core/addr[43]_INST_0_i_2/O['+str(i)+']']==[(0,'x'),(2438,'0'),(2441,'x')] for i in range(3))
        ph=self.hist(top/'12000/diag_max/FRAME/events.txt',604000)
        pins=['core/addr[58]_INST_0_i_1/O[3]','core/addr[58]_INST_0/I5','core/addr[58]_INST_0/O']+[k+'/'+v for v in ['DI[0]','S[2]','S[3]','CO[0]','O[1]','O[2]','O[3]']]
        times=[596118,596614,596738,596102,596196,596539,596628,596778,596738,596738]
        assert all(t in [dt for dt,v in ph[n]] for n,t in zip(pins,times))
        vectors=[]
        for title,case in [('grouped',top/'12000/diag_max/FRAME'),('separate',top/'porttest/12000_diag_max_single')]:
            hist=self.hist(case/'events.txt',604000)
            for tm in [596102,596118,596196,596539,596614,596628,596738,596752,596778,597121,604000]:
                vectors.append([title,tm,*(vector(hist,k+'/'+q,tm,4,']') for q in ['DI','S','CO','O']),state(hist[pins[1]],tm),state(hist[pins[2]],tm)])
        self.csv('transition','case ps DI S CO O LUT58_I5 LUT58_O',vectors)
    def census(self):
        super().census()
        desc=self.load(A/'boot/xelab-help.txt');assert '--O0 ' in desc and '--debug arg' in desc
        data=[]
        for probe,folder in [('pair','pair_sweep'),('first','order87'),('chains','chains2/slow_max')]:
            for tag,flags in [('default',[]),('off',['--O0']),('debug',['--debug','all'])]:
                d=A/folder if tag=='default' else A/'optim'/(probe+'_'+tag)
                cmd=next(shlex.split(l) for l in self.load(d/'commands.txt').splitlines() if ' xelab ' in l)
                assert cmd.count('-sdfmax')==1 and not any('nospecify' in s or 'notimingcheck' in s for s in cmd)
                k=cmd.index('-transport_int_delays')
                assert cmd[k:k+5]==['-transport_int_delays','-pulse_int_r','0','-pulse_r','0']
                assert cmd[k-len(flags):k]==flags
                del cmd[k-len(flags):k]
                sim=self.load(d/'sim.log')
                assert sim.count('CONE_END')==1 and 'Timing violation' not in sim and 'Fatal:' not in sim
                rows=rows_for(probe,sim)
                if tag=='default':ref=rows;baseline=cmd
                assert rows==ref and cmd==baseline
                stable=[x for x in rows if x.startswith(('SUM ','POINT ','FIRST ','RESET '))]
                assert len(stable)==dict(pair=4804,first=643,chains=105)[probe]
                data.append([probe,tag,' '.join(flags),len(stable),len(rows),rows==ref])
        self.csv('optimizers','probe variant flags stable_rows all_rows identical_in_order',data)
        self.summary['optimization']=dict(paired_runs=6,equal_streams=6)
        assert 'not currently supported in path declarations' in self.load(A/'focus_bits/iverilog_specify/compile.log')
        assert '--O0' in desc
if __name__=='__main__':
    assert re.fullmatch('[A-Za-z0-9_-]+',sys.argv[1])
    CompleteAudit(A/sys.argv[1]).run()
