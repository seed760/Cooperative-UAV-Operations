"""按地图聚类的配对统计。所有候选在行动后才结算，事后最短时间仅作诊断。"""

from collections import Counter
import json

import numpy as np

from run_v23_comparison import frozen
from run_v23_data import OUT, scenarios, write

KEYS = ("v19", "v22", "v23")
METRICS = (
    "full",
    "t95",
    "tail",
    "home",
    "mean",
    "p90",
    "last",
    "shared",
    "repeat",
    "high600",
    "km",
    "zero",
)


def validate(data):
    if data["model_sha256"] != frozen():
        raise ValueError("实验模型已变")
    for p, expected in zip(data["pairs"], scenarios("test"), strict=True):
        if any(p[k] != v for k, v in expected.items()) or tuple(p["runs"]) != KEYS:
            raise ValueError("测试分组不完整")
        if p["options"] and (
            p["options"][0]["actual"] != p["runs"]["v22"]
            or p["options"][p["chosen"]]["actual"] != p["runs"]["v23"]
        ):
            raise ValueError("执行与存档不符")
        for r in list(p["runs"].values()) + [o["actual"] for o in p["options"]]:
            if (
                r["full"] is None
                or r["home"] is None
                or r["missing"]
                or r["covered"] != p["valid"]
                or r["landed"] != p["fleet"]
                or r["breach"] != (r["mean"] > 240)
            ):
                raise ValueError(f"{p['seed']} 存在未完成或异常，须单独报告")


def summarize(pairs):
    def avg(k, m):
        return float(np.mean([p["runs"][k][m] for p in pairs]))

    values = {
        k: dict(
            {m: avg(k, m) for m in METRICS},
            breaches=sum(p["runs"][k]["breach"] for p in pairs),
        )
        for k in KEYS
    }

    def diff(p):
        return p["runs"]["v23"]["full"] - p["runs"]["v22"]["full"]

    by_map = [
        np.mean([diff(p) for p in pairs if p["seed"] == seed])
        for seed in sorted({p["seed"] for p in pairs})
    ]
    boot = (
        np.random.default_rng(2317)
        .choice(by_map, size=(20000, len(by_map)))
        .mean(axis=1)
    )
    options = [o for p in pairs for o in p["options"]]
    possible = []
    for p in pairs:
        times = [o["actual"]["full"] for o in p["options"] if not o["actual"]["breach"]]
        if times:
            possible.append(p["runs"]["v23"]["full"] - min(times))
    return dict(
        n=len(pairs),
        values=values,
        decisions=dict(Counter(p["reason"] for p in pairs)),
        wins=sum(diff(p) < 0 for p in pairs),
        losses=sum(diff(p) > 0 for p in pairs),
        changed=sum(p["chosen"] != 0 for p in pairs),
        diff=float(np.mean(by_map)),
        faster_maps=int(np.sum(np.array(by_map) < 0)),
        slower_maps=int(np.sum(np.array(by_map) > 0)),
        ci95=np.percentile(boot, [2.5, 97.5]).tolist(),
        candidate_count=len(options),
        qualifying=len(possible),
        gap=float(np.mean(possible)) if possible else None,
        mae={
            m: float(np.mean([abs(o["pred"][m] - o["actual"][m]) for o in options]))
            for m in ("full", "mean", "tail", "shared", "repeat")
        }
        if options
        else {},
        brier=float(
            np.mean(
                [(o["pred"]["breach"] - o["actual"]["breach"]) ** 2 for o in options]
            )
        )
        if options
        else None,
    )


def diagnostic(pairs):
    """固定同一张图、同样的核实规则，事后检查换案收益对未来加烟是否敏感。"""

    def gain(p):
        return p["runs"]["v22"]["full"] - p["runs"]["v23"]["full"]

    changes = flips = 0
    for a in pairs:
        if a["smoke"]:
            continue
        (b,) = [
            p
            for p in pairs
            if p["smoke"] and p["seed"] == a["seed"] and p["pause"] == a["pause"]
        ]
        if a["chosen"] != b["chosen"] or any(
            x["pred"] != y["pred"] or x["option"] != y["option"]
            for x, y in zip(a["options"], b["options"], strict=True)
        ):
            raise ValueError("开局受未来烟雾影响")
        changes += a["chosen"] != 0
        flips += gain(a) * gain(b) < 0

    def histogram(p):
        old, new = [p["runs"][k]["breach"] for k in ("v22", "v23")]
        return ("both" if old else "new") if new else ("fixed" if old else "neither")

    changed = [p for p in pairs if p["chosen"]]
    return dict(
        changed_pairs=changes,
        sign_flips=flips,
        partition_changes=sum(
            p["options"][0]["option"]["name"]
            != p["options"][p["chosen"]]["option"]["name"]
            for p in changed
        ),
        breaches=dict(Counter(histogram(p) for p in pairs)),
        avoidable_breaches=sum(
            p["runs"]["v23"]["breach"]
            and any(not o["actual"]["breach"] for o in p["options"])
            for p in pairs
        ),
        better_both=sum(
            any(
                all(o["actual"][k] < p["runs"]["v23"][k] for k in ("full", "mean"))
                for o in p["options"]
            )
            for p in pairs
        ),
    )


def main():
    data = json.loads((OUT / "runs.json").read_bytes())
    validate(data)
    pairs = data["pairs"]
    out = {"all": summarize(pairs), "diagnostic": diagnostic(pairs)}
    for c in range(4):
        out[str(c)] = summarize([p for p in pairs if 2 * p["smoke"] + p["pause"] == c])
    write(OUT / "summary.json", out)
    print(json.dumps(out["all"], indent=2))


if __name__ == "__main__":
    main()
