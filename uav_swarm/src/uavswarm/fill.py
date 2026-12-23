"""v1.7 单区域规划实验。每个候选的航点仍使用 survey.Observation。"""
from dataclasses import dataclass
from functools import lru_cache
from math import atan2, cos, dist, hypot, pi, sin
from time import perf_counter

import numpy as np

from .survey import Observation, adaptive_sweeps, connect, disk_cover, length
from .uav import UAV


@dataclass
class Region:
    cfg: dict
    cells: np.ndarray
    smoke: np.ndarray
    start: tuple
    heading: float
    speed: float
    goal: tuple

    def __post_init__(self):
        self.cells = np.asarray(self.cells, dtype=int)
        self.n = len(self.smoke)
        if (self.smoke.shape != (self.n, self.n) or not len(self.cells)
                or len(np.unique(self.cells)) != len(self.cells) or self.cells.min() < 0
                or self.cells.max() >= self.n**2 or not np.isfinite(self.smoke).all()):
            raise ValueError("需要非空且不重复的有效格、方形烟雾场")
        self.grid = float(self.cfg["scenario"]["grid_m"])
        self.dt = float(self.cfg["sim"]["dt"])
        self.step = float(self.cfg["platform"]["cruise_speed"]) * self.dt
        self.rc = np.column_stack(np.divmod(self.cells, self.n))
        self.xy = (self.rc[:, ::-1] + .5) * self.grid
        sensor = self.cfg["sensor"]
        r0 = self.cfg["platform"]["altitude_m"] * np.tan(np.deg2rad(sensor["fov_deg"] / 2))
        self.radii = r0 * np.exp(-sensor["k_smoke_radius"] * self.smoke.astype(float).ravel())
        self.indices = {int(c): i for i, c in enumerate(self.cells)}

    def radius(self, x, y):
        i = min(self.n-1, max(0, int(y // self.grid)))
        j = min(self.n-1, max(0, int(x // self.grid)))
        return float(self.radii[i*self.n+j])


def baseline(z):
    if len(z.cells) <= z.cfg["dynamic_v6"]["survey"]["sparse_cells"]:
        p = connect(disk_cover(z.cells, z.n, z.grid, z.radii), z.start)
        yield p
        yield p[::-1]
    else:
        yield from adaptive_sweeps(z.cells, z.n, z.grid, z.radii[z.cells], z.step)


def rotated(z):
    """同时试贴边和内收两档。留余量降低转弯、烟雾边缘造成的漏扫。"""
    yield from _angled(z, 0.)
    yield from _angled(z, .32*z.grid)


def _angled(z, buffer):
    """投影到沿线/横线两个轴，按横向允许区间的交集分带。"""
    x, y = (z.xy-z.xy.mean(axis=0)).T
    pca = atan2(2*x.dot(y), x.dot(x)-y.dot(y)) / 2
    angles = [pi*i/12 for i in (2, 3, 4, 8, 9, 10)] + [pca, pca+pi/2]
    r = np.maximum(0., z.radii[z.cells]-buffer)
    reach = np.sqrt(np.maximum(0., r*r-(z.step/2)**2))
    for a in dict.fromkeys(round(a % pi, 12) for a in angles):
        axis = np.array([cos(a), sin(a)])
        normal = np.array([-sin(a), cos(a)])
        along, cross = z.xy @ axis, z.xy @ normal
        order = np.argsort(cross, kind="stable")
        lanes = []
        k = 0
        while k < len(order):
            low, high = -np.inf, np.inf
            j = k
            while j < len(order):
                i = order[j]
                left, right = max(low, cross[i]-reach[i]), min(high, cross[i]+reach[i])
                if left > right + 1e-9:
                    break
                low, high = left, right
                j += 1
            group = order[k:j]
            center = (low+high)/2
            # 端部留足侧向余量，尽量缩短条带。真实烟雾与转弯交给逐步试飞。
            margin = np.sqrt(np.maximum(0., reach[group]**2-(cross[group]-center)**2))
            lo, hi = min(along[group]+margin), max(along[group]-margin)
            ends = [lo, hi] if hi > lo+1e-6 else [(lo+hi)/2]
            ids = tuple(z.cells[group].tolist())
            lanes.append([Observation(*(axis*t+normal*center), ids) for t in ends])
            k = j
        for parity in (0, 1):
            path = tuple(w for i, pair in enumerate(lanes)
                         for w in (pair[::-1] if (i+parity)%2 else pair))
            yield path
            yield path[::-1]


def contour(z):
    """逐圈剥离四邻边界。保留边缘上的观测点，按邻近顺序串联各圈。"""
    cells = set(map(tuple, z.rc.tolist()))
    layers = []
    while cells:
        rim = {(i,j) for i,j in cells if any(q not in cells for q in
               ((i+1,j), (i-1,j), (i,j+1), (i,j-1)))}
        cells -= rim
        layers.append(np.array([z.indices[i*z.n+j] for i,j in sorted(rim)]))
    for rings in (layers, layers[::-1]):
        for start in (z.start, z.goal):
            path = []
            pos = start
            covered = np.zeros(len(z.cells), dtype=bool)
            for layer in rings:
                left = layer[~covered[layer]]
                while len(left):
                    idx = left[np.sum((z.xy[left]-pos)**2, axis=1).argmin()]
                    pos = z.xy[idx]
                    hit = np.sum((z.xy-pos)**2, axis=1) <= (.90*z.radii[z.cells[idx]])**2
                    path.append(Observation(*pos, tuple(z.cells[hit & ~covered].tolist())))
                    covered |= hit
                    left = left[~covered[left]]
            yield tuple(path)
            yield tuple(reversed(path))


def split_regions(z):
    """沿空隙和凹陷切分，使两个包围盒减少的空格数最大。"""
    def bounds(rc):
        return int(np.prod(np.ptp(rc, axis=0)+1))

    def cut(ids, depth):
        rc = z.rc[ids]
        area = bounds(rc)
        best = max(3, .08*area)
        parts = None
        if depth and area-len(ids) > best:
            for axis, values in enumerate(rc.T):
                # U 形与中空区域的第一刀可能完全不减面积。找内凹边的
                # 行列变化，预看第二刀能否把空白从子块包围盒中去除。
                lines, counts = np.unique(values, return_counts=True)
                cuts = lines[1:] if not np.all(counts==counts[0]) else lines[1:][np.diff(lines)>1]
                for v in cuts:
                    a = values < v
                    gain = area-bounds(rc[a])-bounds(rc[~a])
                    if depth > 1:
                        for sub in (rc[a],rc[~a]):
                            if len(sub) == bounds(sub):
                                continue
                            across = sub[:,1-axis]
                            gain += .7*max((bounds(sub)-bounds(sub[across<w])
                                            -bounds(sub[across>=w])
                                            for w in np.unique(across)[1:]), default=0)
                    if gain > best:
                        best, parts = gain, (ids[a], ids[~a])
        if parts is None:
            yield z.cells[ids]
        else:
            for sub in parts:
                yield from cut(sub, depth-1)
    yield from cut(np.arange(len(z.cells)), 3)


def decomposed(z):
    """分块后从两端各选一次块序。给定块序，用动态规划选择每块的方向。"""
    pieces = []
    for ids in split_regions(z):
        if len(ids) <= 12:
            p = connect(disk_cover(ids, z.n, z.grid, z.radii), z.start)
            pieces.append([p, p[::-1]])
        else:
            pieces.append(list(adaptive_sweeps(ids,z.n,z.grid,z.radii[ids],z.step)))
    for start, goal in ((z.start,z.goal), (z.goal,z.start)):
        pool = pieces.copy()
        states = [(0., (), start)]
        while pool:
            i = min(range(len(pool)), key=lambda k:
                    min(c+dist(end, p[0][:2]) for c,_,end in states for p in pool[k]))
            updated = []
            for p in pool.pop(i):
                cost, prev = min(((c+dist(end, p[0][:2]), t) for c,t,end in states),
                                 key=lambda a:a[0])
                updated.append((cost+length(p), prev+p, p[-1][:2]))
            states = updated
        for _, path, _ in sorted(states, key=lambda a:a[0]+dist(a[2],goal))[:4]:
            yield path if start == z.start else path[::-1]


def insertion(z):
    """以新增里程选观测点和插入位置。候选为目标格心及其周围一圈。"""
    nearby = z.rc[:,None,:]+np.array([[0,0],[1,0],[0,1],[-1,0],[0,-1]])
    valid = nearby[((nearby >= 0) & (nearby < z.n)).all(axis=2)]
    nodes = np.unique(valid[:,0]*z.n+valid[:,1])
    xy = (np.column_stack(np.divmod(nodes,z.n))[:,::-1]+.5)*z.grid
    dx, dy = xy.T
    d2 = (dx[:,None]-z.xy[:,0])**2 + (dy[:,None]-z.xy[:,1])**2
    for weight in (0., 1.):
        hits = d2 <= (.94*z.radii[nodes,None])**2
        path = [z.start, z.goal]
        costs = []
        def extra(a,b):
            return np.hypot(dx-a[0],dy-a[1])+np.hypot(dx-b[0],dy-b[1])-dist(a[:2],b[:2])
        costs.append(extra(*path))
        while hits.any():
            gain = hits.sum(axis=1)
            score = gain/(z.step + weight*np.maximum(0.,np.minimum.reduce(costs)))
            k = int(score.argmax())
            j = min(range(len(costs)), key=lambda j:costs[j][k])
            covered = hits[k].copy()
            obs = Observation(*xy[k], tuple(z.cells[covered].tolist()))
            costs[j:j+1] = [extra(path[j], obs), extra(obs, path[j+1])]
            path.insert(j+1, obs)
            hits[:,covered] = False
        yield tuple(path[1:-1])
        yield tuple(reversed(path[1:-1]))


METHODS = dict(base=baseline, rotate=rotated, contour=contour, split=decomposed, insert=insertion)


@dataclass
class Flight:
    method: str
    path: tuple
    track: list
    first: np.ndarray
    meters: float
    seconds: float
    turns: int
    cleanup: float
    missed: int
    link: float

    @property
    def total(self):
        return self.meters+self.link

    @property
    def exit(self):
        return self.track[-1][:2]


def fly(z, path, method="trial", cleanup_points=None):
    """固定起始状态，复用原飞控。只在移动后的仿真步观测，不计出发点。"""
    u = UAV(0, z.start, z.cfg, None, verify=False)
    u.heading, u.v = z.heading, z.speed
    first = np.zeros(len(z.cells), dtype=int)
    x, y = z.xy.T
    track = [(*z.start, 0.)]
    turns = 0
    left = set(z.indices)
    def step(point):
        nonlocal turns
        old = u.heading
        u._fly(z.dt, *point)
        turns += abs(u.heading-old) >= pi/6
        r = z.radius(u.x,u.y)
        hit = (first == 0) & ((x-u.x)**2+(y-u.y)**2 <= r*r)
        first[hit] = len(track)
        left.difference_update(z.cells[hit].tolist())
        track.append((u.x,u.y,r))
        if len(track) > 5000:
            raise RuntimeError("单区试飞未收敛")

    for wp in path:
        while left and not left.isdisjoint(wp.targets):
            step(wp[:2])
            if hypot(u.x-wp.x, u.y-wp.y) <= .55*z.step:
                break
    missed, before = len(left), u.distance
    while left:
        remain = np.flatnonzero(first == 0)
        idx = remain[np.argmin((x[remain]-u.x)**2+(y[remain]-u.y)**2)]
        if cleanup_points is not None:
            cleanup_points.append(Observation(*z.xy[idx],(int(z.cells[idx]),)))
        while first[idx] == 0:
            step(z.xy[idx])
    return Flight(method,path,track,first,u.distance,(len(track)-1)*z.dt,
                  int(turns),u.distance-before,missed,dist(track[-1][:2],z.goal))


def evaluate(z):
    """返回每种方法的全部试飞与规划用时（含试飞），便于另选出口。"""
    costs, flights = {}, []
    for key, generate in METHODS.items():
        t0 = perf_counter()
        candidates = list(dict.fromkeys(generate(z)))
        if not candidates:
            raise ValueError(f"{key} 未生成候选")
        flights.extend(fly(z, p, key) for p in candidates)
        costs[key] = (perf_counter()-t0)*1000
    return flights, costs


def shortlist(flights, spacing=20., limit=5):
    """v1.8 可消费的候选。保留真实出口相隔至少一格的短路线。"""
    result = []
    for f in sorted(flights, key=lambda f:(f.total,f.seconds,f.turns)):
        if all(dist(f.exit,g.exit) >= spacing for g in result):
            result.append(f)
            if len(result) >= limit:
                break
    return result


def discrete_reference(z):
    """仅在选中的目标格心观测，固定起点/终点。状态为覆盖位集和最后一站。"""
    n = len(z.cells)
    if n > 14:
        raise ValueError("精确对照最多 14 格")
    nodes = [tuple(p) for p in z.xy]
    masks = [sum(1<<k for k,p in enumerate(nodes) if dist(q,p) <= z.radii[z.cells[i]])
             for i,q in enumerate(nodes)]
    full = (1<<n)-1
    @lru_cache(None)
    def solve(mask, last):
        origin = z.start if last == -1 else nodes[last]
        if mask == full:
            return dist(origin,z.goal), ()
        def choice(j):
            d, path = solve(mask | masks[j], j)
            return dist(origin,nodes[j])+d, (j,)+path
        return min(choice(j) for j in range(n) if masks[j] & ~mask)

    optimum, route = solve(0,-1)
    greedy, mask, xy = [], 0, z.start
    while mask != full:
        i = min((i for i in range(n) if masks[i] & ~mask),
                key=lambda i:(-(masks[i] & ~mask).bit_count(),dist(xy,nodes[i]),i))
        mask |= masks[i]
        xy = nodes[i]
        greedy.append(i)
    return dict(exact=optimum, greedy=length([z.start,*[nodes[i] for i in greedy],z.goal]),
                route=route, greedyRoute=greedy, states=solve.cache_info().currsize)
