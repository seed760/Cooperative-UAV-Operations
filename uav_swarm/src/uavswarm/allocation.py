# -*- coding: utf-8 -*-
"""动态协同调度 V2 的独立全局分配器（小规模确定性组合优化）。

本模块不依赖仿真类，也不修改旧策略；它只解决一个显式的分配问题：

    给定可用 UAV 集合 U、候选工作区集合 R，以及每条边 (i, j) 的
    - feasible：安全硬约束是否允许 i 执行 j；
    - weight_j：工作区 j 的可安全完成未覆盖工作价值（只与区域有关）；
    - load_s：预计完成/负载时间（秒，瓶颈目标用）；
    - secondary：转场、重复访问风险、改派惩罚等第三层代价；

    选择匹配 x_ij ∈ {0,1}，满足
        Σ_j x_ij <= 1   （每架 UAV 同一决策时点最多领取一个新工作区）
        Σ_i x_ij <= 1   （每个工作区同一时点最多归属一架 UAV）
        x_ij = 0        当边 (i, j) 不安全或不可行
        Σ_ij x_ij <= K   （可选机队规模上限 K）

    目标按字典序分层（不合并成一个无解释常数）：
        1) 最大化 Σ_ij w_j x_ij          （可安全完成的未覆盖工作）
        2) 最小化 max_ij load_ij x_ij    （预计完工/最大负载瓶颈）
        3) 最小化 Σ_ij secondary_ij x_ij （转场/重复风险/改派）

实现范围说明：
    - 对给定候选工作区、边和上述三层目标，第 1 层用截断拟阵贪心
      （可行性由 Kuhn 增广匹配检查）精确求解；第 2 层在唯一负载阈值上
      二分 + 最大权匹配可行性检查精确求解；第 3 层在固定前两层最优值
      后，用带元组代价的最小费用流精确求解。
    - 边代价（load_s / secondary）本身来自启发式估计，工作区生成也是
      启发式，因此这不是整个多步搜索问题的全局最优证明。
    - 所有规模都很小（约 12 架、候选区 12~24 个），纯 Python 即可；
      不消耗随机数，平局按确定性的编号顺序处理。
"""

from dataclasses import dataclass, field
import math


@dataclass(frozen=True)
class Edge:
    """一条 UAV-工作区 边。feasible=False 表示安全硬约束不可行。"""

    feasible: bool = False
    load_s: float = 0.0
    secondary: float = 0.0
    info: dict = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class RegionSpec:
    """候选工作区：rid 用于确定性平局与诊断，weight 是未覆盖工作价值。"""

    rid: str
    weight: float
    payload: object = field(default=None, compare=False)


@dataclass
class AllocationResult:
    matched: list          # [(uav_index, region_index, Edge), ...]
    total_weight: float
    max_load_s: float
    total_secondary: float
    unmatched_uavs: list
    unmatched_regions: list


def _weight_close(a, b):
    return abs(float(a) - float(b)) <= 1e-9 * max(
        1.0, abs(float(a)), abs(float(b)))


def _load_allowed(load_s, threshold):
    return float(load_s) <= float(threshold) + 1e-12 * max(
        1.0, abs(float(threshold)))


def _usable_edge(edge):
    if edge is None or not bool(edge.feasible):
        return False
    return (math.isfinite(float(edge.load_s))
            and math.isfinite(float(edge.secondary)))


def _max_weight_value(n_uav, region_indices, weights,
                      feasible_by_region, max_edges):
    """截断拟阵贪心：返回可匹配区域子集的最大总权值。

    feasible_by_region[j] 是已按编号升序排列的可用 uav 索引列表。
    对每个候选区域按权值降序尝试加入，并用 Kuhn 增广检查是否可以
    同时匹配；由于“可匹配区域集合”构成截断 transversal matroid，
    该贪心对最大权值是精确的（平局只影响选择到哪个同权子集，不影响
    最大权值本身）。
    """
    order = sorted(region_indices,
                   key=lambda j: (-float(weights[j]), j))
    match_u = [-1] * n_uav
    total = 0.0
    count = 0
    for j in order:
        if count >= max_edges:
            break
        if not feasible_by_region[j]:
            continue
        seen = [False] * n_uav

        def augment(region):
            for i in feasible_by_region[region]:
                if seen[i]:
                    continue
                seen[i] = True
                owner_region = match_u[i]
                if owner_region < 0 or augment(owner_region):
                    match_u[i] = region
                    return True
            return False

        if augment(j):
            total += float(weights[j])
            count += 1
    return total, count


def _min_cost_flow_tuple(n_uav, n_reg, allowed_edges, max_edges):
    """带元组代价 (c1, c2) 的最小费用流（逐次最短路，Bellman-Ford）。

    allowed_edges: [(i, j, c1, c2), ...]，按确定性顺序传入。
    返回 (matched_ij, total_c1, total_c2)；匹配数为允许的最大流
    （受 max_edges 限制），因为调用方只用它处理正向权值（-weight 或
    最大基数最小费用）场景。
    """
    source = 0
    uav0 = 1
    reg0 = 1 + n_uav
    sink = reg0 + n_reg
    n_nodes = sink + 1
    adj = [[] for _ in range(n_nodes)]

    # 反向边会抵消先前的代价。浮点反复相消可能把零环误判为负环，
    # 导致 parent 链永远回不到源点。每一维的二进制浮点分母都是 2 的幂，
    # 分别通分后用整数松弛，保留输入精度及字典序，无需选舍入阈值。
    def exact_units(values):
        ratios = [float(x).as_integer_ratio() for x in values]
        scale = max((d for _, d in ratios), default=1)
        return [n * (scale // d) for n, d in ratios]

    def add_edge(u, v, cap, c1, c2, tag=None):
        forward = [v, len(adj[v]), cap, c1, c2, tag]
        backward = [u, len(adj[u]), 0, -c1, -c2, None]
        adj[u].append(forward)
        adj[v].append(backward)

    for i in range(n_uav):
        add_edge(source, uav0 + i, 1, 0, 0)
    work = exact_units(e[2] for e in allowed_edges)
    costs = exact_units(e[3] for e in allowed_edges)
    for (i, j, _, _), c1, c2 in zip(allowed_edges, work, costs):
        add_edge(uav0 + i, reg0 + j, 1, c1, c2, tag=(i, j))
    for j in range(n_reg):
        add_edge(reg0 + j, sink, 1, 0, 0)

    flow = 0
    while flow < max_edges:
        dist = [None] * n_nodes
        parent_v = [-1] * n_nodes
        parent_e = [-1] * n_nodes
        dist[source] = (0, 0)
        for _ in range(n_nodes - 1):
            changed = False
            for u in range(n_nodes):
                du = dist[u]
                if du is None:
                    continue
                for ei, e in enumerate(adj[u]):
                    if e[2] <= 0:
                        continue
                    nd = (du[0] + e[3], du[1] + e[4])
                    dv = dist[e[0]]
                    if dv is None or nd < dv:
                        dist[e[0]] = nd
                        parent_v[e[0]] = u
                        parent_e[e[0]] = ei
                        changed = True
            if not changed:
                break
        if dist[sink] is None:
            break
        v = sink
        seen = set()
        while v != source:
            u = parent_v[v]
            if u < 0 or v in seen:
                raise RuntimeError("匹配器增广路径缺失或含环")
            seen.add(v)
            ei = parent_e[v]
            e = adj[u][ei]
            e[2] -= 1
            adj[v][e[1]][2] += 1
            v = u
        flow += 1

    matched = []
    for i in range(n_uav):
        for e in adj[uav0 + i]:
            if e[5] is not None and e[2] == 0:
                matched.append(e[5])
    matched.sort(key=lambda ij: (ij[0], ij[1]))
    total_c1 = 0.0
    total_c2 = 0.0
    for (i, j, c1, c2) in allowed_edges:
        if (i, j) in matched:
            total_c1 += c1
            total_c2 += c2
    return matched, total_c1, total_c2


def solve_allocation(uav_ids, regions, edges, max_edges=None):
    """按三层字典序求解给定候选工作区的全局匹配。

    uav_ids: 可用 UAV 的稳定编号列表（顺序决定内部索引与平局顺序）。
    regions: RegionSpec 列表。
    edges: dict {(uav_index, region_index): Edge}；缺失边视为不可行。
    max_edges: 可选匹配条数上限（K 前沿用）；默认 min(len(u), len(r))。
    """
    n_uav = len(uav_ids)
    n_reg = len(regions)
    if max_edges is None:
        max_edges = min(n_uav, n_reg)
    max_edges = max(0, min(int(max_edges), n_uav, n_reg))
    weights = [float(r.weight) for r in regions]
    valid_regions = [j for j in range(n_reg)
                     if math.isfinite(weights[j]) and weights[j] > 0.0]
    empty = AllocationResult(
        matched=[], total_weight=0.0, max_load_s=0.0, total_secondary=0.0,
        unmatched_uavs=list(range(n_uav)),
        unmatched_regions=list(range(n_reg)))
    if n_uav == 0 or n_reg == 0 or max_edges == 0 or not valid_regions:
        return empty

    usable = {}
    for (i, j), edge in edges.items():
        if not (isinstance(i, int) and isinstance(j, int)):
            continue
        if not (0 <= i < n_uav and 0 <= j < n_reg):
            continue
        if j not in valid_regions:
            continue
        if _usable_edge(edge):
            usable[(i, j)] = edge
    if not usable:
        return empty

    full_feasible = [[] for _ in range(n_reg)]
    for (i, j) in sorted(usable):
        full_feasible[j].append(i)

    # 第 1 层：最大化可安全完成的未覆盖工作价值。
    w_star, _ = _max_weight_value(
        n_uav, valid_regions, weights, full_feasible, max_edges)
    if w_star <= 1e-12:
        return empty

    # 第 2 层：最小化最大预计负载/完工时间瓶颈（阈值二分 + 匹配可行性）。
    load_values = sorted({float(usable[(i, j)].load_s)
                          for (i, j) in usable})
    lo, hi = 0, len(load_values) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        threshold = load_values[mid]
        allowed_by_region = [[] for _ in range(n_reg)]
        for (i, j), edge in usable.items():
            if _load_allowed(edge.load_s, threshold):
                allowed_by_region[j].append(i)
        for j in range(n_reg):
            allowed_by_region[j].sort()
        wt, _ = _max_weight_value(
            n_uav, valid_regions, weights, allowed_by_region, max_edges)
        if _weight_close(wt, w_star):
            hi = mid
        else:
            lo = mid + 1
    threshold_star = load_values[lo]

    # 第 3 层：固定前两层最优后，最小化转场/重复/改派等副代价。
    allowed_edges = []
    for (i, j) in sorted(usable):
        edge = usable[(i, j)]
        if _load_allowed(edge.load_s, threshold_star):
            allowed_edges.append(
                (i, j, -float(weights[j]), float(edge.secondary)))
    matched_ij, _, _ = _min_cost_flow_tuple(
        n_uav, n_reg, allowed_edges, max_edges)

    matched = []
    matched_uavs = set()
    matched_regions = set()
    total_weight = 0.0
    max_load = 0.0
    total_secondary = 0.0
    for (i, j) in matched_ij:
        edge = usable[(i, j)]
        matched.append((i, j, edge))
        matched_uavs.add(i)
        matched_regions.add(j)
        total_weight += weights[j]
        max_load = max(max_load, float(edge.load_s))
        total_secondary += float(edge.secondary)
    matched.sort(key=lambda item: (item[0], item[1]))
    return AllocationResult(
        matched=matched,
        total_weight=total_weight,
        max_load_s=max_load,
        total_secondary=total_secondary,
        unmatched_uavs=[i for i in range(n_uav) if i not in matched_uavs],
        unmatched_regions=[j for j in range(n_reg)
                           if j not in matched_regions])


def solve_min_cost_max_matching(cost_matrix, feasible=None, max_edges=None):
    """精确最小费用最大基数二分匹配（用于微基准/对照贪心）。

    cost_matrix[i][j] 为 uav i 执行 region j 的代价；
    feasible[i][j]=False（或代价非有限）表示该边不可行。
    返回 (matched[(i, j, cost)], total_cost, cardinality)。
    最大基数优先、其次最小总费用；规模约 12×N，纯 Python 精确。
    """
    n_uav = len(cost_matrix)
    n_reg = len(cost_matrix[0]) if n_uav else 0
    if max_edges is None:
        max_edges = min(n_uav, n_reg)
    max_edges = max(0, min(int(max_edges), n_uav, n_reg))
    if max_edges == 0:
        return [], 0.0, 0
    allowed_edges = []
    finite = {}
    for i in range(n_uav):
        for j in range(n_reg):
            ok = feasible[i][j] if feasible is not None else True
            c = float(cost_matrix[i][j])
            if ok and math.isfinite(c):
                allowed_edges.append((i, j, 0.0, c))
                finite[(i, j)] = c
    if not allowed_edges:
        return [], 0.0, 0
    matched_ij, _, _ = _min_cost_flow_tuple(
        n_uav, n_reg, allowed_edges, max_edges)
    matched = [(i, j, finite[(i, j)]) for (i, j) in matched_ij]
    total = sum(item[2] for item in matched)
    return matched, total, len(matched)


def greedy_sequential_matching(cost_matrix, feasible=None):
    """逐架贪心参考实现：按 UAV 顺序，每架挑当前最便宜的可选区域。

    仅用于测试/文档对照，调度器不会使用它。返回
    (matched[(i, j, cost)], total_cost, cardinality)。
    """
    n_uav = len(cost_matrix)
    n_reg = len(cost_matrix[0]) if n_uav else 0
    used = set()
    matched = []
    total = 0.0
    for i in range(n_uav):
        best = None
        for j in range(n_reg):
            if j in used:
                continue
            ok = feasible[i][j] if feasible is not None else True
            c = float(cost_matrix[i][j])
            if not ok or not math.isfinite(c):
                continue
            cand = (c, j)
            if best is None or cand < best:
                best = cand
        if best is not None:
            c, j = best
            used.add(j)
            matched.append((i, j, c))
            total += c
    return matched, total, len(matched)


def pareto_frontier(uav_ids, regions, edges, k_values=None):
    """显式输出不同派机数 K 的（工作价值, 预计完工时间）前沿。

    对每个 K 独立求解 solve_allocation(max_edges=K)，不做任何隐藏的
    常数加权合并；调用方可直接看到少派机损失的未覆盖工作与预计
    完工时间的变化。
    """
    max_k = min(len(uav_ids), len(regions))
    if k_values is None:
        ks = list(range(1, max_k + 1))
    else:
        ks = sorted({max(0, int(k)) for k in k_values})
    out = []
    for k in ks:
        res = solve_allocation(uav_ids, regions, edges, max_edges=k)
        assignments = []
        for i, j, edge in res.matched:
            assignments.append({
                "uav_id": uav_ids[i],
                "region_id": regions[j].rid,
                "weight": float(regions[j].weight),
                "load_s": float(edge.load_s),
                "secondary": float(edge.secondary),
            })
        out.append({
            "k": int(k),
            "matched_count": len(res.matched),
            "total_work": float(res.total_weight),
            "predicted_makespan_s": float(res.max_load_s),
            "total_secondary": float(res.total_secondary),
            "assignments": assignments,
        })
    return out
