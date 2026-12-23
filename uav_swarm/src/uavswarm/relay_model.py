"""按种子重采样的浅层梯度提升树。训练和推理均只依赖 NumPy。"""
import json
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parents[2] / "experiments/exp14_learning/model.json"


def fit_tree(x, y, rng, depth=3, leaf=14):
    """在随机特征子集的分位点上，以平方误差下降选分割。"""
    if depth == 0 or len(y) < 2*leaf or np.ptp(y) < 1.e-6:
        return float(y.mean())
    cols = rng.choice(x.shape[1], int(.75*x.shape[1]), replace=False)
    # 对每列排序，累计残差可一次评估所有候选分割。
    values = x[:, cols].T
    order = values.argsort(axis=1, kind="stable")
    ordered = np.take_along_axis(values, order, axis=1)
    pos = np.unique(np.linspace(leaf, len(y)-leaf, 24, dtype=int))
    sums = y[order].cumsum(axis=1)[:,pos-1]
    gains = sums**2/pos + (y.sum()-sums)**2/(len(y)-pos) - y.sum()**2/len(y)
    gains[ordered[:,pos-1] >= ordered[:,pos]] = -np.inf
    if gains.max() <= 1.e-6:
        return float(y.mean())
    i, j = np.unravel_index(gains.argmax(), gains.shape)
    c, k = int(cols[i]), pos[j]
    split = float((ordered[i,k-1]+ordered[i,k])/2)
    left = x[:,c] <= split
    return [c, split, fit_tree(x[left], y[left], rng, depth-1, leaf),
            fit_tree(x[~left], y[~left], rng, depth-1, leaf)]


def value(tree, x):
    while isinstance(tree, list):
        tree = tree[2] if x[tree[0]] <= tree[1] else tree[3]
    return tree


def train(x, y, seeds, columns, members=7, rounds=48):
    rng = np.random.default_rng(20261223)
    models = []
    rate = .08
    unique = np.unique(seeds)
    for _ in range(members):
        bag = rng.choice(unique, round(.8*len(unique)), replace=False)
        mask = np.isin(seeds, bag)
        features, labels = x[mask], y[mask]
        intercept = float(labels.mean())
        pred = np.full_like(labels, intercept, dtype=float)
        trees = []
        for _ in range(rounds):
            tree = fit_tree(features, labels-pred, rng)
            pred += rate*np.array([value(tree, row) for row in features])
            trees.append(tree)
        models.append(dict(bias=intercept, trees=trees))
    return dict(schema="relay-1", columns=columns, rate=rate, members=models,
                fleets=sorted(set(x[:,columns.index("fleet")].tolist())))


class Ensemble:
    def __init__(self, model):
        if model["schema"] != "relay-1" or not model["members"]:
            raise ValueError("接力模型格式不匹配")
        self.model = model
        self.threshold = float(model.get("threshold", 0.))
        if not np.isfinite(self.threshold) or self.threshold < 0:
            raise ValueError("接力门槛无效")

    def predict(self, row):
        if row["fleet"] not in self.model["fleets"] or set(row) != set(self.model["columns"]):
            return None
        x = [row[k] for k in self.model["columns"]]
        if not np.isfinite(x).all():
            return None
        preds = [m["bias"]+self.model["rate"]*sum(value(t,x) for t in m["trees"])
                 for m in self.model["members"]]
        if not np.isfinite(preds).all():
            return None
        return float(np.mean(preds)), float(np.std(preds))

    def choose(self, rows):
        best, score, scores = "base", self.threshold, {}
        for action, row in rows.items():
            pred = self.predict(row)
            if pred is None:
                continue
            gain, spread = pred
            scores[action] = dict(gain=gain, spread=spread)
            if gain - spread > score:
                best, score = action, gain - spread
        return best, scores


def load_model(options):
    return Ensemble(json.loads(Path(options.get("model", MODEL)).read_bytes()))
