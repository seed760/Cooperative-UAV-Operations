"""v1.8 的双机邻域。只生成提案，不碰任务归属。"""
import numpy as np


def partitions(a, b, xy, work, starts, waits, minimum):
    """按预计时间切边、双向交换、重新二分。保持格集互斥且守恒。"""
    cells = np.concatenate((a,b))
    points = xy[cells]
    n = len(a)
    own = np.arange(len(cells)) < n
    costs = work[cells]
    # 一边有等待时，让它少承担相应的扫掠工作量。
    target = (float(costs.sum())+waits[1]-waits[0])/2
    target = np.clip(target, .15*costs.sum(), .85*costs.sum())
    delta = np.linalg.norm(points-starts[0],axis=1)-np.linalg.norm(points-starts[1],axis=1)
    seen = {own.tobytes()}

    def proposal(kind, mask):
        key = mask.tobytes()
        if key in seen or min(mask.sum(), (~mask).sum()) < minimum:
            return
        seen.add(key)
        yield kind, np.sort(cells[mask]), np.sort(cells[~mask])

    # 沿两块中心连线的投影，先试小幅度的边界平移。
    normal = points[n:].mean(axis=0)-points[:n].mean(axis=0)
    loc = points @ normal
    give = costs[:n].sum() > target
    donor = np.flatnonzero(own == give)
    order = donor[np.argsort((-loc if give else loc)[donor],kind="stable")]
    goal = abs(costs[:n].sum()-target)
    count = int(np.argmin(abs(costs[order].cumsum()-goal)))+1
    count = min(len(order)-minimum, max(minimum, count))
    if count >= minimum:
        mask = own.copy()
        mask[order[:count]] = not give
        yield from proposal("shift",mask)

    k = min(n,len(b))//4
    if k >= minimum:
        mask = own.copy()
        mask[np.argsort(-delta[:n],kind="stable")[:k]] = False
        mask[n+np.argsort(delta[n:],kind="stable")[:k]] = True
        yield from proposal("swap",mask)
    # 重切允许成批改变归属。直线切口优先保持同行或同列。
    for axis in [0,1]:
        values = points[:,axis]
        if points[:n,axis].mean() > points[n:,axis].mean():
            values = -values
        unique, idx = np.unique(values,return_inverse=True)
        if len(unique) < 2:
            continue
        sums = np.bincount(idx,weights=costs).cumsum()[:-1]
        yield from proposal("recut",idx <= np.argmin(abs(sums-target)))


def team_key(others, times, pending, fleet):
    """未派工作按可用工时均摊作乐观估计，再逐项比较降序完工时间。"""
    values = sorted([*others,*times],reverse=True)
    return (max(values[0],(sum(values)+pending)/fleet), *values)
