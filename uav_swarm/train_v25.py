"""只在训练图学习单机隔离工时残差，验证图用于估计误差。"""

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np

from run_v25_data import OUT, scenarios, write
from train_v23 import pack, vectors
from uavswarm.work_model import SCHEMA, WorkModel


def read(folder, split):
    data = json.loads((folder / (split + ".json")).read_bytes())
    for p, expected in zip(data, scenarios(split), strict=True):
        if any(p[k] != v for k, v in expected.items()) or not p["rows"]:
            raise ValueError("采集场景变化")
        if any(r["y"] is None or r["y"] <= 0 for r in p["rows"]):
            raise ValueError("隔离任务未完成，不得静默丢弃")
    return data


def fit(folder):
    train, valid = (read(folder, k) for k in ("train", "valid"))
    if {p["digest"] for p in train} & {p["digest"] for p in valid}:
        raise ValueError("地图泄漏")
    rows = [r for p in train for r in p["rows"]]
    columns = sorted(rows[0]["x"])
    X = np.array(vectors([r["x"] for r in rows], columns))
    y = np.array([r["y"] - r["x"]["estimate"] for r in rows])
    params = dict(
        objective="regression_l1",
        seed=2519,
        num_threads=1,
        deterministic=True,
        force_col_wise=True,
        learning_rate=0.065,
        num_leaves=12,
        max_depth=5,
        min_data_in_leaf=24,
        lambda_l2=2.0,
        verbosity=-1,
    )
    model = lgb.train(
        params, lgb.Dataset(X, label=y, feature_name=columns), num_boost_round=100
    )
    obj = dict(
        schema=SCHEMA,
        columns=columns,
        trees=[pack(t["tree_structure"]) for t in model.dump_model()["tree_info"]],
    )
    pure = WorkModel(obj)
    checks = [r for p in valid for r in p["rows"]]
    val = np.array(vectors([r["x"] for r in checks], columns))
    np.testing.assert_allclose(
        model.predict(val), [pure.residual(r["x"]) for r in checks], rtol=0, atol=1e-8
    )

    def errors(samples):
        e = np.array(
            [
                (r["x"]["estimate"] - r["y"], pure.predict(r["x"]) - r["y"])
                for r in samples
            ]
        )
        return dict(
            n=len(samples),
            mae=np.mean(np.abs(e), axis=0).tolist(),
            bias=e.mean(axis=0).tolist(),
            p90=np.quantile(np.abs(e), 0.9, axis=0).tolist(),
        )

    report = dict(
        train=len(rows),
        valid=errors(checks),
        opening=errors([r for r in checks if not r["t"]]),
        online=errors([r for r in checks if r["t"]]),
        pause=errors([r for r in checks if r["x"]["verify"]]),
        continuous=errors([r for r in checks if not r["x"]["verify"]]),
        version=lgb.__version__,
        params=params,
    )
    write(folder / "model.json", obj)
    write(folder / "training.json", report)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    fit(parser.parse_args().out)
