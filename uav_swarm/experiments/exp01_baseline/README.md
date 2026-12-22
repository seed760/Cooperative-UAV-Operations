# 实验一：之字形基线覆盖

## 目的

跑通"地图 → 飞机 → 覆盖 → 检测 → 指标 → 出图"的完整链路，得到后续实验的对比基线。

## 运行

```powershell
cd D:\xunihuanjing\uav_swarm
& D:\xunihuanjing\venv\Scripts\python.exe run_experiment.py `
    --config configs/platform.yaml `
    --override configs/exp01_baseline.yaml `
    --gif
```

## 结果（种子 42）

| 指标 | 数值 |
|---|---|
| 覆盖率 | 100.0 %（208.0 s） |
| 发现目标 | 5 / 10（50.0 %） |
| T50 | 145.5 s |
| T90 | 未达到 |
| 总航程 | 12.21 km |
| 总能耗 | 74.8 Wh（剩余 86.2 %） |
| 仿真耗时 | 0.06 s |

## 文件

```
exp01_baseline\
├─ config\               本次运行的参数快照
│  ├─ platform.yaml
│  └─ exp01_baseline.yaml
├─ results\
│  ├─ map_paths.png          航迹 + 目标发现情况
│  ├─ coverage_curve.png     覆盖率 / 发现率曲线
│  ├─ detection_timeline.png 每个目标的发现时刻
│  ├─ search.gif             搜索过程动画
│  ├─ metrics.json           全部指标
│  └─ summary.txt            终端摘要
└─ README.md
```

## 结论

覆盖 100% 只用了 13.8% 的电量，但漏了一半目标。
**瓶颈不是"搜不完"，而是"看不见"**：单次飞越只有一次判定机会，且扫完就返航、没有复搜。

详细分析见 `docs\02_实验一_基线实验.md`。
