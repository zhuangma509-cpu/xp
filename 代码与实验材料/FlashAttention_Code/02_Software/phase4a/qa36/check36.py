"""Python 3.9+. Check completed matrix evidence, not simulation provenance or timing."""
import csv,hashlib,re,sys
from pathlib import Path
from collections import Counter
p=Path(__file__).resolve().parent
root=Path(sys.argv[1]).resolve()
def load(f):
 with f.open(encoding='utf-8-sig',newline='') as h:return list(csv.DictReader(h))
def key(r):return tuple(r[x] for x in 'version sim case exp prefetch cross profile'.split())
def need(ok,why):
 if not ok:raise ValueError(why)
def ev(s):
 f=(root/s).resolve()
 need(root in f.parents and f.is_file() and f.stat().st_size>0,s)
 return f
def digest(f):
 a=f.read_text(encoding='ascii').split()
 need(len(a)==512 and all(re.fullmatch('[0-9a-fA-F]{4}',i) for i in a),str(f))
 return hashlib.sha256(bytes.fromhex(''.join(a))).hexdigest()
matrix={key(r):r for r in load(p/'matrix36.csv')}
v={r['case']:r for r in load(p/'vectors.csv')}
need(len(matrix)==106 and len(v)==26,'broken reference')
used=set();seen=set();cycles={}
for r in load(ev('reports/phase36_matrix.csv')):
 k=key(r); ver,sim,name,e,pf,c,t=k
 need(k in matrix and k not in seen,(k,'unexpected/duplicate'))
 seen.add(k)
 count=int(r['cycles'])
 need(count==int(matrix[k]['v3_cycles']),(k,'cycle drift',count))
 need(r['status']=='PASS' and 0<count<100000,(k,'status/cycles'))
 need([int(r[x]) for x in 'read_q read_k read_v writes unique_words mac mismatches'.split()]==[64,128,128,64,512,16384,0],(k,'counts'))
 for n in 'qkv':need(digest(ev(r[n+'_path']))==v[name][n+'_sha'],(k,n))
 out=ev(r['output_path']);log=ev(r['log_path'])
 need(out!=log and out not in used and log not in used,(k,'reused path'));used.update([out,log])
 need(digest(out)==matrix[k]['expected_sha'],(k,'output'))
 a=log.read_text(encoding='utf-8-sig',errors='replace')
 need('FAIL:' not in a and not re.search(r'^\s*(?:FATAL|ERROR):',a,re.M),(k,'log error'))
 if name=='sample' and t=='normal':
  need(f'PASS: all 512 output words match golden ({count} compute cycles)' in a,(k,'official TB'))
 line=f'PASS: exp={e} prefetch={pf} cross={c} stress={int(t=="stress")} cycles={count}'
 need(line in a.splitlines(),(k,'monitor PASS missing or wrong'))
 if name=='sample':
  grp=ver,e,pf,c,t
  need(cycles.setdefault(grp,count)==count,(grp,'backend cycle mismatch'))
need(set(matrix)==seen,('missing',sorted(set(matrix)-seen)[:5]))
print('OK: 106 evidence rows',dict(Counter(k[0] for k in seen)))
for ver in ('V3','V4-R','V4-H','V4-RH'):
 print(ver,'sample P=C=1 LUT/BASE2',*[cycles[ver,e,'1','1','normal'] for e in ('0','1')])
print('Check raw traces, compilation manifests and physical reports separately.')
