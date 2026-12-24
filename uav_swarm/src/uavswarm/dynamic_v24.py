"""v2.4 只决定要不要换掉原案，复用 v2.3 的可行候选、派出检查和执行器。"""

import numpy as np

from .dynamic_v23 import DynamicV23Scheduler


def spatial_features(s, starts, menu):
    """开局可见的重点分布、起点距离及每套分配对重点格的影响。"""
    if not menu:
        return
    ids = np.flatnonzero(s.high_flat)
    if not len(ids):
        raise ValueError("缺少重点格")
    xy = s.xy[ids]
    w = s.world
    valid = s.xy[w.mask.ravel()]
    center = xy.mean(axis=0)
    bases = np.array([start.xy for start in starts])
    dist = np.linalg.norm(xy[:, None] - bases[None], axis=2)
    nearest = dist.min(axis=1)
    # 以有效格质心划四个象限。热点位置与责任分布分开描述。
    quadrant = (xy > valid.mean(axis=0)) @ np.array([1, 2])
    share = np.bincount(quadrant, minlength=4) / len(ids)
    common = dict(
        hot_offset=np.linalg.norm(center - valid.mean(axis=0)),
        hot_spread=np.linalg.norm(xy - center, axis=1).mean(),
        hot_quadrant=share.max(),
        hot_near=nearest.mean(),
        hot_far=np.quantile(nearest, 0.9),
        hot_smoke=w.smoke.ravel()[ids].mean(),
        hot_radius=s.radii[ids].mean(),
    )
    for a in menu:
        owner = np.full(w.mask.size, -1, dtype=int)
        prefix = np.zeros(len(starts))
        entry = np.zeros_like(bases, dtype=float)
        for i, j, choice in a.team.assignments:
            owner[a.parts[j]] = i
            prefix[i] = choice.plan.mode == "hot"
            entry[i] = choice.plan.path[0][:2]
        pilots = owner[ids]
        if np.any(pilots < 0):
            raise ValueError("重点格未派出")
        fractions = np.bincount(pilots, minlength=len(starts)) / len(ids)
        fields = dict(
            **common,
            hot_owner_max=fractions.max(),
            hot_concentration=fractions @ fractions,
            hot_detour=(dist[np.arange(len(ids)), pilots] - nearest).mean(),
            hot_entry=np.linalg.norm(xy - entry[pilots], axis=1).mean(),
            hot_prefix=prefix[pilots].mean(),
        )
        a.row.update({k: round(float(v), 6) for k, v in fields.items()})


class DynamicV24Scheduler(DynamicV23Scheduler):
    name = "dynamic_v24"

    def _menu(self, starts):
        menu = super()._menu(starts)
        spatial_features(self, starts, menu)
        return menu

    def _model(self):
        from .switch_model import load_model

        return load_model(self.learn.get("model"))

    def scenario_conditions(self, sim):
        return dict(super().scenario_conditions(sim), assignment_rule="relative_switch")
