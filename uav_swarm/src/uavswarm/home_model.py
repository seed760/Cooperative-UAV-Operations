"""对同一备选分别预测搜完收益和返航收益，按门槛筛选后排序。"""
import json
from math import isfinite
from pathlib import Path

from .relay_model import Ensemble

MODEL = Path(__file__).resolve().parents[2] / "experiments/exp15_return/model.json"


def pick(scores, rule):
    best, maximum = "base", rule["margin"]
    for action, item in scores.items():
        search = item["full"] - rule["discount"]*item["full_sd"]
        home = item["home"] - rule["discount"]*item["home_sd"]
        if rule["guard"]:
            if home < 0 or search < -rule["tolerance"]:
                continue
            score = search + home
        else:
            score = search
        if score > maximum:
            best, maximum = action, score
    return best


class ReturnAware:
    def __init__(self, artifact, search_only=False):
        if artifact["schema"] != "relay-home-1":
            raise ValueError("双目标模型格式错误")
        self.full = Ensemble(artifact["full"])
        self.home = Ensemble(artifact["home"])
        if self.full.model["columns"] != self.home.model["columns"]:
            raise ValueError("两个目标特征不一致")
        self.rule = dict(artifact["rule"])
        if not all(isfinite(self.rule[k]) and self.rule[k] >= 0
                   for k in ("discount","tolerance","margin")):
            raise ValueError("决策门槛无效")
        if search_only:
            self.rule["guard"] = False

    def choose(self, rows):
        scores = {}
        for action, row in rows.items():
            a, b = self.full.predict(row), self.home.predict(row)
            if a is not None and b is not None:
                scores[action] = dict(full=a[0], full_sd=a[1], home=b[0], home_sd=b[1])
        return pick(scores,self.rule), scores


def load_model(options):
    return ReturnAware(json.loads(Path(options.get("model",MODEL)).read_bytes()),
                       search_only=options.get("search_only",False))
