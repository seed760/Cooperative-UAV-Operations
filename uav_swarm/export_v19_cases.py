"""完整独立重跑两局，另对双笔接力做一次受控干预。"""
import json
from unittest.mock import patch

import numpy as np

from run_v19_comparison import Recorder, Simulation, config, scenarios, OUT
from uavswarm.finish import select_batch


class Study(Recorder):
    def start(self, sim):
        super().start(sim)
        self.frames = []
        self.first = np.full(sim.world.mask.size,-1,dtype=int)

    def maybe_snapshot(self, sim):
        super().maybe_snapshot(sim)
        self.first[(self.first<0)&sim.world.covered.ravel()] = int(sim.t)
        states = []
        for u in sim.uavs:
            task = sim.scheduler.tasks.get(sim.scheduler.active_task[u.uid])
            states.append([round(u.x),round(u.y),u.state,task.remaining if task else 0])
        self.frames.append(states)


def replay(p, key, at=None):
    r = Study()
    policy = "dynamic_v8" if key=="base" else "dynamic_v9"
    sim = Simulation(config(p,key),p["seed"],policy,shape_index=p["shape"],recorder=r)
    changed = []
    def restrict(eta, offers):
        if at is not None and sim.t == at:
            group, single, team = select_batch(eta,offers)
            if len(group)!=2:
                raise ValueError("该时刻没有联合接力")
            best = min((select_batch(eta,[o]) for o in offers),
                       key=lambda x:(x[2],sum(len(a.tx.take) for a in x[0])))
            if best[2]!=single:
                raise ValueError("单笔对照计算不一致")
            changed.append(at)
            return best
        return select_batch(eta,offers)
    with patch("uavswarm.dynamic_v9.select_batch", restrict):
        sim.run()
    if changed != ([] if at is None else [at]):
        raise ValueError("未完成指定干预")
    return sim,r


def export(p,at):
    a,r = replay(p,"base")
    b,q = replay(p,"full")
    branches = {"base":(a,r),"full":(b,q)}
    if at:
        c,v = replay(p,"full",at)
        idx = int(at/a.dt)-1
        if (q.frames[:idx]!=v.frames[:idx] or q.smoke_history!=v.smoke_history
                or not np.array_equal(np.where(q.first<at,q.first,-1),np.where(v.first<at,v.first,-1))):
            raise ValueError("干预前历史不一致")
        branches["single"] = (c,v)
    if not all(r.digest==rec.digest==p["digest"] and r.smoke_history==rec.smoke_history
               for _,rec in branches.values()):
        raise ValueError("复盘场景错误")
    valid=np.flatnonzero(a.world.mask)
    start = min(int(np.sort(rec.first[valid])[int(.84*rec.valid)]/a.dt)-1
                for _,rec in branches.values())
    def pack(sim,rec):
        return dict(times=rec.first[valid].tolist(), frames=rec.frames[start:],
                    full=rec.t_full,home=rec.t_home,t95=rec.t95,
                    log=getattr(sim.scheduler,"finish_log",[]))
    return dict(seed=p["seed"],pause=p["pause"],smoke=p["smoke"],digest=r.digest,
                n=a.world.n,grid=a.world.grid,valid=valid.tolist(),start=(start+1)*a.dt,
                dt=a.dt,at=at, runs={k:pack(*x) for k,x in branches.items()})


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    for seed,pause,at in [(2004,False,None),(2005,True,1404)]:
        p, = (p for p in scenarios() if p["seed"]==seed and p["fleet"]==9
              and p["smoke"] and p["pause"]==pause)
        doc = export(p,at)
        print(seed,doc["start"],[(k,x["t95"],x["full"],x["home"]) for k,x in doc["runs"].items()])
        (OUT/f"case{seed}.json").write_text(json.dumps(doc,allow_nan=False,separators=(",",":")),
                                           encoding="utf-8")


if __name__=="__main__":
    main()
