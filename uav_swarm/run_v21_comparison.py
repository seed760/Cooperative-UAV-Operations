"""实验 15。四个策略从起飞分开跑，按相同场景配对，按种子重采样。"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np

from run_v20_data import create as create20
from run_v21_data import OUT, OLD, Simulation, Recorder, config, create, outcome, write

NAMES = ("v19","v20","search","v21")


def cases():
    return [dict(seed=54000+i,shape=i%16,fleet=9,pause=pause,smoke=smoke)
            for i in range(32) for smoke in (False,True) for pause in (False,True)]


def init(p, name, path):
    if name == "v19":
        return Simulation(config(p),p["seed"],"dynamic_v9",shape_index=p["shape"],recorder=Recorder())
    if name == "v20":
        return create20(p,"learned")
    if name in ("search","v21"):
        return create(p,"learned",model=str(path),search_only=name=="search")
    raise ValueError(name)


def hashes(path):
    return dict(v20=sha256((OLD/"model.json").read_bytes()).hexdigest(),
                v21=sha256(path.read_bytes()).hexdigest())


def trial(job):
    p,path,digests = job
    if hashes(path) != digests:
        raise ValueError("模型发生变化")
    shift = (p["seed"]+2*p["smoke"]+p["pause"])%4
    row = dict(p,runs={})
    for name in NAMES[shift:]+NAMES[:shift]:
        start = perf_counter()
        sim = init(p,name,path).run()
        secs = perf_counter()-start
        rec, s = sim.recorder, sim.scheduler
        result = outcome(sim)
        smoke = result.pop("smoke")
        if rec.digest != row.setdefault("digest",rec.digest) or smoke != row.setdefault("smokeHistory",smoke):
            raise ValueError("不同策略的场景不一致")
        last = rec.samples[-1]
        decisions = getattr(s,"decisions",[])
        result.update(sent=last[5], shared=last[2]/max(1,last[0]), revisit=last[9]/max(1,last[0]),
                      rounds=len(decisions), changes=[d for d in decisions if d["choice"]!="base"],
                      wall_s=round(secs,5), predict_ms=round(1000*getattr(s,"predict_seconds",0),5))
        row["runs"][name] = result
    for name in NAMES[1:]:
        r = row["runs"][name]
        if not r["changes"] and any(r[k]!=row["runs"]["v19"][k] for k in
                                    ("full","home","t95","km","shared","revisit","covered")):
            raise ValueError("未改判却发生漂移")
    return row


def compare(pairs,a,b,k):
    complete = [p for p in pairs if all(p["runs"][n][k] is not None and
                p["runs"][n]["full"] is not None for n in (a,b))]
    if not complete:
        return dict(n=0)
    gains = [p["runs"][a][k]-p["runs"][b][k] for p in complete]
    stats = dict(n=len(complete), saved=float(np.mean(gains)), wins=sum(g>0 for g in gains),
                 ties=gains.count(0), losses=sum(g<0 for g in gains), best=max(gains), worst=min(gains))
    if len(complete)==len(pairs):
        groups = sorted({p["seed"] for p in pairs})
        means = [np.mean([g for p,g in zip(pairs,gains) if p["seed"]==seed]) for seed in groups]
        rng = np.random.default_rng(15)
        reps = rng.choice(means,(10000,len(groups))).mean(axis=1)
        stats["interval"] = np.quantile(reps,[.025,.975]).tolist()
    return stats


def summarize(pairs):
    summary = {}
    for n in NAMES:
        runs = [p["runs"][n] for p in pairs]
        stats = dict(complete=sum(r["full"] is not None for r in runs),
                     returned=sum(r["home"] is not None and r["full"] is not None for r in runs),
                     changes=sum(len(r["changes"]) for r in runs),
                     changed_games=sum(bool(r["changes"]) for r in runs),
                     rounds=sum(r["rounds"] for r in runs))
        for key in ("full","home","km","shared","revisit","predict_ms","wall_s"):
            vals = [r[key] for r in runs if r[key] is not None and (key!="home" or r["full"] is not None)]
            stats[key] = float(np.mean(vals)) if vals else None
        summary[n] = stats
    for a,b in (("v19","v21"),("v20","v21"),("search","v21"),("v19","v20"),("v19","search")):
        summary[b+"_vs_"+a] = {k:compare(pairs,a,b,k) for k in ("full","home")}
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    parser.add_argument("--workers",type=int,default=7)
    args = parser.parse_args()
    path = args.out/"model.json"
    digests = hashes(path)
    jobs = [(p,path,digests) for p in cases()]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pairs = []
        for row in pool.map(trial,jobs):
            pairs.append(row)
            if len(pairs)%16==0:
                print(len(pairs),len(jobs),flush=True)
    summary = summarize(pairs)
    print(summary,flush=True)
    write(args.out/"test.json",dict(version="v2.1.0",models=digests,summary=summary,pairs=pairs))


if __name__ == "__main__":
    main()
