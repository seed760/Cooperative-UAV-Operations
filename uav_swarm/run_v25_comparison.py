"""实验 19。冻结模型后实飞新图六组对照，旧图仅增补 v2.5。"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json

from run_v22_comparison import make as base
from run_v23_data import case, opening_sim, score, write
from run_v24_data import OUT as OLD, make as previous
from run_v25_data import OUT
from uavswarm.work_model import DEFAULT
from uavswarm.switch_model import DEFAULT as OLD_MODEL

MODES = dict(
    v22="base", v24="learned", geometry="geometry", a="opening", b="online", v25="both"
)


def holdout():
    return [case(67000 + i, i, c) for i in range(16) for c in range(4)]


def frozen():
    return {
        k: hashlib.sha256(path.read_bytes()).hexdigest()
        for k, path in (("v24", OLD_MODEL), ("v25", DEFAULT))
    }


def make(p, key="v25", recorder=None, **params):
    if key == "v22":
        return base(p, "b240", recorder=recorder)
    if key == "v24":
        return previous(p, recorder=recorder)
    return opening_sim(p, "dynamic_v25", "exp19", MODES[key], recorder, params)


def fly(p, key):
    sim = make(p, key)
    s = sim.scheduler
    if key not in ("v22", "v24") and s.selected and s.reason != MODES[key]:
        raise ValueError("工时模型异常回退")
    if key == "v24" and s.reason not in ("retain", "switch", "no_global_plan"):
        raise ValueError("换案模型异常回退")
    assigned = sum(len(t.cells) for t in s.tasks.values())
    origin = [
        sorted(s.tasks[s.active_task[u.uid]].cells)
        if s.active_task[u.uid] in s.tasks
        else []
        for u in sim.uavs
    ]
    y, meta = score(sim)
    y.update(
        assigned=assigned,
        opening=s.selected,
        pauses=s.stats["pauses"],
        landed=sum(u.state == "LANDED" and u.landing_reason == "rtl" for u in sim.uavs),
        edits=getattr(s, "edits", []),
        owner=hashlib.sha256(json.dumps(origin).encode()).hexdigest(),
        shifts=[
            {k: e[k] for k in ("t", "ids", "trigger", "moved")}
            for e in s.joint_log
            if e["kind"] == "shift"
        ],
        estimates=[
            s.stats.get(k, 0) for k in ("initial_estimates", "online_estimates")
        ],
    )
    return y, meta


def trial(p):
    runs = {}
    expected = None
    for key in MODES:
        y, meta = fly(p, key)
        if expected and expected != meta:
            raise ValueError("配对地图或烟雾历史不同")
        expected = meta
        runs[key] = y
    return dict(**p, **expected, runs=runs)


def overlay(p):
    params = {k: p[k] for k in ("seed", "shape", "smoke", "pause", "fleet")}
    y, meta = fly(params, "v25")
    if any(p[k] != v for k, v in meta.items()):
        raise ValueError("历史地图或烟雾不同")
    return dict(**params, **meta, runs=dict(v25=y))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    old = json.loads((OLD / "runs.json").read_bytes())
    data = dict(version="v2.5.0", models=frozen(), pairs=[], overlay=[])
    if data["models"]["v24"] != old["models"]["v24"]:
        raise ValueError("v2.4 模型变化")
    path = OUT / "runs.partial.json"
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for target, fn, jobs in (
            ("pairs", trial, holdout()),
            ("overlay", overlay, old["demo"] + old["pairs"] + old["history"]),
        ):
            for i, row in enumerate(pool.map(fn, jobs), 1):
                data[target].append(row)
                if i % 4 == 0 or i == len(jobs):
                    write(path, data)
                    print(target, i, flush=True)
    if data["models"] != frozen():
        raise ValueError("模型变化")
    path.replace(OUT / "runs.json")


if __name__ == "__main__":
    main()
