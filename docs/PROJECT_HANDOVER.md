# ThermoDensity Studio 项目接管报告

日期：2026-11-24
接管范围：当前工作区全部源码、测试、现行文档及现有本地数据的只读核验
当时包版本：1.1.0（现行版本 2.0.0）
后续任务建议：见 [下一阶段开发计划](NEXT_PHASE_PLAN.md)

> **后续状态更新（2026-11-24，v1.2.0）**：界面层已从 PySide6 桌面窗口迁移为本地回环
> HTTP 服务加随包分发的浏览器控制台，`ThermoDensity Studio.app`、`src/thermodensity/gui/`、
> `workers/qt_worker.py` 与 `tests/gui/` 已删除，依赖中不再有 PySide6，Windows 启动入口
> 改为 `launcher/ThermoDensity Studio.cmd` 与 `scripts/create_windows_shortcut.py`。因此本报告
> 中所有涉及 GUI、Qt、离屏窗口、Cocoa 与 `.app` 的描述仅代表 v1.1.0 快照；当前分层、入口、
> 测试与验收见 [架构](ARCHITECTURE.md)、[验收记录](ACCEPTANCE.md#2026-11-24--v120-windows-迁移与浏览器控制台)
> 与 [构建日志](BUILD_LOG.md#2026-11-24--windows-迁移与浏览器控制台)。R-11 的模型数量约束
> 仍成立，只是约束方从 GUI 变为控制台。

> **后续状态更新（2026-11-24）**：本报告记录的是接管当时的快照。用户随后提供
> `前项目隐藏文件/` 备份，其中 `.git` 经只读核验为权威来源并恢复到项目根目录；
> T6.1 已完成。清空宿主注入的 `PYTHONPATH` shim 后重跑全量测试为 178 通过、0 失败，
> 原 R-02（无 Git）与 R-03（NetCDF `git_commit` 回读）不再成立，其余 R-01、R-04 及
> 后续风险仍按原文有效。证据见 [构建日志](BUILD_LOG.md#2026-11-24--迁移后-git-基线恢复与全量复验)。

## 1. 执行摘要

ThermoDensity Studio 已不是基础界面 Demo，而是具备数据中心、两个真实第三方模型适配器、全球网格、后台任务、缓存、历史、比较、科学文件导出、备份恢复和定点时间序列的**本地研究基线**。现有 Phase 0–5 及后续时间序列代码应完整继承，不建议重构技术栈。

当前不能称为正式发布版或业务系统：

- NRLMSIS 2.1 和 JB2008 均为 `experimental`；D.7 实测退出码为 2，具体后端使用依据仍未关闭。
- DTM2013、DTM2020 operational/research 均为明确不可运行的目录条目，不是已接入模型。
- 历史验收记录为 45/46，但当前目录缺少 `.git`、`.gitignore` 和 `_build_revision.txt`，不能把历史 Git 验收直接视为当前副本状态。
- 本次完整执行 178 项测试，174 通过、4 失败；其中 22 项 `native_model` 用例未被排除，真实后端回归已执行。两项失败直接暴露无 Git 副本的 NetCDF 属性问题，一项要求 Git clone，另一项由宿主文件操作代理引入。
- Ruff、格式、严格 mypy、锁文件、三个入口、离屏桌面启动和 sdist/wheel 构建已实际验证。

科学计算方面，本次未发现已证实的密度数值错误；但现有独立基准只覆盖有限场景，不能外推为全高度、全球和全部输出量的正确性证明。

## 2. 证据口径与接管限制

本报告使用以下状态：

- **本次实测**：2026-11-24 在当前工作区实际执行并得到结果。
- **代码确认**：静态追踪到完整实现和调用关系，但未逐项动态复现。
- **历史证据**：来自 [验收记录](ACCEPTANCE.md)、[构建日志](BUILD_LOG.md) 或现有归档，不等于本次重跑。
- **待验证/条件性风险**：存在明确触发条件或缺少上游资料，不描述为已发生 Bug。

当前目录不是 Git 工作区，无法执行 `status`、分支、提交或 diff 核验。历史文档中的提交哈希仅作历史引用。除按用户授权创建锁定 `.venv`、隔离测试目录及本报告/计划外，没有修改生产源码、项目配置或现有业务数据；没有同步实时 OMNI、GFZ、Kyoto 或 SET 业务数据。

## 3. 建设目标与当前定位

项目目标是面向空间天气科研的本地优先热层中性大气质量密度模拟平台，以 UTC、WGS84 地理经纬度和几何高度为输入，管理空间环境数据，调用经验大气模式，展示和比较密度并导出可追溯科学制品。[产品需求](REQUIREMENTS.md)

当前定位是：

1. 本地单机、单用户、Python 3.11 应用：一个只监听回环地址的浏览器控制台与两个 CLI。
2. 历史重建和离线研究优先，不是实时预报或对外服务。
3. 主计算对象为固定 UTC/高度的全球规则网格，以及固定位置的一维 UTC 密度时间序列。
4. 结果强调实际驱动、时标、来源、修订、质量、软件版本和文件哈希追溯。
5. 卫星沿轨密度、阻力/衰减、观测偏差评估、事件库、三维体积地球与多层同心壳层和大规模时高立方体仍属 MVP 后候选能力（单高度球面已在控制台内提供）。

## 4. 目录与核心模块

| 路径 | 实际职责 |
| --- | --- |
| `src/thermodensity/app/` | 控制台启动器、数据 CLI、网格 CLI 入口及初始化 |
| `core/` | 配置、UTC/广播契约、网格、结果、异常、日志、工作区锁 |
| `data/providers/` | OMNI、GFZ、Kyoto、SET 的 HTTP/HAPI/快照解析 |
| `data/ingestion/` | 原始响应的 SHA-256 内容寻址归档和原子发布 |
| `data/database/` | 前进式 DuckDB 迁移，当前 schema v5 |
| `data/repositories/` | 观测修订、覆盖、下载任务、模型运行和制品查询 |
| `models/` | NRLMSIS 2.1、JB2008 Adapter，DTM 受控目录项 |
| `models/drivers/` | Automatic、Database、Manual 的严格分派和模型专属时窗 |
| `services/` | 控制台/CLI 共享的数据、模型、网格、历史、导出和备份业务边界 |
| `compute/` | 分块网格、不可变 NPZ 缓存、同坐标密度比较 |
| `workers/` | 纯 Python 任务、进度回调与协作取消，无界面依赖 |
| `visualization/`、`export/` | 地图/时间序列及 NetCDF、CSV、Parquet、PNG、JSON |
| `web/` | 回环 HTTP 服务与 JSON 接口、后台任务对象、Agg 渲染、JSON 偏好 |
| `web/static/` | 随包分发的控制台页面（模拟、比较、模型、历史、总览、浏览、同步） |
| `tests/` | 单元、HTTP 级控制台、启动器、集成、独立模型回归及合成 fixture |
| `scripts/acceptance/` | Phase 3–5、D.7 专项与浏览器控制台验收脚本 |
| `data/` | CLI 默认数据根；当前库仅见 Phase 0 初始结构 |
| `appData/` | 现有桌面数据根；含真实历史运行、SET 快照、NPZ 和导出 |

## 5. 系统架构

```mermaid
flowchart LR
    User[浏览器 / CLI] --> GUI[控制台 HTTP 接口 / argparse]
    GUI --> Services[Services 应用边界]
    Services --> Sync[DataSynchronizationService]
    Sync --> Providers[OMNI / GFZ / Kyoto / SET Providers]
    Providers --> Raw[内容寻址原始归档]
    Sync --> Repo[Repositories]
    Repo --> DB[(DuckDB schema v5)]
    Services --> Resolver[DriverResolver]
    Resolver --> Auto[Automatic 原生缓存/快照]
    Resolver --> Database[Database 精确窗口读取]
    Resolver --> Manual[Manual 冻结快照]
    Database --> Repo
    Resolver --> Adapter[NRLMSIS 2.1 / JB2008 Adapter]
    Adapter --> Kernel[pymsis Fortran / pyatmos Numba]
    Kernel --> Compute[点、时间序列或分块全球网格]
    Compute --> Cache[不可变 NPZ + 数值/文件哈希]
    Compute --> History[运行与来源历史]
    Cache --> Viz[地图 / 时间序列 / 比较]
    History --> Export[NetCDF / CSV / Parquet / PNG / JSON]
    Viz --> Export
    Lock[每数据根进程内与跨进程锁] -.串行保护.-> DB
    Lock -.串行保护.-> Cache
```

架构的关键优点是界面层不直接读表或调用科学内核，Adapter 不查询数据库；全球网格和时间序列复用同一模型及驱动契约。数据根锁同时保护数据库与关联文件发布窗口。

## 6. 核心数据流与执行流程

### 6.1 数据同步

`DesktopDataService/Data CLI → DataSynchronizationService.synchronize → CoverageRepository.check → Provider.download/parse → store_raw → ObservationRepository.complete_job → 覆盖复查`。

实现证据：`data/synchronization.py:147-312`、`data/repositories/observations.py:206-357`。原始响应、HAPI info/data、修订、质量和下载任务均持久化；网络请求在数据库事务外执行。

### 6.2 全球网格

`MainWindow/CLI → SimulationService.create_task → DriverResolver.resolve → validate_resolved → cache_key/GridCache.load → run_grid 分块调用 Adapter → GridCache.publish → ModelRunRepository.record → 地图/比较/导出`。

实现证据：`services/simulation_service.py:83-317`、`compute/grid_runner.py:39-83`。固定 UTC 的驱动每个模型只解析一次；网格按 C 序分块，纬度含两极，经度排除 +180° 重复端点。缓存键含实际驱动、来源、质量、模型选项、依赖和计算代码哈希；命中还核对历史 owner、数值哈希和文件 SHA-256。

### 6.3 定点时间序列

`PointTimeSeriesRequest → TimeSeriesService → ModelService.run → 完整一维时轴驱动解析与 Adapter 计算 → 历史记录 → draw_time_series`。

实现证据：`core/time_series.py:16-85`、`services/time_series_service.py:15-61`。起止点均采样、最多 10,000 点，不使用全球缓存，不在绘图层插值。当前持久化仍沿用点/广播运行结构，任务关联和历史恢复闭环弱于全球网格，见风险 R-08。

### 6.4 历史、导出与备份

历史重开读取指定 NPZ 并核对 owner、数值和文件哈希；重跑重新解析当前驱动，Manual 原 JSON 还须匹配 SHA-256。导出先核验成功运行，在临时目录生成完整 bundle 后一次发布并登记制品。备份在根锁内 CHECKPOINT、校验引用并逐文件哈希；恢复到新根后重定位内部路径。

## 7. 科学模型与关键物理约束

| 模型 | 当前实现 | 驱动与时间约束 | 输出/范围 | 当前状态 |
| --- | --- | --- | --- | --- |
| NRLMSIS 2.1 | `pymsis 0.13.0`，显式 `version="2.1"` | 前一日 F10.7；以请求日为中心前后各 40 日的 81 日均值；当日 Ap；storm 使用 20 个连续 3 h ap 源样本组成六个实际分量。Automatic/Database 默认 storm，Manual 三项输入默认 daily | kg/m³、K、m⁻³；0–1000 km；pymsis 路径拒绝非整秒 UTC | experimental |
| JB2008 | `pyatmos 1.2.7` 数值核，Numba/llvmlite JIT，GMST82，UTC 近似 UT1 | F/S 滞后 1 日、M 滞后 2 日、Y 滞后 5 日；81 日均值直接采用 SET 发布值；dTc 取相邻真实整点线性求值并舍入整数 K | kg/m³、局地/外逸层温度 K；90–2500 km；UTC 1950–2050 | experimental |
| DTM2013 | 无计算后端 | 只有候选驱动说明 | 不可计算 | unavailable |
| DTM2020 两变体 | 无计算后端、无系数/wrapper | Kp 与 Hp60/ap60 不可互相替代 | 不可计算 | license_pending |

关键约束：

- Dst 与 SYM-H、日 Ap 与 3 小时 ap 分开处理；没有用 SYM-H 推导 JB2008 dTc，也没有用 F10.7 伪造 S/M/Y。
- 缺测、填充值、非法值和所需精确时窗缺样本会失败关闭；默认拒绝预测、上游插值和刷新后仍过期的数据，默认允许 provisional 和 unknown。
- 驱动时间分辨率由 `driver_interpolation` 决定：默认 `step` 保持已发布样本直到下一个边界，`linear` 在相邻两个样本之间按时刻进度求值并记 `time_linear`。控制台把它并入 NRLMSIS 的地磁活动选项 `storm_interp`（等于 `storm` + `linear`），模型层校验两者一致。线性只是建模选择，不放宽上面任何质量判定；Manual 与 JB2008 不支持。
- 多模型比较只保证 UTC、坐标、形状和单位对齐，以及 `A−B`、相对差、对数比公式一致；不同驱动来源的差异不能单独归因于模型物理。
- Manual 校验接口、单位、时标、范围和数组形状，不证明用户给出的 81 日均值或历史分量在科学上计算正确。
- NRL 独立回归覆盖 daily/storm 的密度、局地温度和 He；JB2008 覆盖 Orekit 精确输入密度及 SET 打印精度包围。其他组分、JB 温度、极区/全高度和跨平台数值仍需扩展验证。
- `tests/fixtures/` 中 GFZ/Kyoto/SET 文件是合成用例，不是观测或科学结果。

详细依据见 [模型验证](MODEL_VALIDATION.md)、[数据字典](DATA_DICTIONARY.md) 和 [发布权利](RELEASE_RIGHTS.md)。

## 8. 功能实现状态

| 能力 | 状态 | 本次证据/边界 |
| --- | --- | --- |
| 三个程序入口 | 本次实测可用 | 均报告 1.1.0 |
| 离屏桌面启动 | 本次实测可用 | 新隔离根成功创建并打开 workspace；未做 Cocoa 原生窗口复验 |
| 数据中心与 DuckDB | 代码确认 + 集成测试 | 15 个产品、schema v5；实时上游未重测 |
| NRLMSIS/JB2008 点与批量 | 本次实测通过回归 | 22 项原生后端用例纳入全量测试；仍为 experimental |
| 全球 1°/2°/5° 网格 | 代码确认 + 测试 | 历史真实 2° 场证据存在；本次未重跑真实历史全球场 |
| 比较、缓存、历史、导出 | 代码确认 + 测试 | 主链路真实；无 Git 时 NetCDF 属性有失败 |
| 定点时间序列 | 代码确认 + 测试 | 可计算和展示；无独立缓存、导出及历史打开/重跑闭环 |
| 备份恢复 | 代码确认 + 测试 | 一项大小写路径测试受宿主代理影响；异路径恢复有历史实测 |
| DTM | 受控占位 | 明确拒绝运行，不能列为可用 |
| 卫星/轨道应用、观测评估 | 尚未实现 | 仅候选需求 |
| 业务预报与对外服务 | 尚未实现且未授权 | 实时驱动、稳定性、权利和目标平台均未闭环 |

## 9. 本次运行与测试验证

> 本节记录 v1.1.0 交接轮次的实测结果，保留原样以便对照。界面在该轮次仍为 PySide6 离屏窗口。v1.2.0 起界面改为浏览器控制台，依赖清单不再含 PySide6，新的实测结果见 [验收记录](ACCEPTANCE.md#2026-11-24--v120-windows-迁移与浏览器控制台) 与 [构建日志](BUILD_LOG.md#2026-11-24--windows-迁移与浏览器控制台)。

### 9.1 环境和入口

- macOS arm64；系统 `python3` 为 3.13.12，uv 为 0.13.9。
- 经用户授权执行 `uv sync --locked --python 3.11`，实际使用 CPython 3.11.18，安装 80 个依赖包并构建本项目。
- `uv lock --check` 通过，解析 81 个包。
- 关键版本与历史基线一致：DuckDB 1.5.6、NumPy 2.4.6、pandas 2.3.3、PySide6 6.12.0、pymsis 0.13.0、pyatmos 1.2.7。
- 三个入口 `--version` 均通过。直接导入 pyatmos 的辅助检查触发了 IERS EOP 下载；正式 JB2008 Adapter 的 `_load_kernel()` 会设置 `ENABLE_IERS_LOAD=false`，后续测试均显式关闭该下载。

### 9.2 自动化与构建

| 检查 | 本次结果 |
| --- | --- |
| 完整 `pytest -q`，包含 `native_model` | **174 通过、4 失败、1 条弃用警告**，77.82 s |
| Ruff lint | 通过 |
| Ruff format --check | 160 个文件通过 |
| mypy strict | 104 个源文件通过 |
| sdist + wheel | 构建成功，153,129 / 159,392 字节 |
| D.7 专项入口 | 按门槛退出 2；两模型状态和权利依据不满足 |
| 离屏桌面空工作区 | 启动成功；非 Cocoa 实测 |

首次试图追加 `sandbox-exec` 断网层时，宿主返回 `sandbox_apply: Operation not permitted`，pytest 尚未启动。随后直接运行项目自身的离线 fixture/mock 测试；未访问实时业务源。

四项失败：

1. `test_d7_continues_to_phase3_comparison`：NetCDF 缺少 `git_commit` 属性。
2. `test_bundle_readback_and_atomic_failure`：同一属性问题；此前真实 5° 双模型计算和导出已执行到回读断言。
3. `test_distribution_allowlist_and_revision`：当前目录不能 `git clone`。
4. `test_backup_uses_filesystem_spelling_for_ap_paths`：宿主 broker 对大小写别名 `mkdir(exist_ok=True)` 抛出 `FileExistsError`；使用不加载该代理的系统 Python 做同一路径操作通过，因此不记为产品缺陷。

### 9.3 现有本地数据只读核验

- `appData/`：schema v5、2,192 条观测修订、35 条模型运行（25 success、8 cache_hit、2 failed）、1 条 raw_files 记录、40 条制品登记。
- 两套既有双模型导出各有 13 个登记文件；合计 26 个文件的实际 SHA-256 全部与 `summary.json` 匹配。
- `data/` 保留 Phase 0 初始 schema，尚无业务迁移表，不应当作已有科学数据库。
- 未打开、重算或改写现有运行，也未删除任何缓存。

## 10. 开发规范与不可随意变更的决策

- 科学正确性、来源可追溯和稳定性优先于界面与功能数量。
- `DensityModel`、`SimulationRequest`、`ResolvedDrivers`、`DensityField` 是核心公共契约；变更须评估控制台、CLI、缓存、历史和导出。
- Automatic/Database/Manual 不得静默切换或混用；模型专属驱动时窗不能为统一接口而统一物理算法。
- 控制台只能经 Service 使用业务能力；SQL 归 Repository，模型内核归 Adapter。
- 网格轴序、UTC、SI 单位、质量策略、缓存 owner 和不可变制品路径是兼容性边界。
- 自动化使用离线 fixture/mock；实时源仅用于单独手动 smoke test。
- 数据根锁、迁移、备份和恢复须保留用户历史，不允许以重算结果冒充丢失旧制品。
- 正式发布门槛和模型权利结论不能由测试通过自动改变。

规范入口为 [AGENTS.md](../AGENTS.md)、[架构](ARCHITECTURE.md)、[决策](DECISIONS.md) 和 [验收](ACCEPTANCE.md)。

## 11. 开发成熟度评估

不给出缺乏统一量表的百分比或分数。

| 方面 | 评估 |
| --- | --- |
| 系统架构 | 分层清晰、控制台与 CLI 复用服务，能支撑后续局部扩展；时间序列持久化尚未与网格对齐 |
| 空间环境数据 | 有真实归档、修订、覆盖和同步实现；上游发布状态、部分高分辨率解析测试和离线新鲜度语义需补强 |
| 模型集成 | 两个真实 Adapter 和严格驱动分派；DTM 未接入，权利与后端身份仍是发布阻塞 |
| 科学计算 | 有限独立基准和全球实测证据较强；全域、多组分和跨平台验证不足 |
| 分析与可视化 | 全球比较、定点时间序列与经纬向时变剖面已具备；事件统计、观测偏差和垂直高度剖面未实现 |
| 结果与文件管理 | 缓存、历史、科学导出、备份恢复较完整；无 Git 副本和时间序列历史存在契约缺口 |
| 测试与质量 | 测试面广且包含真实回归；当前副本并非全绿，部分上游/平台/长时场景未覆盖 |
| 文档 | 主题归口清晰、历史证据丰富；少数字段、离线语义和时间序列历史描述不一致 |
| 可维护性/扩展性 | 统一接口、注册表和 Provider 适合增量开发；公共 API 与界面的模型数量约束需统一 |
| 部署运行 | macOS 锁定环境、构建和离屏启动可复现；当前副本 Git 元数据缺失，Windows/Linux 和独立安装器未验收 |

## 12. 问题与风险清单

严重度以当前本地研究基线为语境；P0 表示正式发布/业务使用阻塞，不表示已证实本地密度数值错误。

| ID | 级别 | 状态 | 问题、位置与影响 | 建议 |
| --- | --- | --- | --- | --- |
| R-01 | P0 | 本次实测 | 两模型 experimental，D.7 退出 2；pymsis 修改版、pyatmos 移植及 SET 驱动使用依据未关闭。禁止据此宣称正式/业务可用 | 项目负责人牵头取得书面依据或改用经核验官方后端；完成 D.7 后才改状态 |
| R-02 | P1 | 本次实测 | 当前目录无 `.git`、`.gitignore`、构建修订文件；无法确认工作区归属、提交和未跟踪数据，分发测试失败 | 从可信快照恢复完整版本化工件；在初始化新 Git 前先确定历史来源，避免把数据根纳入新仓库 |
| R-03 | P1 | 本次实测 | `export/netcdf.py:86-97` 在 revision 为 None 时省略 `git_commit`，两项回读测试失败；无 Git 副本的 NetCDF 属性契约不一致 | 明确“未知修订”的序列化约定，保持 run_metadata 与顶层属性一致，并增加无 Git/sdist 回归 |
| R-04 | P1 | 代码确认 | `models/drivers/database.py:76-99,142-164` 离线未检查新鲜度仍写 `refresh_status="fresh"`；`allow_stale=False` 对旧离线数据无拒绝依据 | 区分 `fresh`、`not_checked` 和已知 stale；保留离线可用性但不得误称已验证新鲜度 |
| R-05 | P1 | 代码确认 | `scripts/smoke_test_models.py --local-only` 只设置 `synchronize=False`；Automatic Provider 不读取该开关，缓存不足仍可联网 | 将本地-only 变成跨 Provider 的硬约束，或更名并在文档明确仅约束 Database |
| R-06 | P1 | 条件性风险 | `data/ingestion/archive.py:38-55` 未拒绝父目录符号链接，同步器未验证 Repository 与 data_root 一致；不可信根/直接 API 装配可越界写入 | 校验根一致性和解析后路径，拒绝归档父链符号链接，补安全回归 |
| R-07 | P2 | 代码确认 | `app/data_cli.py:126-131` 的退出码只看 missing/job error，不看残留 stale；合法空响应可仍返回成功 | 在线/手动模式将残留 stale 纳入退出状态并添加 CLI 测试 |
| R-08 | P2 | 代码确认 | `TimeSeriesService` 未把 task_id 传入 ModelService；历史只有详情，不能按任务关联、打开或重跑时间序列 | 明确时间序列持久化 schema 和制品策略，扩展现有历史而非建立平行体系 |
| R-09 | P2 | 代码确认 | `core/logging.py:93-148` 首次并发注册有竞争，重复打开可能泄漏 handler；DEBUG 重配置受 logger 旧 level 限制 | 锁内复核/创建，统一 logger level 规则并做并发首次配置测试 |
| R-10 | P2 | 代码确认 | 桌面在目录/数据库初始化后才配置目标根日志；早期失败可能没有新根堆栈。打开期间关闭窗口也未关闭尚未接管的 workspace | 提前建立初始化日志边界，补齐打开/关闭时序资源所有权测试 |
| R-11 | P2 | 代码确认 | Service 允许超过两个唯一模型，界面/地图/导出仅支持一至两个；直接 API 可生成后续无法展示/导出的结果 | 在公共 Service 统一数量契约或先扩展下游，不允许隐式截断 |
| R-12 | P2 | 条件性风险 | 同步只捕获 ThermoDensityError/取消，Provider 非预期异常可使任务暂留 running，重开才转 interrupted | 增加兜底失败登记并保留原异常，注入 RuntimeError 验证 |
| R-13 | P2 | 覆盖缺口 | 普通缓存键记录包版本/源码哈希，不核验原生 `.so`、参数文件指纹；同版本后端被替换时普通运行不识别 | 将经验证的后端指纹纳入受控运行/验收策略，避免仅凭 D.7 历史核查 |
| R-14 | P2 | 历史+覆盖缺口 | 长时 RSS 仍增长、跨平台锁/Numba/wheel、部分 OMNI/Kyoto/GFZ 产品解析未充分覆盖 | 在目标平台做长时和高分辨率测试，补齐真实样本对应的离线 fixture |
| R-15 | P3 | 文档差异 | `DATA_DICTIONARY.md:101` 写 `source_hash`，实际 `SourceRecord` 字段为 `file_hash` | 修正文档字段名并核对所有引用 |
| R-16 | P3 | 代码确认 | SET Julian 报告时刻未强制 12 UTC；非大写 T 的超额小数检查不完整；多连续缺测 bin 图表只插一个 NaN | 分别增加格式/时间/绘图边界回归，不改变科学数值语义 |
| R-17 | P3 | 代码确认 | 历史、备份和来源会保存根外绝对路径；本次既有摘要亦含旧工作站路径，外发时有目录结构泄露风险 | 外发前做路径/URL 凭据审查，必要时提供脱敏导出，不改动原始科学证据 |

## 13. 架构合理性结论

现有架构能够支撑后续开发，建议**继承而非重构**：

- 数据、模型、Service、界面和文件输出边界已经存在，并有较多故障注入与集成测试。
- 当前问题主要是局部语义、资源生命周期、持久化契约和权利证据，不需要替换 Python、DuckDB、pymsis/pyatmos 或整体目录结构。
- DTM、轨道应用和观测评估可以沿用 Registry/Provider/Service 增量接入。
- 只有在取得后端权利证据后仍无法验证数值或后端无法满足目标平台时，才单独评估替换模型实现；这属于核心科学和关键依赖决策。

## 14. 文档冲突与差异登记

| 事项 | 判断 |
| --- | --- |
| 历史验收 A.4/A.6 与当前目录 | 历史上已满足；当前副本无 Git，不能沿用为当前状态 |
| `source_hash` 与 `file_hash` | 代码、运行 JSON 使用 `file_hash`；数据字典文字需修正 |
| `--local-only` | 名称/复现说明易被理解为全路径离线，实际只约束 Database |
| 每次模拟均可打开/重跑的宽泛需求 | 当前仅网格有完整打开/重跑；时间序列只保存详情 |
| JB2008 Database 自动补齐 | 产品需求表述较宽，现行模型文档明确必须显式准备 SET，代码与后者一致 |
| definitive 驱动 | 历史特定样本为 definitive，不是通用 Database/D.7 的代码级强制保证 |
| 早期审计 BUG-001–014 | 当前代码可见相应修复，不应重复当作现存缺陷；本报告只列新发现或当前实测问题 |

## 15. 实际开发阶段

项目处于**Phase 5 稳定性与本地基线之后、时间序列增量已完成但未形成同等历史闭环的接管修复阶段**。历史 MVP 清单为 45/46，但当前交付副本需先恢复版本化与全绿基线。正式科研发布仍受 D.7 和权利门槛约束，业务应用、实时预报和对外服务尚未进入可验收实现阶段。

## 16. 需要项目负责人确认的决策

1. 当前目录的权威 Git 来源和应继承提交；是否允许从可信快照恢复 `.git`、忽略规则及构建修订，而不是重新初始化无历史仓库。
2. 下一阶段的优先级是否采用“先全绿与追溯修复，再扩展科学功能”。
3. NRLMSIS/JB2008 是继续争取当前 Python 后端依据，还是转向官方原版 Fortran；两者均须保持独立基准。
4. 项目自身 LICENSE、权利归属和仅本机研究/拟公开发布/业务使用的边界。
5. 离线 Database 的期望语义：允许旧归档计算但必须标 `not_checked`，还是默认再做本地 stale 检查。
6. 时间序列是否需要与网格同级的任务关联、制品保存、历史打开/重跑和导出。
7. 正式目标平台及是否仅 macOS Apple Silicon，决定跨平台和安装器工作是否进入近期阶段。

## 17. 暂不能验证的内容

- 当前 Git 分支、提交、工作区清洁度和历史差异：当前目录无 `.git`。
- Cocoa 原生窗口、真实鼠标/显示器 DPI：本次只做 offscreen；历史证据存在。
- 实时上游当前格式、覆盖、限流、许可变化：本次未做实时业务同步。
- 使用真实历史 GFZ/SET 的全新双模型全球场及与旧哈希比较：本次未改动或复制现有科学根；历史归档和当前导出哈希只读核验通过。
- 完整独立 Fortran/Orekit 参考的重新生成：本次执行了仓库回归，但未重新编译外部参考程序。
- 全定义域科学精度、所有 NRL 组分、JB 温度独立参考和 UTC≈UT1 的误差量级。
- Windows/Linux、其他 macOS、不同文件系统、长期资源上限和 0.5° 性能。
- DTM 的源码、构建、驱动、数值和许可；当前没有可运行实现。

后续顺序和验收工作单元见 [下一阶段开发计划](NEXT_PHASE_PLAN.md)。
