"""分别复跑 U 形和十字图，每次只跳过一个指定决定。"""
import json

import numpy as np

from run_v18_comparison import OUT, config, inputs, Simulation, ComparisonRecorder


class Case(ComparisonRecorder):
    def start(self,sim):
        super().start(sim)
        self.frames = []
        self.first = np.full(sim.world.mask.size,-1,dtype=int)

    def maybe_snapshot(self,sim):
        super().maybe_snapshot(sim)
        self.first[(self.first<0)&sim.world.covered.ravel()] = int(sim.t)
        self.frames.append([[round(float(u.x),2),round(float(u.y),2),u.state]
                            for u in sim.uavs])


def branch(p,skip=None):
    cfg,policy = config(p["fleet"],p["smoke"],p["pause"],record=True)
    rec = Case()
    sim = Simulation(cfg,p["seed"],policy,shape_index=p["shape"],recorder=rec)
    s = sim.scheduler
    skipped = []
    if skip:
        commit = s._commit_pair

        def override(sim,a,b,kind,x,y,*rest):
            if sim.t == skip["t"]:
                if [a[0].uid,b[0].uid]!=skip["ids"] or [x.tolist(),y.tolist()]!=skip["new"]:
                    raise ValueError("分支起点不一致")
                skipped.append(sim.t)
                return
            commit(sim,a,b,kind,x,y,*rest)
        s._commit_pair = override
    sim.run()
    if rec.digest!=p["digest"] or (skip and skipped!=[skip["t"]]):
        raise ValueError("场景或分支错误")
    return sim,rec


def export(p,at,filename):
    sim,rec = branch(p)
    event, = (e for e in sim.scheduler.joint_log if e["t"]==at)
    alt,control = branch(p,event)
    step = int(event["t"]/sim.dt)
    if rec.frames[:step]!=control.frames[:step] or rec.smoke_history!=control.smoke_history:
        raise ValueError("分支前历史或烟雾不一致")
    ids = sorted(event["old"][0]+event["old"][1])
    if any(min(r.first[ids])<=at for r in [rec,control]):
        raise ValueError("改派时应只包含未覆盖格")
    start = max(1,step-10)
    cleared = max(int(r.first[ids].max()) for r in [rec,control])
    stop = min(int((cleared+30)/sim.dt),len(rec.frames),len(control.frames))
    if stop*sim.dt < cleared:
        raise ValueError("轨迹未包含该区域完成时刻")
    def pack(r):
        return dict(full=r.t_full,home=r.t_home,first=r.first[ids].tolist(),
                    tracks=[[f[i] for i in event["ids"]] for f in r.frames[start-1:stop]])
    case = dict(event=event,dt=sim.dt,n=sim.world.n,grid=sim.world.grid,
                start=start*sim.dt,cells=ids,seed=p["seed"],digest=rec.digest,
                full=pack(rec),skip=pack(control))
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/filename).write_text(json.dumps(case,allow_nan=False,separators=(",",":")),
                                  encoding="utf-8")
    print(event["t"],event["ids"],event["states"],event["kind"],event["moved"],
          rec.t_full,control.t_full,rec.t_home,control.t_home,
          max(rec.first[ids]),max(control.first[ids]),list(map(len,event["old"])),
          list(map(len,event["new"])))


def main():
    rows = inputs("exp10_paired","runs_v16.json")
    for seed,paused,at,file in [(2003,True,58,"u2003.json"),(2004,False,722,"cross2004.json")]:
        p, = (x for x in rows if x["seed"]==seed and x["fleet"]==9
              and x["pause"]==paused and x["smoke"])
        export(p,at,file)


if __name__=="__main__":
    main()
