# 灾害搜救下无人机集群协同搜索（课程设计一）

[课程设计演示与讲稿](../frontend/course.html)可直接双击打开。第 1 至 11 页回顾旧课件 V3（这里称 v0.3）至 v1.3，后续保留至 v2.5。左右键翻页，N 查看讲稿，M 打开目录，F 全屏。底栏蓝色链接在新标签页打开本页实验，关闭标签页即可回到原进度。

单独复制 course.html 可放映全部幻灯片。要切换到各个前端页面，从项目根目录使用项目虚拟环境运行 `python -B frontend/course/build.py --pack`，把 `cache/课程设计-离线演示.zip` 整包解压后打开 course.html。脚本会从原实验记录生成实验三的离线副本 exp03.html，并复核演示数据。改动对比页后先运行 `python -B frontend/compare/build.py`。逐页讲稿在 `frontend/course/deck.html`，变更实验后需同步复核。

[首页全图耗时拆解](../frontend/index.html#timing)覆盖 v1.1 至 v2.5 的 14 个调度版本。沿用实验 07 的 16 张历史地图与 192 组条件。可在本目录运行 `python -B extend_comparison_v20_v25.py --workers 6` 补跑 v2 系列，再运行 `python -B ../frontend/compare/build.py` 重建离线页。中断后可加 `--resume`。6 和 12 架时，v2.0、v2.1 实跑并沿用 v1.9 的接力规则，v2.3 至 v2.5 按策略回退，归档显式引用 v2.2。各版学习决策请选 9 架查看，独立测试见各实验报告。

v2.5.0 让 LightGBM 校正单区工时，起飞前和飞行中都能移动责任区边界。[离线回放与散点图](../frontend/learned.html#pareto)收录 196 个场景。[实验 19 报告](../docs/24_v2.5.md)拆开规则调区、仅开局学习、仅途中学习和两处学习，讲解单区估得更准但全队未稳定提速的原因。策略名为 `dynamic_v25`，配置为 `configs/exp19_dynamic_v25.yaml`。运行只需现有仿真环境，重新训练需要 LightGBM。

v2.4.0 学习相对 v2.2 的全图节省与重点等待变化，用七组模型间的分歧筛选换案。[离线帕累托图](../frontend/learned.html#pareto)保留历史场景并加入 64 组新测试，可逐步加回筛选规则、查看错过的双优方案。[实验 18 报告](../docs/23_v2.4.md)说明为什么新测试全部保留了原案，以及怎样复跑。策略名为 `dynamic_v24`，配置为 `configs/exp18_dynamic_v24.yaml`。

v2.3.0 使用 LightGBM 在起飞前挑选整队分区与航线，起飞后沿用 v2.2 的动态规则。[离线实验页](../frontend/learned.html)可回放两局 U 形演示，并查看 64 组独立测试的全部候选预测与实测。[学习报告和复现步骤](../docs/22_v2.3.md)说明为什么保留 v2.2 作基准。策略名为 `dynamic_v23`，配置为 `configs/exp17_dynamic_v23.yaml`。仅训练需要额外依赖，推理使用随仓库提供的数值树。

v2.2.0 从起飞时分配全图责任区，按重点格等待预算选扫线，途中调整邻区边界。[双击离线回放](../frontend/global.html)可同步对照 v1.9 和五档 v2.2 策略，并按地图、烟雾与停机筛选 64 组新场景。[实验 16 报告](../docs/21_v2.2.md)解释求解过程、消融结果与复跑方法。策略名为 `dynamic_v22`，配置为 `configs/exp16_dynamic_v22.yaml`。

v2.1.0 同时估计搜完与返航收益。[实验 15 的四策略对照和楔形图复盘](../docs/19_双目标接力与返航验证.md)包含新地图的结果、局限和复跑方法。策略名为 `dynamic_v21`，配置文件为 `configs/exp15_dynamic_v21.yaml`。

v2.0.0 在 v1.9 的接力候选上学习整局收益。[实验 14 报告与复跑方法](../docs/18_学习接力与整局验证.md)记录了训练数据、独立测试和返航代价。9 架以外沿用 v1.9 的接力选择。

v1.7.0 的[单区覆盖实验室](../frontend/fill_lab.html)支持离线双击打开。先看「出口的代价」，再读[五种填补方式与精确解](../docs/15_单区域覆盖与出口选择.md)。实验 11 复用 v1.6 的 222 个仿真派工快照，单独研究单机覆盖。多机对比仍可从[算法对比页](../frontend/index.html)进入。

双击 [实验 07 离线对比页](../frontend/index.html)，可对比 v1.1.0、v1.2.0 和 v1.3.0 的 192 组同图实验。下方的 U 形地图支持按 2 秒步长拖动三版航迹，还能只看各自最后 5%。再往下可切换核实条件，查看五项单独改动在新种子上的效果。

先读 [v1.3.0 覆盖路径与协作实验](../docs/11_动态协同调度V3与覆盖路径实验.md)。[实验 06 的结果与架构审查](../docs/10_两版调度器的对照实验与仿真架构.md) 和 [历史回放](../frontend/offline_replay.html) 仍可查看。旧版本的原始数据保留在 `experiments/exp06_paired/`。

## 复跑实验 07

在仓库根目录打开 PowerShell。前两条仿真命令分别生成主实验和新种子实验。第三条复跑 U 形案例并核对主实验结果，最后将数据打包成可独立打开的 HTML。

```powershell
Set-Location D:\xunihuanjing
. .\tools\project-env.ps1
.\venv\Scripts\python.exe -B uav_swarm\run_comparison.py --workers 4
.\venv\Scripts\python.exe -B uav_swarm\run_comparison.py --holdout --workers 4
.\venv\Scripts\python.exe -B uav_swarm\export_case_study.py
.\venv\Scripts\python.exe -B frontend\compare\build.py
.\venv\Scripts\python.exe -B -m unittest discover -s uav_swarm/tests -p "test_*.py"
node frontend\compare\test.cjs
```

v1.3.0 的策略名为 `dynamic_v3`。单独加载 `configs/exp07_dynamic_v3.yaml` 会继承 `platform.yaml` 的平台参数。上面的对照脚本统一覆盖为单机 500 Wh、70 分钟、无随机坠机，并在组内固定机数、停机规则和烟雾变化。

## 历史实验三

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

## 动态协同搜索 V1（新方向，保留旧基线）

新增 `dynamic` 模式（`src/uavswarm/dynamic.py`）：事件驱动滚动重规划、
高嫌疑优先、烟雾效率与交通/服务代价、返航安全余量、任务黏性/冷却/切换门槛
防抖、可选的少派机 `STANDBY` 备份与故障 handoff 接力。动态模式默认完成目标
为原始覆盖 `world.covered / valid_cells` 达到 100%（`completion.raw_coverage_target=1`），
未达全图目标时不发 `coverage_complete` 且 `t_full=null`，如实记录未完成；
旧五种策略与既有 `exp01`–`exp03` 记录未改动。

- 配置：`configs/exp04_dynamic.yaml`
- 单局：`python run_experiment.py --config configs/platform.yaml --override configs/exp04_dynamic.yaml --mode single --seed 1000 --policy dynamic --out ..\cache\tmp\single_dynamic`
- 回放导出：`python export_replay.py --help`
- 4 局真实 demo 回放（仅演示，不混入正式汇总）：`experiments/demo_dynamic_v1/`
  （demo1–3 在默认资源/时间限制下未全图完成；补充 demo4 小图达到 100% 后完成）
- 契约与设计说明：`..\docs\07_动态协同调度V1与Replay契约.md`
- 测试：`python -m unittest discover -s tests -p "test_*.py" -v`

## 动态协同搜索 V2（全队联合匹配，独立新模式）

新增 `dynamic_v2` 模式（`src/uavswarm/dynamic_v2.py` 与独立分配器
`src/uavswarm/allocation.py`）：同一决策时点把所有空闲 UAV 与候选
连通工作区（池中释放任务 + 未覆盖块/格候选区）一起送入确定性的
三层字典序全局匹配（最大化可安全完成工作 → 最小化预计完工/最大
负载瓶颈 → 最小化转场/重复风险/改派副代价），并保留安全不可行边、
每机最多一个新工作区、每区最多一机等硬约束。核实暂停、故障、返航、
烟雾变化只释放受影响任务并整体重配空闲/受影响机，周期重规划默认
关闭且开启时也不抢占已有任务。为 V2 逐仿真步统计有效格访问次数，
区分首次覆盖与重复访问；Replay v1 增加可选 `visit_added` 增量字段
与 `duplicate_visits` / `repeated_cell_count` 等指标，旧回放仍兼容。
另外提供 `run_dynamic_v2_frontier.py` 显式输出不同派机数 K 的
预计/实际完工时间前沿。

- 配置：`configs/exp05_dynamic_v2.yaml`（旧配置与旧策略输出不变）
- 单局：`python run_experiment.py --config configs/platform.yaml --override configs/exp05_dynamic_v2.yaml --mode single --seed 1000 --policy dynamic_v2 --out ..\cache\tmp\single_dynamic_v2`
- 回放导出：`python export_replay.py --policy dynamic_v2 ...`
- K 前沿：`python run_dynamic_v2_frontier.py --k-values 1-12 --out ..\cache\tmp\v2_frontier.json`
- 架构与范围说明：`..\docs\08_动态协同调度V2优化架构.md`

## 动态协同搜索 v1.4.0（自适应覆盖路径）

v1.4.0 在 `dynamic_v4` 中保留 v1.3.0 的事件驱动全队匹配，并增加单双行混合扫掠候选。观测线可以放在相邻格之间，实际覆盖仍由仿真逐步结算。短停机保留和下一块区域入口前瞻是可选开关，默认关闭，避免未经配对验证的预测项影响主结果。

- 配置：`configs/exp08_dynamic_v4.yaml`
- 单局：`python run_experiment.py --config configs/platform.yaml --override configs/exp08_dynamic_v4.yaml --mode single --seed 2003 --shape 3 --policy dynamic_v4 --out ..\cache\tmp\single_dynamic_v4`
- 配对实验：`python run_v14_comparison.py --workers 4`
- 数据：`experiments/exp08_paired/runs.json`
- 设计与结果：`..\docs\12_动态协同调度V4与自适应扫掠实验.md`
- 双击 `..\frontend\index.html` 在五版对照中查看 v1.4.0 和 U 形地图 2003 的航迹复盘。实验 08 的独立 32 组保留在 `..\frontend\v14_compare.html`。
- 从本目录执行 `python extend_exp07_v14.py --workers 4` 刷新 v1.4.0 的补跑数据，再执行 `python ../frontend/compare/build.py` 重建页面。补跑只写入 `experiments/exp07_paired/runs_v14.json` 和 `u2003_v14.json`，原始三版数据保持不变。

## 动态协同搜索 v1.5.0（动态接力）

双击 `../frontend/index.html`，默认对比 v1.4.0 和 v1.5.0。点击「看 U 形地图的接力过程」后选择接力时刻，黄色格和机号标注来自调度记录。详见 `../docs/13_动态接力与最晚完工时间.md`。

从本目录使用项目虚拟环境执行以下命令。前三条会重新生成 `experiments/exp09_paired/` 下的对应数据，沿用实验 07 和 08 的已发布输入。

```text
python run_v15_comparison.py --workers 4
python run_v15_comparison.py --workers 4 --ablate
python export_v15_study.py
python ../frontend/compare/build.py
node ../frontend/compare/test.cjs
python -B -m unittest discover -s tests
```

通用单局命令使用 `--policy dynamic_v5 --override configs/exp09_dynamic_v5.yaml`。单局沿用平台默认电量、时限和故障设置，复现实验 09 的 500 Wh、70 分钟、无坠机条件请使用上面的实验脚本。

## 动态协同搜索 v1.6.0（按工作量分区与延迟出口）

用浏览器打开 [离线对比页](../frontend/index.html)，默认比较 v1.5 与 v1.6。U 形图的「看开局分工」能逐机查看工作量估计，点具体时刻可查看出口或接力。详见[学习报告](../docs/14_从按面积分区到按工作量分区.md)。

从本目录使用项目虚拟环境执行以下命令。前两条刷新实验 10 主结果与独立消融数据，完整主实验还会生成固定 480 米对照、两份 U 形回放和一份决策样本。使用 `--out` 可另存结果。第三条演示如何单独导出一个种子的决策记录。

```text
python -B run_v16_comparison.py --workers 8
python -B run_v16_comparison.py --workers 8 --ablate
python -B run_v16_comparison.py --trace 2004 --out ../cache/tmp/v16
python -B ../frontend/compare/build.py
node ../frontend/compare/test.cjs
python -B -m unittest discover -s tests
```

配置文件为 `configs/exp10_dynamic_v6.yaml`。在 `planning` 中逐项控制 `adaptive`、`late_exit`、`estimate_pauses` 与 `separate_priority`。关闭全部四项恢复 v1.5 行为。单局导出使用 `python -B export_replay.py --override configs/exp10_dynamic_v6.yaml --policy dynamic_v6 --seed 2003 --shape 3 --out ../cache/tmp/replay16.json`，沿用平台默认环境。实验 10 另设 500 Wh、70 分钟、无坠机。

实验数据保存在 [exp10_paired](experiments/exp10_paired/) 中。可导入离线回放页的是 `export_replay.py` 的 Replay v1 文件。决策样本 `decisions_2003.json` 供分析候选和执行后果使用，轨迹复盘数据由对比页自动打包。

## 动态协同搜索 v1.8.0（双机联合改派与路径优化）

双击[离线实验页](../frontend/joint.html)查看 192 组四策略对照。回放可在 U 形图和十字图之间切换，左右只相差一次改派决定。[学习报告](../docs/16_双机联合改派与路径优化.md)解释单区试飞、双机重划、停机分组、局部提速却延迟全图完成的反例和复现方法。

策略名为 `dynamic_v8`。[配置](configs/exp12_dynamic_v8.yaml)的 `joint.routes` 控制单区路线精算与出口限制，`joint.repartition` 控制双机重划。从本目录用项目虚拟环境运行以下命令可重建[实验 12 数据](experiments/exp12_joint/)和网页。

```text
python -B run_v18_comparison.py --workers 5
python -B export_v18_case.py
python -B ../frontend/joint/build.py
```

## 动态协同搜索 v1.9.0（多机联合接力与动态收尾）

双击[离线对比与全队回放](../frontend/finish.html)，可以在原 192 组和新种子 64 组之间切换。十字图比较两个版本，哑铃图单独检查同一轮第二笔接力的效果。[学习报告](../docs/17_多机联合接力与动态收尾.md)给出实验分组、算法细节、退步案例与复现方法。

策略名为 `dynamic_v9`。[配置文件](configs/exp13_dynamic_v9.yaml)的 `finish.batch` 与 `finish.lab` 分别控制联合接力与收尾复核。在本目录用项目虚拟环境依次运行下列命令可以重建[实验 13 数据](experiments/exp13_finish/)和页面。

```text
python -B run_v19_comparison.py --workers 7
python -B export_v19_cases.py
python -B ../frontend/finish/build.py
```
