"""LightGBM 数值树的纯 Python 推理。只在训练脚本中依赖原生库。"""

from functools import lru_cache
import json
import math
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[2] / "experiments/exp17_opening/model.json"
TARGETS = ("full", "delta", "mean", "tail", "shared", "repeat", "breach")
SCHEMA = "v23.numeric.1"


def vectors(rows, columns):
    if not rows or any(set(row) != set(columns) for row in rows):
        raise ValueError("开局特征不匹配")
    values = [[float(row[c]) for c in columns] for row in rows]
    if not all(math.isfinite(x) for row in values for x in row):
        raise ValueError("非有限开局特征")
    return values


def evaluate(tree, vector):
    while isinstance(tree, list):
        j, threshold, left, right = tree
        tree = left if vector[j] <= threshold else right
    return tree


def check(tree, n):
    if isinstance(tree, list):
        j, threshold, left, right = tree
        if type(j) is not int or not 0 <= j < n or not math.isfinite(threshold):
            raise ValueError("无效分支")
        check(left, n)
        check(right, n)
    elif type(tree) not in (float, int) or not math.isfinite(tree):
        raise ValueError("无效叶值")


def decide(scores, rule):
    """风险筛选后，差 5 秒以内才用收尾与重叠打破平局。"""
    eligible = [
        i
        for i, s in enumerate(scores)
        if s["breach"] <= rule["risk"] and s["mean"] <= 240
    ]
    if not eligible:
        return 0, "no_pass"
    best = min(scores[i]["full"] for i in eligible)
    near = [i for i in eligible if scores[i]["full"] <= best + 5]
    i = min(
        near,
        key=lambda j: (scores[j]["tail"], scores[j]["shared"] + scores[j]["repeat"], j),
    )
    if i == 0:
        return 0, "retain"
    if 0 not in eligible:
        return i, "priority"
    if scores[0]["full"] - scores[i]["full"] < rule["gain"]:
        return 0, "small_gain"
    return i, "faster"


class Model:
    def __init__(self, obj):
        if (
            obj["schema"] != SCHEMA
            or not isinstance(obj["trees"], dict)
            or set(obj["trees"]) != set(TARGETS)
        ):
            raise ValueError("开局模型版本不符")
        self.columns = obj["columns"]
        if (
            not isinstance(self.columns, list)
            or not self.columns
            or not all(isinstance(k, str) for k in self.columns)
            or len(set(self.columns)) != len(self.columns)
        ):
            raise ValueError("特征列损坏")
        self.rule = obj["rule"]
        if not (0 <= self.rule["risk"] <= 1 and 0 <= self.rule["gain"] <= 300):
            raise ValueError("模型规则异常")
        self.trees = obj["trees"]
        for group in self.trees.values():
            if not isinstance(group, list) or not group:
                raise ValueError("缺少决策树")
            for tree in group:
                check(tree, len(self.columns))

    def raw(self, v):
        pred = {
            k: sum(evaluate(t, v) for t in trees) for k, trees in self.trees.items()
        }
        if not all(math.isfinite(x) for x in pred.values()):
            raise ValueError("模型输出无效")
        z = pred["breach"]
        pred["breach"] = 1 / (1 + math.exp(-max(-700, z)))
        return pred

    def predict(self, rows):
        scores = [self.raw(v) for v in vectors(rows, self.columns)]
        # 绝对用时模型提供整张图的水平，组内残差模型决定候选间的相对差。
        offset = sum(s["full"] - s["delta"] for s in scores) / len(scores)
        for s in scores:
            s["full"] = offset + s.pop("delta")
            if not math.isfinite(s["full"]):
                raise ValueError("模型用时溢出")
        return scores

    def choose(self, rows):
        scores = self.predict(rows)
        i, reason = decide(scores, self.rule)
        return i, scores, reason


@lru_cache(maxsize=4)
def _read(path, mtime, size):
    return Model(json.loads(path.read_bytes()))


def load_model(path=None):
    p = DEFAULT if path is None else Path(path)
    st = p.stat()
    return _read(p, st.st_mtime_ns, st.st_size)
