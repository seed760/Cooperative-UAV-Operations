"""用开发集拟合 LightGBM 并在独立验证场景选定换案门槛。"""

import argparse
import hashlib
import json
from itertools import product
from pathlib import Path

import lightgbm as lgb
import numpy as np

from run_v23_data import OUT, scenarios, write
from uavswarm.opening_model import Model, TARGETS, SCHEMA, decide, vectors

# 固定树数，不用验证集早停。每个地图等权，避免候选较多的地图主导损失。
PARAMS = dict(
    num_threads=1,
    seed=2317,
    deterministic=True,
    force_col_wise=True,
    learning_rate=0.065,
    max_depth=4,
    num_leaves=8,
    min_data_in_leaf=16,
    lambda_l2=2.0,
    feature_fraction=0.8,
    verbosity=-1,
)
ROUNDS = 64
RULES = [dict(risk=r, gain=g) for r, g in product((0.15, 0.30, 0.45), (0, 15, 30))]


def read_split(folder, split):
    if split not in ("train", "valid"):
        raise ValueError("只允许训练与验证样本")
    data = json.loads((folder / (split + ".json")).read_bytes())
    for p, expected in zip(data, scenarios(split), strict=True):
        if any(p[k] != v for k, v in expected.items()):
            raise ValueError("样本与预先分组不匹配")
        rows = p["rows"]
        for y in [a["y"] for a in rows] or [p["fallback"]]:
            if (
                y["missing"]
                or y["full"] is None
                or y["home"] is None
                or y["covered"] != p["valid"]
                or y["breach"] != (y["mean"] > 240)
            ):
                raise ValueError(f"缺少完整标签 {p['seed']}，不能静默删除")
    return data


def dataset(data, columns):
    x, ys, weights = [], [], []
    for p in data:
        group = p["rows"]
        if not group:
            continue
        avg = np.mean([a["y"]["full"] for a in group])
        for row in group:
            x.append(row["x"])
            y = row["y"]
            ys.append(dict(y, delta=y["full"] - avg))
            weights.append(1 / len(group))
    Y = {k: np.array([y[k] for y in ys], dtype=float) for k in TARGETS}
    return np.array(vectors(x, columns)), Y, np.array(weights) / np.mean(weights)


def pack(t):
    if "leaf_value" in t:
        return t["leaf_value"]
    if t["decision_type"] != "<=" or t["missing_type"] != "None":
        raise ValueError("导出仅支持完整数值特征")
    return [
        t["split_feature"],
        t["threshold"],
        pack(t["left_child"]),
        pack(t["right_child"]),
    ]


def actions(data, pred, rule):
    choices = []
    for p, scores in zip(data, pred, strict=True):
        rows = p["rows"]
        if not rows:
            choices.append([p["fallback"]] * 2)
            continue
        i = 0 if not rule else decide(scores, rule)[0]
        choices.append([rows[0]["y"], rows[i]["y"]])
    changes = [y["full"] - b["full"] for b, y in choices]
    return dict(
        rule=rule,
        changed=sum(y is not b for b, y in choices),
        wins=sum(d < 0 for d in changes),
        losses=sum(d > 0 for d in changes),
        diff=float(np.mean(changes)),
        breaches=sum(y["breach"] for _, y in choices),
        priority=float(np.mean([y["mean"] for _, y in choices])),
    )


def fit(folder, output):
    train, valid = [read_split(folder, k) for k in ("train", "valid")]
    if {p["digest"] for p in train} & {p["digest"] for p in valid}:
        raise ValueError("训练与验证场景重复")
    columns = sorted(next(p["rows"][0]["x"] for p in train if p["rows"]))
    xt, yt, w = dataset(train, columns)
    xv, yv, _ = dataset(valid, columns)
    obj = dict(schema=SCHEMA, columns=columns, rule=RULES[0], trees={})
    predictions = {}
    gains = {}
    for k in TARGETS:
        d = lgb.Dataset(xt, label=yt[k], weight=w, feature_name=columns)
        booster = lgb.train(
            dict(PARAMS, objective="binary" if k == "breach" else "regression"),
            d,
            num_boost_round=ROUNDS,
        )
        predictions[k] = booster.predict(np.vstack((xt, xv)), num_threads=1)
        obj["trees"][k] = [
            pack(t["tree_structure"]) for t in booster.dump_model()["tree_info"]
        ]
        imp = booster.feature_importance(importance_type="gain")
        gains[k] = {columns[j]: float(imp[j]) for j in np.argsort(-imp)[:10]}
    model = Model(json.loads(json.dumps(obj)))
    raw = [model.raw(v) for v in np.vstack((xt, xv))]
    for k in TARGETS:
        np.testing.assert_allclose(
            [r[k] for r in raw], predictions[k], rtol=1e-10, atol=1e-10
        )
    pred = [
        model.predict([r["x"] for r in p["rows"]]) if p["rows"] else [] for p in valid
    ]
    metrics = {}
    for k in TARGETS:
        observed = yv[k]
        estimated = (
            predictions[k][len(xt) :]
            if k == "delta"
            else np.array([r[k] for g in pred for r in g])
        )
        metrics[k] = dict(
            mae=float(np.mean(abs(observed - estimated))),
            mse=float(np.mean((observed - estimated) ** 2)),
        )
    baseline = actions(valid, pred, None)
    grid = [actions(valid, pred, rule) for rule in RULES]
    # 先压低相对原策略新增的超标局数，再比较全图用时，最后按重点均值打破平局。
    chosen = min(
        grid,
        key=lambda a: (
            max(0, a["breaches"] - baseline["breaches"]),
            a["diff"],
            a["priority"],
        ),
    )
    obj["rule"] = chosen["rule"]
    write(output / "model.json", obj)

    def describe(split, data):
        return dict(
            maps=len(data),
            rows=sum(len(p["rows"]) for p in data),
            fallback=[p["seed"] for p in data if not p["rows"]],
            sha256=hashlib.sha256(
                (folder / (split + ".json")).read_bytes()
            ).hexdigest(),
        )

    report = dict(
        library=lgb.__version__,
        rounds=ROUNDS,
        params=PARAMS,
        features=len(columns),
        train=describe("train", train),
        valid=describe("valid", valid),
        validation=metrics,
        base=baseline,
        selection=chosen,
        grid=grid,
        gain=gains,
        model_sha256=hashlib.sha256((output / "model.json").read_bytes()).hexdigest(),
    )
    write(output / "training.json", report)
    print(json.dumps({k: v for k, v in report.items() if k != "gain"}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=OUT)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    fit(args.data, args.out)
