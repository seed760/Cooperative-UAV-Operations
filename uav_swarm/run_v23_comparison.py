"""实验 17。冻结模型后评估三种调度，另跑未选候选仅供事后诊断。"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json

from run_v22_comparison import make as previous
from run_v23_data import OUT, branch, case, make, scenarios, score, write
from uavswarm.opening_model import DEFAULT, load_model


def frozen():
    digest = hashlib.sha256(DEFAULT.read_bytes()).hexdigest()
    training = json.loads((OUT / "training.json").read_bytes())
    if (
        digest != training["model_sha256"]
        or load_model().rule != training["selection"]["rule"]
    ):
        raise ValueError("模型与验证选择不一致")
    return digest


def snapshot(sim):
    return [(t.owner, sorted(t.cells)) for t in sim.scheduler.tasks.values()]


def pair(p):
    live = make(p)
    s = live.scheduler
    if s.reason.startswith("model_unavailable"):
        raise RuntimeError(s.reason)
    old = previous(p, "b240")
    if not s.index and (
        snapshot(live) != snapshot(old)
        or [u.waypoints for u in live.uavs] != [u.waypoints for u in old.uavs]
    ):
        raise ValueError("原开局不一致")
    runs = {}
    meta = None

    def fly(sim):
        nonlocal meta
        assigned = sum(len(t.cells) for t in sim.scheduler.tasks.values())
        row, info = score(sim)
        if meta is None:
            meta = info
        if info != meta:
            raise ValueError("地图或烟雾条件不同")
        row.update(
            assigned=assigned,
            pauses=sim.scheduler.stats["pauses"],
            landed=sum(u.state == "LANDED" for u in sim.uavs),
        )
        return row

    runs["v19"] = fly(previous(p, "v19"))
    runs["v22"] = fly(old)
    runs["v23"] = fly(live)
    if not s.index and runs["v22"] != runs["v23"]:
        raise ValueError("同开局执行结果不同")
    # 先完成真实在线决策，随后才读取各方案成绩。0 号是 v2.2 的方案。
    alternatives = []
    for i, a in enumerate(s.menu):
        if i == 0:
            actual = runs["v22"]
            if old.scheduler.selected != a.name:
                raise ValueError("首候选不是 v2.2")
        elif i == s.index:
            actual = runs["v23"]
        else:
            actual = fly(branch(p, a))
        alternatives.append(dict(option=a.summary(), pred=s.scores[i], actual=actual))
    return dict(
        **p, **meta, runs=runs, chosen=s.index, reason=s.reason, options=alternatives
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=7)
    args = parser.parse_args()
    digest = frozen()
    pairs = []
    demo = []
    data = dict(version="v2.3.0", model_sha256=digest, pairs=pairs, demo=demo)
    jobs = [case(2003, 3, c) for c in [0, 3]] + list(scenarios("test"))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, row in enumerate(pool.map(pair, jobs), 1):
            (demo if row["seed"] == 2003 else pairs).append(row)
            print(
                i,
                row["seed"],
                row["reason"],
                row["chosen"],
                [v["full"] for v in row["runs"].values()],
                flush=True,
            )
            write(OUT / "runs.partial.json", data)
    if frozen() != digest:
        raise ValueError("实验中模型变化")
    (OUT / "runs.partial.json").replace(OUT / "runs.json")


if __name__ == "__main__":
    main()
