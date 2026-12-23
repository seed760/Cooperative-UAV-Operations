"""在独立地图上配对跑完整策略。每次都从起飞重跑，记录实际改派和返航。"""
import argparse
import hashlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter

import numpy as np

from run_v20_data import OUT, config, create, outcome, scenarios, write, Simulation, Recorder


def pair(job):
    p, path, digest = job
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("测试期间模型文件有变")
    # 交替执行次序，减轻对运行耗时记录的偏差。
    runs = {}
    order = ["v19", "v20"] if (p["seed"]+p["pause"]+p["smoke"])%2 else ["v20", "v19"]
    row = dict(p)
    for name in order:
        start = perf_counter()
        sim = (Simulation(config(p),p["seed"],"dynamic_v9",shape_index=p["shape"],recorder=Recorder())
               if name == "v19" else create(p,"learned",model=str(path)))
        sim.run()
        seconds = perf_counter()-start
        if sim.recorder.digest != row.setdefault("digest",sim.recorder.digest):
            raise ValueError("地图、任务或电量参数不匹配")
        r = outcome(sim)
        smoke = r.pop("smoke")
        if smoke != row.setdefault("smokeHistory",smoke):
            raise ValueError("两版烟雾变化不一致")
        last = sim.recorder.samples[-1]
        r.update(wall=round(seconds,5), sent=last[5], shared=last[2]/max(1,last[0]),
                 repeat=last[9]/max(1,last[0]), zero=last[8])
        if name == "v20":
            row.update(decisions=sim.scheduler.decisions,
                       predict_ms=round(sim.scheduler.predict_seconds*1000,4))
        runs[name] = r
    return dict(row, runs=runs)


def summarize(pairs):
    changes = [p for p in pairs if any(r["choice"]!="base" for r in p["decisions"])]
    matched = [p for p in pairs if all(x["full"] is not None for x in p["runs"].values())]
    back = [p for p in matched if all(x["home"] is not None for x in p["runs"].values())]
    def delta(p,key):
        return p["runs"]["v19"][key]-p["runs"]["v20"][key]
    gains = [delta(p,"full") for p in matched]
    result = dict(n=len(pairs), both=len(matched), returned=len(back), changed=len(changes),
                  rounds=sum(len(p["decisions"]) for p in pairs),
                  overrides=sum(r["choice"]!="base" for p in pairs for r in p["decisions"]),
                  wins=sum(g>0 for g in gains), ties=gains.count(0), losses=sum(g<0 for g in gains),
                  saved=float(np.mean(gains)) if gains else None,
                  home_saved=float(np.mean([delta(p,"home") for p in back])) if back else None,
                  predict_ms=float(np.mean([p["predict_ms"] for p in pairs])))
    for v in ("v19","v20"):
        result[v] = dict(completed=sum(p["runs"][v]["full"] is not None for p in pairs),
                         returned=sum(p["runs"][v]["home"] is not None for p in pairs))
        for k in ("full","home","wall","km","shared","repeat","zero"):
            rows = matched if k=="full" else back if k=="home" else pairs
            result[v][k] = float(np.mean([p["runs"][v][k] for p in rows])) if rows else None
    # 同一张地图的四个条件一起抽，避免按四张独立地图计算。
    if len(matched)==len(pairs):
        seeds = sorted({p["seed"] for p in pairs})
        blocks = np.array([np.mean([delta(p,"full") for p in pairs if p["seed"]==s]) for s in seeds])
        rng = np.random.default_rng(14)
        boot = rng.choice(blocks,(10000,len(seeds))).mean(axis=1)
        result["interval"] = np.quantile(boot,[.025,.975]).tolist()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    path = args.out/"model.json"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    jobs = [(p,path,digest) for p in scenarios("test")]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pairs = []
        for i,p in enumerate(pool.map(pair,jobs),1):
            pairs.append(p)
            if i%8 == 0:
                print(i,"/",len(jobs),flush=True)
    summary = summarize(pairs)
    print(summary)
    write(args.out/"test.json",dict(version="v2.0.0",model_sha256=digest,summary=summary,pairs=pairs))


if __name__=="__main__":
    main()
