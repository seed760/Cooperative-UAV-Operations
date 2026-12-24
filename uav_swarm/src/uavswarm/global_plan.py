"""全图候选、四邻域校正与带平均等待预算的瓶颈匹配。仅使用公开场景。"""

from collections import deque
from dataclasses import dataclass
import math

import numpy as np

from .allocation import solve_min_cost_max_matching


def neighbors(i, n):
    if i % n:
        yield i - 1
    if i % n < n - 1:
        yield i + 1
    yield i - n
    yield i + n


def components(ids, n):
    left = set(map(int, ids))
    groups = []
    for k in sorted(left):
        if k not in left:
            continue
        left.remove(k)
        group = [k]
        for v in group:
            for j in neighbors(v, n):
                if j in left:
                    left.remove(j)
                    group.append(j)
        groups.append(group)
    return groups


def repair(parts, n):
    """每区冻结最大连通分量。从共同边界同步长回碎片，独立无人岛不能强接。"""
    anchors = []
    free = set()
    for p in parts:
        if not len(p):
            return None
        groups = sorted(components(p, n), key=len, reverse=True)
        anchors.append(groups[0])
        for group in groups[1:]:
            free.update(group)
    if free:
        queue = deque(
            (i, x)
            for i, group in enumerate(anchors)
            for x in group
            if any(j in free for j in neighbors(x, n))
        )
        while free and queue:
            i, x = queue.popleft()
            for j in neighbors(x, n):
                if j in free:
                    free.remove(j)
                    anchors[i].append(j)
                    queue.append((i, j))
    if free:
        return None
    return [np.array(sorted(a), dtype=int) for a in anchors]


def _cut(ids, k, xy, work):
    if k == 1:
        return [np.sort(ids)]
    pts = xy[ids]
    axis = int(np.argmax(np.ptp(pts, axis=0)))
    order = ids[np.lexsort((pts[:, 1 - axis], pts[:, axis]))]
    cum = work[order].cumsum()
    left = k // 2
    cut = int(np.argmin(abs(cum - cum[-1] * left / k))) + 1
    cut = min(len(ids) - k + left, max(left, cut))
    return _cut(order[:cut], left, xy, work) + _cut(order[cut:], k - left, xy, work)


def _lloyd(points, starts, weights):
    centers = np.array(starts, float)
    k = len(centers)
    scale = np.ones(k)
    last = None

    def distance():
        return (points[:, 0, None] - centers[:, 0]) ** 2 + (
            points[:, 1, None] - centers[:, 1]
        ) ** 2

    for _ in range(100):
        d = distance()
        label = d.argmin(1)
        if np.array_equal(last, label):
            break
        last = label
        # 重合起点可能让质心失去所有格。改放在离已有质心最远的格。
        closest = d.min(1)
        for i in range(k):
            group = points[label == i]
            if len(group):
                centers[i] = group.mean(0)
            else:
                j = closest.argmax()
                centers[i] = points[j]
                closest = np.minimum(closest, ((points - centers[i]) ** 2).sum(1))
    if len(np.unique(label)) < k:
        return
    yield "lloyd", label
    target = weights.sum() / k
    best = math.inf
    for step in range(60):
        if step % 6 == 0:
            d = distance()
        label = (d * scale).argmin(1)
        mass = np.bincount(label, weights=weights, minlength=k)
        if not mass.all():
            break
        err = mass / target - 1
        if max(abs(err)) < best:
            best = max(abs(err))
            winner = label
        if best < 0.02:
            break
        scale *= np.exp(0.16 * err.clip(-1, 1))
        if step % 6 == 5:
            centers = np.array(
                [
                    np.average(points[label == i], axis=0, weights=weights[label == i])
                    for i in range(k)
                ]
            )
    if best < math.inf:
        yield "balanced", winner


def partitions(ids, n, xy, work, starts):
    """三种开局都严格覆盖同一批有效格。无可行整图解时交由滚动派工。"""
    ids = np.sort(ids)
    k = len(starts)
    if k < 1 or k > len(ids):
        return
    proposed = [("rcb", _cut(ids, k, xy, work))]
    for name, labels in _lloyd(xy[ids], starts, work[ids]):
        proposed.append((name, [ids[labels == i] for i in range(k)]))
    seen = set()
    for name, raw in proposed:
        parts = repair(raw, n)
        if parts is None:
            continue
        key = tuple(sorted(a.tobytes() for a in parts))
        if key in seen:
            continue
        seen.add(key)
        if not np.array_equal(np.sort(np.concatenate(parts)), ids):
            raise ValueError("分区不守恒")
        yield name, parts


@dataclass(frozen=True)
class Choice:
    plan: object
    wait: float  # 重点格的预计等待秒数之和


@dataclass(frozen=True)
class Team:
    assignments: tuple  # (i,j,choice)
    mean: float
    finish: float
    total: float
    excess: float

    @property
    def key(self):
        return self.excess, self.finish, self.total, self.mean


def choose_team(k, options, count, budget):
    """固定时间上限后，每条边只需保留等待最小的路线。二分可行的最早时刻。
    若预算不可能达到，先将超额降至最小。最后尽量减少全队工时。
    """
    times = sorted({c.plan.seconds for choices in options.values() for c in choices})
    if not times or not k:
        return None

    def solve(bound, by_wait):
        matrix = np.full((k, k), np.inf)
        edges = {}
        for ij, choices in options.items():
            for c in choices:
                if c.plan.seconds > bound:
                    continue
                cost = c.wait if by_wait else c.plan.seconds
                if cost < matrix[ij] or (
                    cost == matrix[ij] and c.plan.seconds < edges[ij].plan.seconds
                ):
                    matrix[ij] = cost
                    edges[ij] = c
        pairs, _, size = solve_min_cost_max_matching(matrix)
        if size != k:
            return None
        selected = tuple((i, j, edges[i, j]) for i, j, _ in sorted(pairs))
        mean = math.fsum(c.wait for _, _, c in selected) / max(1, count)
        return Team(
            selected,
            mean,
            max(c.plan.seconds for _, _, c in selected),
            sum(c.plan.seconds for _, _, c in selected),
            0.0 if budget is None else max(0.0, mean - budget),
        )

    constrained = budget is not None
    best = solve(times[-1], constrained)
    if best is None:
        return None
    lo, hi = 0, len(times) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        trial = solve(times[mid], constrained)
        if trial is not None and trial.excess <= best.excess:
            hi = mid
            best = trial
        else:
            lo = mid + 1
    if constrained:
        cheap = solve(times[lo], False)
        if cheap.key < best.key:
            best = cheap
        elif not best.excess:
            # 已有合规匹配时，用剩余时间预算在相同边上换取更短航线。
            chosen = {(i, j): c for i, j, c in best.assignments}
            room = budget * count - math.fsum(c.wait for c in chosen.values())
            for ij, c in sorted(chosen.items(), key=lambda p: -p[1].plan.seconds):
                pick = min(
                    (p for p in options[ij] if p.wait <= c.wait + max(0.0, room)),
                    key=lambda p: (p.plan.seconds, p.wait),
                )
                room += c.wait - pick.wait
                chosen[ij] = pick
            best = Team(
                tuple((i, j, c) for (i, j), c in chosen.items()),
                math.fsum(c.wait for c in chosen.values()) / max(1, count),
                max(c.plan.seconds for c in chosen.values()),
                sum(c.plan.seconds for c in chosen.values()),
                0.0,
            )
    return best


def boundary_options(donor, receiver, n, work, goal, minimum):
    """从相邻的接触面往重载一侧推进，组成不同厚度的连通边界块。
    允许原来因观测而断开的残区，但不能切出新孤岛。
    """
    src = set(donor)
    dst = set(receiver)
    boundary = sorted(i for i in src if any(j in dst for j in neighbors(i, n)))
    if not boundary:
        return
    center = len(boundary) // 2
    initial = len(components(src, n))
    seen = set()
    for seed in (boundary[center], boundary[0], boundary[-1]):
        queue = deque([seed])
        patch = {seed}
        mass = work[seed]
        while (
            queue
            and (mass < goal or len(patch) < minimum)
            and len(patch) < len(src) - minimum
        ):
            x = queue.popleft()
            for v in neighbors(x, n):
                if v in src and v not in patch and len(patch) < len(src) - minimum:
                    patch.add(v)
                    mass += work[v]
                    queue.append(v)
        key = frozenset(patch)
        if key in seen or len(key) < minimum:
            continue
        seen.add(key)
        rest = src - patch
        if len(rest) >= minimum and len(components(rest, n)) <= initial:
            yield np.array(sorted(rest)), np.array(sorted(dst | patch))
