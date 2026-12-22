# -*- coding: utf-8 -*-
"""导出 demo_dynamic_v1 的 3 局真实仿真回放（仅 demo，不并入正式汇总）。

在 uav_swarm 目录运行：
    python export_demo_replays.py

输出目录：uav_swarm/experiments/demo_dynamic_v1/
  - replays/demo1_no_pause.json
  - replays/demo2_verify_pause.json
  - replays/demo3_failure_relay_smoke.json
  - manifest.json
  - README.md
"""

import copy
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
CACHE = PROJECT_ROOT / "cache"
for _sub in ("tmp", "matplotlib", "pycache"):
    (CACHE / _sub).mkdir(parents=True, exist_ok=True)
os.environ.setdefault("TEMP", str(CACHE / "tmp"))
os.environ.setdefault("TMP", str(CACHE / "tmp"))
os.environ.setdefault("MPLCONFIGDIR", str(CACHE / "matplotlib"))
os.environ.setdefault("PYTHONPYCACHEPREFIX", str(CACHE / "pycache"))
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "src"))

from uavswarm.config import load_config  # noqa: E402
from uavswarm.replay import export_replay, validate_replay  # noqa: E402

OUT_DIR = ROOT / "experiments" / "demo_dynamic_v1"
REPLAY_DIR = OUT_DIR / "replays"
BASE_CFG = ROOT / "configs" / "platform.yaml"
DYN_CFG = ROOT / "configs" / "exp04_dynamic.yaml"
SNAPSHOT_EVERY_S = 40.0

DEMOS = [
    {
        "file": "demo1_no_pause.json",
        "seed": 1000,
        "label": "Demo1 无核实停机（pause off, 无故障, 静态烟雾）",
        "overrides": {
            "sim": {"crash_time_s": 99999.0},
            "dynamic": {"verify_pause": False},
        },
        "note": "关闭核实停机的场景消融：用于展示无暂停时的基础动态调度，"
                "不与正式实验三/四汇总混用。",
    },
    {
        "file": "demo2_verify_pause.json",
        "seed": 1000,
        "label": "Demo2 有核实停机（核实暂停释放任务并重分配，无故障）",
        "overrides": {
            "sim": {"crash_time_s": 99999.0},
            "dynamic": {"verify_pause": True},
        },
        "note": "同一张地图上启用核实暂停：pause/release/resume/assignment "
                "记录真实暂停与接力重分配。",
    },
    {
        "file": "demo3_failure_relay_smoke.json",
        "seed": 1001,
        "label": "Demo3 故障接力 + 少派机（10/12 初始）+ 定时烟雾变化",
        "overrides": {
            "sim": {"crash_time_s": 480.0},
            "dynamic": {
                "verify_pause": True,
                "dispatch": {"initial_active_uavs": 10},
                "smoke_changes": [
                    {"t_s": 240, "fx": 0.5, "fy": 0.5,
                     "radius_m": 700, "factor": 1.8},
                ],
            },
        },
        "note": "10 架初始在空 + 2 架基地备份；480 s 故障触发 handoff 接力，"
                "240 s 烟雾变化触发 replan；备份机按需启用。",
    },
    {
        "file": "demo4_small_map_full_coverage.json",
        "seed": 1000,
        "label": "补充 Demo4 小图（约 1.2 km²）原始全图 100% 完成后才完成",
        "overrides": {
            "sim": {"crash_time_s": 99999.0},
            "scenario": {"area_m2": 1200000.0},
            "dynamic": {"verify_pause": True},
        },
        "note": "补充真实仿真演示：小图（约 1.2 km²，核实暂停开启、无故障）"
                "达到原始覆盖 100% 后才发 coverage_complete；仅演示新完成目标，"
                "不与正式 5–8 km² 地图均值比较。",
    },
]


def _merge(base, over):
    out = copy.deepcopy(base)
    for key, value in (over or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def main():
    REPLAY_DIR.mkdir(parents=True, exist_ok=True)
    base = load_config(str(BASE_CFG), str(DYN_CFG))
    manifest = {
        "demo_only": True,
        "note": "本目录仅为动态协同 V1 的演示回放，不是正式实验汇总，"
                "不得并入 exp01/02/03 的 runs.csv/runs.json 或正式指标；"
                "默认完成目标为原始 world.covered/valid_cells 达到 100%，"
                "demo1-3 在默认地图/资源/时间限制下未完成（无 coverage_complete，"
                "t_full=null），demo4 为小图全图 100% 完成补充演示。",
        "snapshot_every_s": SNAPSHOT_EVERY_S,
        "demos": [],
    }
    all_types = {}
    for spec in DEMOS:
        cfg = _merge(base, spec["overrides"])
        out_path = REPLAY_DIR / spec["file"]
        doc, _sim = export_replay(
            cfg, spec["seed"], "dynamic", label=spec["label"],
            snapshot_every_s=SNAPSHOT_EVERY_S, output_path=out_path)
        raw = json.loads(out_path.read_text(encoding="utf-8"))
        validate_replay(raw)
        digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
        ev_counts = {}
        for ev in doc["events"]:
            ev_counts[ev["type"]] = ev_counts.get(ev["type"], 0) + 1
            all_types[ev["type"]] = all_types.get(ev["type"], 0) + 1
        manifest["demos"].append({
            "file": f"replays/{spec['file']}",
            "run_id": doc["run_id"],
            "label": doc["label"],
            "seed": spec["seed"],
            "scenario": doc["scenario"],
            "note": spec["note"],
            "bytes": out_path.stat().st_size,
            "sha256": digest,
            "snapshots": len(doc["snapshots"]),
            "events": len(doc["events"]),
            "event_counts": ev_counts,
            "metrics": doc["metrics"],
            "full_map_completed": bool(doc["metrics"].get("raw_complete")),
            "completion_status": doc["metrics"].get("completion_status"),
            "t_full": doc["metrics"].get("t_full"),
            "raw_final": doc["metrics"].get("raw_final"),
            "raw_coverage_target": doc["metrics"].get("raw_coverage_target"),
            "contract_valid": True,
        })
        print(f"{spec['file']}: run_id={doc['run_id']} "
              f"snapshots={len(doc['snapshots'])} events={len(doc['events'])} "
              f"bytes={out_path.stat().st_size}")
    manifest["event_types_covered"] = sorted(all_types)
    manifest["event_type_totals"] = dict(sorted(all_types.items()))
    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print("manifest ->", (OUT_DIR / "manifest.json").resolve())


if __name__ == "__main__":
    main()
