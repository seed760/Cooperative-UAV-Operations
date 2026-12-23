"""把实验数据、样式和绘图逻辑打包成可单独复制的离线 HTML。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "uav_swarm/experiments/exp07_paired/runs.json"


def build():
    dataset = json.loads(DATA.read_text(encoding="utf-8"))
    if dataset["meta"]["versions"] != ["v1.1.0", "v1.2.0", "v1.3.0"]:
        raise ValueError("缺少实验 07 的动态调度版本")
    data = json.dumps(dataset, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    html = (HERE / "template.html").read_text(encoding="utf-8")
    for name in ("style.css", "metrics.js", "app.js", "study.js"):
        html = html.replace("{{" + name + "}}", (HERE / name).read_text(encoding="utf-8"))
    study = json.loads(DATA.with_name("u2003.json").read_bytes())
    html = html.replace("{{study}}", json.dumps(study, separators=(",", ":")).replace("<", r"\u003c"))
    # 独立的消融表只用全覆盖时刻，不重复内嵌所有轨迹采样。
    holdout = json.loads(DATA.with_name("holdout.json").read_bytes())
    cases = [
        dict(seed=p["seed"], pause=p["pause"],
             times={v: run["tFull"] for v, run in p["runs"].items()})
        for p in holdout["pairs"]
    ]
    html = html.replace("{{cases}}", json.dumps(cases, separators=(",", ":")).replace("<", r"\u003c"))
    return html.replace("{{data}}", data.replace("<", r"\u003c"))


if __name__ == "__main__":
    (HERE.parent / "index.html").write_text(build(), encoding="utf-8")
