"""实验 13。共用 85% 以前的仿真历史，分叉后独立执行四种策略。"""
import argparse
import copy
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter

from run_v18_comparison import (OUT as OLD, ROOT, config as previous, Simulation,
                                ComparisonRecorder, load_config)

OUT = ROOT/"experiments/exp13_finish"
VARIANTS = {"base": (False,False), "batch": (True,False),
            "lab": (False,True), "full": (True,True)}


def config(p, key="full"):
    cfg, old = previous(p["fleet"], p["smoke"], p["pause"])
    opt = load_config(ROOT/"configs/exp13_dynamic_v9.yaml")["dynamic_v9"]
    opt.update(verify_pause=p["pause"], smoke_changes=cfg[old]["smoke_changes"])
    if {k:v for k,v in opt.items() if k!="finish"} != cfg[old]:
        raise ValueError("实验 13 与实验 12 的公共参数不一致")
    opt["finish"].update(zip(("batch","lab"), VARIANTS[key]))
    cfg["dynamic_v9"] = opt
    return cfg


class Recorder(ComparisonRecorder):
    def start(self, sim):
        self.early = []
        self.search_steps = self.tail_steps = 0
        self.at95 = None
        super().start(sim)

    def on_event(self, event):
        if event["type"]=="return_start" and self.covered<self.valid:
            self.early.append([event["t_s"], event["uav_id"], self.valid-self.covered])

    def maybe_snapshot(self, sim):
        # 区间 [t95,tFull) 内，各仿真步开始时实际执行搜索任务的飞机数。
        if self.t95 is not None and self.t_full is None:
            self.search_steps += self.prev_search
            self.tail_steps += 1
        super().maybe_snapshot(sim)
        if self.t95 is not None and self.t_full is None:
            self.prev_search = sum(u.state=="SEARCH" and
                                   sim.scheduler.active_task[u.uid] is not None for u in sim.uavs)
            if self.at95 is None:
                self.at95 = self.prev_search


def result(sim, seconds):
    r, s = sim.recorder, sim.scheduler
    last = r.samples[-1]
    return dict(full=r.t_full, home=r.t_home, t95=r.t95,
                tail=None if r.t_full is None else r.t_full-r.t95,
                covered=r.covered, km=last[3], zero=last[8], sent=last[5],
                shared=last[2]/max(1,r.covered), repeat=last[9]/max(1,r.covered),
                high600=r.samples[min(10,len(r.samples)-1)][1]/int(r.high.sum()),
                early=r.early, at95=r.at95,
                active=round(r.search_steps/r.tail_steps,4) if r.tail_steps else None,
                lab=s.stats["lab_trials"], changed=s.stats["lab_changes"],
                methods=Counter(e["method"] for e in s.finish_log if e["kind"]=="lab"),
                batch=s.stats["batch_moves"], doubles=s.stats["double_rounds"],
                gain=round(s.stats["extra_gain"],3), waits=s.stats["waits"]*sim.dt,
                cpu=round(s.finish_seconds,5), wall=round(seconds,5),
                recuts=sum(e["trigger"]=="tail" for e in s.joint_log),
                decisions=[e for e in s.finish_log if e["kind"]=="batch" and len(e["moves"])==2])


def pair(p):
    cfg = config(p)
    t = perf_counter()
    shared = Simulation(cfg,p["seed"],"dynamic_v9",shape_index=p["shape"],recorder=Recorder())
    # 所有开关触发点都晚于此处。额外预留 10% 全图，避免在一个步内跨过门槛。
    while (shared.world.raw < .75 and shared.t<shared.max_t and any(u.alive for u in shared.uavs)):
        shared.step()
    if shared.world.raw>=shared.scheduler.batch_at or shared.scheduler.waiting:
        raise ValueError("共用前缀过长")
    prefix = perf_counter()-t
    row = {k:p[k] for k in ["seed","shape","fleet","smoke","pause","sample"]}
    row.update(map=shared.terrain.shape_name,valid=shared.recorder.valid,
               digest=shared.recorder.digest, runs={})
    if "digest" in p and row["digest"]!=p["digest"]:
        raise ValueError("原场景不同")
    for key,(batch,lab) in VARIANTS.items():
        sim = copy.deepcopy(shared)
        if sim.scheduler.sim is not sim or sim.world.search_observer.__self__ is not sim.recorder:
            raise ValueError("分支状态未独立复制")
        sim.scheduler.batch, sim.scheduler.lab = batch,lab
        sim.cfg["dynamic_v9"]["finish"].update(batch=batch, lab=lab)
        t = perf_counter()
        sim.run()
        v = result(sim,prefix+perf_counter()-t)
        smoke = [list(x) for x in sim.recorder.smoke_history]
        if smoke!=row.setdefault("smokeHistory",p.get("smokeHistory",smoke)):
            raise ValueError("烟雾历史不同")
        if key=="base" and "runs" in p:
            old = p["runs"]["full"]
            for m in ("full","home","t95","covered","km","zero","shared","repeat","high600","sent"):
                if v[m]!=old[m]:
                    raise ValueError((p["seed"],"v1.8 存档未复现",m,v[m],old[m]))
        row["runs"][key]=v
    return row


def scenarios():
    old = json.loads((OLD/"runs.json").read_bytes())["pairs"]
    # 复用地形类别，各换一个未用于调参的随机种子。9 架，烟雾与停机均分层。
    fresh = [dict(seed=42000+i, shape=i, fleet=9, smoke=smoke, pause=pause, sample="new")
             for i in range(16) for smoke in (False,True) for pause in (False,True)]
    return [dict(p,sample="old") for p in old]+fresh


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=5)
    parser.add_argument("--out",type=Path,default=OUT)
    parser.add_argument("--quick",action="store_true")
    args=parser.parse_args()
    rows=scenarios()
    if args.quick:
        rows=rows[:8]
    args.out.mkdir(parents=True,exist_ok=True)
    path=args.out/("quick.json" if args.quick else "runs.json")
    data=dict(version="v1.9.0",pairs=[])
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i,row in enumerate(pool.map(pair,rows),1):
            data["pairs"].append(row)
            if i%8==0 or i==len(rows):
                print(i,row["seed"],[v["full"] for v in row["runs"].values()],flush=True)
                tmp=path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data,allow_nan=False,separators=(",",":")),encoding="utf-8")
                tmp.replace(path)


if __name__=="__main__":
    main()
