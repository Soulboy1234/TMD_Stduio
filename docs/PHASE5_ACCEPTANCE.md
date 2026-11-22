# Phase 5 稳定性与发布准备验收

2026-11-22，macOS 27.0（26A428）arm64、Apple M5 Max、64 GiB、Python 3.11.18、uv 0.13.9、Apple Git 2.54.0、DuckDB 1.5.6、Qt/PySide6 6.12.0。开始时项目卷约有 1.2 TiB 空间。起点为 `main` 的 `1e9c9ba`，包含 Phase 4 验收 `fa79dc9` 和后续默认日期、并排地图修订。源工作区的本地数据和桌面启动器留在原位。开发、故障注入和验收使用 `codex/phase5-stability-release` 的独立 worktree 与单独数据根。

| 问题 | 判定 |
| --- | --- |
| Phase 5 工程工作是否通过 | **通过**。macOS Apple Silicon 上完成构建隔离、故障注入、备份异路径恢复、锁定安装和原生桌面验证。 |
| 本地研究工作流是否可用 | **可用**。两个 experimental 模型可在已核验驱动下重现历史网格、对比及科学文件。 |
| 是否满足正式发布条件 | **未通过**。§10.2 D 的“两种正式可用模型”未达到。项目许可及第三方使用、再分发授权和目标平台验证仍待关闭。 |

## 工程命令

| 检查 | 结果 |
| --- | --- |
| 基线 `uv run --locked pytest -q` | 115 通过，0 失败，0 跳过 |
| `uv run --locked pytest -q` | 134 通过，0 失败，0 跳过 |
| `uv run --locked pytest --cov=thermodensity --cov-report=term-missing` | 134 通过，0 失败，0 跳过，生产源码语句覆盖率 90% |
| `uv run --locked pytest -q tests/model_regression` | 10 通过，0 失败，0 跳过，固定参考和容差沿用 |
| `uv lock --check` | 通过，81 个锁定包 |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 通过，156 个 Python 文件格式正确 |
| `uv run --locked mypy src/thermodensity scripts` | 严格检查通过，99 个源文件。沿用已声明第三方类型边界 |
| `uv run --locked pre-commit run --all-files` | 3 个钩子通过 |
| `uv run --locked python -m build`、`python -m build --wheel` | 构建隔离，通过 sdist、从 sdist 构建的 wheel、直接 wheel |
| `uv pip sync --require-hashes` 与 `uv pip install --no-deps` | 从直接 wheel 和 sdist 分别安装，各使用独立 Python 3.11 环境与 52 个锁定运行时依赖 |

pytest 记录上游 pyatmos 的一条 `pkg_resources` 弃用告警。本轮对 Windows、Linux、Intel macOS 及其他 macOS 版本的原生依赖和文件路径行为均为**未验证**。

## 构建与安装证据

`pytest -q tests/integration/test_distribution.py` 使用临时 checkout。修复前确认 sdist 泄漏合成 SET 文件、NPZ、本机启动器和任意命名目录。修复后同时验证 `appData`、DuckDB、缓存、导出、`.env`、启动器、其他本地文件夹及包目录内的合成 NPZ。归档成员逐项枚举，sdist 保留 101 项，包括源码、构建钩子、README、CHANGELOG、锁文件和生成的修订。两个 wheel 均为 98 项。三种制品均嵌入构建提交 `139aafb`，并使用 `0.1.0.dev5` 包元数据。

按 README 导出锁定运行时依赖，检查哈希后安装直接 wheel 和 sdist。离开源码树分别执行三个版本入口、`thermodensity-data catalog`、本地 GFZ 覆盖检查、`thermodensity-grid` 两模型 2° 导出和 `thermodensity` Cocoa 启动。两个安装环境的 NetCDF 修订与构建提交一致，科学数值哈希与原基准一致，均生成 14 个制品。证据目录中的 `distribution-inventory.json` 含每个归档的成员及文件哈希，`installed-wheel.json` 和 `installed-sdist.json` 记录入口及结果。

## 故障、并发和资源

- 同根任务按数据根串行。在真实子进程试验中，正在运行的同键模型任务、重叠同步和备份都会拒绝另一进程的同根争用。完成或进程退出以后重新运行成功。不同根独立。同键再运行命中缓存，重叠区间只补剩余窗口。
- 测试在 NPZ 暂存完成、NPZ 已发布未登记、导出已发布未登记、导出已登记摘要尚未发布、下载任务启动之后分别使子进程退出。未登记的 NPZ 会复算。未登记导出只留待核验的 `summary.json.pending`，可重新导出。默认目录中已登记且文件哈希匹配的摘要在重启后发布。未完成下载重开后标为 `interrupted`。仅回收能确认归属的网格暂存文件，保留历史引用、其他用户文件和原始响应。
- 使用 mock 重现超时、HTTP 429、503、连接失败、截断的有效 JSON、永久格式错误、填充值和 provisional → definitive。观察退避和覆盖检查，重复响应未增加观测修订。取消覆盖下载前、请求返回后、退避时以及第一块入库后，保留第一块及已归档响应。旧 Cocoa 验收副本原有 `failed / 操作已取消` 保持原证据，新的 Cocoa 验收分别产生 `failed` 与 `cancelled`。重开后可按状态筛选及按原区间重试。
- 项目历史同步与 SET 使用项目 HTTP 超时和退避设置，pymsis 使用其原生下载和缓存。真实 CelesTrak 在线冷缓存是单独的固定点 smoke test，结果见 [模型验证](MODEL_VALIDATION.md)。此前本地快照和本轮独立离线 2° 载入只验证本地路径。
- `verify_phase5_stability.py --root ROOT_A ROOT_B --cycles 24` 在两个已复制真实驱动的数据根间切换。50.54 秒完成 48 个成功网格、48 个缓存命中、24 个块间取消、24 次双模型导出（336 个文件）与历史重开。日志按任务和运行 ID 验证，5 MiB 配置下观察到一次主动触发的生产日志轮转，结束时无运行下载和待发布的项目暂存文件。

| 资源采样 | 运行前 | 第 1 轮 | 第 12 轮 | 第 24 轮 |
| --- | ---: | ---: | ---: | ---: |
| RSS（十进制 GB） | 0.188 | 0.699 | 1.074 | 1.115 |
| 进程峰值 RSS（十进制 GB） | 0.188 | 0.699 | 1.074 | 1.116 |
| Python 线程 | 1 | 1 | 1 | 1 |
| 原生线程 | 20 | 20 | 19 | 19 |
| 打开的文件描述符 | 6 | 12 | 12 | 12 |

样本覆盖两个真实内核、Numba JIT、Qt 以外的服务、图形与文件导出依赖。24 轮后半程 RSS 继续增加约 42 MB，暂无法据此判断长期内存上限。

## 真实备份恢复

复制 Phase 4 已验收目录。使用 `thermodensity-data backup SNAPSHOT --previous-root RECORDED_ROOT`、`verify-backup SNAPSHOT` 和 `restore SNAPSHOT NEW_ROOT`。源副本中 DuckDB schema 为 v3。快照包含 25 个文件、46,610,853 字节和 16 个外部引用。外部项属于继承的 Phase 3 结果和导出。一个 GFZ 原始文件在库中以小写 `ap` 引用，macOS 卷的实际目录拼写是 `Ap`。清单记录映射并在恢复中保留原引用。

通过 macOS `sandbox-exec` 禁止验证进程联网，并禁止它读取原仓库数据、备份源副本、备份载荷和 appData。恢复到新路径后运行 `python scripts/verify_phase5_restore.py --data-root NEW_ROOT`，再用 `QT_QPA_PLATFORM=cocoa python scripts/verify_phase4.py reopen --data-root NEW_ROOT` 核对桌面。现行观测与可查询修订均为 102 条，原始响应与驱动文件 SHA-256 逐项一致。打开以下两个原运行、核对 NPZ 文件哈希及数值哈希，再回读 14 个已登记导出文件。PNG 可解码且约 300 dpi，NetCDF、CSV、Parquet 的密度按原数组逐值相等。

| 模型 | Phase 4 原运行 ID | NPZ 文件 SHA-256 |
| --- | --- | --- |
| NRLMSIS 2.1 | `eb418a20-b451-489a-9196-545e579f6f89` | `fb8413819e3d073a99057b02a560ddfea05ff1421ad1615f88879160d859422b` |
| JB2008 | `5c7b723d-5cf1-4a5f-be21-ffc68520f760` | `2ed4cc7b874d944731241e1c01209a1cb1b42da1f58fd47f64dac62c75680111` |

集成测试额外覆验已提交 WAL、正在备份时并发写入、备份进程中止、磁盘不足、文件缺失和被改写、已有目的目录及 schema v1 的迁移。移除外部 Manual 文件时，历史仍可查实际驱动和原网格，重跑明确提示需原文件。外部导出与驱动可根据清单中的原路径和 SHA-256 另行核验。底图与日志排查方法见 [用户指南](USER_GUIDE.md#备份和恢复)。

## 科学与 Cocoa 复验

空结果缓存使用真实 GFZ、SET 副本。命令为 `python scripts/verify_phase3.py --data-root ROOT`，以及用 Cocoa 顺序执行 `python scripts/verify_phase4.py compute|reopen|empty --data-root ROOT`。地图资源使用独立复制的 Natural Earth 1:110m 文件。Cocoa 验收的代码提交为 `44e9ba0`。运行条件为 2025-01-01 12:00 UTC、400 km、2°，两场均为 91×180、每模型 16,380 点，密度单位 kg/m³。Phase 3 点核验、块长变化、读回及科学元数据保持一致。

| 模型及驱动 | 数值 SHA-256（与 Phase 3/4 相同） |
| --- | --- |
| NRLMSIS 2.1 · Database 仅本地 GFZ | `a155e9510a74b0693bade869ba891e5d07d6a065e9acb802e8f74207060048e5` |
| JB2008 · Automatic 归档 SET | `86ceb05f500553fa0a769ea14109d469178602603af8e140756d22d71a45c7a6` |

Cocoa 首次任务约 3.16 秒，缓存重跑约 0.59 秒。Plate Carrée 默认双图共用色标和 `jet`，Robinson 点选在纬度 −16°、经度 62° 对应第 37 行、第 121 列。NRLMSIS 2.1 和 JB2008 点值分别为 1.0865714578089936×10⁻¹¹、1.2171423722987368×10⁻¹¹ kg/m³。三种差异均显示公式、单位与屏蔽点数。两模型导出包含 14 项。核对 NetCDF 四维坐标、密度单位、运行 ID 和驱动时标，CSV 与 Parquet 核对坐标和数值，PNG 核对解码和 dpi。跨进程离线重开与无驱动空库、网络失败后取消均通过。默认 42 天前 12:00 UTC、离线无海岸线降级、三种驱动模式隔离和预测质量政策继续由自动化回归验证。

## AGENTS.md §10.2 逐项验收

| A · 工程和 Git | 判定与证据 |
| --- | --- |
| 全新 Python 环境按 README 安装 | 通过。直接 wheel 与 sdist 的 clean install |
| 锁文件一致 | 通过。`uv lock --check` |
| src 布局与分层 | 通过。模块、CLI 与构建清单核对 |
| Git 仓库 | 通过。基线、开发分支与 worktree 已核对 |
| 忽略数据库、缓存、原始数据和导出 | **复核未通过**。默认 `data/` 和数据库文件已忽略。仓库内实际使用的 `appData/` 仍有 12 个缓存、3 个原始数据文件和 28 个导出文件可被 Git 暂存。打包白名单另行通过。 |
| 阶段提交可追踪 | 通过。见本报告 Git 记录 |
| README 涵盖安装、启动、目录、测试、故障 | 通过。两种安装路径实测 |

| B · 数据系统 | 判定与证据 |
| --- | --- |
| OMNI 小时数据下载入库 | 通过。离线产品与入库测试，真实 HTTPS 证据沿用 Phase 1 |
| OMNI 高分辨率和原分辨率 | 通过。1/5 分钟 fixture、产品筛选，真实证据沿用 Phase 1 |
| GFZ ap、Ap、Kp | 通过。Provider 及同步 fixture，恢复真实 GFZ 观测 |
| Kyoto Dst、AE、SYM-H | 通过。HAPI 元数据及独立指数测试，真实 HTTPS 证据沿用 Phase 1 |
| 查询任意已有区间 | 通过。数据浏览、半开区间及查询过滤测试 |
| 重启后持久 | 通过。运行、观测、修订及下载状态重启核对 |
| 自动发现缺口 | 通过。段检测、Cocoa 空库 |
| 自动仅获取缺失或需刷新窗口 | 通过。分块补齐、provisional → definitive 及进程重试 |
| 断网保留已存数据及缺失提示 | 通过。Cocoa 空库、HTTP fixture 和取消后保留分块 |
| 填充值不作为真实记录 | 通过。数据质量和历史同步测试 |
| 来源、版本、分辨率、质量可查 | 通过。当前及修订接口、驱动追溯及恢复 |

| C · 模型计算 | 判定与证据 |
| --- | --- |
| NRLMSIS 2.1 固定基准 | 通过。NRL 日 Ap 与 storm-time |
| JB2008 固定基准 | 通过。Orekit 点与 SET 输出范围核对 |
| 两模型单位、时间和坐标 | 通过。固定点、全球抽点、NetCDF 回读 |
| 缺驱动拒绝或明确处理 | 通过。三种模式隔离与 Cocoa 空库 |
| 超高度阻止或提示 | 通过。模型验证与 GUI 输入回归 |
| DTM 正式状态须经代码、许可和回归 | 通过。保持不可用或待许可状态 |

| D · 全球网格和地图 | 判定与证据 |
| --- | --- |
| 指定 UTC/高度生成全球场 | 通过。真实驱动复验证据 |
| 默认 2° 输出 91×180 | 通过。每模型 16,380 点 |
| 纬度/经度与数值对应 | 通过。非对称点、坐标及 CSV/Parquet 回读 |
| 密度 kg/m³ | 通过。适配器、地图和 NetCDF |
| log10 图 | 通过。Cocoa |
| 经纬度、海岸线、色标、单位 | 通过。Cocoa 含底图，离线降级通过自动化 |
| 至少两个**正式可用**模型同网格比较 | **未通过**。同网格比较已验证，两个模型仍是 experimental，所需授权及正式状态待确认 |
| 同一色标 | 通过。Cocoa 默认并排及导出 |
| 差值公式与单位 | 通过。三差值、掩码及比较 NetCDF |

| E · 结果管理 | 判定与证据 |
| --- | --- |
| 导出 NetCDF | 通过。四维读回及数值哈希 |
| 导出 CSV 和 Parquet | 通过。坐标与密度逐值回读 |
| 导出 300 dpi PNG | 通过。解码及 dpi |
| 文件含模型、时空/网格、驱动、软件版本 | 通过。NetCDF/Parquet、CSV 摘要列、PNG 描述与整套 JSON |
| 历史可查询 | 通过。Cocoa 跨进程和异路径恢复 |
| 缓存命中和失效 | 通过。代码、依赖、驱动值、时标、质量/来源修订及并发复验 |

| F · 稳定性和代码质量 | 判定与证据 |
| --- | --- |
| 全部自动化测试 | 通过。134 通过 |
| Ruff | 通过。lint 和格式 |
| mypy | 通过。严格模式 |
| 后台任务不冻结 GUI | 通过。offscreen Qt 定时器、Cocoa 进度及退出 |
| 网络异常不崩溃 | 通过。含真实进程离线与 HTTP fixture |
| 坏数据库/写入失败有明确提示 | 通过。CLI 损坏库、路径阻挡、ENOSPC 和备份原子发布测试 |
| 取消释放资源 | 通过。子进程释放、Qt worker、循环句柄和线程采样 |

### MVP 清单复核

2026-11-22 在 macOS 27.0 arm64 上，以 `18ebed6` 为代码基线，用 Python 3.11.18 和 uv 0.13.9 复核。44 项通过，2 项未通过。本机证据位于 Git 忽略目录 `data/mvp-audit.5SUW2n/`。[AGENTS.md §10.2](../AGENTS.md#102-mvp-验收清单)

| 清单 | 通过 / 总计 | 本轮证据 |
| --- | ---: | --- |
| A · 工程和 Git | 6 / 7 | `uv sync --locked --python 3.11` 在新环境成功。`uv lock --check` 和 `python -m build` 通过。在源码目录外按 README 的哈希锁安装 wheel，三个入口报告 `0.1.0.dev5`。Phase 0–5 的可追踪提交分别包括 `6803eeb`、`8059c7e`、`6735334`、`ca0052f`、`fa79dc9` 和 `18ebed6`。`git check-ignore` 和 `git ls-files --others --exclude-standard -- appData` 确认仓库内 `appData/` 的忽略缺口。 |
| B · 数据系统 | 11 / 11 | 在独立空库手动执行 9 个真实 HTTPS 小窗口同步，共 153 条变量观测。新进程按原窗口离线检查均覆盖完整。查询复核来源 URL、原始文件、采样周期、质量和 Kyoto 版本。自动补齐、仅下载所需窗口、断网保留、填充值转空和修订另由 [同步测试](../tests/integration/test_synchronization.py) 及 [仓储测试](../tests/integration/test_observation_repository.py) 覆盖。 |
| C · 模型计算 | 6 / 6 | `pytest -q tests/model_regression` 为 10 通过。用实际适配器验证 NRLMSIS 2.1 的 1001 km 与 JB2008 的 89 km 均被拒绝并报告允许范围。Cocoa 的空库任务报告缺驱动。DTM2013 和两个 DTM2020 变体保持不可用或待许可。[模型验证](MODEL_VALIDATION.md) · [DTM 状态测试](../tests/unit/test_dtm_catalog.py) |
| D · 全球网格和地图 | 8 / 9 | 用真实 GFZ 和 SET 历史归档在隔离数据根复算 2025-01-01 12:00 UTC、400 km 的两个 91 × 180 场。数值哈希与此前一致，两个块长和非对称格点通过。Cocoa 双图显示共用 log10 色标和海岸线，三类差值图复验通过。模型注册表中的正式可用模型数为 0。[发布权利核查](RELEASE_RIGHTS.md) |
| E · 结果管理 | 6 / 6 | 每套 14 个制品。NetCDF、CSV、Parquet 数值回读，6 张 PNG 解码并核对约 300 dpi，逐格式核对模型、UTC、高度、网格、驱动来源和软件版本。Cocoa 新进程重开原任务，同输入重跑取得缓存命中。输入变动由 [缓存回归](../tests/integration/test_grid_tasks.py) 核对。 |
| F · 稳定性和代码质量 | 7 / 7 | `pytest -q --cov=thermodensity --cov-report=term-missing` 为 134 通过、0 失败、0 跳过、语句覆盖率 90%，有 1 条 pyatmos 上游弃用告警。Ruff lint、格式、mypy（99 个源文件）和三个 pre-commit 钩子通过。Cocoa 重现网络失败及重试取消，Qt 响应、坏库提示、写入失败和取消释放由 [GUI 测试](../tests/gui/test_data_workflow.py)、[CLI 测试](../tests/integration/test_cli.py) 和 [进程测试](../tests/integration/test_workspace_processes.py) 核验。 |

手动数据源检查使用 `thermodensity-data sync SOURCE PRODUCT START END --mode online`，随后以 `--mode offline` 重开检查。OMNI 小时、1 分钟、5 分钟产品分别以 3600、60、300 秒入库，每个产品 45 条变量观测。GFZ `ap`、`Ap`、`Kp` 和 Kyoto `hour_dst`、`hour_ae`、`min_asysym` 各 3 条。样本取自 2024-05-10 至 13 日的部分区间，以及 Kyoto 小时 AE 的 1986-01-01 00:00–03:00 UTC。科学和原生桌面复验使用 `scripts/verify_phase3.py` 与 `scripts/verify_phase4.py compute|reopen|empty`，均使用独立数据根。

## AGENTS.md §11.6 逐项结果

| 门槛 | 判定与证据 |
| --- | --- |
| 1 干净安装 | 通过。两个分发路径各自使用锁定环境 |
| 2 全部测试 | 通过。134 项 |
| 3 代码质量 | 通过。锁、Ruff、mypy、pre-commit |
| 4 模型固定点 | 通过。10 项 |
| 5 完整全球网格 | 通过。实际 GFZ 和 SET 2° |
| 6 多模型比较 | 通过。两个研究模型、统一色标及三差值 |
| 7 NetCDF 元数据 | 通过。Cocoa 与干净安装文件读回 |
| 8 重启持久性 | 通过。旧库迁移、恢复后数据库与原运行重开 |
| 9 网络断开 | 通过。Cocoa fixture、系统沙箱和本地归档读取 |
| 10 Git 状态和历史 | 通过。独立工作树、明确暂存、可追踪增量。工程验收后使用 `git merge --ff-only`，两分支最终哈希记录在本机证据中 |
| 11 版本与 CHANGELOG | 通过。`0.1.0.dev5`、GUI、CLI 和发行元数据一致 |
| 12 验收报告 | 通过。本文及本地证据 |

## Git 与交接

阶段增量为 `d1e9743`（计划）、`406c26a`（打包边界）、`f22de80`（取消）、`ae3c05f`（数据根锁）、`c8aebb0`（备份和恢复）、`c845644`（网络）、`9e77764`（中断和路径）、`c941370`（开发版本）、`cb9f091` 与 `44e9ba0`（耐久和原生验证）、`139aafb`（手册、权利与最终故障用例）。本报告随后提交。可用 `git log --oneline 1e9c9ba..main` 与 `git rev-parse main codex/phase5-stability-release` 复核。本机证据保存于 Library Application Support 下独立的 ThermoDensity Studio Phase 5 验收目录。

发布前由项目所有者选择项目自身许可证、明确研究与业务发布范围，并就 NRL、SpaceWx/SET 及相关数据和输出取得所需许可。随后在拟支持的平台核实安装、Qt 与文件系统行为，并重新检查两种模型的正式可用条件。[权利核查](RELEASE_RIGHTS.md) · [待核查事项](OPEN_ISSUES.md)
