"""Process an explicit list of OOC requests with limits on memory and concurrency."""
import sys, os,time,subprocess,concurrent.futures, re
from ooc import P,run
def active():
    return sum(int(n)>120000 for n in subprocess.getoutput('ps -C vivado -o rss=').split())
def free():
    with open('/proc/meminfo') as f:return int(re.search(r'MemAvailable:\s*(\d+)',f.read())[1])/(1<<20)
def main():
    done={}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        while True:
            pending=[]
            for key in (P/'control/queue.txt').read_text().split():
                if key not in done and not (P/f'results/{key}/ooc').exists():pending.append(key)
            for key,f in list(done.items()):
                if f is not None and f.done():
                    try:print('RESULT',key,f.result(),flush=True)
                    except Exception as e:print('EXCEPTION',key,repr(e),flush=True)
                    done[key]=None
            if not pending and not any(done.values()) and (P/'control/queue.stop').exists():return
            maxjob,minfree=map(int,(P/'control/limits').read_text().split())
            if pending and active()<maxjob and free()>minfree:
                k=pending[0]
                print(time.strftime('%H:%M:%S'),active(),round(free(),1),'GiB available',flush=True)
                done[k]=pool.submit(run,k)
                time.sleep(8)
            time.sleep(3)
if __name__=='__main__':main()
