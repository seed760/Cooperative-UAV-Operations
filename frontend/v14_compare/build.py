"""生成可双击打开的 v1.3/v1.4 离线配对对照页。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "uav_swarm/experiments/exp08_paired/runs.json"


def build():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    template = (HERE / "template.html").read_text(encoding="utf-8")
    return template.replace("{{data}}", payload.replace("<", r"\u003c"))


if __name__ == "__main__":
    (ROOT / "frontend/v14_compare.html").write_text(build(), encoding="utf-8")
    print(ROOT / "frontend/v14_compare.html")
