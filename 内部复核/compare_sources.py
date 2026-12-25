"""Compare course Verilog/Python to local upstream ZIPs only. No network or execution of upstream files."""
from pathlib import Path
import re,sys,csv,zipfile,keyword,tokenize,io
HERE=Path(__file__).resolve().parent
PKG=HERE.parent/'代码与实验材料'/'FlashAttention_Code'
K=16
RESERVED=set('''always always_ff always_comb always_latch assign begin end posedge negedge or if else reg wire logic integer int signed unsigned initial genvar generate endgenerate for while case casez default endcase module endmodule parameter localparam input output inout function endfunction task endtask return automatic typedef enum struct bit time repeat wait forever disable specify do unique generate join fork'''.split())|set(keyword.kwlist)
def parse(name,data):
    if name.endswith('.py'):
        return [t.string for t in tokenize.generate_tokens(io.StringIO(data).readline) if t.type in (tokenize.NAME,tokenize.NUMBER,tokenize.OP,tokenize.STRING)]
    text=re.sub(r'//[^\n]*|/\*.*?\*/',' ',data,flags=re.S)
    return re.findall(r"""[a-zA-Z_$][\w$]*|\d*'[sS]?[hHoObBdD][a-zA-Z0-9_?]+|\d+|===|!==|==|!=|&&|\|\||<=|>=|>>|<<|\S""",text)
def normal(tokens):
    return ['ID' if t not in RESERVED and re.match(r'[a-zA-Z_$]',t) else t for t in tokens]
def longest(local,remote):
    lookup={}
    for f,t in local.items():
        for i in range(len(t)-K+1):
            lookup.setdefault(tuple(t[i:i+K]),[]).append((f,i))
    best=K-1
    found=['<16','','','']
    for g,u in remote.items():
        for j in range(len(u)-K+1):
            for f,i in lookup.get(tuple(u[j:j+K]),()):
                t=local[f]
                if i and j and t[i-1]==u[j-1]:continue
                n=K
                while i+n<len(t) and j+n<len(u) and t[i+n]==u[j+n]:n+=1
                if n>best:
                    best=n
                    found=[n,f,g,' '.join(t[i:i+n])[:250]]
    return found
def main():
    rows=csv.writer(sys.stdout,lineterminator='\n')
    rows.writerow(['zip','commit','group','type','local_count','remote_count','exact_files','longest_tokens','local','public','sample'])
    for lang,suffixes in [('hdl',('.sv','.v','.svh','.vh')),('python',('.py',))]:
        group='01_Verilog_HDL' if lang=='hdl' else '02_Software'
        files={str(p.relative_to(PKG)):parse(p.name,p.read_text(errors='replace')) for p in sorted((PKG/group).rglob('*')) if p.name.endswith(suffixes) and 'official' not in p.parts}
        for z in sorted(Path(sys.argv[1]).glob('*.zip')):
            with zipfile.ZipFile(z) as src:
                other={p:parse(p,src.read(p).decode('utf-8-sig',errors='replace')) for p in src.namelist() if p.endswith(suffixes)}
                commit=src.comment.decode()
            if not other:continue
            for label in ('main','extra'):
                local={f:t for f,t in files.items() if ('/main/' in f)==(label=='main')}
                for variant in ('literal','id_masked'):
                    a,b=local,other
                    if variant!='literal':
                        a,b=({f:normal(t) for f,t in c.items()} for c in (local,other))
                    exact=sum(1 for t in a.values() if len(t)>=K and t in b.values())
                    rows.writerow([z.stem,commit,label,lang+'_'+variant,len(a),len(b),exact,*longest(a,b)])
if __name__=='__main__':main()
