"""生成可复制到任意目录的独立文件。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "uav_swarm/experiments/exp11_fill/cases.json"


def build():
    data = json.loads(DATA.read_bytes())
    if data["version"] != "v1.7.0" or data["maps"] != 16:
        raise ValueError("需要完整的实验 11 数据")
    seen = set()
    for c in data["cases"]:
        if c["source"] == "snapshot":
            seen.add((c["seed"],c["pause"]))
        if set(c["runs"]) != {"base","rotate","contour","split","insert"}:
            raise ValueError(c["name"])
        for f in [c["local"], *c["runs"].values()]:
            if (len(f["first"]) != len(c["cells"]) or min(f["first"]) < 1
                    or max(f["first"]) != len(f["track"])-1
                    or f["sec"] != (len(f["track"])-1)*c["dt"]
                    or abs(f["m"]+f["link"]-f["total"]) > 1e-5):
                raise ValueError(c["name"])
        if abs(min(f["total"] for f in c["runs"].values())-c["choices"][0]["total"]) > 1e-6:
            raise ValueError(c["name"])
        # 实验文件保留多出口航点，离线视图只需实际轨迹。
        for choice in c["choices"]:
            choice.pop("via")
    if seen != {(seed, pause) for seed in range(2000,2016) for pause in (False,True)}:
        raise ValueError("缺少源局")
    doc = (HERE / "template.html").read_text(encoding="utf-8")
    for filename in ["style.css","app.js"]:
        doc = doc.replace("{{"+filename+"}}", (HERE / filename).read_text(encoding="utf-8"))
    return doc.replace("{{cases}}",json.dumps(data["cases"],ensure_ascii=False,
                       allow_nan=False,separators=(",",":")).replace("<",r"\u003c"))


if __name__ == "__main__":
    (HERE.parent / "fill_lab.html").write_text(build(),encoding="utf-8")
