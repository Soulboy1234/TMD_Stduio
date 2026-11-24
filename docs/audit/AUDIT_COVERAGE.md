# 审计覆盖与复现

2026-11-24，Git `e3cd45e`，分支 `codex/project-bug-audit`。本文件是本次执行记录。缺陷影响与修复标准分别见[审计报告](BUG_AUDIT_REPORT.md)和[修复计划](BUG_FIX_PLAN.md)。

> 历史记录：本次审计针对使用 PySide6 的 v1.1.0 界面。v1.2.0 已删除 `src/thermodensity/gui/`、`workers/qt_worker.py` 与 macOS `.app`，界面改为本地回环服务加浏览器页面（`src/thermodensity/web/`），对应测试为 `tests/web/`。文中 `gui/*`、`tests/gui`、Qt offscreen 与 `PySide6 6.12.0` 等条目描述的是审计当日状态；`probe_audit.py` 中的历史选择探针已改写为控制台的历史打开守卫检查，其余探针保留原文。

## 环境与基线

| 项目 | 本次核对 |
|---|---|
| 系统与工具 | macOS 27.0 / arm64，Git 2.54.0，系统 python3 为 3.9.6，项目已有 .venv 为 CPython 3.11.18；可用空间约 1.1 TiB |
| 实际依赖 | 对照 uv.lock，NumPy 2.4.6、pandas 2.3.3、DuckDB 1.5.6、pymsis 0.13.0、pyatmos 1.2.7、pyerfa 2.0.1.5、PySide6 6.12.0、xarray 2026.9.0、pytest 9.2.0、pytest-cov 7.1.0、Ruff 0.17.6、mypy 2.4.1 版本一致。此对照仅涉及列出的包 |
| 工作区 | `pwd`、`uname -srm`、`df -h .`、`git status --short --branch`、`git branch --show-current`、`git log -5 --oneline`、`git ls-files`。原分支干净，新审计分支同一 HEAD |
| 项目入口资料 | 根 AGENTS.md 是唯一跟踪的代理指引；README、CHANGELOG、REQUIREMENTS、ARCHITECTURE、DATA_DICTIONARY、MODEL_VALIDATION、ACCEPTANCE、OPEN_ISSUES、RELEASE_RIGHTS、USER_GUIDE、DECISIONS、BUILD_LOG，另查 fixtures 与模型回归说明。阶段计划按 REQUIREMENTS、ACCEPTANCE 与 BUILD_LOG 对照 |
| 隔离 | 使用 pytest 临时根和自建临时目录，HTTP 为 mock，Qt 为 offscreen。最终复跑用 macOS sandbox-exec 禁止远端 IP 出站。未对用户 data、appData、appVersion 中的观测、运行或备份进行实验 |

## 实现模块与文件

下表从 `src/thermodensity/` 起算，列出文件名时省略 `.py` 后缀。共 92 个跟踪的 Python 源文件，加 1 个 py.typed。所有包初始化文件及标记文件按导入、静态检查或打包路径覆盖。**重点追踪**表示检查实现、调用者及输入输出；**接口检查**表示阅读契约和选定路径；测试通过只适用于下述实际选择集合。

| 模块及文件 | 检查状态与证据 | 剩余边界 |
|---|---|---|
| 包根 `__init__, __main__, py.typed`；`app/{bootstrap,main,data_cli,simulation_cli}` | 接口检查，启动、版本、默认根、CLI 参数与错误传播；数据 CLI 重试跨 GUI 记录复现 013 | 真实双模型 grid CLI 因后端条件未运行 |
| `core/{config,exceptions,files,grid,logging,operation,result,schemas,workspace_lock,workspace_paths}` | 重点追踪 UTC 归一化、广播、经纬轴、SI 输出、哈希输入、原子发布、取消、可重入根锁及路径重定位；007、011 和进程/备份测试 | UTC 闰秒没有由 Python datetime 定义新表示；Windows 文件锁未实机验证 |
| `data/{types,quality,coverage,synchronization}`；`data/ingestion/archive` | 重点追踪半开窗口、缺口与 stale、Decimal 填充码、分块/退避、大小/部分响应、原始字节哈希；503 有旧值见 003 | 实际限流和连续几个月的大数据量未压测 |
| `data/providers/{base,gfz,hapi,kyoto_hapi,omni,omni_daily,jb2008_drivers}` | 重点追踪 GFZ Ap/ap 大小写、Kp 以 1/3 为步长的编码、OMNI 日通量、GSE/GSM 共享 X 轴、Kyoto 时间偏移和版本、SET 年积日与 Ssrc。本机 fixture 验证解析、缺值和部分 HAPI 列 | 真实服务当日端点、字段增删、发布标记和许可未重新联网核对 |
| `data/database/{schema,migrations,backup}`；`data/repositories/{observations,coverage,model_runs}` | 重点追踪 v1–v4 列/视图、修订优先级、原始文件关联、时效状态、实际驱动、历史与制品 SHA；旧库、回退修订、覆盖及备份用例 | 大型旧库迁移、断电和跨机器恢复未重演 |
| `models/{base,registry,nrlmsis21,jb2008,dtm2013,dtm2020,unavailable}` | 检查模型注册/状态、几何、外部函数参数、范围和输出，两个真实 Adapter 的边界用 mock 核验证；DTM 拒绝运行的测试通过 | 真实 Fortran 或 Numba 数值核未执行，DTM 无已接入数值核 |
| `models/drivers/{base,resolver,manual,timed,database,nrlmsis_automatic,nrlmsis_database,jb2008,jb2008_automatic}` | 重点追踪模式派发、窗口、张量、质量、自动文件与本地修订证据；001–003、005–007、014。对照已安装 pymsis 0.13.0 的 utils.py 中日期滞后、ap 表及警告实现 | CelesTrak 真实冷缓存、SET 发布件修订、上游预报来源仍依赖外部证据 |
| `compute/{cache,comparison,grid_runner}` | 重点追踪经纬度分块、三种公式和掩码、有主运行的缓存命中、NPZ manifest、SHA 与 owner。合成网格多块、同键重算、异根冷算，001、004 | 偏差量级只对明确给出的合成函数有效 |
| `services/{data_service,desktop_data,desktop_workspace,model_service,simulation_service,manual_drivers,history_service,export_service,backup_service}` | 重点追踪下载到解析、数据库到网格、工作区组装、模型历史重开、Manual 哈希、科学制品登记、快照校验及恢复；003、004、011、013 | 外部 Manual 原件丢失、根外导出等既有使用边界按文档，不以测试重建原件 |
| `export/{netcdf,tables}`、`visualization/density_map` | 对照 time/altitude/latitude/longitude 维、表格 C 序、数值单位、源字段、色标、经度接缝、降级。合成 D.7 走完整导出及回读；坏底图 008 | 真实数据科学文件的全量回读沿用历史证据 |
| `gui/{main_window,preferences}`、`gui/pages/{history,models,simulation,data_center}`、`gui/widgets/{inputs,maps}`、`gui/dialogs/__init__` | 接口与重点回调检查，含工作区切换、模式、图上选点、历史选择、同任务 A/B、模型状态和后台完成信号；8 项仓库 GUI 用例及 012 | 未逐像素检查每个页面；窗口系统原生操作、显示器 DPI 和长时资源未实测 |
| `workers/{qt_worker,compute_worker}` | 接口检查及任务用例，覆盖取消、部分成功/失败、进度与任务结果；涉及真实核的五个进程实例依 BUG-009 另记 | 网络请求/原生块内的取消延迟未测 |
| `scripts/{init_database,check_environment,smoke_test_models}`、`scripts/acceptance/{verify_phase3,verify_phase4,verify_phase5_restore,verify_phase5_stability}` | 前两个脚本通过环境检查/既有 CLI 测试触及。Phase 3 D.7 真实门槛、合成正向流程实测。其余按输入、假设、真实归档与内核需求审查入口 | 后三份历史验收脚本及真实模型 smoke 未运行；无新增原生窗口、历史运行 ID 或资源稳定性证据 |
| `hatch_build.py, pyproject.toml, uv.lock, .pre-commit-config.yaml, .gitignore, .python-version` | 接口与分发检查；测试临时 clone 完成白名单及修订号核对，另完成实际 sdist→wheel 构建 | 无 uv 的 hook 失败，未另装依赖；没有制作独立桌面安装器 |

33 个跟踪的 `test_*.py` 文件均经 pytest 收集。审查关注科学断言的单位、绝对容差、合成 adapter 与真实调用边界，以及备份、重算、旧记录等组合后的断言。具体缺口见报告第 10 节。 [审计结论](BUG_AUDIT_REPORT.md)

## 实际命令与结果

以下命令在仓库根执行。为便于复用，将本次随机临时目录写为 `$AUDIT_TMP`。

```sh
AUDIT_TMP="$(mktemp -d)"
export QT_QPA_PLATFORM=offscreen XDG_CONFIG_HOME="$AUDIT_TMP/config"
export MPLCONFIGDIR="$AUDIT_TMP/mpl" COVERAGE_FILE="$AUDIT_TMP/coverage"
.venv/bin/python scripts/check_environment.py
.venv/bin/pytest --collect-only -q
```

共 143 项，包含 58 项单元、8 项 GUI、67 项集成、10 项模型回归。下一命令执行全部 58 项单元、8 项 GUI 和 50 项集成。普通离线运行 116 通过、0 失败、0 跳过；以下断网复跑同样 116 通过、0 失败、0 跳过，19.89 秒，生产包 5309 条语句、837 条未覆盖，取整 84%。

```sh
AUDIT_FILTER='not test_nrlmsis_grid_to_netcdf and not test_jb2008_grid_blocks_match_point_and_preserve_temperature and not test_restore_reopens_history_with_external_manual_file_missing and not test_automatic_calls_native_download_then_uses_cache and not test_overview_reports_only_flagged_native_drivers and not test_database_fills_exact_windows_and_offline_reuses_rows and not test_explicit_model_option_selects_daily_ap and not test_same_grid_key_across_processes and not test_recover_unregistered_cache and not test_recover_export_registration'
sandbox-exec -p '(version 1)(allow default)(deny network-outbound (remote ip))' \
  .venv/bin/python -m pytest -q --cov=thermodensity --cov-report=term \
  --basetemp "$AUDIT_TMP/pytest" tests/unit tests/gui tests/integration \
  --ignore=tests/integration/test_jb2008_modes.py \
  --ignore=tests/integration/test_model_comparison.py \
  --ignore=tests/integration/test_grid_exports.py -k "$AUDIT_FILTER"
```

| 未执行的原用例 | 项数 | 真实调用依赖 |
|---|---:|---|
| tests/model_regression/ 两个模型文件 | 10 | NRL 日/风暴、Orekit 精确点和 SET 量化驱动参考 |
| test_jb2008_modes、test_model_comparison、test_grid_exports | 5 | 整文件分别 2、1、2 项；真实后端计算后才核对数据或制品 |
| test_global_grid、test_backup、test_nrlmsis_drivers 中筛出的部分 | 7 | 分别为 2、1、4 项；保留不会计算的失败路径、网格轴及其他备份用例 |
| test_workspace_processes 中三个函数的五个实例 | 5 | 子进程 Manual 请求仍使用真实 NRL 包装。探针 009 已在公开函数入口截停确认 |
| 合计 | **27** | 命令未收集 15 项，另有 12 项 deselected。互斥分类，与 143 − 116 一致 |

```sh
sandbox-exec -p '(version 1)(allow default)(deny network-outbound (remote ip))' \
  .venv/bin/python -m pytest -q -s docs/audit/probe_audit.py
.venv/bin/python scripts/acceptance/verify_phase3.py --d7 --data-root "$AUDIT_TMP/d7"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy src/thermodensity scripts
.venv/bin/python -m build --no-isolation --outdir "$AUDIT_TMP/dist"
uv lock --check --offline
.venv/bin/pre-commit run --all-files
```

- 独立探针 16 通过、0 失败，断网复跑 2.26 秒。坏底图触发 reader 解码错误；Qt 输出字体别名提示。仓库基线没有 pytest warning 摘要。本次未导入真实 JB 内核，不据此判断其历史弃用告警已经解决。
- D.7 预期退出 2，列出两个实验状态和两项具体使用依据缺口，未报指纹不符。Ruff lint、最终 152 个文件格式、99 个源文件类型检查通过。已有构建环境生成 v1.1.0 的 sdist 和 wheel。无 uv 可执行文件，锁校验返回 command not found；三个 pre-commit hook 均返回 `Executable uv not found`。未把这三项记作代码检查通过。
- 另用 `shasum -a 256 .venv/lib/python3.11/site-packages/pymsis/tests/msis2.1_test_ref_dp.txt` 核对随包 NRL 数值参考，结果 `59210a442f175b6b3f9e15034856989eea46d54ddb4fe3057a289a77512b7ce3` 与仓库历史记录一致。按请求秒和高度定位三个日 Ap 样本，直接从参考文本换算后的密度依次为 1.1310e−10、1.3300e−10、1.3000e−10 kg/m³，温度为 675、771.75、848.01 K，逐项与回归测试的参考输入核对一致。本次没有重新计算这些模型输出。 [参考来源及历史误差](../MODEL_VALIDATION.md#nrlmsis-21)
- 交付核对使用 `git diff --check`、对新增文件的空白差异检查、Markdown 本地链接及锚点核验、`git status --short --branch -uall`。生产目录及原测试均无跟踪改动。

## 独立探针使用说明

[probe_audit.py](probe_audit.py) 只在显式指定文件时收集。每个编号函数对应同号缺陷，使用 `-k test_004` 可单独复现。探针生成的数据库、缓存、备份及合成源文件均写入 pytest 创建的临时目录。004 删除的是该用例刚生成的合成 NPZ。009 的子进程在内核包装函数入口抛出哨兵异常。合成 GFZ 响应、模型场与手工驱动仅用于验证代码行为。两项无编号的科学对照分别检查 JB 时间几何、取样、比较公式和 NRL 包装输入输出；第三方大气数值核均由哨兵或纯 Python fixture 替代。

如修复后编号探针失败，应检查其旧行为是否已消失，再运行对应的正式回归。下阶段实际大气密度回归、生产条件下的最近数据源、不同目标 OS 和长时资源消耗分别需要已核实的后端使用依据、经许可的源数据、目标机器和独立数据根。 [后续验收](BUG_FIX_PLAN.md)
