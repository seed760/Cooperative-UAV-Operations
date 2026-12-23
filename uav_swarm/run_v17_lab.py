"""实验 11。固定 v1.6 派工快照，隔离分析单区域飞行。"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from math import atan2
from pathlib import Path
from unittest.mock import patch

import numpy as np

from run_v16_comparison import config, inputs, Simulation, ComparisonRecorder, ROOT
from uavswarm.dynamic_v6 import DynamicV6Scheduler
from uavswarm.fill import Region, evaluate, shortlist, discrete_reference, METHODS

OUT = ROOT / "experiments/exp11_fill"
KINDS = ["斜长带", "矩形", "L 形", "U 形", "中空", "零散残格", "局部浓烟"]
SIZES = [(1,36), (37,128), (129,256), (257,576)]


def artificial():
    cfg, _ = config(9, True, False)
    n = 32
    y,x = np.indices((n,n))-4
    box = (x>=0)&(x<24)&(y>=0)&(y<24)
    sparse = np.zeros_like(box)
    for i,j in [(0,0),(0,4),(2,6),(6,0),(10,9),(15,10),(12,12),
                (16,17),(22,17),(7,22),(11,21),(23,23)]:
        sparse[i+4,j+4] = True
    masks = [abs(x-y)<=3,box,(x<7)|(y>=17),(x<6)|(x>=18)|(y>=18),
             (x<4)|(x>=20)|(y<5)|(y>=19), sparse, box]
    for title, mask in zip(KINDS, masks):
        smoke = np.zeros((n,n))
        if title == KINDS[-1]:
            smoke[(x-9)**2+(y-12)**2<=6**2] = .15
        yield dict(name=title, source="demo"), Region(
            cfg,np.flatnonzero(mask & box),smoke,(90.,90.),atan2(1,1),10.,(550.,550.))


def snapshots(p):
    """只在真实任务首次激活时取样。钩子只读，复核源局完工时刻和输入。"""
    cfg, policy = config(9, True, p["pause"])
    recorder = ComparisonRecorder()
    saved, seen, fields = [], set(), {}
    original = DynamicV6Scheduler._activate
    def capture(s, u, seq, plan):
        original(s,u,seq,plan)
        if seq in seen:
            return
        seen.add(seq)
        sim = s.sim
        if sim.smoke_revision not in fields:
            fields[sim.smoke_revision] = sim.world.smoke.copy()
        cells = np.array(sorted(s.tasks[seq].cells))
        # 统一下一站代理点，沿入口指向格心均值的射线，越过最远投影两格。
        xy = s.xy[cells]
        pos = (float(u.x),float(u.y))
        direction = xy.mean(axis=0)-pos
        norm = np.linalg.norm(direction)
        direction = direction/norm if norm > 1e-8 else np.array([1.,0.])
        goal = pos + (max((xy-pos)@direction)+2*sim.world.grid)*direction
        z = Region(cfg,cells,fields[sim.smoke_revision],pos,float(u.heading),
                   float(u.v),tuple(np.clip(goal,0,sim.world.n*sim.world.grid)))
        saved.append((dict(name=f"{p['seed']} · #{seq} · {len(cells)} 格",
                           seed=p["seed"], source="snapshot", uid=int(u.uid),
                           task=int(seq), at=sim.t, pause=p["pause"], rev=sim.smoke_revision),z))
    with patch.object(DynamicV6Scheduler, "_activate", capture):
        Simulation(cfg,p["seed"],policy,shape_index=p["shape"],recorder=recorder).run()
    if recorder.digest != p["digest"] or recorder.result["tFull"] != p["result"]["tFull"]:
        raise ValueError(f"源局校验未通过 {p['seed']}")
    # 每局每档至多两块，按派工先后在 1/3 和 2/3 处分位采样，不看试飞成败。
    for lo,hi in SIZES:
        group = [pair for pair in saved if lo <= len(pair[1].cells) <= hi]
        for i in sorted({len(group)//3, 2*len(group)//3}) if group else []:
            yield group[i]


def playback(f):
    return dict(key=f.method, m=f.meters, link=f.link, total=f.total, sec=f.seconds,
                turns=f.turns, clean=f.cleanup, missed=f.missed, first=f.first.tolist(),
                track=np.round(f.track,3).tolist())


def pack(meta, z):
    flights, costs = evaluate(z)
    rows = {}
    for key in METHODS:
        all_runs = [f for f in flights if f.method == key]
        f = shortlist(all_runs,limit=1)[0]
        rows[key] = dict(**playback(f),count=len(all_runs),ms=round(costs[key],3))
    best = shortlist(flights,spacing=z.grid)
    local = min(flights,key=lambda f:(f.meters,f.seconds,f.turns))
    exits = [dict(key=f.method, xy=f.exit, m=f.meters, total=f.total, sec=f.seconds,
                  turns=f.turns, via=[w[:2] for w in f.path]) for f in best]
    small = discrete_reference(z) if len(z.cells) <= 14 else None
    return dict(**meta, cells=z.cells.tolist(), n=z.n, grid=z.grid, dt=z.dt,
                local=playback(local),
                origin=z.start, goal=z.goal, speed=z.speed, heading=z.heading,
                runs=rows, choices=exits, exact=small,
                radii=np.round(z.radii[z.cells],2).tolist())


def batch(p):
    return [pack(meta,z) for meta,z in snapshots(p)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    parser.add_argument("--workers",type=int,default=4)
    parser.add_argument("--maps",type=int,choices=range(17),default=16)
    args = parser.parse_args()
    pairs = inputs("exp10_paired","runs_v16.json")
    jobs = [p for p in pairs if p["fleet"] == 9 and p["smoke"] and p["seed"] < 2000+args.maps]
    cases = [pack(m,z) for m,z in artificial()]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for job, result in zip(jobs, pool.map(batch,jobs)):
            print(job["seed"],job["pause"],len(result),flush=True)
            cases.extend(result)
    args.out.mkdir(parents=True,exist_ok=True)
    data = dict(version="v1.7.0", maps=args.maps, cases=cases)
    (args.out/"cases.json").write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,
                                      separators=(",",":")),encoding="utf-8")


if __name__ == "__main__":
    main()
