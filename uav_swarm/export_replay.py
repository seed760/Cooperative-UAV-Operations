# -*- coding: utf-8 -*-
"""Replay JSON v1 导出命令行。

示例（在 uav_swarm 目录）：
    python export_replay.py --config configs/platform.yaml \
        --override configs/exp04_dynamic.yaml \
        --seed 1000 --policy dynamic --label "dynamic seed 1000" \
        --snapshot-every 40 --out experiments/demo_dynamic_v1/replays/one.json
"""

import argparse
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
from uavswarm.replay import export_replay  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="导出单局 Replay JSON v1")
    parser.add_argument("--config", default=str(ROOT / "configs" / "platform.yaml"))
    parser.add_argument("--override", default=str(ROOT / "configs" / "exp04_dynamic.yaml"))
    parser.add_argument("--seed", type=int, default=1000)
    parser.add_argument("--policy", default="dynamic")
    parser.add_argument("--shape", type=int, default=None)
    parser.add_argument("--label", default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--snapshot-every", type=float, default=40.0)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    cfg = load_config(args.config, args.override)
    doc, _sim = export_replay(
        cfg, args.seed, args.policy, shape_index=args.shape,
        label=args.label, snapshot_every_s=args.snapshot_every,
        output_path=args.out, run_id=args.run_id)
    print(f"run_id={doc['run_id']} snapshots={len(doc['snapshots'])} "
          f"events={len(doc['events'])} out={Path(args.out).resolve()}")


if __name__ == "__main__":
    main()
