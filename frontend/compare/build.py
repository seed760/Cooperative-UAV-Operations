"""把实验数据、样式和绘图逻辑打包成可单独复制的离线 HTML。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "uav_swarm/experiments/exp06_paired/runs.json"


def build():
    dataset = json.loads(DATA.read_text(encoding="utf-8"))
    if dataset["meta"]["versions"] != ["v1.1.0", "v1.2.0"]:
        raise ValueError("前端只接受两版动态调度")
    data = json.dumps(dataset, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    html = (HERE / "template.html").read_text(encoding="utf-8")
    for name in ("style.css", "metrics.js", "app.js"):
        html = html.replace("{{" + name + "}}", (HERE / name).read_text(encoding="utf-8"))
    return html.replace("{{data}}", data.replace("<", r"\u003c"))


if __name__ == "__main__":
    (HERE.parent / "index.html").write_text(build(), encoding="utf-8")
