"""独立测试按地图聚类，历史图和 U 形演示只作复盘。"""

from collections import Counter
import json

import numpy as np

from analyze_v23 import METRICS, diagnostic, validate as validate_old
from run_v23_data import OUT as OLD, write
from run_v24_comparison import frozen
from run_v24_data import OUT, holdout
from uavswarm.switch_model import decide, gate, load_model

KEYS = ("v19", "v22", "v23", "v24")


def validate_case(p):
    runs, options, switch = p["runs"], p["options"], p["switch"]
    scores = switch["scores"]
    if tuple(runs) != KEYS or len(scores) != len(options):
        raise ValueError("策略或候选不齐")
    if options:
        rule = load_model().rule
        if decide(scores, rule) != (switch["chosen"], switch["reason"]) or any(
            s["gate"] != (gate(s, rule) if i else "base") for i, s in enumerate(scores)
        ):
            raise ValueError("换案规则与存档不符")
        for k, i in (("v22", 0), ("v23", p["chosen"]), ("v24", switch["chosen"])):
            if not 0 <= i < len(options) or options[i]["actual"] != runs[k]:
                raise ValueError("所选方案与实测不符")
    elif (
        switch["reason"] != "no_global_plan"
        or switch["chosen"]
        or p["chosen"]
        or not runs["v22"] == runs["v23"] == runs["v24"]
    ):
        raise ValueError("回退结果不一致")
    for r in [*runs.values(), *(o["actual"] for o in options)]:
        if (
            not r["full"]
            or not r["home"]
            or r["missing"]
            or r["covered"] != p["valid"]
            or r["landed"] != p["fleet"]
            or r["breach"] != (r["mean"] > 240)
            or not 0 <= r["mean"] <= r["last"] <= r["full"] <= r["home"]
        ):
            raise ValueError(f"{p['seed']} 未完成或异常，须单独报告")


def validate(data):
    if data["models"] != frozen():
        raise ValueError("冻结模型不符")
    old = json.loads((OLD / "runs.json").read_bytes())
    validate_old(old)
    for p, expected in zip(data["pairs"], holdout(), strict=True):
        if any(p[k] != v for k, v in expected.items()):
            raise ValueError("独立测试分组变化")
        validate_case(p)
    for key in ("demo", "history"):
        for p, prev in zip(
            data[key], old["demo" if key == "demo" else "pairs"], strict=True
        ):
            validate_case(p)
            original = {k: p[k] for k in prev}
            original["runs"] = {k: p["runs"][k] for k in prev["runs"]}
            if original != prev:
                raise ValueError("历史复盘对应场景变化")
    for sample in ("pairs", "history"):
        diagnostic(data[sample])  # v2.3 的同图加烟对核对
        for a, b in zip(data[sample], data[sample][2:]):
            if not a["smoke"] and a["switch"] != b["switch"]:
                raise ValueError("换案受未来加烟影响")


def delta(pairs, key, metric="full"):
    seeds = sorted({p["seed"] for p in pairs})
    by_map = np.array(
        [
            np.mean(
                [
                    p["runs"]["v24"][metric] - p["runs"][key][metric]
                    for p in pairs
                    if p["seed"] == seed
                ]
            )
            for seed in seeds
        ]
    )
    boot = np.random.default_rng(2418).choice(by_map, size=(20000, len(seeds))).mean(1)
    return dict(
        diff=float(by_map.mean()),
        ci95=np.percentile(boot, [2.5, 97.5]).tolist(),
        better_maps=int((by_map < 0).sum()),
        worse_maps=int((by_map > 0).sum()),
    )


def ablation_indices(p):
    """事后依次加入等待预算、相对等待限制、模型分歧，只读取存档中的预测。"""
    rule = load_model().rule
    scores = p["switch"]["scores"]
    picks = []
    for stage in range(3):
        choices = []
        for i, s in enumerate(scores[1:], 1):
            if s["gain"] < rule["gain"]:
                continue
            if stage >= 1 and s["mean"] > 240 - rule["margin"]:
                continue
            if stage >= 2 and (
                s["wait_change"] > rule["slack"] or s["gain"] < 2 * s["wait_change"]
            ):
                continue
            choices.append((-s["gain"], s["wait_change"], i))
        picks.append(min(choices)[2] if choices else 0)
    return [*picks, p["switch"]["chosen"]]


def ablation(pairs):
    stages = []
    for indices in zip(*(ablation_indices(p) for p in pairs), strict=True):
        before = [p["runs"]["v22"] for p in pairs]
        after = [
            p["options"][i]["actual"] if i else p["runs"]["v22"]
            for p, i in zip(pairs, indices, strict=True)
        ]
        times = [b["full"] - a["full"] for a, b in zip(before, after)]
        stages.append(
            dict(
                changes=sum(i != 0 for i in indices),
                wins=sum(t < 0 for t in times),
                losses=sum(t > 0 for t in times),
                diff=float(np.mean(times)),
                wait=float(
                    np.mean([b["mean"] - a["mean"] for a, b in zip(before, after)])
                ),
                breaches=sum(y["breach"] for y in after),
            )
        )
    return stages


def summarize(pairs):
    def dominated(p, k):
        v = p["runs"][k]
        return any(
            o["actual"]["full"] <= v["full"]
            and o["actual"]["mean"] <= v["mean"]
            and (o["actual"]["full"] < v["full"] or o["actual"]["mean"] < v["mean"])
            for o in p["options"]
        )

    comparable = [p for p in pairs if p["options"]]
    values = {}
    for k in KEYS:
        runs = [p["runs"][k] for p in pairs]
        values[k] = {m: float(np.mean([r[m] for r in runs])) for m in METRICS}
        values[k]["breaches"] = sum(r["breach"] for r in runs)
        if k != "v19":
            values[k]["frontier"] = sum(not dominated(p, k) for p in comparable)
    changed = [p for p in pairs if p["switch"]["chosen"]]
    effects = [p["runs"]["v24"]["full"] - p["runs"]["v22"]["full"] for p in changed]
    return dict(
        n=len(pairs),
        values=values,
        comparable=len(comparable),
        opportunities=sum(
            any(
                o["actual"]["full"] < p["runs"]["v22"]["full"]
                and o["actual"]["mean"] <= min(240, p["runs"]["v22"]["mean"])
                for o in p["options"]
            )
            for p in comparable
        ),
        gates=dict(
            Counter(s["gate"] for p in pairs for s in p["switch"]["scores"][1:])
        ),
        ablation=ablation(pairs),
        decisions=dict(Counter(p["switch"]["reason"] for p in pairs)),
        candidates=sum(len(p["options"]) for p in pairs),
        changed=len(changed),
        wins=sum(d < 0 for d in effects),
        losses=sum(d > 0 for d in effects),
        new_breaches=sum(
            not p["runs"]["v22"]["breach"] and p["runs"]["v24"]["breach"]
            for p in changed
        ),
        fixed=sum(
            p["runs"]["v22"]["breach"] and not p["runs"]["v24"]["breach"]
            for p in changed
        ),
        versus={
            k: {m: delta(pairs, k, m) for m in ("full", "mean")} for k in ("v22", "v23")
        },
    )


def report(data):
    pairs = data["pairs"]
    return dict(
        all=summarize(pairs),
        conditions=[
            summarize([p for p in pairs if 2 * p["smoke"] + p["pause"] == c])
            for c in range(4)
        ],
        history=summarize(data["history"]),
    )


if __name__ == "__main__":
    data = json.loads((OUT / "runs.json").read_bytes())
    validate(data)
    out = report(data)
    write(OUT / "summary.json", out)
    print(json.dumps(out["all"], indent=2))
