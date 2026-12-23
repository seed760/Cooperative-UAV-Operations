"""实验 15。训练集拟合，验证集上选择共同门槛，测试集不参与。"""
import argparse
from collections import defaultdict
from itertools import product
from pathlib import Path

import numpy as np

from run_v21_data import OUT, read, write
from uavswarm.home_model import ReturnAware, pick
from uavswarm.relay_model import train


def labels(p,r):
    if any(result[k] is None for result in (p["base"], r["result"]) for k in ("full","home")):
        raise ValueError("存在未完成或未返航局，不能按完整配对训练")
    return tuple(p["base"][k]-r["result"][k] for k in ("full","home"))


def fit(data):
    rows = [(p["seed"], r["x"], labels(p,r)) for p in data for r in p["rows"]]
    columns = sorted(rows[0][1])
    x = np.array([[f[k] for k in columns] for _,f,_ in rows])
    y = np.array([g for _,_,g in rows], dtype=float)
    seeds = np.array([s for s,_,_ in rows])
    return dict(schema="relay-home-1",full=train(x,y[:,0],seeds,columns),
                home=train(x,y[:,1],seeds,columns),
                rule=dict(guard=True,discount=1.,tolerance=0.,margin=0.))


def evaluate(decisions, rule):
    outcomes = []
    for scores, actual in decisions:
        choice = pick(scores, rule)
        if choice != "base":
            outcomes.append(actual[choice])
    rec = dict(rule=rule, changes=len(outcomes))
    for i,k in enumerate(("full","home")):
        rec[k] = dict(saved=sum(x[i] for x in outcomes),wins=sum(x[i]>0 for x in outcomes),
                      losses=sum(x[i]<0 for x in outcomes))
    return rec


def validate(artifact, data):
    model = ReturnAware(artifact)
    decisions, truths, predictions = [], [], []
    for p in data:
        by_time = defaultdict(list)
        for r in p["rows"]:
            by_time[r["t"]].append(r)
        for rows in by_time.values():
            _, scores = model.choose({r["action"]:r["x"] for r in rows})
            actual = {r["action"]:labels(p,r) for r in rows}
            for key,y in actual.items():
                truths.append(y)
                predictions.append([scores[key]["full"], scores[key]["home"]])
            decisions.append((scores, actual))
    # 最多容忍一个仿真步的预估搜索损失。以两个实际目标均不退步为优先条件。
    rules = [dict(guard=True, discount=d, tolerance=t, margin=m)
             for d,t,m in product((0.,.5,1.),(0.,2.),(0.,2.,4.))]
    trace = [evaluate(decisions, rule) for rule in rules]
    def key(r):
        a,b = r["full"]["saved"],r["home"]["saved"]
        return min(a,b)>=0, a+b, min(a,b), -r["changes"], r["rule"]["discount"]
    eligible = [r for r in trace if r["changes"]>=5]
    best = max(eligible or trace,key=key)
    artifact["rule"] = best["rule"]
    ablation = evaluate(decisions, dict(best["rule"],guard=False))
    y = np.array(truths)
    return dict(samples=len(truths), decisions=len(decisions), selected=best,
                search_only=ablation, trace=trace,
                mae=np.abs(y-predictions).mean(axis=0).tolist(),
                zero_mae=np.abs(y).mean(axis=0).tolist())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    folder = parser.parse_args().out
    training, validation = read("train",folder), read("validation",folder)
    if {p["seed"] for p in training} & {p["seed"] for p in validation}:
        raise ValueError("存在重叠种子")
    artifact = fit(training)
    report = validate(artifact,validation)
    report.update(train=sum(len(p["rows"]) for p in training),features=len(artifact["full"]["columns"]))
    write(folder/"model.json",artifact)
    write(folder/"fit.json",report)
    print({k:v for k,v in report.items() if k!="trace"})


if __name__=="__main__":
    main()
