"""把实验数据、样式和绘图逻辑打包成可单独复制的离线 HTML。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "uav_swarm/experiments/exp07_paired/runs.json"
V15_FOLDER = DATA.parent.parent / "exp09_paired"
V16_FOLDER = DATA.parent.parent / "exp10_paired"
LATEST = {8: DATA.parent.parent / "exp12_joint", 9: DATA.parent.parent / "exp13_finish"}


def add_version(dataset, study, folder, number):
    version = f"v1.{number}.0"
    extra = json.loads((folder / f"runs_v1{number}.json").read_bytes())
    replay = json.loads((folder / f"u2003_v1{number}.json").read_bytes())
    if extra["version"] != version or replay["version"] != version:
        raise ValueError("补跑版本错误")
    if len(dataset["pairs"]) != 192 or len(extra["pairs"]) != 192:
        raise ValueError("实验 07 需要 192 组完整配对")
    for pair, row in zip(dataset["pairs"], extra["pairs"]):
        if {k: v for k, v in pair.items() if k != "runs"} != {
                k: v for k, v in row.items() if k != "result"}:
            raise ValueError(f"{version} 配对条件不一致，种子 {pair['seed']}")
        pair["runs"][version] = row["result"]
    dataset["meta"]["versions"].append(version)
    fixed, = (p for p in dataset["pairs"] if p["seed"] == 2003 and p["fleet"] == 9
              and not p["pause"] and not p["smoke"])
    if fixed["digest"] != study["digest"] or any(
            replay[k] != study[k] for k in ("digest", "n", "grid", "dt", "valid")):
        raise ValueError("U 形回放的场景或网格不一致")
    study["runs"][version] = replay["run"]
    for version, run in study["runs"].items():
        result = fixed["runs"][version]
        if (run["t95"], run["full"]) != (result["t95"], result["tFull"]):
            raise ValueError(f"{version} 回放时间与配对实验不一致")


def add_v2(dataset):
    extra = json.loads((DATA.parent.parent / "comparison_v2/runs.json").read_bytes())
    versions = [f"v2.{n}.0" for n in range(6)]
    if extra["versions"] != versions or len(extra["pairs"]) != 192:
        raise ValueError("v2 系列补跑不完整")
    for pair, row in zip(dataset["pairs"], extra["pairs"], strict=True):
        runs = row.pop("runs")
        if set(runs) != set(versions) or row != {k: v for k, v in pair.items() if k != "runs"}:
            raise ValueError(f"v2 配对条件不一致，种子 {pair['seed']}")
        for v in versions:
            run = runs[v]
            if pair["fleet"] != 9 and v in versions[3:]:
                if run != {"fallback": "v2.2.0"}:
                    raise ValueError(f"{v} 非九机组缺少策略来源")
                run = {**runs["v2.2.0"], **run}
            elif "fallback" in run:
                raise ValueError(f"{v} 非预期回退")
            samples, full = run["samples"], run["tFull"]
            if (len(samples) != (run["end"] + 59) // 60 + 1
                    or any(len(s) != len(dataset["meta"]["columns"]) for s in samples)
                    or (samples[-1][0] == pair["valid"]) != (full is not None)
                    or (full is not None and not 0 <= run["t95"] <= full <= run["end"])):
                raise ValueError(f"{v} 采样或完成时间错误，种子 {pair['seed']}")
            pair["runs"][v] = run
    dataset["meta"]["versions"].extend(versions)


def build():
    dataset = json.loads(DATA.read_text(encoding="utf-8"))
    if dataset["meta"]["versions"] != ["v1.1.0", "v1.2.0", "v1.3.0"]:
        raise ValueError("缺少实验 07 的动态调度版本")
    study = json.loads(DATA.with_name("u2003.json").read_bytes())
    add_version(dataset, study, DATA.parent, 4)
    add_version(dataset, study, V15_FOLDER, 5)
    add_version(dataset, study, V16_FOLDER, 6)
    fixed = json.loads((V16_FOLDER / "runs_fixed.json").read_bytes())
    if fixed["version"] != "480m" or len(fixed["pairs"]) != len(dataset["pairs"]):
        raise ValueError("固定 480 米对照缺失")
    for p, row in zip(dataset["pairs"], fixed["pairs"]):
        if {k:v for k,v in p.items() if k != "runs"} != {k:v for k,v in row.items() if k != "result"}:
            raise ValueError("固定分区与主样本不一致")
        p["runs"]["480m"] = row["result"]
    dataset["meta"]["versions"].append("480m")
    for number, folder in LATEST.items():
        add_version(dataset, study, folder, number)
    pause = json.loads((V15_FOLDER / "u2003_pause.json").read_bytes())
    pair, = (p for p in dataset["pairs"] if p["seed"] == 2003 and p["fleet"] == 9
             and p["smoke"] and p["pause"])
    if pause["digest"] != pair["digest"] or any(
            pause[k] != study[k] for k in ("n", "grid", "dt", "valid")):
        raise ValueError("加烟停机航迹的场景或网格不一致")
    late = json.loads((V16_FOLDER / "u2003_pause.json").read_bytes())
    if late["version"] != "v1.6.0" or any(late[k] != pause[k] for k in ("digest","n","grid","dt","valid")):
        raise ValueError("v1.6 加烟停机回放与前版场景不一致")
    pause["runs"]["v1.6.0"] = late["run"]
    cross = {"runs": {}}
    cross_pair, = (p for p in dataset["pairs"] if p["seed"] == 2004 and p["fleet"] == 9
                   and p["smoke"] and not p["pause"])
    for number, folder in LATEST.items():
        version = f"v1.{number}.0"
        for prefix, scene, source in (("u2003_pause", pause, pair), ("cross2004", cross, cross_pair)):
            case = json.loads((folder / f"{prefix}_v1{number}.json").read_bytes())
            if case["version"] != version or case["digest"] != source["digest"]:
                raise ValueError(f"{version} {prefix} 场景不匹配")
            for k in ("digest", "n", "grid", "dt", "valid"):
                if case[k] != scene.setdefault(k, case[k]):
                    raise ValueError(f"{version} {prefix} 网格不一致")
            run, reference = case["run"], source["runs"][version]
            if (run["full"], run["t95"]) != (reference["tFull"], reference["t95"]):
                raise ValueError(f"{version} {prefix} 回放时间不一致")
            scene["runs"][version] = run
    study["cross"] = cross
    for version, run in pause["runs"].items():
        result = pair["runs"][version]
        if (run["full"], run["t95"]) != (result["tFull"], result["t95"]):
            raise ValueError(f"{version} 加烟停机回放与主实验不一致")
    study["pauseRuns"] = pause["runs"]
    ablation = json.loads((V15_FOLDER / "ablation.json").read_bytes())
    experiments = json.loads((V16_FOLDER / "ablation.json").read_bytes())
    if experiments["version"] != "v1.6.0" or len(experiments["pairs"]) != 32:
        raise ValueError("实验 10 的独立样本不完整")
    for p, row in zip(ablation["pairs"], experiments["pairs"]):
        if ({k:v for k,v in p.items() if k != "runs"} !=
                {k:v for k,v in row.items() if k not in ("runs","home")}
                or p["runs"]["v1.5.0"] != row["runs"]["off"]):
            raise ValueError("实验 10 的消融与原有场景不匹配")
    add_v2(dataset)
    data = json.dumps(dataset, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    html = (HERE / "template.html").read_text(encoding="utf-8")
    for name in ("style.css", "metrics.js", "app.js", "study.js"):
        html = html.replace("{{" + name + "}}", (HERE / name).read_text(encoding="utf-8"))
    html = html.replace("{{study}}", json.dumps(study, separators=(",", ":")).replace("<", r"\u003c"))
    html = html.replace("{{ablation}}", json.dumps(
        [p["runs"] for p in ablation["pairs"]], separators=(",", ":")).replace("<", r"\u003c"))
    html = html.replace("{{v6cases}}", json.dumps(
        [dict(pause=p["pause"], **p["runs"]) for p in experiments["pairs"]],
        separators=(",", ":"), allow_nan=False))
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
