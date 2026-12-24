"""对实验 16 按地图等权配对。以完整地图为单位重抽样，四种条件始终一起进出。"""

import json
from pathlib import Path
from statistics import mean

import numpy as np


def summarize(rows, key, reference="v19"):
    missing = [
        (p["seed"], p["smoke"], p["pause"])
        for p in rows
        if any(
            p["runs"][k]["full"] is None
            or p["runs"][k]["home"] is None
            or p["runs"][k]["missing"]
            for k in (key, reference)
        )
    ]
    if missing:
        return dict(incomplete=missing)
    runs = [p["runs"][key] for p in rows]
    diffs = {}
    for p, r in zip(rows, runs):
        baseline = p["runs"][reference]
        d = diffs.setdefault(p["seed"], {})
        condition = p["smoke"], p["pause"]
        if condition in d:
            raise ValueError("重复的配对条件")
        d[condition] = r["full"] - baseline["full"]
    if not diffs or any(len(d) != 4 for d in diffs.values()):
        raise ValueError("每个种子需要四个条件")
    values = [v for d in diffs.values() for v in d.values()]
    maps = np.array([mean(d.values()) for d in diffs.values()])
    boot = np.random.default_rng(22).choice(maps, (20000, len(maps))).mean(axis=1)
    stats = {
        m: round(mean(r[m] for r in runs), 4)
        for m in (
            "full",
            "t95",
            "home",
            "mean",
            "p90",
            "last",
            "high600",
            "shared",
            "repeat",
            "km",
            "zero",
        )
    }
    stats.update(
        tail=mean(r["full"] - r["t95"] for r in runs),
        wins=sum(d < 0 for d in values),
        ties=values.count(0),
        mapsWon=int(np.sum(maps < 0)),
        delta=float(maps.mean()),
        interval=np.percentile(boot, [2.5, 97.5]).round(2).tolist(),
        byPause=[
            mean(v for d in diffs.values() for (_, t), v in d.items() if t == paused)
            for paused in (False, True)
        ],
        breaches=sum(r.get("breach") is True for r in runs)
        if runs[0].get("budget") is not None
        else None,
    )
    return stats


if __name__ == "__main__":
    archive = json.loads(Path(__file__).with_name("runs.json").read_bytes())
    rows = [p for p in archive["pairs"] if p["sample"] == "new"]
    if len(rows) != 64:
        raise ValueError("新地图配对数不符")
    for key in rows[0]["runs"]:
        print(key, summarize(rows, key))
    for ref in ("fixed", "same", "plain"):
        print("b240 vs", ref, summarize(rows, "b240", ref))
