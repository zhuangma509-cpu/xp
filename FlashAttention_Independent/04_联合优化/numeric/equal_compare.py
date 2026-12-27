"""Separate mathematical scoring of the exact equal-score path."""
from pathlib import Path
import sys
import itertools
from model import np, ref, integer, stress
from unit import csvfile


def compare(dest):
    x,meta=ref.public()
    public={"all":np.arange(len(x)),"teacher":np.array([0]),"unique":np.sort(np.unique([r["sha"] for r in meta],return_index=True)[1])}
    for key in sorted({r["suite"] for r in meta}):
        public["suite_"+key]=np.array([i for i,r in enumerate(meta) if r["suite"]==key])
    metrics=[]; pairs=[]
    for dataset,a,groups in [("public",x,public),("stress",stress(),{"all":np.arange(32)})]:
        y=integer(a,"wideeq",11)
        real,target=ref.mathematical(a)
        for key,ids in groups.items():
            metrics.append(dict(dataset=dataset,group=key,**ref.metrics(y[ids],real[ids],target[ids],ids),
                                sha=ref.sha(y[ids].astype(">u2").tobytes())))
        for mode,drop in (("base2",0),("curve10",10),("wide",11)):
            before=integer(a,mode,drop)
            delta=abs(y-target)-abs(before-target)
            totals=delta.sum(axis=(1,2))
            if mode=="wide": assert not np.any(delta>0)
            pairs.append(dict(dataset=dataset,before=mode,drop=drop,better=(delta<0).sum(),same=(delta==0).sum(),worse=(delta>0).sum(),
                              frames_better=(totals<0).sum(),frames_same=(totals==0).sum(),frames_worse=(totals>0).sum()))
    csvfile(dest/"math.csv",metrics)
    csvfile(dest/"pairs.csv",pairs)


if __name__=="__main__":
    compare(Path(sys.argv[1]))
