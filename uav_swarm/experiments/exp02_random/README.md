# 实验二：随机灾区下的协同搜索（A 版）

## 目的

在 30 张**没见过的随机地图**上，验证 A（先验效用 + 任务认领 + 动态补位），
并与最近优先、随机、栅格扫掠、只扫不核四个基线对比。

## 运行

```powershell
cd D:\xunihuanjing\uav_swarm
& D:\xunihuanjing\venv\Scripts\python.exe run_experiment.py `
  --config configs/platform.yaml --override configs/exp02_random.yaml `
  --mode batch --n-maps 30
```

## 结果（30 局均值）

| 策略 | AUC | C_w | T90 / s | 达标 | 确认 | 任务时长 / s |
|---|---|---|---|---|---|---|
| A：先验效用 | 0.753 | 0.900 | 1178 | 30/30 | 10.5 | 1352 |
| 最近优先 | 0.696 | 0.898 | 1135 | 26/30 | 10.5 | 1367 |
| 随机搜索 | 0.606 | 0.821 | 1416 | 2/30 | 9.8 | 1899 |
| 栅格扫掠 | 0.646 | 0.877 | 1515 | 18/30 | 10.5 | 1777 |
| 只扫不核 | 0.768 | 0.900 | 1065 | 29/30 | 0 | 1260 |

**核实代价**：平均 17.8 次核实，其中假点 7.2 次；全队核实 741 s，平均每架 62 s，
占任务时长 4.6%，换回 10.5 个确认。

## 文件

```
exp02_random/
├─ config/                     本次参数快照
│  ├─ platform.yaml
│  └─ exp02_random.yaml
├─ results/
│  ├─ runs.csv / runs.json     每局指标
│  ├─ summary.json             按策略聚合
│  ├─ coverage_curves.png      加权覆盖率曲线
│  ├─ summary_bars.png         AUC / 覆盖 / 确认 / 时长
│  ├─ t90_bars.png             T90 对比
│  ├─ example_map.png          一张真实地图的航迹
│  └─ example_search.gif       搜索过程动画
└─ README.md
```

详细分析见 `docs\04_实验二_随机地图协同搜索.md`。
