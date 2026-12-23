"""复跑 v1.9 的决策，逐项核对实验 14 的特征和结局，补上返航特征。"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from run_v20_data import ROOT, OUT as OLD, config, Recorder, Simulation, outcome, write, scenarios

OUT = ROOT / "experiments/exp15_return"


def create(p, mode="collect", **options):
    cfg = config(p)
    cfg["dynamic_v21"] = dict(cfg["dynamic_v9"], learning=dict(mode=mode, **options))
    return Simulation(cfg,p["seed"],"dynamic_v21",shape_index=p["shape"],recorder=Recorder())


def augment(p):
    sim = create(p).run()
    if sim.recorder.digest != p["digest"] or outcome(sim) != p["base"]:
        raise ValueError(f"基准未复现 {p['seed']}")
    decisions = {r["t"]:r["rows"] for r in sim.scheduler.decisions}
    if len(decisions) != p["opportunities"]:
        raise ValueError("决策点数量不一致")
    extra = []
    for row in p["rows"]:
        x = decisions[row["t"]][row["action"]]
        if any(abs(x[k]-v)>1.e-9 for k,v in row["x"].items()):
            raise ValueError(f"原始特征未复现 {p['seed']} {row['t']}")
        extra.append(dict(t=row["t"], action=row["action"],
                          home={k:v for k,v in x.items() if k not in row["x"]}))
    return dict(digest=p["digest"], rows=extra)


def read(split, folder=OUT, augmented=True):
    if split not in ("train","validation"):
        raise ValueError("训练只读训练和验证集")
    data = json.loads((OLD/(split+".json")).read_bytes())
    expected = scenarios(split)
    if len(expected)!=len(data) or any(any(p[k]!=v for k,v in e.items()) for e,p in zip(expected,data)):
        raise ValueError("实验 14 条件不齐")
    if augmented:
        extras = json.loads((folder/(split+".json")).read_bytes())
        for p,more in zip(data,extras,strict=True):
            if more["digest"]!=p["digest"]:
                raise ValueError("地图不匹配")
            for r,x in zip(p["rows"],more["rows"],strict=True):
                if (x["t"],x["action"]) != (r["t"],r["action"]) or x["home"].keys() & r["x"].keys():
                    raise ValueError("特征错配")
                r["x"].update(x["home"])
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=7)
    parser.add_argument("--out",type=Path,default=OUT)
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for split in ("train","validation"):
            src = read(split,augmented=False)
            data = []
            for row in pool.map(augment,src):
                data.append(row)
                if len(data)%32 == 0:
                    print(split,len(data),flush=True)
            write(args.out/(split+".json"),data)


if __name__ == "__main__":
    main()
