"""只读复核共用台原始总线和回读二进制。排除复位、协议重跑，专查公共与压力集。"""
from collections import defaultdict
import csv
import gzip
import json
import argparse
from run import sha,ref,csv_out
from model import HERE,DESIGNS
import pressure


def audit_frames(folder,rows,x,y):
    path=folder/'bus.log.gz'
    actual=(folder/'actual.u16be').read_bytes()
    assert len(actual)==len(rows)*1024
    with gzip.open(path,'rb') as f:
        for seq,row in enumerate(rows):
            i=int(row['id'])
            assert int(row['entry'])==seq
            assert [int(row[k]) for k in ('cycles','reads','writes','first','last','cut')]==[350,192,64,210,350,0]
            assert row['bases']=='0/512/1024/1536'
            frame=x[3072*i:3072*(i+1)]
            wanted=y[1024*i:1024*(i+1)]
            assert sha(frame)==row['qkv_sha256']
            assert sha(wanted)==row['expected_sha256']==row['rtl_sha256']
            assert actual[1024*seq:1024*(seq+1)]==wanted
            prev=0
            seen=bytearray(1536)
            seen_out=bytearray()
            for beat in range(256):
                j,cycle,flag,wr,a,v=f.readline().split()
                cycle=int(cycle)
                assert int(j)==seq and flag==b'0' and int(wr)==int(beat>=192)
                assert prev<cycle<=350 and len(a)==22 and len(v)==32
                prev=cycle
                addrs=int(a,16)
                values=int(v,16)
                if beat<192:
                    assert cycle==beat+2
                    for lane in range(8):
                        addr=(addrs>>(11*lane))&2047
                        assert addr<1536 and not seen[addr]
                        seen[addr]=1
                        assert frame[2*addr]*256+frame[2*addr+1]==(values>>(16*lane))&65535
                else:
                    if beat==192:
                        assert cycle==210
                    for lane in range(8):
                        addr=(addrs>>(11*lane))&2047
                        assert addr==1536+len(seen_out)//2
                        seen_out.extend(((values>>(16*lane))&65535).to_bytes(2,'big'))
            assert prev==350 and all(seen) and bytes(seen_out)==wanted
        assert not f.read()
    return sha(actual),sha(path.read_bytes())


def check(out,inputs):
    assert __debug__
    x=ref.public()[0].astype('>u2').tobytes()+pressure.make()[0].astype('>u2').tobytes()
    assert x[1200*3072:]==(inputs/'stress.qkv.u16be').read_bytes()
    summary=[]
    files=[]
    for mode in DESIGNS:
        rel=f'exp/results/internal/{mode}' if mode in ('base2','lut') else (
            'exp/results/rtl' if mode=='curve10' else f'fixed/results/{mode}/rtl')
        path=HERE.parent/rel
        reports=json.loads((path/'summary.json').read_text())
        byrun=defaultdict(list)
        with (path/'frames.csv').open() as f:
            for r in csv.DictReader(f):
                if r['run']=='stress' or r['run'].startswith('public_'):
                    byrun[r['run']].append(r)
        ids=[int(r['id']) for key in sorted(byrun) for r in byrun[key]]
        assert ids==list(range(1232))
        y=(inputs/f'{mode}.public.u16be').read_bytes()+(inputs/f'{mode}.stress.u16be').read_bytes()
        assert len(y)==1232*1024 and sha(y[:1200*1024])==reports['public_actual_sha256']
        for k,rows in byrun.items():
            readback,bus=audit_frames(path/k,rows,x,y)
            files.append(dict(mode=mode,relative_path=rel+'/'+k,frames=len(rows),
                              actual_sha256=readback,bus_gz_sha256=bus))
        summary.append(dict(mode=mode,path=rel,public=1200,stress=32,words=len(ids)*512,
                            input_beats=192*len(ids),output_beats=64*len(ids),mismatches=0,
                            first=210,last=350,public_sha=sha(y[:1200*1024]),
                            stress_sha=sha(y[1200*1024:]),frames_sha=sha((path/'frames.csv').read_bytes())))
        print('PASS',mode,'1232 frames, 630784 words, 315392 active memory beats')
    out.mkdir(parents=True,exist_ok=False)
    csv_out(out/'rtl_check.csv',summary)
    csv_out(out/'rtl_files.csv',files)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=lambda s: HERE/s,required=True)
    ap.add_argument('--results',type=lambda s: HERE/s,default=HERE/'results')
    a=ap.parse_args()
    check(a.out,a.results)
