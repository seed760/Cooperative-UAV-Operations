"""配对核对 U 形九等分，另做同图热点平移教学试验。原始存档只读。"""

from contextlib import contextmanager
import json
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "uav_swarm"), str(HERE.parent)]
from partition.build import Nine  # noqa: E402
from run_v22_comparison import make as previous  # noqa: E402
from run_v23_data import OUT, score, write  # noqa: E402
from run_v23_comparison import pair, frozen  # noqa: E402
from uavswarm.spatial import high_suspicion_mask  # noqa: E402
from uavswarm.terrain import Terrain  # noqa: E402
from uavswarm.comparison import scenario_digest  # noqa: E402


def nine(p):
    with patch("uavswarm.sim.make_policy", lambda name, cfg: Nine(cfg)):
        sim = previous(p, "v19")
    row, meta = score(sim)
    if any(meta[k] != p[k] for k in meta) or row["full"] is None or row["home"] is None:
        raise ValueError("九等分缺少同条件结果")
    return row


def spans(mask):
    # 逐行编码连续格，供缩略图绘制。
    changes = np.diff(np.pad(mask.astype(int), ((0, 0), (1, 1))), axis=1)
    rows, left = np.where(changes > 0)
    right = np.where(changes < 0)[1]
    return np.column_stack((left, rows, right - left)).tolist()


def layer(sim):
    w = sim.world
    high = high_suspicion_mask(w)
    starts = np.array([(u.x, u.y) for u in sim.uavs]) / w.grid
    cells = np.argwhere(high)[:, ::-1] + 0.5
    nearest = np.linalg.norm(cells[:, None] - starts[None], axis=-1).min(axis=1)
    return dict(
        n=w.n,
        mask=spans(w.mask),
        hot=spans(high),
        count=int(high.sum()),
        starts=starts.round(2).tolist(),
        distance=round(float(nearest.mean() * w.grid), 1),
    )


def shifted(sim):
    """把同一块热点平移。仅交换两个等形状斑块，其他格在两组之间保持一致。"""
    w = sim.world
    high = high_suspicion_mask(w)
    k = int(high.sum())
    y, x = np.mgrid[-20:21, -20:21]
    order = np.argsort((x * x + y * y).ravel(), kind="stable")[:k]
    dy, dx = y.ravel()[order], x.ravel()[order]
    if len(dx) != k:
        raise ValueError("高嫌疑区大于试验模板")
    cy, cx = np.where(w.mask)
    ok = np.ones(len(cy), dtype=bool)
    for r, c in zip(dy, dx):
        sy, sx = cy + r, cx + c
        ok &= (sy >= 0) & (sx >= 0) & (sy < w.n) & (sx < w.n)
        ok &= w.mask[sy.clip(0, w.n - 1), sx.clip(0, w.n - 1)]
    starts = np.array([(u.x, u.y) for u in sim.uavs])
    centers = np.column_stack((cx[ok], cy[ok]))
    distance = np.linalg.norm(
        (centers[:, None] + 0.5) * w.grid - starts[None], axis=-1
    ).min(axis=1)
    locs = []
    for j in (distance.argmin(), distance.argmax()):
        a, b = centers[j]
        locs.append((b + dy, a + dx))
    near, far = locs
    values = np.sort(w.prior[w.mask])
    rest = w.mask.copy()
    rest[near] = rest[far] = False
    if rest.sum() != w.mask.sum() - 2 * k:
        raise ValueError("热点重叠")
    # 背景延续原图排序，留出最低 k 个值给未占用的斑块。
    base = np.zeros_like(w.prior)
    idx = np.flatnonzero(rest)
    base.ravel()[idx[np.argsort(w.prior[rest], kind="stable")]] = values[k:-k]
    for a, b in ((near, far), (far, near)):
        prior = base.copy()
        prior[a] = values[-k:][::-1]
        prior[b] = values[:k]
        np.testing.assert_array_equal(np.sort(prior[w.mask]), values)
        yield prior


@contextmanager
def replace_prior(prior):
    original = Terrain.generate

    def generate(t):
        original(t)  # 先生成完烟雾、目标、基地，再换先验，不改变随机流。
        t.prior = prior.copy()
        return t

    with patch.object(Terrain, "generate", generate):
        yield


def compare_location(p, ref, prior):
    with replace_prior(prior):
        sim = previous(p, "v19")
        preview = layer(sim)
        sim.world.prior = ref.world.prior
        if scenario_digest(sim) != ref.recorder.digest:
            raise ValueError("热点外的仿真条件不一致")
        row = pair({k: p[k] for k in ("seed", "shape", "fleet", "pause", "smoke")})
        row["nine"] = nine(row)
        if row["high"] != p["high"] or any(
            not y["home"] or not y["full"] or y["missing"] or y["pauses"]
            for y in list(row["runs"].values()) + [o["actual"] for o in row["options"]]
        ):
            raise ValueError("热点测试的覆盖或核实条件不符")
        return dict(layer=preview, case=row)


def locations24(archive):
    """复用旧九等分与近远热点，对两个移动热点各实飞一次新策略。"""
    from run_v24_comparison import review
    from analyze_v24 import validate_case

    loc = json.loads((HERE / "locations.json").read_bytes())
    if loc["model"] != archive["models"]["v23"]:
        raise ValueError("请重新生成位置实验")
    ref = previous(archive["demo"][0], "v19")
    for item, prior in zip(loc["extra"], shifted(ref), strict=True):
        with replace_prior(prior):
            review(item["case"])
            validate_case(item["case"])
    for p in archive["pairs"]:
        key = str(p["seed"])
        if key not in loc["maps"]:
            sim = previous(p, "v19")
            if sim.recorder.digest != p["digest"]:
                raise ValueError("新图与场景不符")
            loc["maps"][key] = layer(sim)
    return loc


def main():
    data = json.loads((OUT / "runs.json").read_bytes())
    if data["model_sha256"] != frozen():
        raise ValueError("模型变更，不能复用归档")
    static, smoky = data["demo"]
    ref = previous(static, "v19")
    if static["pause"] or static["smoke"] or ref.recorder.digest != static["digest"]:
        raise ValueError("需要 U 形 2003 静态不停机基准")
    extra = [compare_location(static, ref, a) for a in shifted(ref)]
    maps = {}
    for p in [static] + data["pairs"]:
        if p["seed"] not in maps:
            sim = previous(p, "v19")
            if sim.recorder.digest != p["digest"]:
                raise ValueError("缩略图与场景不符")
            maps[p["seed"]] = layer(sim)
    output = dict(
        model=data["model_sha256"],
        maps=maps,
        extra=extra,
        demos=[dict(digest=p["digest"], nine=nine(p)) for p in (static, smoky)],
    )
    write(HERE / "locations.json", output)


if __name__ == "__main__":
    main()
