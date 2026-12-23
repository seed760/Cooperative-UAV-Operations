"""实验 12。与实验 10 对齐的 2×2 配对实验，逐场核对输入与烟雾历史。"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import pstdev
from time import perf_counter

import numpy as np

from run_v16_comparison import (config as previous, inputs, ROOT, Simulation,
                                ComparisonRecorder, load_config)

OUT = ROOT / "experiments/exp12_joint"
VARIANTS = {"base":(False,False),"route":(True,False),"joint":(False,True),"full":(True,True)}
COUNTERS = ("shifts","swaps","recuts","moved","pause_moves","smoke_moves","route_changes",
            "joint_checks","proposals","uncertain_exits","route_checks","split_checks")


def config(fleet,smoke,pause,variant="full",record=False):
    cfg,policy = previous(fleet,smoke,pause)
    if variant == "base":
        return cfg,policy
    settings = load_config(ROOT/"configs/exp12_dynamic_v8.yaml")["dynamic_v8"]
    settings.update(verify_pause=pause,smoke_changes=cfg[policy]["smoke_changes"])
    route,joint = VARIANTS[variant]
    settings["joint"].update(routes=route,repartition=joint,record_events=record)
    if {k:v for k,v in settings.items() if k!="joint"} != cfg[policy]:
        raise ValueError("对照参数存在额外变化")
    cfg["dynamic_v8"] = settings
    return cfg,"dynamic_v8"


def trial(p,key,record=False):
    cfg,policy = config(p["fleet"],p["smoke"],p["pause"],key,record)
    rec = ComparisonRecorder()
    now = perf_counter()
    sim = Simulation(cfg,p["seed"],policy,shape_index=p["shape"],recorder=rec).run()
    elapsed = perf_counter()-now
    s = sim.scheduler
    if (rec.digest != p["digest"] or rec.valid!=p["valid"] or s.verify_pause!=p["pause"]
            or [list(x) for x in rec.smoke_history]!=p["smokeHistory"]):
        raise ValueError("场景不一致")
    if key=="base" and any(rec.result[k]!=p["result"][k] for k in ("tFull","tHome","samples")):
        raise ValueError("历史基准不一致")
    final = rec.samples[-1]
    stats = {k:s.stats.get(k,0) for k in COUNTERS}
    result = dict(t95=rec.t95,full=rec.t_full,home=rec.t_home,covered=rec.covered,
                  high600=rec.samples[min(10,len(rec.samples)-1)][1]/int(rec.high.sum()),
                  shared=final[2]/max(1,rec.covered),repeat=final[9]/max(1,rec.covered),
                  km=final[3],zero=final[8],pauses=final[4],sent=final[5],
                  balance=pstdev(u.distance/1000 for u in sim.uavs if u.uid in s.dispatched_uids),
                  legacy=s.stats["partial_handoffs"]+s.stats["full_handoffs"],
                  moves=len(getattr(s,"joint_log",[])),wall=round(elapsed,5),
                  extra=round(getattr(s,"cpu_s",0),5),**stats)
    return result,sim


def pair(p):
    runs = {k:trial(p,k)[0] for k in VARIANTS}
    return dict(**{k:v for k,v in p.items() if k!="result"},runs=runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=4)
    parser.add_argument("--out",type=Path,default=OUT)
    parser.add_argument("--quick",action="store_true")
    args = parser.parse_args()
    pairs = inputs("exp10_paired","runs_v16.json")
    pairs.sort(key=lambda p:(not (p["fleet"]==9 and p["smoke"]),p["seed"],p["fleet"],
                             p["smoke"],p["pause"]))
    if args.quick:
        pairs = pairs[:32]
    args.out.mkdir(parents=True,exist_ok=True)
    data = dict(version="v1.8.0",pairs=[])
    path = args.out/("quick.json" if args.quick else "runs.json")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i,row in enumerate(pool.map(pair,pairs),1):
            data["pairs"].append(row)
            if i%4==0 or i==len(pairs):
                print(i,row["seed"],[x["full"] for x in row["runs"].values()],flush=True)
                path.write_text(json.dumps(data,allow_nan=False,separators=(",",":")),encoding="utf-8")


if __name__=="__main__":
    main()
