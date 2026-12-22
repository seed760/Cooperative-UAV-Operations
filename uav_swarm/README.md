# 灾害搜救下无人机集群协同搜索（课程设计一）

A2 版：**16 张手工灾区形状 + 区域认领 + 条带扫掠 + 搜索—核实—引导**。
纯仿真，没有硬件。

## 快速开始

```powershell
cd D:\xunihuanjing\uav_swarm

# 单局（带 GIF）
& D:\xunihuanjing\venv\Scripts\python.exe run_experiment.py `
  --config configs/platform.yaml --override configs/exp03_region.yaml `
  --mode single --seed 1000 --policy region --gif

# 批量（32 张图 × 5 策略，含 16 宫格与视频，约 3 分钟）
& D:\xunihuanjing\venv\Scripts\python.exe run_experiment.py `
  --config configs/platform.yaml --override configs/exp03_region.yaml `
  --mode batch --n-maps 32 --video
```

## 目录

```
uav_swarm/
├─ configs/
│  ├─ platform.yaml          唯一参数源（含 N_hat / stop_eps / lane_step）
│  └─ exp03_region.yaml      实验三覆盖配置
├─ src/uavswarm/
│  ├─ shapes.py              16 张手工灾区形状
│  ├─ terrain.py             不规则居民区、弯曲道路、烟雾、基地、候选点
│  ├─ blocks.py              50 m 块、先验种子分区、测地 BFS、条带扫掠
│  ├─ world.py               覆盖、候选揭示、R_eff、加权覆盖
│  ├─ uav.py                 搜索/核实/广播/返航/坠机
│  ├─ policy.py              5 种策略
│  ├─ sim.py                 主循环、区域分配、补位、停止
│  ├─ metrics.py             AUC_c、T90、确认时间
│  ├─ viz.py                 地图、快照、曲线、GIF
│  ├─ video.py               MP4（overview / event）
│  └─ run.py                 单局 / 批量入口
├─ run_experiment.py
├─ experiments/exp03_region/ 配置快照、data、figures、videos
└─ README.md
```

## A2 结果（32 张随机地图）

| 策略 | AUC_c | 最终确认 | 首次确认 | 全确认 | T90 | 达标 |
|---|---|---|---|---|---|---|
| **A2：区域认领** | **9.06** | 11.28 | 89 s | **909 s** | **976 s** | 30/32 |
| 最近优先 | 8.94 | 11.50 | 79 s | 981 s | 1036 s | 31/32 |
| 随机认领 | 8.19 | 11.03 | 100 s | 1243 s | 1334 s | 31/32 |
| 条带扫掠 | 4.41 | 5.19 | 94 s | — | — | 0/32 |
| 只扫不核 | 0.00 | 0.00 | — | — | 1064 s | 20/32 |

结论：A2 的 AUC_c 最高，全部 12 人确认平均快 72 s（比最近优先）／334 s（比随机）；
只扫不核确认 0，说明核实是必要成本（3.6% 时间换 11 人）。

## 关键参数

- 地图：16 张手工形状，5–8 km²，内部随机
- 机队：12 架，3 个外围随机基地，120 Wh ≈ 33 min
- 候选点：12 真 + 8 假，扫到才揭示
- 烟雾：`R_eff = 56·exp(-7.7β)`
- 核实：`t = 8 + 44·exp(-(s-0.5)²/(2·0.18²)) + 300β`
- 停止：`N̂(1-C_w) < 0.8`，`N̂=15` 可调
- 指标：`AUC_c`（主）、T90、全确认时间

## 文档

- `docs\01_总体实现方案.md`：需求、目标函数、区域规则
- `docs\05_实验三_A2区域协同.md`：结果与分析
- `docs\04_实验二_随机地图协同搜索.md`：A1 历史记录
- `docs\00_项目文件地图.md`：每个文件是干什么的
