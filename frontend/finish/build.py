"""将两局回放和四组实验嵌入一个可离线打开的页面。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1]/"uav_swarm/experiments/exp13_finish"


def build():
    data = json.loads((DATA/"runs.json").read_bytes())
    expected = {(seed,f,s,p) for seeds,fleets in [(range(2000,2016),(6,9,12)),
                (range(42000,42016),(9,))] for seed in seeds for f in fleets
                for s in (False,True) for p in (False,True)}
    for row in data["pairs"]:
        key = tuple(row[k] for k in ("seed","fleet","smoke","pause"))
        expected.remove(key)
        if (set(row["runs"])!={"base","batch","lab","full"} or
                row["sample"]!=("old" if row["seed"]<42000 else "new")):
            raise ValueError("策略或样本标识错误")
        for v in row["runs"].values():
            if ((v["full"] is None)!=(v["covered"]<row["valid"])
                    or (v["full"] is not None and v["full"]-v["t95"]!=v["tail"])
                    or v["doubles"]!=len(v["decisions"]) or v["changed"]!=sum(v["methods"].values())):
                raise ValueError("实验统计错误")
    if expected or data["version"]!="v1.9.0":
        raise ValueError("需要完整的两批配对数据")
    data["cases"]=[]
    for seed in [2004,2005]:
        case = json.loads((DATA/f"case{seed}.json").read_bytes())
        row, = (p for p in data["pairs"] if p["seed"]==seed and p["fleet"]==9
                and p["smoke"] and p["pause"]==case["pause"])
        for k,v in case["runs"].items():
            if (case["digest"]!=row["digest"] or len(v["times"])!=row["valid"]
                    or max(v["times"])!=v["full"] or min(v["times"])<=0
                    or (k!="single" and any(v[m]!=row["runs"][k][m] for m in ["t95","full","home"]))):
                raise ValueError("独立回放与配对实验不一致")
        data["cases"].append(case)
    html = (HERE/"template.html").read_text(encoding="utf-8")
    for name,path in [("css", HERE.parent/"fill/style.css"),("js",HERE/"app.js")]:
        html=html.replace("{{"+name+"}}",path.read_text(encoding="utf-8"))
    return html.replace("{{data}}",json.dumps(data,allow_nan=False,separators=(",",":")).replace("<",r"\u003c"))


if __name__=="__main__":
    (HERE.parent/"finish.html").write_text(build(),encoding="utf-8")
