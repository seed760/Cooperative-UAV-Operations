"""生成可单独复制的课设演示。运行 python -B frontend/course/build.py。"""
import json
import re
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
FRONT = HERE.parent
EXPS = FRONT.parent / "uav_swarm" / "experiments"


def read(name):
    return json.loads((EXPS / (name + ".json")).read_bytes())


def embedded(file, key):
    page = (FRONT / file).read_text(encoding="utf8")
    return json.loads(re.search(rf'<script [^>]*id="{key}"[^>]*>(.*?)</script>', page, re.S)[1])


def collect():
    main = embedded("index.html", "dataset")
    group = [p for p in main["pairs"] if p["fleet"] == 9 and p["smoke"] and p["pause"]]
    versions = [v for v in main["meta"]["versions"] if v != "480m"]
    assert len(versions) == 14 and len(group) == 16
    assert all(not r.get("fallback") for p in group for r in p["runs"].values())
    times = []
    common = [p for p in group if all(p["runs"][v]["tFull"] for v in versions)]
    assert len(common) == 13
    for v in versions:
        runs = [p["runs"][v] for p in common]
        times.append([v[:-2], mean(r["t95"] for r in runs), mean(r["tFull"] for r in runs),
                      sum(p["runs"][v]["tFull"] is not None for p in group)])
    gains = [p["runs"]["v1.9.0"]["tFull"] - p["runs"]["v2.5.0"]["tFull"] for p in group]
    assert [p["seed"] for p in group] == list(range(2000, 2016))
    assert mean(gains) == 21.5 and sum(x > 0 for x in gains) == 11
    assert [p["seed"] for p in group if not p["runs"]["v1.2.0"]["tFull"]] == [2002, 2007, 2014]
    counts = [p["runs"]["v1.2.0"]["tailMatches"] for p in common]
    assert sum(r["oneToOne"] for r in counts) == 1027 and sum(r["total"] for r in counts) == 1284
    u = read("exp07_paired/u2003")
    cross = {}
    for version, folder in [(18, "exp12_joint"), (19, "exp13_finish")]:
        scene = read(folder + f"/cross2004_v{version}")
        if cross:
            assert cross["valid"] == scene["valid"] and cross["n"] == scene["n"]
        cross.update({key: scene[key] for key in ["n", "grid", "valid"]})
        run = scene["run"]
        cross[str(version)] = dict(first=run["first"], tracks=[t[640:681] for t in run["tracks"]])
    assert [sum(t > 1360 for t in cross[str(k)]["first"]) for k in (18, 19)] == [298, 33]
    event = read("exp12_joint/cross2004")
    assert [max(event[k]["first"]) for k in ("skip", "full")] == [1048, 988]
    assert [event[k]["full"] for k in ("skip", "full")] == [1360, 1502]
    world = embedded("global.html", "data")
    assert world["valid"] == u["valid"] and world["dt"] == 2
    owners = world["cases"][0]["runs"]
    assert [owners[k]["assigned"] for k in ("v19", "b240")] == [3342, 14670]
    demo = {k: u[k] for k in ["n", "valid", "grid"]}
    for v in ("v1.2.0", "v1.3.0"):
        run = u["runs"][v]
        start = run["t95"]
        demo[v] = dict(first=run["first"], tracks=[t[start // 2:] for t in run["tracks"]],
                       t95=start, tail=run["full"] - start)
    assert [sum(t > d["t95"] for t in d["first"])
            for d in (demo["v1.2.0"], demo["v1.3.0"])] == [730, 726]
    assert [demo[k]["tail"] for k in ("v1.2.0", "v1.3.0")] == [1860, 486]
    for k in ("v19", "b240"):
        demo[k] = dict(owner=owners[k]["owner"])
    demo["hero"] = [list(zip(t[::3], t[1::3]))[:next((i for i, st in enumerate(t[2::3]) if st >= 3), None)]
                    for t in owners["b240"]["tracks"]]
    demo["opening"] = read("exp10_paired/u2003_pause")["run"]["opening"]["v1.6.0"]
    new = [p["runs"] for p in read("exp16_global/runs")["pairs"] if p["sample"] == "new"]
    assert len(new) == 64
    points = [[k, mean(p[k]["mean"] for p in new), mean(p[k]["full"] for p in new)]
              for k in ("free", "b300", "b240", "b180", "b120", "v19")]
    boundary = read("exp19_boundary/summary")["versions"]
    rows = [[k, r["averages"]["full"], r["averages"]["mean"], r["breaches"]]
            for k, r in boundary.items()]
    assert boundary["v25"]["opened"] == 42
    samples = [c for c in read("exp11_fill/cases")["cases"] if c["source"] == "snapshot"]
    assert len(samples) == 222
    fill = next(c for c in samples if c["seed"] == 2014 and c["uid"] == 8 and c["task"] == 32)
    return dict(times=times, gains=gains, u=demo, cross=cross, points=points, rows=rows, fill=fill)


if __name__ == "__main__":
    data = json.dumps(collect(), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    html = (HERE / "deck.html").read_text(encoding="utf8")
    for key in ("style.css", "show.js"):
        html = html.replace("{{" + key + "}}", (HERE / key).read_text(encoding="utf8"))
    html = html.replace("{{data}}", data.replace("<", r"\u003c"))
    assert "{{" not in html
    (FRONT / "course.html").write_text(html, encoding="utf8")
