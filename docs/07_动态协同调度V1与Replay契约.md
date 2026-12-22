# 动态协同搜索调度 V1 与 Replay JSON 契约

2026-12-22 · 后端/算法交付说明（含全图完成目标 follow-up）。新增代码只位于
`uav_swarm/`，新增文档只位于 `docs/`；未修改 `frontend/`、既有 `runs.csv` /
`runs.json` / 正式实验记录和 Git 历史；不安装依赖、不联网。基线仍是原有策略
（仓库里没有独立的拍卖模块，现有 `region` 先验种子认领 + 测地 Voronoi 分区 +
之字扫掠 + 贪心 `steal` 补位即作为基线保留），新增模式名为 `dynamic`，所有旧
策略结果逐位不变。

**本轮完成目标修订（核心）**：`dynamic` 默认完成目标改为**原始覆盖
`world.covered / valid_cells` 达到 100%（全图）**；只有达到该目标才设置
`mission_complete` 并发出 `coverage_complete`。未达到全图目标时绝不发
`coverage_complete`，且 `t_full` 必须为 `null`（不用 `mission_time`、`t_all`
或当前时刻冒充完成时间），如实记录 `raw_final`、`completion_status` 与返航结果。
旧五种策略仍走原有 `N_hat*(1-C_w) < stop_eps` 停止条件，逐位不变。

---

## 1. 现有仿真架构能否承载事件驱动重规划

**结论：足以承载，采用局部扩展即可，不需要 Mesa 或大规模迁移。**

理由：

1. 所有时间推进和状态迁移集中在 `Simulation.step()` 与 `UAV.update()` 的状态机
   （SEARCH / VERIFY / BROADCAST / RTL / LANDED / CRASHED），核实暂停、恢复、
   坠机、返航、停止判据都有明确分支，可以挂接事件回调而不改变原执行顺序。
2. `BlockGrid` 已经提供 50 m 任务块、连通生长、之字路径和 `owner` 映射；
   `World` 已经提供覆盖、先验、烟雾 `beta`、有效半径 `R_eff` 等**可观测**状态，
   调度器不需要读取未揭示候选点真值。
3. 策略层通过 `make_policy(policy_name, cfg)` 可插拔，随机数、逐机更新顺序、
   `dt=2 s` 时序和 `_record()` 指标路径明确；新增模式可与旧基线隔离。
4. 仿真规模很小（12 架、2666 个 50 m 块、单局约 1 秒），纯 Python/NumPy
   事件回调与滚动重规划的开销可接受，引入 Mesa 只会增加一层转发和时序风险
   （参见 `docs/06_仿真框架选型与验证.md` 对随机数消费顺序的警告）。

局部扩展内容（仅 dynamic 路径生效）：

- 新增 `DynamicScheduler`、事件挂钩（`emit`、`on_candidate_found`、
  `on_verify_resolved`、`on_failure`、`on_return_start`、`on_landed`、
  `on_mission_complete`、`on_step`、`should_return_safety`、`on_cells_covered`）
  以及清理任务所需的格中心航点支持（`UAV.set_cell_waypoints`）。
- 为了真正做到“原始全图 100%”，当块任务耗尽/无法安全接块任务时，动态调度器
  会从 `world.mask & ~world.covered` 中生成**未覆盖格清理任务**（cell task），
  直接飞往未覆盖格中心补扫；剩余格集中在重烟区且电池余量不足时，硬性安全约束
  优先，任务会停在未完成并如实记录，不会为了指标违背返航硬约束。

局限与处理（如实记录）：

- 原策略接口只负责“挑种子”，区域分配/释放写死在 `Simulation` 和 `UAV` 中；
  旧策略分支未改。
- 原烟雾是静态场，没有随时间变化的烟雾事件；V1 以可选配置
  `dynamic.smoke_changes` 扩展了确定性定时烟雾扰动（默认空，不影响基线），
  触发 `smoke_change` 事件与重规划；没有实现风场/火势物理演化。
- 原故障只在 `crash_time_s` 抽一架坠机；V1 保留该机制，未新增多机随机故障模型。
- 为支持“尽量少派无人机”和故障接力，`dynamic` 模式新增 `STANDBY` 状态
  （基地备份，不耗电、不产生虚假飞行轨迹），仅在配置了
  `dynamic.dispatch.initial_active_uavs < n_uav` 时使用；没有单独建模
  起飞能耗/爬升；`STANDBY` 一旦启用或落地后不再二次起飞，属于 V1 简化。
- 为确保测试与补充 demo 能构造“可达 100% 的小图”，`Terrain.generate` 增加了
  可选 `scenario.area_m2` 覆盖；配置缺省时仍走原来的 `rng.uniform(5e6, 8e6)`
  同一行随机数消费，旧基线逐位不变。

---

## 2. 动态协同调度器 V1（`src/uavswarm/dynamic.py`）

### 2.1 任务与可观测输入

- 任务单元有两种：
  - `kind="blocks"`：50 m 块集合（常规搜索任务，沿用 `BlockGrid`）；
  - `kind="cells"`：未覆盖原始格集合（清尾任务，格中心作为自定义航点）。
  每个 `Task` 记录剩余块/格、`owner`、创建时间、上次切换时间、切换次数。
- 块优先级（全部由当前可观测状态计算，确定性、不消耗 `sim.rng`）：

  ```
  rel_prior_b = prior_b / mean(prior[valid])
  value_b     = rel_prior_b * (1 + high_suspicion_bonus * is_high_b)
  eff_b       = exp(-k_smoke * beta_b)            # 与 World.R_eff 一致
  priority_b  = value_b * max(eff_b, min_eff) ^ smoke_weight
  ```

  `is_high_b` 为块中心落在高嫌疑格（先验排序前 5% 有效格，见 §3.2）的标记。
  清理任务使用同公式的逐格版本 `cell_priority_flat` / `cell_eff_flat`。
- 任务/种子效用：

  ```
  decay  = exp(-(w_travel * travel_s + w_service * service_s) / time_scale_s)
  score  = sum(priority_b) * decay * state_factor / (1 + queue_penalty * queued)
  state_factor = 1 - battery_weight * (1 - clip(headroom_frac / margin_ref_frac, 0, 1))
  ```

  `headroom_frac = (battery - return_need - reserve) / battery0`；
  `travel_s` 为到任务最近块/格的直飞时间，`service_s = Σ 6 s / max(eff_b, min_eff)`
  （清理任务每格 2 s）为可解释的服务时间估计（不是精确路径时长）；
  `VERIFY/BROADCAST` 状态再乘 0.6。默认权重：`high_suspicion_bonus=0.8,
  smoke_weight=1.0, travel_weight=0.5, service_weight=0.3, battery_weight=0.5,
  time_scale_s=600, service_time_per_block_s=6, service_time_per_cell_s=2,
  min_eff=0.15, margin_ref_frac=0.25`。每次 assignment/handoff 事件的
  `message` 附带 `value/eff/travel/service/margin/queue/score` 分解，便于解释。
- 任务生成：
  - 块任务：对空闲 UAV 先在无主池中选效用最高且可安全执行的任务；否则按种子
    效用选点，以“优先级优先的连通 BFS”长成任务，块数上限
    `min(ceil(剩余空闲块/在空机数 * task_size_factor), max_task_blocks, 能量余量块数)`，
    默认 `max_task_blocks=120`。
  - 清理任务：块任务池无法再派（空闲块为 0，或块任务因安全余量不可执行）且
    原始覆盖未达标时，先筛出“单格往返 + 电池储备”对该 UAV 仍安全的未覆盖格，
    按近距离优先（`cleanup_travel_tau_s=120 s`）选种子，连通生长最多
    `min(ceil(剩余未覆盖格/在空机数 * cleanup_task_size_factor),
    max_cleanup_cells=60, 能量余量格数)` 个格；每格一个 `(x,y,flat)` 航点，
    飞行中按“最近未覆盖格优先”排序；航点目标格被顺路覆盖时自动跳过。
    任务创建后按安全余量估算收缩；单格都不安全则不创建，交给安全返航逻辑。

### 2.2 事件驱动重规划

| 触发 | 动作 |
|---|---|
| 初始化 / UAV 无航点请求 | 按效用分配块任务或清理任务并发出 `assignment` |
| 核实暂停（`on_candidate_found`，pause 开启） | 释放该机全部任务到池（`release`，块任务与清理任务均支持），清空调度队列与航点，立即尝试把释放任务重分配给其他安全在空机（`assignment`）；UAV 进入 VERIFY 并发 `pause` |
| 核实/广播结束 | `verification`（结果与耗时）与 `resume`；之后按正常请求重新领任务 |
| 疑似目标暂停关闭（`pause_condition=verify_pause_disabled`） | 直接即时记录核实结果、不悬停不停机、不发 pause/resume；仅用于场景消融 |
| 块任务完成/航点耗尽 | 仍有未覆盖块时对同一任务重排之字路径；任务清空则回收 |
| 块任务池无法再派但 raw < 目标 | 从“无主且未被其他清理任务认领”的未覆盖格生成 cell 清理任务；覆盖事件会即时从任务中移除已覆盖格 |
| 无人机故障（`crash_time_s`） | `failure`；其任务（块或清理格）优先按 handoff 直接交给其他在空机（或在无在空候选时启用 STANDBY 备份机），整任务不安全时按安全余量切块/切格分段 `handoff`，其余仍在池中等待接力 |
| RTL（安全余量/电量低/任务完成/无任务） | 释放未完成任务（`release`，达到全图完成后的返航不再重派）、`return_start`；随后 `landed` |
| 定时烟雾变化 | 按圆形区域乘 `factor` 修改 `world.smoke`（上限 0.20），刷新块/格 `eff/priority`，发 `smoke_change` 并重规划 |
| 周期重规划（默认 60 s） | 刷新任务表，分配池中任务，并按防抖规则检查是否值得交接 |
| **达到 dynamic 完成目标** | 仅当原始覆盖率 `covered/valid >= completion.raw_coverage_target`（默认 1.0）时，记录 `t_full`、设置 `mission_complete`、发 `coverage_complete`；在空机随后 RTL，未派出的 `STANDBY` 在基地落地 |

### 2.3 少派无人机与备份

- `dynamic.dispatch.initial_active_uavs` 可设为 `K < n_uav`：按初始种子效用挑选
  最优的 K 架在空，其余进入 `STANDBY`。未派出机不耗电、不移动，不计入
  `metrics.uav_dispatched`，任务完成时在基地落地（`landed`，原因
  `standby_mission_complete`），不伪造搜索轨迹。
- 任务接力/重分配优先复用已在空或可排队的无人机；仅当没有可用在空候选时
  才启用 `STANDBY` 备份机（效用乘 `1 - dispatch_penalty`，默认 0.15）。
  若无任何在空可执行机且仍有未完成工作，`_ensure_capacity` 会按需启用备份机。
- 若在到达时间上限时仍有备份机在空清理，属于 `incomplete_time_limit`；
  不会为了让状态好看而提前伪造完成事件。

### 2.4 返航安全约束（优先级高于覆盖率指标）

- 返航能耗估计（保守，含 1.2 倍安全系数）：

  ```
  return_need_wh(x,y) = dist_to_nearest_base / cruise / 3600
                        * (power_hover_w + power_cruise_w) * return_safety_factor
  reserve_wh = reserve_battery_frac * battery0        # 默认 10%
  ```

- **硬约束**：
  - 块任务/交接前用 `blocks.boustrophedon` 估算“当前位置→任务航点→最近基地”
    的路径能耗（含 1.15 倍服务安全系数），要求
    `battery >= service_need + return_need + reserve`，否则不派新任务；整任务
    不安全时按安全余量切出连通子块（`_assign_partial`），剩余块留作池任务。
  - 清理任务先按“单格直飞 + 单格返航 + 储备”对每个未覆盖格做可行性过滤
    （`_feasible_cleanup_cells`），再对整条最近邻路径估算安全余量；不可行格
    留给余量更足或更近的 UAV；若所有 UAV 都不可安全到达，则不派任务并让
    UAV 安全返航，最终如实记录 `raw_final < 1`，**不为了 100% 覆盖违背硬约束**。
- **飞行中**：每步检查 `battery <= return_need + reserve`，满足即提前
  `return_start`（原因 `return_safety_margin`），不再等待原 15% 固定阈值。
  原 15% 电量阈值仍保留为更晚的兜底（原因 `battery_low`）。
- 正常动态仿真与 demo 中所有返航均满足安全约束，落地电量 > 0；
  测试覆盖低余量拒派、提前 RTL、清理任务不可行不派、落地电量与
  `battery_depleted` 不得出现。

### 2.5 防抖稳定机制（避免频繁改派）

1. **任务黏性**：已分配任务不因普通请求/周期重规划被随意剥夺；只有所有者
   不可用（核实暂停、故障、RTL）或安全约束不足才释放/交接。
2. **重派冷却**：任务被释放后，原机在 `min_reassign_interval_s`（默认 60 s）
   内不会立即收回该任务，优先给其他在空机。
3. **切换门槛与次数上限**：预交接（rollout replan 的中途改派）必须同时满足
   `alt_score > current_score * (1 + switch_margin)`（默认 0.15）、
   距上次切换超过冷却时间、且该任务切换次数 `< max_task_switches`（默认 3）；
   见 `_should_switch`。
4. **队列上限**：每机最多排队 `max_task_queue=2` 个任务，并对已有排队施加
   0.25 的效用折扣，避免把全部接力任务堆到同一架机。

### 2.6 完成目标、真实未完成与 `t_full` 语义

- 配置：`dynamic.completion.raw_coverage_target`，默认 `1.0`（必须全图）。
  判定：`int((world.covered & world.mask).sum()) / int(world.mask.sum()) >=
  raw_coverage_target`（`target=1.0` 时要求全部有效格覆盖）。
- **旧策略不受影响**：`Simulation._check_stop` 中 `region/nearest/random/raster/
  scanonly` 仍执行原 `N_hat*(1-C_w) < stop_eps`；`dynamic` 分支完全不使用
  `N_hat/stop_eps` 判定完成（`C_w` 仅作为参考指标继续记录）。
- **不得假完成**：未达到目标时 `mission_complete=False`，不产生
  `coverage_complete` 事件，`metrics.raw_complete=false`，`metrics.t_full=null`，
  `metrics.completion_status` 为：
  - `complete`：达到 raw 目标；
  - `incomplete_time_limit`：到达 `sim.max_time_s` 仍未达到目标；
  - `incomplete_safety_or_resource_limit`：因能量/安全余量/无安全可行任务等
    原因结束仍未达到目标。
- **完成时间字段**：
  - `t_full`：仅当达到 raw 全图目标时，等于 `coverage_complete` 事件时间；
    未完成时严格为 `null`。
  - `t_all`：原有“全部真实候选点被确认”的时间，**不是**全图覆盖完成时间；
  - `mission_time`：既有“最后一架落地时间”定义；
  - `run_end_t`：仿真结束时 `sim.t`（到达 `max_time_s` 时等于上限）。
  未完成局同时如实输出 `raw_final`、`raw_cells_covered`、`valid_cells_total`。
- **不声称全局最优**：V1 是可解释的滚动启发式，没有求解器、对偶界或最优性证明；
  覆盖率未达 100% 时会如实说明是资源/安全/时间限制，而不是伪造完成。

---

## 3. 共享 Replay JSON 契约 v1

每个文件是一局独立 JSON 对象，UTF-8。导出器 `src/uavswarm/replay.py` 的
`export_replay(...)` 在写文件前调用 `validate_replay(doc)`；写盘格式为顶层键各占
一行、`snapshots`/`events` 每条记录一行，紧凑且可逐行阅读。
最小合法示例见 `docs/replay_v1_example.json`（测试中也会校验）。

### 3.1 顶层字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | int | 必须为 `1` |
| `run_id` | string | 本局唯一标识；默认 `algorithm-s{seed}-shape{NN}-{scenario与world几何哈希8位}`，同配置同种子确定性一致 |
| `label` | string | 人类可读标签 |
| `algorithm` | string | `dynamic` 模式导出为 `"dynamic_v1"`；其他策略为策略名 |
| `scenario` | object | 至少含 `map_id`（如 `shape-03`）、`seed`（int）、`smoke_condition`（`static` 或 `scheduled(N)`）、`pause_condition`（`verify_pause_enabled` / `verify_pause_disabled`）；本导出器额外附 `failure_condition`（`single_crash_at_480s` / `none`）与 `completion_target`（`raw_coverage>=1`） |
| `world` | object | 地图几何，见 §3.2 |
| `snapshots` | array | 按 `t_s` **严格递增**；每帧是一个时间点的真实仿真状态 |
| `events` | array | 按 `t_s` **非递减**；事件按发生顺序记录，同一时刻可有多条 |
| `metrics` | object（可选） | 本局真实汇总指标，均由仿真/调度器统计得出 |

### 3.2 `world` 与坐标约定

- 所有坐标都是**整数格坐标** `[x, y]`，`x` 为列、`y` 为行，范围
  `0 <= x < width_cells`、`0 <= y < height_cells`；格中心对应仿真米制坐标
  `((x+0.5)*cell_size_m, (y+0.5)*cell_size_m)`。
- 本导出器直接使用仿真 20 m 覆盖栅格：`width_cells = height_cells = world.n`，
  `cell_size_m = 20.0`（来自 `scenario.grid_m`）。
- `valid_cells: [[x,y],...]`：地图有效（多边形内）格，行优先排序；
  `high_suspicion`、`smoke_regions`、`coverage_added_cells`、`task_owners[].cells`
  中的格都必须是 `valid_cells` 子集（校验器检查）。
- `high_suspicion: [{id, cells, score}]`：对有效格按先验值降序取前 5%
  （排序选择，平局按格索引，避免并列森林先验把阈值拉低），做 4 邻域连通分量；
  `cells` 为该分量格集合；`score = round(mean(prior[cell]) / mean(prior[valid]), 4)`
  为相对嫌疑均值（>1 表示高于全图平均）。注意：旧 `World.high_mask` 因并列
  阈值问题覆盖 97% 图，仅旧指标使用，**未改动**；回放契约用上述明确定义。

### 3.3 `snapshots` 字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `t_s` | number | 仿真时间（秒），严格递增 |
| `uavs` | array | `[{id:int, x:int, y:int, status:str, battery_pct:number, task_id:str\|null}]`；`status` 取 `search/verify/broadcast/return/landed/crashed/standby`；位置为 `floor(米制坐标/cell_size_m)`；`battery_pct` 为 0–100 的当前电量百分比；`task_id` 为当前执行中（或队首）任务 id，无则 `null` |
| `task_owners` | array | `[{task_id:str, uav_id:int, cells:[[x,y],...]}]`；仅列出当前有 owner 且仍有未完成内容的 task；`cells` 对块任务为该任务 50 m 块映射的 20 m 有效格，对清理任务为尚未覆盖的原始格；基线策略无任务表时导出 `region-{uid}` |
| `coverage_added_cells` | array | 自上一帧以来**新增**覆盖的格 `[[x,y],...]`；首帧为空；浏览器累计各帧即可重建完整覆盖集合（导出与真实 `world.covered` 逐格一致，测试核对） |
| `smoke_regions` | array | `[{id:str, cells:[[x,y],...], intensity:number}]`；当前烟雾 `beta >= 0.008`（与 `World.smoke_level` 的 1 级阈值一致）的 4 邻域连通分量，`intensity` 为分量内 `beta` 均值（4 位小数）；烟雾变化后下一帧自动反映 |

首帧在 `t=0`（初始化分配后），末帧在仿真结束时补拍；`t_s` 不强制对齐固定网格，
记录间隔由导出参数 `snapshot_every_s` 决定（默认 20 s，CLI/demo 用 40 s）。

### 3.4 `events` 字段与类型

每条事件：`t_s`（number）、`type`（string）、`message`（string，人类可读原因/分解，
不保证机器可解析），以及按类型出现的可选字段 `uav_id` / `task_id` /
`from_uav_id` / `to_uav_id`。事件类型至少覆盖：

| type | 必要/常见字段 | 语义 |
|---|---|---|
| `assignment` | `uav_id`, `task_id` | 任务从池或新建分配给无人机（含核实恢复后重新领任务、块任务/清理任务） |
| `release` | `uav_id`, `task_id` | 无人机放弃未完成任务并回到池（核实暂停、RTL 返航等） |
| `handoff` | `from_uav_id`, `to_uav_id`, `task_id` | 任务所有权直接转交（故障接力、重规划满足切换门槛的交接、分段切块/切格接力） |
| `pause` | `uav_id` | 进入核实悬停（仅 `verify_pause_enabled`） |
| `resume` | `uav_id` | 核实/广播结束恢复 SEARCH 可用 |
| `smoke_change` | — | 定时烟雾扰动生效并触发重规划；`message` 记录中心、半径、倍数、影响格数 |
| `verification` | `uav_id` | 核实完成（真实/假点/暂停关闭时的即时核实） |
| `failure` | `uav_id` | 无人机坠机失效；随后通常紧跟 `handoff`/`release` |
| `return_start` | `uav_id` | 切换 RTL；`message` 记录 `reason=`（`battery_low` / `return_safety_margin` / `mission_complete` / `no_work`）与当时电量、预计返航能耗 |
| `landed` | `uav_id` | 落地（`rtl` / `standby_mission_complete` / `battery_depleted`）；正常 V1 不应出现 `battery_depleted` |
| `coverage_complete` | — | **仅当 dynamic 达到原始覆盖目标时发出**；`message` 记录 `raw_coverage=xx% (covered/valid); target=xx%; C_w=xx%`。未达到全图目标的回放中不得出现该事件 |

### 3.5 `metrics`（可选，本导出器内容）

导出器写入真实标量：`auc_c, auc_cw, cw_final, raw_final, confirmed, n_real,
t_first, t_half, t_all, t90_cw, mission_time, verify_time_total,
raw_coverage_target, raw_complete, t_full, completion_status, run_end_t,
raw_cells_covered, valid_cells_total, uav_total, uav_dispatched, tasks_created,
assignments, releases, handoffs, pauses, resumes, failures, smoke_changes,
replans, cleanup_tasks, snapshots, events, event_counts`。
不含序列数组；demo 目录的 `manifest.json` 原样保存这些真实值，绝不并入正式汇总。

- `raw_final`：仿真结束时 `world.covered / valid_cells`，未完成局如实小于 1。
- `raw_coverage_target`：dynamic 为配置目标（默认 1.0）；旧基线为 `null`。
- `raw_complete`：dynamic 是否达到 raw 目标（等价于存在唯一 `coverage_complete`）；
  旧基线为 raw 是否恰好 100%（不改变旧停止语义）。
- `t_full`：达到 raw 目标的时间（等于 `coverage_complete.t_s`）；未完成严格为 `null`。
- `completion_status`：`complete` / `incomplete_time_limit` /
  `incomplete_safety_or_resource_limit`；旧基线为 `legacy_weighted_stop`。
- `run_end_t`：仿真结束时的 `sim.t`；`mission_time` 仍是最后一架落地时间。
- `t_all`：全部真实候选点被确认的时间（与地图覆盖完成不是同一概念）。

### 3.6 校验

`uavswarm.replay.validate_replay(doc)`（失败抛 `ReplayValidationError`）检查：
顶层/嵌套必需字段与类型、`schema_version==1`、坐标整数且不越界且属于
`valid_cells`、快照 `t_s` 严格递增、事件 `t_s` 非递减、事件类型在允许集合内、
`task_owners.uav_id` 出现在该帧 `uavs` 中、handoff/assignment/release/pause 等
必要字段齐全、`battery_pct` 在 0–100。测试覆盖正例（含 `docs/replay_v1_example.json`）
与缺字段、乱序、未知事件、越界、handoff 缺字段等反例；另核对回放累计覆盖重算的
`C_w`/`raw_final` 与 `metrics` 一致、末帧 UAV 状态与仿真一致、事件与仿真事件逐条
一致、未完成局无 `coverage_complete` 且 `t_full=null`、小图完成局在 raw 100%
后才出现唯一 `coverage_complete`。

### 3.7 最小例子（`docs/replay_v1_example.json`）

> 仅用于展示契约字段，是手工构造的最小示例，不是实验数据。

```json
{
  "schema_version": 1,
  "run_id": "demo-example-seed0-shape00",
  "label": "Replay JSON v1 最小契约示例（仅用于说明字段，不是实验数据）",
  "algorithm": "dynamic_v1",
  "scenario": {
    "map_id": "shape-00",
    "seed": 0,
    "smoke_condition": "static",
    "pause_condition": "verify_pause_enabled",
    "failure_condition": "single_crash_at_3s",
    "completion_target": "raw_coverage>=1"
  },
  "world": {
    "width_cells": 2,
    "height_cells": 1,
    "cell_size_m": 50.0,
    "valid_cells": [[0, 0], [1, 0]],
    "high_suspicion": [
      {"id": "hs0", "cells": [[1, 0]], "score": 2.5}
    ]
  },
  "snapshots": [
    {
      "t_s": 0.0,
      "uavs": [
        {"id": 0, "x": 0, "y": 0, "status": "search", "battery_pct": 100.0, "task_id": "T0001"},
        {"id": 1, "x": 1, "y": 0, "status": "search", "battery_pct": 100.0, "task_id": "T0002"}
      ],
      "task_owners": [
        {"task_id": "T0001", "uav_id": 0, "cells": [[0, 0]]},
        {"task_id": "T0002", "uav_id": 1, "cells": [[1, 0]]}
      ],
      "coverage_added_cells": [],
      "smoke_regions": [
        {"id": "smoke0", "cells": [[1, 0]], "intensity": 0.05}
      ]
    },
    {
      "t_s": 5.0,
      "uavs": [
        {"id": 0, "x": 0, "y": 0, "status": "landed", "battery_pct": 70.0, "task_id": null},
        {"id": 1, "x": 1, "y": 0, "status": "crashed", "battery_pct": 50.0, "task_id": null}
      ],
      "task_owners": [],
      "coverage_added_cells": [[0, 0], [1, 0]],
      "smoke_regions": [
        {"id": "smoke0", "cells": [[1, 0]], "intensity": 0.05}
      ]
    }
  ],
  "events": [
    {"t_s": 0.0, "type": "assignment", "uav_id": 0, "task_id": "T0001", "message": "new_task:init; blocks=1"},
    {"t_s": 0.0, "type": "assignment", "uav_id": 1, "task_id": "T0002", "message": "new_task:init; blocks=1"},
    {"t_s": 1.0, "type": "pause", "uav_id": 0, "message": "verify_pause cid=1 s=0.800 timer=20.0s"},
    {"t_s": 1.2, "type": "verification", "uav_id": 0, "message": "cid=1 verdict=real verify_time=2.00s"},
    {"t_s": 1.4, "type": "resume", "uav_id": 0, "message": "after_broadcast"},
    {"t_s": 1.5, "type": "release", "uav_id": 0, "task_id": "T0001", "message": "verify_pause; cells=1"},
    {"t_s": 1.6, "type": "assignment", "uav_id": 0, "task_id": "T0001", "message": "reassign_pool; cells=1"},
    {"t_s": 2.0, "type": "smoke_change", "message": "t=2s center=(50,25)m radius=50m factor=1.20 cells=1; replan"},
    {"t_s": 3.0, "type": "failure", "uav_id": 1, "message": "uav_failure at t=3.0s; owned_tasks=1"},
    {"t_s": 3.1, "type": "handoff", "task_id": "T0002", "from_uav_id": 1, "to_uav_id": 0, "message": "failure_relay; blocks=1"},
    {"t_s": 4.8, "type": "coverage_complete", "message": "raw_coverage=100.00% (2/2); target=100.00%; C_w=100.00%"},
    {"t_s": 4.9, "type": "return_start", "uav_id": 0, "message": "reason=mission_complete; battery=84.00Wh (70.0%); return_need=0.10Wh"},
    {"t_s": 5.0, "type": "landed", "uav_id": 0, "message": "reason=rtl; battery=84.00Wh (70.0%)"}
  ],
  "metrics": {
    "cw_final": 1.0, "raw_final": 1.0,
    "raw_coverage_target": 1.0, "raw_complete": true,
    "t_full": 4.8, "completion_status": "complete",
    "raw_cells_covered": 2, "valid_cells_total": 2,
    "confirmed": 1, "n_real": 1, "mission_time": 5.0,
    "uav_total": 2, "uav_dispatched": 2,
    "handoffs": 1, "failures": 1, "smoke_changes": 1,
    "snapshots": 2, "events": 13
  }
}
```

---

## 4. Demo 回放（仅演示，不混入正式汇总）

目录：`uav_swarm/experiments/demo_dynamic_v1/`；生成脚本：`uav_swarm/export_demo_replays.py`；
清单：`manifest.json`；说明：`README.md`。四局均为真实仿真，快照 40 s，
由 `export_replay` 导出并逐文件 `validate_replay` 通过：

| 文件 | 场景 | seed | 快照/事件 | raw 终值 | 全图 100% 完成 | `t_full` | 完成状态/说明 |
|---|---|---:|---|---:|---|---|---|
| `replays/demo1_no_pause.json` | pause off、无故障、静态烟雾（5–8 km² 默认图） | 1000 | 46 / 174 | 97.76% | **否** | null | `incomplete_safety_or_resource_limit`：12 架安全落地，残余格在重烟区且不满足返航安全余量；无 `coverage_complete` |
| `replays/demo2_verify_pause.json` | pause on、无故障、静态烟雾（5–8 km² 默认图） | 1000 | 47 / 269 | 96.88% | **否** | null | `incomplete_safety_or_resource_limit`：20 次核实暂停、真实释放/重分配，12 架安全落地；无 `coverage_complete` |
| `replays/demo3_failure_relay_smoke.json` | pause on、480 s 故障、240 s 烟雾变化、初始 10/12 架（5–8 km² 默认图） | 1001 | 54 / 225 | 94.29% | **否** | null | `incomplete_time_limit`：`run_end_t=2100 s`，1 架 CRASHED、9 架已落地、2 架仍清理；handoff/smoke_change 真实记录，无 `coverage_complete` |
| `replays/demo4_small_map_full_coverage.json` | 补充小图（约 1.2 km²，`scenario.area_m2=1.2e6`）、pause on、无故障、静态烟雾 | 1000 | 21 / 244 | 100.00% | **是** | 702.0 s | `complete`：达到原始 100% 后发唯一 `coverage_complete`，随后安全返航落地（`run_end_t=796 s`） |

- **明确区分**：demo1/2/3 **未完成全图**（受电池安全余量/时间上限限制），
  不出现 `coverage_complete`，`t_full=null`；demo4 为补充的小图可达场景，
  是唯一全图完成局。四局事件类型并集覆盖契约要求的 11 种。
- 此前的旧 demo 在加权阈值 ~94.7% 就发 `coverage_complete`，本轮已按新目标
  真实重跑并修正；demo 数据不写入 `exp01`–`exp03`，也不进入正式汇总统计；
  demo4 的小图不与正式 5–8 km² 地图均值比较。

---

## 5. 配置与运行命令

`uav_swarm/configs/exp04_dynamic.yaml` 新增/明确：
`completion.raw_coverage_target: 1.0`（默认全图），其余调度/安全/清理参数与
代码默认值一致；旧 `platform.yaml`、`exp01`–`exp03` 配置未修改。
`scenario.area_m2` 为可选覆盖（仅测试小图 / 补充 demo4 使用，默认不设置）。

```powershell
cd D:\xunihuanjing\uav_swarm
. ..\tools\project-env.ps1

# 单局导出 Replay JSON v1
& ..\venv\Scripts\python.exe export_replay.py `
  --config configs\platform.yaml --override configs\exp04_dynamic.yaml `
  --policy dynamic --seed 1000 --label "dynamic seed 1000" `
  --snapshot-every 40 --out ..\cache\tmp\one_replay.json

# 重新生成 4 局 demo（3 局原演示 + 1 局补充小图全图完成）
& ..\venv\Scripts\python.exe export_demo_replays.py

# 单局动态运行（无回放；Windows GBK 控制台建议先设 UTF-8 输出）
$env:PYTHONIOENCODING = "utf-8"
& ..\venv\Scripts\python.exe run_experiment.py `
  --config configs\platform.yaml --override configs\exp04_dynamic.yaml `
  --mode single --seed 1000 --policy dynamic --out ..\cache\tmp\single_dynamic
```

`run.py` 的批量默认策略仍是原来的五种基线；需要时可用
`--policies region,nearest,dynamic` 显式追加，不会悄悄改变旧批量输出行。

## 6. 自动化测试与运行证据

测试仅在仓库 `cache/` 下使用临时/Matplotlib/字节码缓存目录，不写 C 盘、不装包。

```powershell
cd D:\xunihuanjing
. .\tools\project-env.ps1
& .\venv\Scripts\python.exe -m unittest discover -s uav_swarm\tests -p "test_*.py" -v
```

结果（本机真实运行）：`Ran 18 tests ... OK`：

- `test_exp03_baseline.py`（既有测试，未改动，2 项）：seed 1000 的 `region`、
  `nearest` 仍与 `experiments/exp03_region/data/runs.csv` 的 AUC_c、确认人数、
  首确认时间、`t_all` 语义在 1e-6 容差内一致；旧策略 `summarize` 不出现
  `raw_complete`/`t_full` 等 dynamic 字段，逐位保持旧行为。
- `test_dynamic_v1.py`（10 项）：同场景可复现、任务块归属一致且无重叠、
  核实暂停释放并重分配、480 s 故障触发 handoff、10/12 初始在空与备份机行为、
  低余量拒派/`return_safety_margin` 提前返航且落地电量>0、正常局无
  `battery_depleted`、防抖 `_should_switch` 与多次烟雾变化下切换上限、
  **raw 未全覆盖时不误报完成**（含旧 `C_w` 超过 0.947 但 raw=0.978<1 的安全受限局，
  以及 120 s 时间上限局：均无 `coverage_complete`、`t_full=null`）、
  **可完成小图（1.2 km²）raw 达到 100% 后才完成**（唯一 `coverage_complete`，
  `t_s == t_full`，message 为 `raw_coverage=100.00%`，清理任务实际执行）、
  旧策略仍可运行且不产生动态对象。
- `test_replay_v1.py`（6 项）：回放累计覆盖与真实 `world.covered` 逐格一致且重算
  `C_w`/`raw_final` 与 metrics 一致、末帧 UAV 位置/状态/电量一致、事件逐条一致、
  未完成局无 `coverage_complete` 且 `t_full=null`、小图完成局 raw 100% 与唯一
  `coverage_complete` 一致、同场景导出完全一致、记录器不改变旧基线指标与字段、
  示例与反例校验、demo 四局契约合法/事件类型覆盖 11 种/manifest 与回放完成
  状态一致且同时保留完成局与未完成局。

设计限制/未完成项（如实列出，不伪造指标）：

1. 调度器是启发式滚动重规划，没有全局最优性证明或可验证下界；后续若要比较
   “最优”需要独立建模/求解器验证。
2. 默认 5–8 km² 地图 + 120 Wh 电池 + 2100 s 时限下，重烟区残余格可能因
   返航安全余量不足或时间上限而无法 100% 覆盖；三局默认规模 demo 均如此，
   已如实标记为 incomplete 且未发 `coverage_complete`。小图 demo4 证明
   可达时会在 raw 100% 后正确完成。
3. 烟雾随时间变化仅支持确定性的圆形区域乘倍率计划（`smoke_changes`），不是
   真实风场/火势动力学；默认关闭。
4. 故障模型仍沿用原有“在 `crash_time_s` 随机抽一架”的单机故障；V1 不做故障
   概率分布或维修/重新起飞建模。`STANDBY` 备份机可启用但落地后不可再起飞。
5. 任务路径/能耗估计用 `boustrophedon` 与每块/格 30 m 的保守估计，不是精确
   飞行动力学积分；返航安全通过安全系数与硬余量约束保证，未做形式化可达性证明。
6. 清理任务按未覆盖格中心飞行、最近邻排序；残余格非常分散且电量临近储备时，
   即使还有少量时间也会优先安全返航，因此不承诺所有地图都能 100% 完成。
7. `random` 基线使用 `np.random.shuffle` 全局随机数，原本就不可逐位复现；为不改变
   旧基线，本次未修复该历史行为，确定性回归以 `region`/`nearest` 为准。
8. 旧正式实验记录、旧前端、`docs/06` 等既有文件均未改动；demo 数据单独存放。
