from pathlib import Path
A=Path(__file__).resolve().parent
def apply(name,before,after):
    raw=(A/name).read_text()
    for k,v in zip(before,after):
        assert k in raw
        raw=raw.replace(k,v)
    exec(compile(raw,str(A/name),'exec'),dict(__file__=str(A/name),__name__='__main__'))
apply('tabulate.py',["'slow_core','slow_all'"],["'slow_core','slow_all','slow_ready','slow_pending','slow_last','slow_pair'"])
apply('finish_check.py',["A/'results'",'len(cases)==30',"'ready','pending'"],["A/'final'",'len(cases)==32',"'ready','pending','last','pair'"])
