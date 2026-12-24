"""只读开局特征的配对预测。组间分歧用作保守余量，不解释成概率。"""

from functools import lru_cache
import json
import math
from pathlib import Path
from statistics import fmean, pstdev

from .opening_model import check, evaluate, vectors

DEFAULT = Path(__file__).resolve().parents[2] / "experiments/exp18_switch/model.json"
SCHEMA = "v24.paired.1"
TARGETS = ("gain", "wait_change", "mean")
MEMBERS = 7
# 单图不变量只需一份。其余输入同时给出候选值和相对原案的变化。
COMMON = {
    "pause",
    "valid",
    "aspect",
    "compact",
    "boundary",
    "shape_turns",
    "area_high_smoke",
    "hot_offset",
    "hot_spread",
    "hot_quadrant",
    "hot_near",
    "hot_far",
    "hot_smoke",
    "hot_radius",
}


def paired(base, row):
    if set(base) != set(row):
        raise ValueError("原案与候选特征不一致")
    return dict(
        row, **{"diff_" + k: v - base[k] for k, v in row.items() if k not in COMMON}
    )


def gate(score, rule):
    if score["mean"] + score["mean_sd"] > 240 - rule["margin"]:
        return "budget"
    wait_cost = score["wait_change"] + score["wait_change_sd"]
    if wait_cost > rule["slack"]:
        return "wait"
    # 若预测牺牲了重点等待，全图提速至少要覆盖其两倍。
    if score["gain"] - score["gain_sd"] < max(rule["gain"], 2 * wait_cost):
        return "small_gain"
    return "pass"


def decide(scores, rule):
    allowed = [i for i in range(1, len(scores)) if gate(scores[i], rule) == "pass"]
    if not allowed:
        return 0, "retain"
    best = min(
        allowed,
        key=lambda i: (
            scores[i]["gain_sd"] - scores[i]["gain"],
            scores[i]["wait_change"],
            i,
        ),
    )
    return best, "switch"


class Model:
    def __init__(self, obj):
        if obj["schema"] != SCHEMA:
            raise ValueError("换案模型版本不符")
        self.columns = obj["columns"]
        if (
            not isinstance(self.columns, list)
            or not self.columns
            or not all(isinstance(c, str) for c in self.columns)
            or len(set(self.columns)) != len(self.columns)
        ):
            raise ValueError("换案模型列损坏")
        self.rule = obj["rule"]
        if not (
            0 < self.rule["gain"] <= 300
            and 0 <= self.rule["margin"] <= 240
            and 0 <= self.rule["slack"] <= 20
        ):
            raise ValueError("换案门槛异常")
        self.trees = obj["trees"]
        if not isinstance(self.trees, dict) or set(self.trees) != set(TARGETS):
            raise ValueError("换案模型缺失")
        for group in self.trees.values():
            if not isinstance(group, list) or len(group) != MEMBERS:
                raise ValueError("换案模型数量异常")
            for forest in group:
                if not isinstance(forest, list) or not forest:
                    raise ValueError("缺少换案树")
                for tree in forest:
                    check(tree, len(self.columns))

    def raw(self, vector, key):
        preds = [
            sum(evaluate(tree, vector) for tree in forest) for forest in self.trees[key]
        ]
        if not all(math.isfinite(v) for v in preds):
            raise ValueError("预测溢出")
        return preds

    def predict(self, rows):
        if not rows:
            raise ValueError("候选为空")
        inputs = vectors([paired(rows[0], r) for r in rows], self.columns)
        scores = []
        for i, v in enumerate(inputs):
            score = {}
            for key in TARGETS:
                # 原案对自己的相对变化严格为零，绝对重点等待仍需要预测。
                preds = [0.0] if i == 0 and key != "mean" else self.raw(v, key)
                score[key] = fmean(preds)
                score[key + "_sd"] = pstdev(preds)
            scores.append(score)
        return scores

    def choose(self, rows):
        scores = self.predict(rows)
        index, reason = decide(scores, self.rule)
        return index, scores, reason


@lru_cache(maxsize=4)
def _read(path, modified, size):
    return Model(json.loads(path.read_bytes()))


def load_model(path=None):
    p = DEFAULT if path is None else Path(path)
    st = p.stat()
    return _read(p, st.st_mtime_ns, st.st_size)
