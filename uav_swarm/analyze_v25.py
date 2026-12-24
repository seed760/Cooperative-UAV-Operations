"""验证分组与完整性，按整张地图重采样，避免把同图四个条件当成独立地图。"""

import json
from statistics import mean
import numpy as np

from run_v25_comparison import OLD, OUT, MODES, frozen, holdout, write


def validate(p):
    for k, y in p["runs"].items():
        if (
            not y["home"]
            or not y["full"]
            or y["missing"]
            or y["covered"] != p["valid"]
            or y["landed"] != p["fleet"]
            or y["sent"] != p["fleet"]
            or not (y["mean"] <= y["last"] <= y["full"] <= y["home"])
            or y["breach"] != (y["mean"] > 240)
            or (y["pauses"] and not p["pause"])
        ):
            raise ValueError((p["seed"], k, "存在未完成或不一致结果，请单独报告"))
        if len(y["edits"]) > 2 or any(
            e["moved"] <= 0
            or e["team_after"] > e["team_before"]
            or max(e["before"]) - max(e["after"]) <= 16
            for e in y["edits"]
        ):
            raise ValueError("无效的开局调整")
    if "v22" in p["runs"]:
        r = p["runs"]
        if (
            list(r) != list(MODES)
            or r["v22"]["owner"] != r["b"]["owner"]
            or r["a"]["owner"] != r["v25"]["owner"]
            or r["a"]["edits"] != r["v25"]["edits"]
            or r["geometry"]["estimates"] != [0, 0]
            or r["a"]["estimates"][1]
            or r["b"]["estimates"][0]
        ):
            raise ValueError("消融组未隔离")


def read():
    data = json.loads((OUT / "runs.json").read_bytes())
    if data["models"] != frozen():
        raise ValueError("模型版本变化")
    old = json.loads((OLD / "runs.json").read_bytes())
    for row, expected in zip(
        data["overlay"], old["demo"] + old["pairs"] + old["history"], strict=True
    ):
        if any(expected[k] != v for k, v in row.items() if k != "runs"):
            raise ValueError("历史回放场景不符")
        validate(row)
    for p, expected in zip(data["pairs"], holdout(), strict=True):
        if any(p[k] != v for k, v in expected.items()):
            raise ValueError("测试图或分组变化")
        validate(p)
    for i in range(0, len(data["pairs"]), 4):
        quartet = data["pairs"][i : i + 4]
        for a, b in zip(quartet[:2], quartet[2:]):
            for k in MODES:
                if any(
                    a["runs"][k][key] != b["runs"][k][key] for key in ("owner", "edits")
                ):
                    raise ValueError("开局受未来加烟影响")
    return data


def contrast(rows, key, base="v22"):
    deltas = [p["runs"][key]["full"] - p["runs"][base]["full"] for p in rows]
    dt = [p["runs"][key]["mean"] - p["runs"][base]["mean"] for p in rows]
    ans = dict(
        n=len(rows),
        full=mean(deltas),
        wait=mean(dt),
        wins=sum(d < 0 for d in deltas),
        losses=sum(d > 0 for d in deltas),
        ties=deltas.count(0),
        both=sum(d < 0 and t < 0 for d, t in zip(deltas, dt)),
        worse=sum(d > 0 and t > 0 for d, t in zip(deltas, dt)),
    )
    if len(rows) == 64:
        # 同一张图整体抽取，等概率有放回，每次 16 张。
        idx = np.random.default_rng(2519).integers(0, 16, (10000, 16))
        for field, values in (("full", deltas), ("wait", dt)):
            means = np.array(values).reshape(16, 4).mean(axis=1)
            ans[field + "_95"] = np.quantile(
                means[idx].mean(axis=1), [0.025, 0.975]
            ).tolist()
    return ans


def report(rows):
    def summary(k):
        v = [p["runs"][k] for p in rows]
        return dict(
            averages={
                m: mean(a[m] for a in v)
                for m in (
                    "full",
                    "mean",
                    "p90",
                    "home",
                    "t95",
                    "tail",
                    "shared",
                    "repeat",
                    "km",
                )
            },
            breaches=sum(a["breach"] for a in v),
            edits=sum(len(a["edits"]) for a in v),
            opened=sum(
                a["owner"] != p["runs"]["v22"]["owner"] for p, a in zip(rows, v)
            ),
            online=sum(len(a["shifts"]) for a in v),
            front=sum(
                not any(
                    (
                        b["full"] <= a["full"]
                        and b["mean"] <= a["mean"]
                        and (b["full"] < a["full"] or b["mean"] < a["mean"])
                    )
                    for b in p["runs"].values()
                )
                for p, a in zip(rows, v)
            ),
            delta=contrast(rows, k),
        )

    return dict(
        versions={k: summary(k) for k in MODES},
        conditions=[{k: contrast(rows[i::4], k) for k in MODES} for i in range(4)],
        opening_model_vs_geometry=contrast(rows, "a", "geometry"),
        online_given_opening=contrast(rows, "v25", "a"),
        vs24=contrast(rows, "v25", "v24"),
    )


if __name__ == "__main__":
    data = read()
    summary = report(data["pairs"])
    write(OUT / "summary.json", summary)
    for k, v in summary["versions"].items():
        print(
            k,
            v["averages"]["full"],
            v["averages"]["mean"],
            v["breaches"],
            v["opened"],
            v["delta"],
        )
