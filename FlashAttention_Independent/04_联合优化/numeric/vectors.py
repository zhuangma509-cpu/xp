"""Recompute the integer expectations used by replay.sh."""
import argparse
from pathlib import Path
from model import GOLD, integer, ref, stress, np

VARIANTS = {
    "base2": ("base2",0),
    "u10": ("base2",10),
    "curve10": ("curve10",0),
    "curve10_u10": ("curve10",10),
    "fine": ("fine",0),
    "fine_u10": ("fine",10),
    "wide": ("wide",11),
}
LEGACY = tuple(VARIANTS)[:4]


def vectors(root):
    root.mkdir(parents=True)
    for dataset, x in [("public",ref.public()[0]),("stress",stress())]:
        for tag, (exp,drop) in VARIANTS.items():
            raw = integer(x,exp,drop).astype(">u2").tobytes()
            name = f"{tag}.{dataset}.u16be"
            if tag in LEGACY:
                assert raw == (GOLD/name).read_bytes()
            else:
                (root/name).write_bytes(raw)
            print("PASS", name, len(raw)//2, ref.sha(raw))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    vectors(parser.parse_args().out)
