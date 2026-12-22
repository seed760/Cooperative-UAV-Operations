# demo_dynamic_v1：动态协同调度 V1 演示回放（仅 demo）

> **重要：本目录不是正式实验汇总，`replays/` 与 `manifest.json` 中的指标
> 不得并入 `exp01_baseline`、`exp02_random`、`exp03_region` 的
> `runs.csv` / `runs.json` 或正式报告均值。** 既有正式实验记录未被修改。

本目录由 `uav_swarm/export_demo_replays.py` 调用真实仿真内核与
Replay JSON v1 导出器生成，每局都是独立 JSON 对象，导出后经
`uavswarm.replay.validate_replay` 校验。协议见
`docs/07_动态协同调度V1与Replay契约.md`。

本轮按新完成目标重跑：`dynamic` 默认要求 **原始覆盖
`world.covered / valid_cells` 达到 100%** 才发 `coverage_complete`；
未达到目标时不发该事件，且 `metrics.t_full = null`、`raw_complete = false`，
只如实记录 `raw_final`、`completion_status`、`run_end_t` 与真实返航结果。
旧 `N_hat*(1-C_w) < stop_eps` 加权完成条件只保留给旧基线策略，不用于
`dynamic` 的完成判定。

## 回放与全图完成状态

| 文件 | 场景 | 种子 | 快照/事件 | 原始覆盖终值 | 全图 100% 完成 | `t_full` | 状态说明 |
|---|---|---:|---|---:|---|---|---|---|
| `replays/demo1_no_pause.json` | 核实暂停关闭、无故障、静态烟雾 | 1000 | 46 / 174 | 97.76% | 否 | null | **安全/资源受限未完成**：剩余格集中在重烟区，受返航硬余量约束不冒险；12 架全部安全落地（无 `coverage_complete`） |
| `replays/demo2_verify_pause.json` | 核实暂停开启、无故障、静态烟雾 | 1000 | 47 / 269 | 96.88% | 否 | null | **安全/资源受限未完成**：20 次核实暂停、真实释放/重分配；12 架全部安全落地（无 `coverage_complete`） |
| `replays/demo3_failure_relay_smoke.json` | 核实暂停开启、480 s 单机故障、240 s 烟雾变化、初始 10/12 架在空 | 1001 | 54 / 225 | 94.29% | 否 | null | **时间上限（`run_end_t=2100 s`）未完成**：1 架故障 CRASHED、9 架已落地、2 架备份机仍在清理残余格；handoff/smoke_change 均真实记录（无 `coverage_complete`） |
| `replays/demo4_small_map_full_coverage.json` | 补充小图（约 1.2 km²）、核实暂停开启、无故障、静态烟雾 | 1000 | 21 / 244 | 100.00% | **是** | 702.0 s | **全图完成**：达到原始覆盖 100% 后才发唯一一次 `coverage_complete`，随后安全返航落地 |

> 说明：demo1–3 是默认 5–8 km² 正式规模地图上的三局演示。改用全图目标后，
> 它们**不再声称完成**：demo1/2 因电池安全余量限制未完成，demo3 因 2100 s
> 时间上限未完成；`t_full` 均为 `null`。demo4 是为演示“可达全图 100% 才完成”
> 补充的小图真实仿真，地图面积由可选 `scenario.area_m2` 指定，
> **不与正式 5–8 km² 地图均值比较**。四局事件类型并集覆盖契约要求的 11 种
> （`coverage_complete` 仅出现在 demo4；demo1–3 不包含该事件）。

## 真实仿真指标（来自 `manifest.json`，非正式汇总）

| 文件 | C_w 终值 | 原始覆盖终值 | 确认目标 | `t_full`/s | `run_end_t`/s | 派出/总机数 | 故障 | 交接 | 清理任务 | 完成状态 |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---|
| demo1 | 98.39% | 97.76% | 12/12 | null | 1770 | 12/12 | 0 | 3 | 54 | incomplete_safety_or_resource_limit |
| demo2 | 97.72% | 96.88% | 12/12 | null | 1826 | 12/12 | 0 | 8 | 57 | incomplete_safety_or_resource_limit |
| demo3 | 96.53% | 94.29% | 11/12 | null | 2100 | 12/12 | 1 | 6 | 13 | incomplete_time_limit |
| demo4 | 100.00% | 100.00% | 12/12 | 702 | 796 | 12/12 | 0 | 3 | 63 | complete |

- `t_full` 仅在 `raw_complete=true` 时等于唯一 `coverage_complete` 事件时间；
  未完成局 `t_full=null`，不使用 `mission_time`（末次落地时间）或 `t_all`
  （全员确认时间）冒充全图完成时间。
- `run_end_t` 是仿真结束时的 `sim.t`（demo3 到达 2100 s 上限时仍有 2 架在空）；
  `mission_time` 仍沿用既有“最后一架落地时间”定义（demo3 为 1864 s）。
- `manifest.json` 中每局都有 `full_map_completed`、`completion_status`、`t_full`、
  `raw_final`、`raw_coverage_target` 与真实 `metrics`；可据此区分全图完成局与
  安全/资源/时间受限未完成局。

## 重新生成

在 `D:\xunihuanjing\uav_swarm` 下：

```powershell
& D:\xunihuanjing\venv\Scripts\python.exe export_demo_replays.py
```

只使用仓库现有 `venv`，不安装依赖；Python 临时/缓存目录已指向仓库
`cache/`。回放快照间隔为 40 s，可在脚本顶部 `SNAPSHOT_EVERY_S` 调整。
