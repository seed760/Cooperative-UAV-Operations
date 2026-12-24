"""复跑 U 形图的两个条件，核对实验 16 逐局存档后生成自包含回放。"""

import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
COMMON = HERE.parent / "partition"
sys.path[:0] = [str(HERE.parents[1] / "uav_swarm"), str(HERE.parent)]
from partition.build import Trace, connected  # noqa: E402
from run_v22_comparison import OUT, make, result, scenarios, timing, VERSIONS  # noqa: E402

NAMES = {
    "v19": "v1.9 · 滚动派工",
    "b240": "v2.2 · 240 秒",
    "free": "v2.2 · 无预算",
    "b120": "v2.2 · 120 秒",
    "b180": "v2.2 · 180 秒",
    "b300": "v2.2 · 300 秒",
}


def replay(p, key):
    r = Trace()
    sim = make(p, key, recorder=r)
    return extract(p, key, sim, r)


def extract(p, key, sim, r):
    """将本次飞行逐项与存档核对，供全局分区和学习开局实验共用。"""
    tasks = list(sim.scheduler.tasks.values())
    links = sum(connected(t.cells, sim.world.n) for t in tasks)
    sim.run()
    v = p["runs"][key]
    a = result(sim, 0)
    if (
        p["digest"] != r.digest
        or [list(x) for x in r.smoke_history] != p["smokeHistory"]
        or not r.t_home
        or r.first.min() < 0
        or r.first.max() != r.t_full
        or int((r.owner >= 0).sum()) != v["assigned"]
        or not np.isclose((r.shared >= 0).mean(), a["shared"])
        or any(len(t) != 3 * (1 + int(sim.t / sim.dt)) for t in r.tracks)
    ):
        raise ValueError("回放与存档场景或轨迹不符")
    high = np.flatnonzero(r.high[r.ids])
    a.update(timing(r.first[high]))
    for metric in (
        "mean",
        "last",
        "p90",
        "full",
        "home",
        "t95",
        "high600",
        "shared",
        "km",
    ):
        if a[metric] != v[metric]:
            raise ValueError((key, metric, v[metric], a[metric]))
    layer = dict(
        n=sim.world.n,
        grid=sim.world.grid,
        dt=int(sim.dt),
        valid=r.ids.tolist(),
        high=high.tolist(),
    )
    return dict(
        v,
        links=links,
        first=r.first.tolist(),
        owner=r.owner.tolist(),
        tracks=r.tracks,
        sharedAt=r.shared.tolist(),
        events=r.events,
    ), layer


def build():
    rows = json.loads((OUT / "runs.json").read_bytes())["pairs"]
    if len(rows) != 68:
        raise ValueError("缺少实验组")
    cases = []
    study = []
    base = None
    for expected, p in zip(scenarios(), rows):
        if any(p[k] != v for k, v in expected.items()) or tuple(p["runs"]) != VERSIONS:
            raise ValueError("缺少配对数据")
        runs = {}
        for key, v in p["runs"].items():
            if not v["home"] or not v["full"] or v["missing"]:
                raise ValueError("存在未完成场次，请单列未完成结果")
            if p["sample"] == "new":
                runs[key] = {
                    m: v.get(m)
                    for m in (
                        "full",
                        "t95",
                        "repeat",
                        "home",
                        "mean",
                        "p90",
                        "last",
                        "high600",
                        "shared",
                        "breach",
                    )
                }
            elif key in NAMES:
                if p["pause"] == p["smoke"]:
                    runs[key], layer = replay(p, key)
                    if base is None:
                        base = layer
                    if layer != base:
                        raise ValueError("演示地形不同")
                else:
                    runs[key] = v
        case = dict(
            seed=p["seed"],
            shape=p["map"],
            pause=p["pause"],
            smoke=p["smoke"],
            runs=runs,
        )
        (cases if p["sample"] == "demo" else study).append(case)
    data = json.dumps(
        dict(**base, names=NAMES, cases=cases, study=study),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).replace("<", r"\u003c")
    template = (COMMON / "template.html").read_text(encoding="utf8")
    controls = template[
        template.index('<section class="bar">') : template.index('<section id="table">')
    ]
    html = (HERE / "template.html").read_text(encoding="utf8")
    for k, v in {
        "controls": controls,
        "data": data,
        "style.css": (COMMON / "style.css").read_text(encoding="utf8"),
        "app.js": (COMMON / "app.js").read_text(encoding="utf8"),
        "study.js": (HERE / "study.js").read_text(encoding="utf8"),
    }.items():
        html = html.replace("{{" + k + "}}", v)
    return html


if __name__ == "__main__":
    (HERE.parent / "global.html").write_text(build(), encoding="utf8")
