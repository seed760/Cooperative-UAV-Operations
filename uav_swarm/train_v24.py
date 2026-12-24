"""与原案配对学习。以地图为单位抽样，只用验证集决定换案门槛。"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from itertools import product

import numpy as np

from run_v23_data import OUT as OLD, write
from run_v24_data import OUT, extra, make
from uavswarm.switch_model import (
    MEMBERS,
    SCHEMA,
    TARGETS,
    Model,
    decide,
    paired,
    vectors,
)


def reconstruct(p):
    """复建起飞时的空间特征，核对场景摘要、全部旧特征与候选顺序，再关联历史标签。"""
    sim = make(p, "collect")
    if sim.recorder.digest != p["digest"]:
        raise ValueError("开发地图已变化")
    for r, a in zip(p["rows"], sim.scheduler.menu, strict=True):
        if (
            a.summary() != r["option"]
            or len(r["x"]) != 81
            or any(a.row[k] != v for k, v in r["x"].items())
        ):
            raise ValueError(f"历史候选不匹配 {p['seed']}")
        r["x"] = a.row
    return p


def development(workers):
    from train_v23 import read_split

    train, valid = [read_split(OLD, split) for split in ("train", "valid")]
    support = json.loads((OUT / "extra.json").read_bytes())
    for p, expected in zip(support, extra(), strict=True):
        if any(p[k] != v for k, v in expected.items()):
            raise ValueError("补充训练分组异常")
        for y in [a["y"] for a in p["rows"]] or [p["fallback"]]:
            if (
                y["missing"]
                or not y["full"]
                or not y["home"]
                or y["covered"] != p["valid"]
                or y["breach"] != (y["mean"] > 240)
            ):
                raise ValueError(f"训练场景未完整结算 {p['seed']}")
    train += support
    for key in ("seed", "digest"):
        if len({p[key] for p in train + valid}) != len(train) + len(valid):
            raise ValueError("开发场景重复")
    with ProcessPoolExecutor(max_workers=workers) as pool:
        data = list(pool.map(reconstruct, train + valid))
    return data[: len(train)], data[len(train) :]


def examples(group):
    if group:
        base = group[0]
        for r in group:
            yield (
                paired(base["x"], r["x"]),
                dict(
                    gain=base["y"]["full"] - r["y"]["full"],
                    wait_change=r["y"]["mean"] - base["y"]["mean"],
                    mean=r["y"]["mean"],
                ),
            )


def evaluate_rule(valid, predictions, rule):
    actions = []
    for p, scores in zip(valid, predictions, strict=True):
        rows = p["rows"]
        i = decide(scores, rule)[0] if rows and rule else 0
        ys = [r["y"] for r in rows] or [p["fallback"]]
        actions.append((i, ys[0], ys[i]))
    return dict(
        rule=rule,
        changed=sum(i != 0 for i, _, _ in actions),
        wins=sum(a["full"] > b["full"] for _, a, b in actions),
        losses=sum(a["full"] < b["full"] for _, a, b in actions),
        new_breaches=sum(not a["breach"] and b["breach"] for _, a, b in actions),
        breaches=sum(b["breach"] for _, a, b in actions),
        gain=float(np.mean([a["full"] - b["full"] for _, a, b in actions])),
        wait_change=float(np.mean([b["mean"] - a["mean"] for _, a, b in actions])),
    )


def fit(train, valid):
    import lightgbm as lgb
    from train_v23 import PARAMS, pack

    x, y, group, base = [], [], [], []
    for i, p in enumerate(train + valid):
        for j, (row, label) in enumerate(examples(p["rows"])):
            x.append(row)
            y.append(label)
            group.append(i)
            base.append(j == 0)
    columns = sorted(x[0])
    matrix = np.array(vectors(x, columns))
    group, base = np.array(group), np.array(base)
    rng = np.random.default_rng(2418)
    subsets = [
        rng.choice(len(train), size=int(0.8 * len(train)), replace=False)
        for _ in range(MEMBERS)
    ]
    trees = {k: [] for k in TARGETS}
    native = {k: [] for k in TARGETS}
    params = dict(PARAMS, objective="regression", min_data_in_leaf=24)
    rounds = 56
    for k in TARGETS:
        labels = np.array([a[k] for a in y])
        for j, subset in enumerate(subsets):
            # 同一张图的所有候选始终一起进出。原案自身只训练绝对等待。
            keep = np.isin(group, subset) & ((k == "mean") | ~base)
            chosen = group[keep]
            weights = 1 / np.bincount(chosen)[chosen]
            ds = lgb.Dataset(
                matrix[keep],
                label=labels[keep],
                weight=weights / weights.mean(),
                feature_name=columns,
            )
            booster = lgb.train(dict(params, seed=2418 + j), ds, num_boost_round=rounds)
            native[k].append(booster.predict(matrix, num_threads=1))
            trees[k].append(
                [pack(t["tree_structure"]) for t in booster.dump_model()["tree_info"]]
            )

    rules = [
        dict(gain=g, margin=m, slack=s)
        for g, m, s in product((5, 10, 20, 30), (0, 10), (0, 5, 10, 15, 20))
    ]
    obj = dict(schema=SCHEMA, columns=columns, trees=trees, rule=rules[0])
    model = Model(json.loads(json.dumps(obj)))
    for k in TARGETS:
        np.testing.assert_allclose(
            [model.raw(v, k) for v in matrix],
            np.array(native[k]).T,
            rtol=1e-10,
            atol=1e-10,
        )
    predictions = [
        model.predict([a["x"] for a in p["rows"]]) if p["rows"] else [] for p in valid
    ]
    grid = [evaluate_rule(valid, predictions, rule) for rule in rules]
    # 优先避免从达标变超标和平均重点等待退步，再看平均全图收益。
    best = min(
        grid,
        key=lambda a: (
            a["new_breaches"],
            max(0, a["wait_change"]),
            -a["gain"],
            a["wait_change"],
            -a["rule"]["gain"],
            -a["rule"]["margin"],
            a["rule"]["slack"],
        ),
    )
    obj["rule"] = best["rule"]
    write(OUT / "model.json", obj)

    def describe(data):
        return dict(
            maps=len(data),
            rows=sum(len(p["rows"]) for p in data),
            contrasts=sum(max(0, len(p["rows"]) - 1) for p in data),
            fallback=[p["seed"] for p in data if not p["rows"]],
        )

    report = dict(
        library=lgb.__version__,
        rounds=rounds,
        params=dict(params, seed="2418 + member"),
        members=MEMBERS,
        subset_size=len(subsets[0]),
        columns=len(columns),
        train=describe(train),
        valid=describe(valid),
        selection=best,
        baseline=evaluate_rule(valid, predictions, None),
        grid=grid,
        sha256={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                OLD / "train.json",
                OLD / "valid.json",
                OUT / "extra.json",
                OUT / "model.json",
            )
        },
    )
    write(OUT / "training.json", report)
    print(json.dumps({k: v for k, v in report.items() if k != "grid"}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    fit(*development(parser.parse_args().workers))
