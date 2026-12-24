"""实验 17。训练/验证地图的全部候选独立执行，不生成测试地图标签。"""

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch


from run_v22_comparison import (
    ROOT,
    Timing,
    Simulation,
    config,
    result,
    timing,
    load_config,
)
from uavswarm.dynamic_v23 import DynamicV23Scheduler

OUT = ROOT / "experiments/exp17_opening"


def scenarios(split):
    if split == "test":
        for i in range(16):
            for condition in range(4):
                yield case(63000 + i, i, condition)
    elif split in ("train", "valid"):
        # 训练集每种地形覆盖四个条件。验证集独立种子，每种地形两组。
        for i in range(64 if split == "train" else 32):
            yield case(
                (61000 if split == "train" else 62000) + i,
                i % 16,
                (i % 16 + (1 if split == "train" else 3) * (i // 16)) % 4,
            )
    else:
        raise ValueError(split)


def case(seed, shape, condition):
    return dict(
        seed=seed,
        shape=shape,
        smoke=bool(condition & 2),
        pause=bool(condition & 1),
        fleet=9,
    )


def make(p, mode="learned", recorder=None, **params):
    return opening_sim(p, "dynamic_v23", "exp17", mode, recorder, params)


def opening_sim(p, policy, experiment, mode, recorder, params):
    cfg = config(p)
    opt = load_config(ROOT / f"configs/{experiment}_{policy}.yaml")[policy]
    opt.update(
        verify_pause=p["pause"], smoke_changes=cfg["dynamic_v9"]["smoke_changes"]
    )
    if {k: v for k, v in opt.items() if k not in ("learning", "global_plan")} != cfg[
        "dynamic_v9"
    ]:
        raise ValueError("公共配置变化")
    opt["learning"] = dict(mode=mode, **params)
    cfg[policy] = opt
    return Simulation(
        cfg,
        p["seed"],
        policy,
        shape_index=p["shape"],
        recorder=recorder or Timing(),
    )


def score(sim):
    sim.run()
    r = sim.recorder
    a = result(sim, 0)
    row = {
        k: a[k]
        for k in (
            "full",
            "home",
            "tail",
            "t95",
            "high600",
            "shared",
            "repeat",
            "sent",
            "km",
            "zero",
            "covered",
        )
    }
    times = r.first[r.high]
    if (
        hasattr(sim.scheduler, "seen_sum")
        and sum(times[times >= 0]) != sim.scheduler.seen_sum
    ):
        raise ValueError("逐步等待记录不符")
    row.update(timing(times))
    row["breach"] = row["mean"] is None or row["mean"] > 240.0
    return row, dict(
        digest=r.digest,
        smokeHistory=[list(v) for v in r.smoke_history],
        valid=r.valid,
        terrain=sim.terrain.shape_name,
        high=int(r.high.sum()),
    )


def branch(p, a):
    # 离线复用完全相同起点的候选，只省去重复求解。重新生成所有飞行与观测状态。
    def forced(self, starts):
        return self.accept(starts, a)

    with patch.object(DynamicV23Scheduler, "_opening", forced):
        return make(p, "collect")


def collect(p):
    original = make(p, "collect")
    menu = original.scheduler.menu
    if not menu:
        # 无可行全图开局时沿用 v2.2 的局部调度，记录但不伪造可选方案。
        y, meta = score(original)
        return dict(**p, **meta, rows=[], fallback=y)
    rows = []
    base = None
    for i, a in enumerate(menu):
        sim = branch(p, a) if i else original
        y, meta = score(sim)
        if base is None:
            base = meta
        if base != meta:
            raise ValueError("场景不匹配")
        rows.append(dict(option=a.summary(), x=a.row, y=y))
    return dict(**p, **base, rows=rows)


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
        encoding="utf8",
    )
    for attempt in range(10):
        try:
            tmp.replace(path)
            return
        except PermissionError:  # Windows may still have the previous checkpoint open.
            if attempt == 9:
                raise
            time.sleep(0.1 * (attempt + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=7)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--resume", action="store_true", help="同一次实验断点续跑")
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for split in ("train", "valid"):
            rows = []
            jobs = list(scenarios(split))
            checkpoint = args.out / (split + ".partial.json")
            if args.resume:
                for path in (
                    args.out / (split + ".json"),
                    checkpoint,
                ):
                    if path.exists():
                        old = json.loads(path.read_bytes())
                        if any(
                            any(r[k] != v for k, v in jobs[i].items())
                            for i, r in enumerate(old)
                        ):
                            raise ValueError("断点与场景不符")
                        if len(old) > len(rows):
                            rows = old
            if len(rows) == len(jobs) and (args.out / (split + ".json")).exists():
                continue
            for i, row in enumerate(
                pool.map(collect, jobs[len(rows) :]), len(rows) + 1
            ):
                rows.append(row)
                write(args.out / (split + ".partial.json"), rows)
                print(
                    split,
                    i,
                    row["seed"],
                    [v["y"]["full"] for v in row["rows"]],
                    flush=True,
                )
            write(args.out / (split + ".json"), rows)
            checkpoint.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
