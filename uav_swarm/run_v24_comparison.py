"""冻结换案规则后，同一场景运行四种策略。历史复盘与新测试分别存档。"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json

from run_v23_comparison import frozen as frozen23, pair
from run_v23_data import OUT as OLD, score, write
from run_v24_data import OUT, holdout, make
from uavswarm.opening_model import load_model as old_model
from uavswarm.switch_model import DEFAULT, gate, load_model


def frozen():
    training = json.loads((OUT / "training.json").read_bytes())
    digest = hashlib.sha256(DEFAULT.read_bytes()).hexdigest()
    if (
        digest != training["sha256"]["model.json"]
        or load_model().rule != training["selection"]["rule"]
    ):
        raise ValueError("模型与验证选择不一致")
    return dict(v23=frozen23(), v24=digest)


def fly_new(p):
    """派机和飞行均在读入其他候选的成绩前完成。"""
    live = make(p)
    s = live.scheduler
    if s.reason not in ("retain", "switch", "no_global_plan"):
        raise RuntimeError(s.reason)
    assigned = sum(len(t.cells) for t in s.tasks.values())
    y, meta = score(live)
    y.update(
        assigned=assigned,
        pauses=s.stats["pauses"],
        landed=sum(u.state == "LANDED" for u in live.uavs),
    )
    # 用旧版的冻结模型交叉校验候选行与存档顺序，空间新特征不传入旧模型。
    m = old_model()
    pred = (
        m.predict([{k: a.row[k] for k in m.columns} for a in s.menu]) if s.menu else []
    )
    return dict(
        meta=meta,
        actual=y,
        chosen=s.index,
        reason=s.reason,
        options=[a.summary() for a in s.menu],
        old_pred=pred,
        scores=[
            dict(v, gate=gate(v, load_model().rule) if i else "base")
            for i, v in enumerate(s.scores)
        ],
    )


def attach(p, flight):
    if any(p[k] != v for k, v in flight["meta"].items()):
        raise ValueError("场景或烟雾历史变化")
    if flight["options"] != [o["option"] for o in p["options"]] or flight[
        "old_pred"
    ] != [o["pred"] for o in p["options"]]:
        raise ValueError("候选或顺序变化")
    idx = flight["chosen"]
    selected = p["options"][idx]["actual"] if p["options"] else p["runs"]["v22"]
    if flight["actual"] != selected:
        raise ValueError("在线执行与同开局对照不一致")
    p["runs"]["v24"] = flight["actual"]
    p["switch"] = {k: flight[k] for k in ("chosen", "reason", "scores")}
    return p


def trial(p):
    flight = fly_new(p)
    return attach(pair(p), flight)


def review(p):
    params = {k: p[k] for k in ("seed", "shape", "pause", "smoke", "fleet")}
    return attach(p, fly_new(params))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    hashes = frozen()
    old = json.loads((OLD / "runs.json").read_bytes())
    if hashes["v23"] != old["model_sha256"]:
        raise ValueError("历史模型变化")
    data = dict(version="v2.4.0", models=hashes, pairs=[], history=[], demo=[])
    tmp = OUT / "runs.partial.json"
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for target, fn, jobs in (
            ("pairs", trial, holdout()),
            ("demo", review, old["demo"]),
            ("history", review, old["pairs"]),
        ):
            for i, row in enumerate(pool.map(fn, jobs), 1):
                data[target].append(row)
                if i % 4 == 0 or i == len(jobs):
                    print(target, i, flush=True)
                    write(tmp, data)
    if hashes != frozen():
        raise ValueError("实验中模型已改变")
    tmp.replace(OUT / "runs.json")


if __name__ == "__main__":
    main()
