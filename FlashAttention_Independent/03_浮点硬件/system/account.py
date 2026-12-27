"""Replay bus and lower bounds. No predicted end-to-end latency for unbuilt systems."""
import argparse
import csv
from pathlib import Path
from math import ceil

HERE = Path(__file__).resolve().parent


def bus(log):
    rd, wr, ins, outs = [], [], [], []
    for line in log.read_text().splitlines():
        if line.startswith("BUS "):
            _, t, w, ad, data = line.split()
            t, addr = int(t), int(ad, 16)
            assert len(data) == 32 and len(ad) == 22 and int(data, 16) >= 0 and w in ("0", "1")
            (wr if int(w) else rd).append(t)
            (outs if int(w) else ins).extend((addr >> (11*i)) & 2047 for i in range(8))
    assert rd == list(range(2,194)) and sorted(ins) == list(range(1536))
    assert outs == list(range(1536,2048))
    assert ins[:8] == [32*i for i in range(8)]
    assert ins[160*8:160*8+8] == list(range(1280,1288))
    pred = []
    for g in range(2):
        for i in range(8):
            for j in range(4):
                arrival = 210 + 2*(g*32+j*8+i)
                pred.append(max(arrival, pred[-1]+1 if pred else 0))
    assert wr == pred and wr[-1] == 350 and "DONE 350" in log.read_text().splitlines()
    issue = set(range(36,292))
    accesses = set(rd+wr)
    assert len(issue & accesses) == 192 and 350-len(issue|accesses) == 30
    print("PASS teacher. Reads", len(rd), "writes",len(wr),"first/last",wr[0],wr[-1],
          "bytes",(len(ins)+len(outs))*2, "overlap with documented issue window",len(issue&accesses))


def layout():
    rows = []
    for code, payload, scales, padding in (
        ("uq88_or_fp16",3072,0,0), ("qk8_v16",2048,0,0), ("qk16_v8",2560,0,0),
        ("fp8",1536,0,0), ("mx_rows_packed",1536,48,0),
        ("mx_rows_word_aligned",1536,48,48), ("mx_rows_beat_aligned",1536,48,15*48),
        ("mx_v_transposed_implicit",1536,64,0), ("mx_v_transposed_explicit",1536,64,512)):
        b = payload + scales + padding
        r = ceil(b/16)
        rows.append(dict(layout=code, payload_B=payload,scale_B=scales,pad_B=padding,
                         read_B=b,read_words=ceil(b/2),read_beats=r,write_beats=64,total_B=b+1024,
                         bus_beats=r+64,mac_per_B=16384/(b+1024),
                         cold_lower_bound=1+max(r+64,16384//64)))
    assert [x["read_beats"] for x in rows] == [192,128,160,96,99,102,144,100,132]
    return rows


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--bus",type=Path,default=HERE/"teacher_bus.log")
    args=p.parse_args()
    bus(args.bus)
    rows=layout()
    with args.out.open("x") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print("PASS",len(rows),"layout bounds; read cycles", [r["read_beats"] for r in rows])
