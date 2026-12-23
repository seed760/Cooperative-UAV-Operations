"""将四组配对实验与干预复盘打包成独立 HTML。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1]/"uav_swarm/experiments/exp12_joint"


def build():
    d = json.loads((DATA/"runs.json").read_bytes())
    cases = [json.loads((DATA/file).read_bytes()) for file in ("u2003.json","cross2004.json")]
    pairs = d["pairs"]
    expected = {(n,m,s,p) for n in range(2000,2016) for m in (6,9,12)
                for s in (False,True) for p in (False,True)}
    actual = {(x["seed"],x["fleet"],x["smoke"],x["pause"]) for x in pairs}
    if actual!=expected or len(pairs)!=len(actual) or d["version"]!="v1.8.0":
        raise ValueError("需要完整的 192 个配对场景")
    for p in pairs:
        if set(p["runs"])!={"base","route","joint","full"}:
            raise ValueError("缺少对照组")
        for v in p["runs"].values():
            if (v["full"] is None)!=(v["covered"]<p["valid"]) or v["moves"]!=sum(
                    v[k] for k in ["shifts","swaps","recuts"]):
                raise ValueError("完成时间或改派统计不一致")
    for case in cases:
        row, = [p for p in pairs if p["seed"]==case["seed"] and p["smoke"]
                and p["pause"]==(case["seed"]==2003) and p["fleet"]==9]
        if row["digest"]!=case["digest"] or any(
                row["runs"]["full"][k]!=case["full"][k] for k in ("home","full")):
            raise ValueError("干预复盘与主实验不同")
        e = case["event"]
        if (any(sorted(a+b)!=case["cells"] for a,b in [e["old"],e["new"]])
                or len(set(e["old"][0]) ^ set(e["new"][0]))!=e["moved"]):
            raise ValueError("改派格集不一致")
        pivot = int((e["t"]-case["start"])/case["dt"])+1
        a,b = case["skip"],case["full"]
        if len(a["tracks"])!=len(b["tracks"]) or a["tracks"][:pivot]!=b["tracks"][:pivot]:
            raise ValueError("干预前的轨迹不一致")
        for r in (a,b):
            if (len(r["first"])!=len(case["cells"]) or min(r["first"])<=e["t"]
                    or max(r["first"])>case["start"]+(len(r["tracks"])-1)*case["dt"]):
                raise ValueError("轨迹未覆盖全部观察时刻")
    html = (HERE/"template.html").read_text(encoding="utf-8")
    for marker,source in [("base",HERE.parent/"fill/style.css"),("js",HERE/"app.js")]:
        html = html.replace("{{"+marker+"}}",source.read_text(encoding="utf-8"))
    blob = json.dumps(dict(pairs=pairs,cases=cases),allow_nan=False,separators=(",",":"))
    return html.replace("{{data}}",blob.replace("<",r"\u003c"))


if __name__=="__main__":
    (HERE.parent/"joint.html").write_text(build(),encoding="utf-8")
