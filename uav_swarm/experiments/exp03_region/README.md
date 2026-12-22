# 实验三：A2 区域认领 + 条带扫掠

32 张随机灾区 × 5 种策略 = 160 局，总耗时约 3 分钟（含 16 宫格与视频）。

## 运行

```powershell
cd D:\xunihuanjing\uav_swarm
& D:\xunihuanjing\venv\Scripts\python.exe run_experiment.py `
  --config configs/platform.yaml --override configs/exp03_region.yaml `
  --mode batch --n-maps 32 --video
```

## 结果（32 局均值）

| 策略 | AUC_c | 确认 | 首次 / s | 全确认 / s | T90 / s | 达标 |
|---|---|---|---|---|---|---|
| A2：区域认领 | 9.06 | 11.28 | 89 | 909 | 976 | 30/32 |
| 最近优先 | 8.94 | 11.50 | 79 | 981 | 1036 | 31/32 |
| 随机认领 | 8.19 | 11.03 | 100 | 1243 | 1334 | 31/32 |
| 条带扫掠 | 4.41 | 5.19 | 94 | — | — | 0/32 |
| 只扫不核 | 0.00 | 0.00 | — | — | 1064 | 20/32 |

## 目录

```
exp03_region/
├─ config/          参数快照
├─ data/
│  ├─ runs.csv      每局指标
│  ├─ runs.json     每局指标 + 曲线
│  ├─ summary.json  按策略聚合
│  └─ metrics.json  单局示例
├─ figures/
│  ├─ coverage_confirmed.png   C_w 与救人曲线
│  ├─ summary_bars.png         AUC / 确认 / 首次 / 时长
│  ├─ t90_bars.png             T90
│  ├─ example_map.png          示例地图与航迹
│  ├─ snapshots.png            三时刻快照
│  ├─ example_search.gif       单局动画
│  └─ grid16.gif               16 张形状同时跑
└─ videos/
   ├─ overview.mp4             整场 60 s
   └─ event_slow.mp4           首次确认前后 60 s 慢放
```

详细分析见 `docs\05_实验三_A2区域协同.md`。
