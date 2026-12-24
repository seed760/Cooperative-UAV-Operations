"""v2.5 单区工时。所有特征都从起飞或复核时可见的状态计算。"""

from functools import lru_cache
import json
import math
from pathlib import Path

import numpy as np

from .opening_model import check, evaluate, vectors

DEFAULT = Path(__file__).resolve().parents[2] / "experiments/exp19_boundary/model.json"
SCHEMA = "v25.region.seconds.1"


def features(s, u, ids, c):
    path = c.plan.path
    legs = [math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:])]
    approach = math.dist((u.x, u.y), path[0][:2]) / u.cruise
    delay = s._delay(u)
    pause = float(s.pause_field[ids].sum())
    flight = sum(legs) / u.cruise
    radii = s.radii[ids]
    width, height = np.ptp(s.xy[ids], axis=0) / s.world.grid + 1
    sweep = float(s.sweep_field[ids].sum())
    return dict(
        estimate=float(c.plan.seconds),
        approach=approach,
        delay=delay,
        pause=pause,
        flight=flight,
        turns=c.plan.seconds - flight - pause - approach - delay,
        short=sum(d <= 2 * u.cruise * s.sim.dt for d in legs),
        waypoints=len(path),
        cells=len(ids),
        sweep=sweep,
        spread=float(max(width, height)),
        density=float(len(ids) / (width * height)),
        compact=float(min(width, height) / max(width, height)),
        excess=flight - sweep,
        priority=float(s.high_flat[ids].mean()),
        prior=float(s.world.prior.ravel()[ids].sum()),
        radius=float(radii.mean()),
        minimum=float(radii.min()),
        variation=float(radii.std()),
        initial=int(s.sim.t == 0),
        verify=int(s.verify_pause),
        speed=float(u.v),
        progress=float(s.world.raw),
        hot=int(c.plan.mode == "hot"),
    )


class WorkModel:
    def __init__(self, obj):
        self.columns = obj["columns"]
        self.trees = obj["trees"]
        if (
            obj["schema"] != SCHEMA
            or not isinstance(self.columns, list)
            or not self.columns
            or not all(isinstance(k, str) for k in self.columns)
            or len(set(self.columns)) != len(self.columns)
            or not isinstance(self.trees, list)
            or not self.trees
        ):
            raise ValueError("工时模型格式错误")
        for tree in self.trees:
            check(tree, len(self.columns))

    def residual(self, row):
        (v,) = vectors([row], self.columns)
        delta = sum(evaluate(tree, v) for tree in self.trees)
        if not math.isfinite(delta):
            raise ValueError("无效工时预测")
        return delta

    def predict(self, row):
        raw = row["estimate"]
        # 防止外推把小任务压到零或把大任务翻倍。不能缩短已经承诺的停机。
        limit = min(180.0, 0.35 * raw)
        return max(row["delay"], raw + max(-limit, min(limit, self.residual(row))))


@lru_cache(maxsize=4)
def _read(path, mtime, size):
    return WorkModel(json.loads(path.read_bytes()))


def load_model(path=None):
    p = DEFAULT if path is None else Path(path)
    st = p.stat()
    return _read(p, st.st_mtime_ns, st.st_size)
