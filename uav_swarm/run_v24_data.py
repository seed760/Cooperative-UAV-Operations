"""实验 18。增加 128 张训练地图，保留实验 17 的验证集，另设全新测试集。"""

import argparse
from concurrent.futures import ProcessPoolExecutor

from run_v23_data import ROOT, case, collect, opening_sim, write

OUT = ROOT / "experiments/exp18_switch"


def make(p, mode="learned", recorder=None, **params):
    return opening_sim(p, "dynamic_v24", "exp18", mode, recorder, params)


def extra():
    # 每一类地形的四种条件各出现两次，地图种子互不重复。
    return [case(64000 + i, i % 16, (i + i // 16) % 4) for i in range(128)]


def holdout():
    return [case(66000 + i, i, c) for i in range(16) for c in range(4)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, row in enumerate(pool.map(collect, extra()), 1):
            rows.append(row)
            if i % 8 == 0:
                write(OUT / "extra.partial.json", rows)
                print(i, row["seed"], flush=True)
    (OUT / "extra.partial.json").replace(OUT / "extra.json")
