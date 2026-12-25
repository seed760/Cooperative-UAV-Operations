"""生成可单独复制的课设演示。运行 python -B frontend/course/build.py。"""
import argparse
import json
import re
import sys
from collections import deque
from pathlib import Path
from statistics import mean
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
FRONT = HERE.parent
EXPS = FRONT.parent / "uav_swarm" / "experiments"


def read(name):
    return json.loads((EXPS / (name + ".json")).read_bytes())


def embedded(file, key):
    page = (FRONT / file).read_text(encoding="utf8")
    return json.loads(re.search(rf'<script [^>]*id="{key}"[^>]*>(.*?)</script>', page, re.S)[1])


def relay_example():
    """使用同一决策的两条真实分支，核对输入与整局标签。"""
    original = read("exp14_learning/train")
    extended = read("exp15_return/train")
    assert sum(len(p["rows"]) for p in original) == 840
    scenario, = (p for p in original if p["seed"] == 51000 and not p["smoke"] and not p["pause"])
    # 同一场景的备选按决策秒数和动作对齐。
    source = extended[original.index(scenario)]
    assert source["digest"] == scenario["digest"]
    extra = {r["action"]: r["home"] for r in source["rows"] if r["t"] == 944}
    base = scenario["base"]["full"]
    assert base == 1146
    examples = {}
    for row in scenario["rows"]:
        if row["t"] != 944:
            continue
        action, inputs = row["action"], row["x"]
        home = extra[action]
        assert len(inputs) == 43 and len(home) == 20 and not inputs.keys() & home.keys()
        examples[action] = dict(x=inputs, home=home, end=row["result"]["full"])
    assert {k: v["end"] for k, v in examples.items()} == {"hold": 1162, "alternate": 1144}
    test = read("exp14_learning/test")
    flight, = (p for p in test["pairs"] if p["seed"] == 53000 and p["pause"] and not p["smoke"])
    assert [d["t"] for d in flight["decisions"] if d["choice"] != "base"] == [1312]
    assert [(flight["runs"][v]["full"], flight["runs"][v]["home"])
            for v in ("v19", "v20")] == [(1548, 1778), (1526, 1790)]
    assert (test["summary"]["overrides"], test["summary"]["ties"]) == (10, 62)
    records = [p["runs"] for p in read("exp15_return/test")["pairs"]]
    saved = [r["v19"]["full"] - r["v21"]["full"] for r in records]
    assert len(saved) == 128 and sum(t > 0 for t in saved) == 26 and saved.count(0) == 71
    assert sum(r["v21"]["rounds"] for r in records) == 400
    assert sum(len(r["v21"]["changes"]) for r in records) == 97
    return dict(base=base, examples=examples)


def learning_examples(demo):
    """课件中用于演算的训练、验证与新图测试记录。"""
    sys.path.insert(0, str(EXPS.parent / "src"))
    from uavswarm.work_model import load_model

    training = read("exp17_opening/train")
    assert len(training) == 64 and sum(len(p["rows"]) for p in training) == 405
    sample, = (p for p in training if p["seed"] == 61000)
    plans = sample["rows"]
    assert len(plans) == 7 and all(len(p["x"]) == 81 for p in plans)
    assert [r["option"]["name"] for r in plans[:3]] == ["rcb", "balanced", "lloyd"]
    assert round(plans[0]["x"]["slow_help"], 1) == -140.8
    assert [p["y"]["full"] for p in plans[:2]] == [1140, 1022]

    web = embedded("learned.html", "data")
    assert web["valid"] == demo["valid"] and web["n"] == demo["n"]
    for k in ("history", "study", "boundary"):
        assert len(web[k]) == 64 and len({p["seed"] for p in web[k]}) == 16
    # 按同图、同核实方式配成静态与加烟两局，核对模型在起飞时的决策。
    flights = {}
    pairs = {(p["seed"], p["pause"]): {} for p in web["history"]}
    for p in web["history"]:
        pairs[p["seed"], p["pause"]][p["smoke"]] = p
    assert len(pairs) == 32
    outcomes = []
    for (seed, pause), pair in pairs.items():
        static, smoke = pair[False], pair[True]
        assert static["chosen"] == smoke["chosen"]
        for a, b in zip(static["options"], smoke["options"], strict=True):
            assert a["option"] == b["option"] and a["pred"] == b["pred"]
        if not static["chosen"]:
            continue
        rows = [[[r["t95"], r["tail"], r["full"], r["mean"]]
                 for r in (p["runs"]["v22"], p["runs"]["v23"])] for p in (static, smoke)]
        assert all(a + b == total for row in rows for a, b, total, _ in row)
        outcomes.append([r[0][2] - r[1][2] for r in rows])
        if pause or seed not in (63005, 63007):
            continue
        old, new = (static["options"][i] for i in (0, static["chosen"]))
        assert all(o["option"]["name"] == "balanced" for o in (old, new))
        assert [(o["option"]["hot"], o["option"]["proposal"]) for o in (old, new)] == [(2, 240), (1, 300)]
        flights[seed] = dict(rows=rows, prediction=old["pred"]["full"] - new["pred"]["full"],
                             wait=new["pred"]["mean"], choice=static["chosen"])
    assert len(outcomes) == 17
    assert sum(a > 0 > b for a, b in outcomes) == 2 and sum(a < 0 < b for a, b in outcomes) == 7
    for seed, expected in [(63007, [[1150, 1134], [1218, 1252]]), (63005, [[1500, 1504], [1638, 1442]])]:
        assert [[r[2] for r in row] for row in flights[seed]["rows"]] == expected
    study = read("exp17_opening/summary")["all"]
    a, b = (study["values"][v] for v in ("v22", "v23"))
    assert (study["changed"], a["breaches"], b["breaches"]) == (34, 10, 20)
    assert (round(a["full"] - b["full"], 2), round(b["mean"] - a["mean"], 2)) == (3.84, 8.73)

    test = read("exp18_switch/summary")["all"]
    assert test["gates"] == dict(small_gain=202, budget=134, wait=16)
    assert (test["candidates"], test["opportunities"], test["changed"]) == (416, 24, 0)
    assert [r["changes"] for r in test["ablation"]] == [62, 12, 6, 0]
    assert read("exp18_switch/training")["columns"] == 172
    missed, = (p for p in web["study"] if p["seed"] == 66000 and p["pause"] and not p["smoke"])
    assert missed["switch"]["chosen"] == 0
    assert [(o["actual"]["full"], round(o["actual"]["mean"], 1))
            for o in missed["options"][:2]] == [(1246, 231.8), (1200, 211.3)]
    score = missed["switch"]["scores"][1]
    assert score["gate"] == "small_gain" and round(score["gain"] - score["gain_sd"], 1) == -6.8

    model = load_model()
    valid = read("exp19_boundary/valid")
    assert len(valid) == 32 and sum(len(p["rows"]) for p in valid) == 1040
    example, = (p for p in valid if p["seed"] == 62000)
    estimates = []
    for uid in (0, 4):
        r = next(row for row in example["rows"] if row["t"] == 0 and row["uid"] == uid)
        assert len(r["x"]) == 24
        estimates.append(dict(uid=uid, x=r["x"], actual=r["y"], adjusted=model.predict(r["x"])))
    assert [round(row["adjusted"], 1) for row in estimates] == [883.3, 987.6]
    assert [round(e, 2) for e in read("exp19_boundary/training")["valid"]["mae"]] == [64.73, 52.87]
    v25 = read("exp19_boundary/summary")["versions"]["v25"]
    assert v25["opened"] == 42 and round(v25["delta"]["full"], 2) == 5.56
    scene, = (p for p in web["cases"] if p["seed"] == 2003 and p["smoke"] and p["pause"])
    before, after = (scene["runs"][v] for v in ("v22", "v25"))
    edit, = after["edits"]
    owner = before["owner"]
    moved = [i for i, (v, w) in enumerate(zip(owner, after["owner"], strict=True)) if v != w]
    assert len(owner) == len(demo["valid"]) and len(moved) == edit["moved"] == 83
    assert edit["ids"] == [8, 0] and all(owner[i] == 8 and after["owner"][i] == 0 for i in moved)
    assert edit["team_before"] == edit["team_after"] and round(edit["team_after"], 1) == 1406.5
    assert (before["full"], after["full"]) == (1506, 1570)
    return dict(plans=plans, flights=flights, stages=test["ablation"], estimates=estimates,
                patch=dict(owner=owner, moved=moved, edit=edit))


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
    gap = times[1][2] - times[0][2]
    assert round(gap, 1) == 637.7 and round(gap - times[1][1] + times[0][1], 1) == 622.3
    u = read("exp07_paired/u2003")
    # 十字图只在前端回放中展示，课件仅核对讲稿用到的统计。
    for folder, version, left, done in [("exp12_joint", 18, 298, 1502),
                                        ("exp13_finish", 19, 33, 1374)]:
        run = read(f"{folder}/cross2004_v{version}")["run"]
        assert sum(t > 1360 for t in run["first"]) == left and run["full"] == done
        if version == 19:
            assert [(r["t_s"], r["from_uav_id"], r["to_uav_id"], len(r["cells"]))
                    for r in run["relays"][:2]] == [(1216, 4, 3, 145), (1238, 6, 0, 98)]
    finish = read("exp13_finish/runs")["pairs"]
    cross, = (p for p in finish if p["seed"] == 2004 and p["fleet"] == 9
              and p["smoke"] and not p["pause"])
    assert cross["runs"]["full"]["doubles"] == 0
    saved = [p["runs"]["base"]["full"] - p["runs"]["full"]["full"]
             for p in finish if p["sample"] == "new"]
    assert len(saved) == 64 and round(mean(saved), 2) == 39.22
    assert (sum(t > 0 for t in saved), saved.count(0), sum(t < 0 for t in saved)) == (50, 9, 5)
    turn = read("exp12_joint/u2003")
    assert turn["event"]["ids"] == [0, 3] and sum(t > 198 for t in turn["full"]["first"]) == 130
    assert turn["event"]["t"] == 58 and min(turn["full"]["first"]) > 58
    assert (max(turn["full"]["first"]), turn["full"]["full"]) == (252, 1534)
    event = read("exp12_joint/cross2004")
    assert cross["digest"] == event["digest"] and event["event"]["ids"] == [0, 4]
    assert event["event"]["kind"] == "recut" and event["event"]["moved"] == 285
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
    demo["high"] = world["high"]
    assert len(demo["high"]) == 734
    assert sum(t > 1784 + 486 for t in demo["v1.2.0"]["first"]) == 374
    assert [round(mean(p["runs"][v]["samples"][10][1]*100 / p["high"] for p in group), 2)
            for v in versions[:3]] == [55.23, 84.98, 95.13]
    assert len([p for p in group if all(p["runs"][v]["tFull"] for v in versions[:3])]) == len(common)
    assert [round(row[2]) for row in times[:3]] == [2876, 3514, 1884]
    assert [round(row[2] - row[1]) for row in times[:3]] == [902, 1524, 429]
    checks = embedded("index.html", "holdout")
    assert len(checks) == 32
    changes = []
    for option in ("fixed_direction", "without_forecast", "without_exit", "without_repeat", "sweep_holes"):
        diffs = [p["times"][option] - p["times"]["v1.3.0"] for p in checks]
        changes.append([round(mean(diffs), 2), sum(d > 0 for d in diffs)])
    assert changes == [[239.25, 32], [44.81, 19], [-5.19, 15], [1.19, 14], [-7.81, 13]]
    log = read("demo_dynamic_v1/replays/demo2_verify_pause")
    assert [(e["t_s"], e["type"], e["uav_id"], e.get("task_id")) for e in log["events"][12:18]] == [
        (24, "release", 1, "T0002"), (24, "assignment", 5, "T0002"), (24, "pause", 1, None),
        (42, "verification", 1, None), (42, "resume", 1, None), (44, "assignment", 1, "T0013")]
    assert log["metrics"]["confirmed"] == 12 and log["metrics"]["raw_final"] == 0.96875
    assert len(log["world"]["valid_cells"]) == 16896
    assert sum(len(s["coverage_added_cells"]) for s in log["snapshots"]) == 16368
    scene = read("exp10_paired/u2003_pause")
    assert scene["valid"] == u["valid"] and scene["n"] == u["n"] and scene["grid"] == 20
    demo["opening"] = scene["run"]["opening"]
    old = {j["uid"]: j["cells"] for j in demo["opening"]["v1.5.0"]}
    assert len(old) == 9 and len(old[5]) == 256 and len(old[4]) == 70
    n = scene["n"]
    assert (len({k % n for k in old[4]}), len({k // n for k in old[4]})) == (14, 5)
    for cells in old.values():
        r, c = divmod(cells[0], n)
        assert set(cells) == {k for k in scene["valid"]
                              if k // n // 16 == r // 16 and k % n // 16 == c // 16}
    job = next(j for j in demo["opening"]["v1.6.0"] if j["uid"] == 5)
    assert (len(job["cells"]), round(job["sweep"]), round(job["pause"])) == (576, 192, 45)
    new = [p["runs"] for p in read("exp16_global/runs")["pairs"] if p["sample"] == "new"]
    assert len(new) == 64
    points = [[k, mean(p[k]["mean"] for p in new), mean(p[k]["full"] for p in new)]
              for k in ("free", "b300", "b240", "b180", "b120", "v19")]
    boundary = read("exp19_boundary/summary")["versions"]
    rows = [[k, r["averages"]["full"], r["averages"]["mean"], r["breaches"]]
            for k, r in boundary.items()]
    assert boundary["v25"]["opened"] == 42
    # 展望页区分场景、开局交接与途中交接，取样时刻单独核对。
    train = read("exp19_boundary/train")
    snapshots = [r["t"] for p in train for r in p["rows"]]
    assert len(snapshots) == 2097 and set(snapshots) == {0, 300, 600}
    runs = [p["runs"] for p in read("exp19_boundary/runs")["pairs"]]
    assert len(runs) == 64 and all(r["a"]["owner"] == r["v25"]["owner"] for r in runs)
    assert all(r["b"]["owner"] == r["v22"]["owner"] for r in runs)
    assert sum(r["a"]["shifts"] != r["v25"]["shifts"] for r in runs) == 59
    edits = [e for r in runs for e in r["v25"]["edits"]]
    shifts = [e for r in runs for e in r["v25"]["shifts"]]
    assert len(edits) == 64 and sum(e["team_before"] == e["team_after"] for e in edits) == 28
    assert len(shifts) == 326 and sum(e["t"] > max(snapshots) for e in shifts) == 97
    samples = [c for c in read("exp11_fill/cases")["cases"] if c["source"] == "snapshot"]
    assert len(samples) == 222
    fill = next(c for c in samples if c["seed"] == 2014 and c["uid"] == 8 and c["task"] == 32)
    local, toward = fill["local"], fill["runs"]["base"]
    assert round(local["total"] - toward["total"]) == 445
    baseline = mean(c["runs"]["base"]["total"] for c in samples)
    best = mean(min(r["total"] for r in c["runs"].values()) for c in samples)
    assert round((1 - best / baseline) * 100, 2) == 4.81
    return dict(a2=partition(), changes=changes, times=times, gains=gains, u=demo,
                points=points, rows=rows, fill=fill, relayExample=relay_example(),
                ml=learning_examples(demo))


def partition():
    """复现旧版的开局。动画帧按网格扩张层数排列，不代表飞行用时。"""
    sys.path.insert(0, str(EXPS.parent / "src"))
    from uavswarm.config import load_config
    from uavswarm.sim import Simulation

    root = EXPS / "exp03_region" / "config"
    cfg = load_config(str(root / "platform.yaml"), str(root / "exp03_region.yaml"))
    sim = Simulation(cfg, 1000, "region")
    b = sim.blocks
    seeds = [int(i) for i in b._prior_seeds(len(sim.uavs))]
    owner, depth = [-1] * len(b), [-1] * len(b)
    todo = deque(seeds)
    for uid, block in enumerate(seeds):
        owner[block], depth[block] = uid, 0
    while todo:
        block = todo.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            y, x = int(b.row[block]) + dy, int(b.col[block]) + dx
            if 0 <= x < b.bw and 0 <= y < b.bw:
                j = int(b.id_grid[y, x])
                if j >= 0 and owner[j] < 0:
                    owner[j], depth[j] = owner[block], depth[block] + 1
                    todo.append(j)
    assert owner == b.owner.tolist() and len(seeds) == 12 and min(depth) == 0
    return dict(n=b.bw, valid=(b.row * b.bw + b.col).tolist(), owner=owner, depth=depth,
                seeds=seeds, grid=b.step)


def archive():
    """用实验三原页面、图表与完整记录生成可双击播放的副本。"""
    folder = FRONT / "exp03"
    data = read("exp03_region/data/runs")
    for policy, scores in [("region", (9.06, 11.28)), ("nearest", (8.94, 11.50))]:
        rows = [r for r in data["rows"] if r["policy"] == policy]
        assert len(rows) == 32
        assert tuple(round(mean(r[k] for r in rows), 2) for k in ("auc_c", "confirmed")) == scores
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    html = (folder / "index.html").read_text(encoding="utf8")
    metrics = (folder / "metrics.js").read_text(encoding="utf8").replace("export ", "")
    app = (folder / "app.js").read_text(encoding="utf8").split("\n", 1)[1]
    css = (folder / "styles.css").read_text(encoding="utf8")
    html = html.replace('<link rel="stylesheet" href="styles.css">', f"<style>{css}</style>")
    html = html.replace('  <script type="module" src="app.js"></script>\n', "")
    html = html.replace('href="../../uav_swarm/experiments/exp03_region/data/runs.json"', 'href="#"')
    html = html.replace(" 若直接打开了文件，请从仓库根目录启动静态服务。", "")
    html = html.replace("</body>", '<script type="application/json" id="archive">' +
                        payload.replace("<", r"\u003c") + "</script><script>\n" +
                        metrics + "\n" + app + "</script></body>")
    (FRONT / "exp03.html").write_text(html, encoding="utf8")


def pack():
    output = FRONT.parent / "cache" / "课程设计-离线演示.zip"
    output.parent.mkdir(exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as z:
        for name in ("course", "index", "exp03", "offline_replay", "v14_compare", "partition",
                     "fill_lab", "finish", "joint", "global", "learned"):
            z.write(FRONT / f"{name}.html", f"{name}.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", action="store_true", help="同时打包所有离线演示页")
    args = parser.parse_args()
    archive()
    data = json.dumps(collect(), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    html = (HERE / "deck.html").read_text(encoding="utf8")
    for key in ("style.css", "show.js", "lesson.js", "learning.js"):
        html = html.replace("{{" + key + "}}", (HERE / key).read_text(encoding="utf8"))
    html = html.replace("{{data}}", data.replace("<", r"\u003c"))
    assert "{{" not in html
    (FRONT / "course.html").write_text(html, encoding="utf8")
    if args.pack:
        pack()
