"""按实验 07 的场景补齐 v2 系列，使用相同的逐步观测与分钟采样。"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json

from run_v20_data import create as make20
from run_v21_data import create as make21
from run_v22_comparison import ROOT, make as make22
from run_v23_data import make as make23, write
from run_v24_data import make as make24
from run_v25_comparison import make as make25

EXPS = ROOT / "experiments"
OUT = EXPS / "comparison_v2"
VERSIONS = [f"v2.{i}.0" for i in range(6)]
MODELS = ("exp14_learning", "exp15_return", "exp17_opening", "exp18_switch", "exp19_boundary")


def hashes():
    return {k: sha256((EXPS / k / "model.json").read_bytes()).hexdigest() for k in MODELS}


def inputs():
    data = json.loads((EXPS / "exp07_paired/runs.json").read_bytes())
    rows = [{k: v for k, v in p.items() if k != "runs"} for p in data["pairs"]]
    if len(rows) != 192 or len({(p["seed"], p["fleet"], p["smoke"], p["pause"]) for p in rows}) != 192:
        raise ValueError("缺少原始配对")
    return rows


def fly(p):
    runs = {}
    for version, create in zip(VERSIONS, (make20, make21, make22, make23, make24, make25), strict=True):
        if p["fleet"] != 9 and version in VERSIONS[3:]:
            # 非九机按公开策略的确定性回退路径显示。归档显式保留来源。
            runs[version] = {"fallback": VERSIONS[2]}
            continue
        if create in (make20, make21):
            sim = create(p, "learned")
        elif create is make22:
            sim = create(p, "b240")
        else:
            sim = create(p)
        sim.run()
        r, s = sim.recorder, sim.scheduler
        if (r.digest != p["digest"] or r.valid != p["valid"] or int(r.high.sum()) != p["high"]
            or s.verify_pause != p["pause"] or len(sim.uavs) != p["fleet"]
            or [list(e) for e in r.smoke_history] != p["smokeHistory"]):
            raise ValueError((p["seed"], p["fleet"], version, "配对不符"))
        reason = getattr(s, "reason", "")
        if str(reason).startswith("model_unavailable") or reason in ("model_fallback","unsupported","v22"):
            raise ValueError((version,reason))
        runs[version] = r.result
    return dict(**p, runs=runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    rows = inputs()
    data = dict(versions=VERSIONS, models=hashes(), pairs=[])
    checkpoint = OUT / "runs.partial.json"
    if args.resume and checkpoint.exists():
        old = json.loads(checkpoint.read_bytes())
        if old["models"] != data["models"] or old["versions"] != VERSIONS:
            raise ValueError("断点模型或版本变化")
        for p, expected in zip(old["pairs"], rows):
            if any(p[k]!=v for k,v in expected.items()):
                raise ValueError("断点场景变化")
            data["pairs"].append(p)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(fly, rows[len(data["pairs"]):]):
            data["pairs"].append(row)
            if len(data["pairs"]) % 8 == 0:
                write(checkpoint, data)
                print(len(data["pairs"]), "/", len(rows), flush=True)
    if data["models"] != hashes():
        raise ValueError("补跑中模型发生变化")
    checkpoint.replace(OUT/"runs.json")


if __name__ == "__main__":
    main()
