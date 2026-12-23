"""整图留出。训练只读训练集，验证集用于选门槛，整局测试另跑。"""
import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from run_v20_data import OUT, scenarios, write
from uavswarm.relay_model import Ensemble, train


def read(folder, split):
    data = json.loads((folder / (split+".json")).read_bytes())
    keys = list(scenarios(split)[0])
    if [{k:p[k] for k in keys} for p in data] != scenarios(split):
        raise ValueError(f"{split} 集不完整或混入其他种子")
    return data


def gain(base, result):
    if base["full"] is None or base["home"] is None:
        raise ValueError("基准未完成，请单独处理删失样本")
    if result["full"] is None or result["home"] is None:
        return -240.
    return float(base["full"]-result["full"])


def samples(data):
    return [(p["seed"],r["x"],gain(p["base"],r["result"])) for p in data for r in p["rows"]]


def validation(model, data):
    decisions = {}
    labels, predictions, errors = [], [], []
    for p in data:
        for r in p["rows"]:
            key = (p["seed"],p["smoke"],p["pause"],r["t"])
            y = gain(p["base"],r["result"])
            pred, spread = model.predict(r["x"])
            labels.append(y)
            predictions.append(pred)
            home = r["result"]["home"]
            errors.append(y-pred)
            decisions.setdefault(key, []).append((pred-spread, y,
                p["base"]["home"]-home if home is not None else -240.,r["action"]))
    options = []
    for threshold in [0, 2, 4, 6, 10, 15, 25]:
        best = [max(v,key=lambda t:t[0]) for v in decisions.values()]
        picks = [v for v in best if v[0] > threshold]
        options.append(dict(threshold=threshold, n=len(picks), full=sum(v[1] for v in picks),
                            home=sum(v[2] for v in picks), wins=sum(v[1]>0 for v in picks),
                            losses=sum(v[1]<0 for v in picks)))
    # 用验证集上至少 5 个干预的总省时选门槛。即使全部为负也保留实验模型。
    eligible = [o for o in options if o["n"] >= 5]
    choice = max(eligible or options[:1],key=lambda o:(o["full"],o["home"],o["threshold"]))
    return dict(mae=float(np.mean(np.abs(errors))), zero_mae=float(np.mean(np.abs(labels))),
                rmse=float(np.sqrt(np.mean(np.square(errors)))), decisions=len(decisions),
                oracle=sum(max(0,max(v[1] for v in a)) for a in decisions.values()),
                trace=options, threshold=choice["threshold"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    folder = parser.parse_args().out
    train_set = read(folder,"train")
    valid = read(folder,"validation")
    if {p["seed"] for p in train_set} & {p["seed"] for p in valid}:
        raise ValueError("地图泄漏")
    rows = samples(train_set)
    cols = sorted(rows[0][1])
    x = np.array([[r[k] for k in cols] for _,r,_ in rows])
    y = np.array([g for _,_,g in rows])
    seeds = np.array([s for s,_,_ in rows])
    model = train(x,y,seeds,cols)
    result = validation(Ensemble(model),valid)
    model["threshold"] = result["threshold"]
    write(folder/"model.json",model)
    report = dict(train=len(rows),validation=len(samples(valid)),features=len(cols),
                  actions=Counter(r["action"] for p in train_set for r in p["rows"]),
                  improves=int((y>0).sum()),ties=int((y==0).sum()),
                  losses=int((y<0).sum()),validation_metrics=result)
    write(folder/"fit.json",report)
    print(report)


if __name__ == "__main__":
    main()
