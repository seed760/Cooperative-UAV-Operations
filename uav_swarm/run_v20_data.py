"""实验 14。沿基准轨迹存档，只替换一次决策，后续继续执行 v1.9。"""
import argparse
import copy
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from run_v19_comparison import ROOT, Simulation, Recorder, config

OUT = ROOT / "experiments/exp14_learning"
SPLITS = {"train": (51000, 48), "validation": (52000, 16), "test": (53000, 16)}


def scenarios(split):
    start, count = SPLITS[split]
    return [dict(seed=start+i, shape=i%16, fleet=9, smoke=smoke, pause=pause, split=split)
            for i in range(count) for smoke in (False, True) for pause in (False, True)]


def create(p, mode="collect", **options):
    cfg = config(p)
    cfg["dynamic_v20"] = dict(cfg["dynamic_v9"], learning=dict(mode=mode, **options))
    return Simulation(cfg, p["seed"], "dynamic_v20", shape_index=p["shape"], recorder=Recorder())


def outcome(sim):
    rec = sim.recorder
    return dict(full=rec.t_full, home=rec.t_home, t95=rec.t95, covered=rec.covered,
                km=rec.samples[-1][3], smoke=[list(x) for x in rec.smoke_history])


def clone(sim):
    # 历史大图和已采样轨迹不参与调度。避免每次复制所有历史帧。
    branch = copy.deepcopy(sim, {id(sim.history): []})
    if (branch.scheduler.sim is not branch or branch.world.search_observer.__self__ is not branch.recorder
            or branch.rng is sim.rng or branch.scheduler is sim.scheduler):
        raise ValueError("分支未隔离")
    return branch


def collect(p):
    sim = create(p)
    while sim.world.raw < .80 and sim.t < sim.max_t and any(u.alive for u in sim.uavs):
        sim.step()
    if sim.scheduler.decisions or sim.t >= sim.max_t or not any(u.alive for u in sim.uavs):
        raise ValueError(f"无法取得分支前缀 {p}")
    base = clone(sim).run()
    baseline = outcome(base)
    trace = base.scheduler.decisions
    # 每局最多三个时刻，覆盖早中晚；优先包含稀有的双笔接力。
    ordered = sorted(trace, key=lambda d: ("single" not in d["rows"], d["t"]))
    chosen = [d for d in ordered if "single" in d["rows"]][:3]
    for d in (trace[:1] + trace[-1:] + trace[len(trace)//2:] + trace):
        if len(chosen) == 3:
            break
        if d not in chosen:
            chosen.append(d)
    rows = []
    for d in sorted(chosen, key=lambda d: d["t"]):
        while sim.t + sim.dt < d["t"]:
            sim.step()
        if sim.t + sim.dt != d["t"]:
            raise ValueError("未在决策前一步存档")
        for label, x in d["rows"].items():
            branch = clone(sim)
            branch.scheduler.mode = "baseline"
            branch.scheduler.force = (d["t"], label, x, d["identity"][label])
            branch.run()
            result = outcome(branch)
            if (branch.scheduler.force is not None or branch.recorder.digest != sim.recorder.digest
                    or baseline["smoke"] != result["smoke"]):
                raise ValueError("干预时刻或外部条件不一致")
            rows.append(dict(t=d["t"], action=label, x=x, result=result))
    return dict(**p, digest=base.recorder.digest, base=baseline, opportunities=len(trace), rows=rows)


def write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":"), allow_nan=False)+"\n",
                   encoding="utf-8", newline="\n")
    tmp.replace(path)


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workers", type=int, default=6)
    arg.add_argument("--out", type=Path, default=OUT)
    args = arg.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for split in ("train", "validation"):
            path = args.out / (split+".json")
            jobs = scenarios(split)
            data = json.loads(path.read_bytes()) if path.exists() else []
            if any(any(row[k] != p[k] for k in p) for row,p in zip(data,jobs)):
                raise ValueError("已有场景与当前方案不一致")
            for row in pool.map(collect, jobs[len(data):]):
                data.append(row)
                if len(data)%8 == 0 or len(data) == len(jobs):
                    write(path, data)
                    print(split, len(data), "branches", sum(len(r["rows"]) for r in data), flush=True)


if __name__ == "__main__":
    main()
