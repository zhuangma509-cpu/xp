"""Run enhanced and/or original course tests on assembled candidates."""
from bench import P,test
import json, argparse
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('kind',choices=['teacher','full','smoke','stress'])
    ap.add_argument('cores',nargs='+')
    ap.add_argument('-j',type=int,default=3)
    opt=ap.parse_args()
    for key in opt.cores:
        folder=P/'results'/key
        path=folder/'config.json'
        if path.exists():
            cfg=json.loads(path.read_text());mode=cfg['recipe']['mode']
        else:
            cfg=json.loads((folder/'smoke/pass.json').read_text());mode=cfg['mode']
        test(key,mode,cfg['first'],opt.kind,cfg['order'],opt.j)
