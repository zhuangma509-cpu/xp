"""Sample memory, swap and free space without touching any simulator process."""
from pathlib import Path
import sys,time,datetime,shutil
pid=Path('/proc')/sys.argv[1]
root=Path(__file__).resolve().parent
print('time,available_MiB,used_swap_MiB,swap_in_pages,swap_out_pages,disk_free_MiB,elab_rss_MiB')
def counters(path,keys):
    raw=[s.split() for s in Path(path).read_text().splitlines()]
    byname={r[0].rstrip(':'):int(r[1]) for r in raw if r[0].rstrip(':') in keys}
    return [byname[k] for k in keys]
while True:
    mem,size,left=counters('/proc/meminfo',['MemAvailable','SwapTotal','SwapFree'])
    i,o=counters('/proc/vmstat',['pswpin','pswpout'])
    rss=0
    for p in Path('/proc').glob('[0-9]*'):
        try:
            if (p/'comm').read_text().strip()=='xelab' and (p/'cwd').resolve().is_relative_to(root):
                rss+=counters(p/'status',['VmRSS'])[0]
        except (OSError, KeyError):pass
    print(datetime.datetime.now().astimezone().isoformat(),mem//1024,(size-left)//1024,i,o,shutil.disk_usage(root).free//1024**2,rss//1024,sep=',',flush=True)
    if not pid.exists() or b'suite.py' not in (pid/'cmdline').read_bytes():break
    time.sleep(10)
