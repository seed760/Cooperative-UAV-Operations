"""将实验 17 和 18 的四策略轨迹、每个开局的预测与实测打包成离线页。"""

from importlib import import_module
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
COMMON = HERE.parent / "partition"
sys.path[:0] = [str(HERE.parents[1] / "uav_swarm"), str(HERE.parent)]
from run_v23_data import OUT, make, case  # noqa: E402
from run_v22_comparison import make as previous  # noqa: E402
from run_v24_data import OUT as LATEST, make as make24  # noqa: E402
from analyze_v24 import validate  # noqa: E402
from learned.pareto_data import locations24  # noqa: E402
from learned.pareto import markup  # noqa: E402

renderer = import_module("global.build")
NAMES = {
    "v19": "v1.9 · 滚动派工",
    "v22": "v2.2 · 规则开局",
    "v23": "v2.3 · 学习开局",
    "v24": "v2.4 · 相对收益",
}


def build():
    archive = json.loads((LATEST / "runs.json").read_bytes())
    validate(archive)
    loc = locations24(archive)
    chart = markup(archive, loc)
    train = json.loads((OUT / "training.json").read_bytes())
    base = None
    for p, condition in zip(archive["demo"], [0, 3], strict=True):
        if any(p[k] != v for k, v in case(2003, 3, condition).items()):
            raise ValueError("演示场景变化")
        for key in NAMES:
            r = renderer.Trace()
            if key == "v24":
                sim = make24(p, recorder=r)
                chosen = p["switch"]
                if (
                    sim.scheduler.index != chosen["chosen"]
                    or sim.scheduler.reason != chosen["reason"]
                    or sim.scheduler.scores
                    != [
                        {k: v for k, v in a.items() if k != "gate"}
                        for a in chosen["scores"]
                    ]
                ):
                    raise ValueError("换案决策变化")
            elif key == "v23":
                sim = make(p, recorder=r)
                if sim.scheduler.index != p["chosen"] or sim.scheduler.scores != [
                    o["pred"] for o in p["options"]
                ]:
                    raise ValueError("开局模型或决策变化")
            else:
                sim = previous(p, "v19" if key == "v19" else "b240", recorder=r)
            p["runs"][key], layer = renderer.extract(p, key, sim, r)
            if base is None:
                base = layer
            if layer != base:
                raise ValueError("演示图层不同")
    payload = dict(
        **base,
        names=NAMES,
        cases=archive["demo"],
        study=archive["pairs"],
        history=archive["history"],
        switchRule=json.loads((LATEST / "training.json").read_bytes())["selection"][
            "rule"
        ],
        location_cases=[
            dict(item["case"], location=name)
            for name, item in zip(
                ("热点移近", "热点移远"),
                loc["extra"],
                strict=True,
            )
        ],
        rule=train["selection"]["rule"],
    )
    template = (COMMON / "template.html").read_text(encoding="utf8")
    controls = template[
        template.index('<section class="bar">') : template.index('<section id="table">')
    ]
    controls = controls.replace("734 个重点格", f"{len(base['high'])} 个重点格")
    html = (HERE / "template.html").read_text(encoding="utf8")
    for k, v in {
        "controls": controls,
        "pareto": chart,
        "pareto.css": (HERE / "pareto.css").read_text(encoding="utf8"),
        "pareto.js": (HERE / "pareto.js").read_text(encoding="utf8"),
        "data": json.dumps(
            payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).replace("<", r"\u003c"),
        "style.css": (COMMON / "style.css").read_text(encoding="utf8"),
        "app.js": (COMMON / "app.js").read_text(encoding="utf8"),
        "study.js": (HERE / "study.js").read_text(encoding="utf8"),
    }.items():
        html = html.replace("{{" + k + "}}", v)
    return html


if __name__ == "__main__":
    (HERE.parent / "learned.html").write_text(build(), encoding="utf8")
