# ThermoDensity Studio

ThermoDensity Studio 是本地热层中性大气质量密度模拟与可视化工具。当前版本为 **[5.2.0 开发基线](docs/ACCEPTANCE.md#520-开发基线)**。密度和轨道模拟共用驱动设置与手动 CSV 模板。新版支持 OMNI 原档补齐，修复 UTC 解析、模型停用、轨道取消和曲线抽样问题。更新后请同步锁定依赖并刷新已打开的控制台页面。详见[更新日志](CHANGELOG.md#520--2026-12-17--开发基线)。

浏览器控制台支持同步 NASA OMNI、GFZ 与 Kyoto WDC 数据，计算、比较和导出全球密度场、定点时序及时变剖面，查看交互球面及相对平静参考的扰动。轨道模拟可设置三种初值、传播轨迹、对比历史结果并导出科学文件，范围见[轨道用户指南](docs/USER_GUIDE.md#轨道模拟开发增量)。

NRLMSIS 2.1、JB2008 和 TMD_ResNetModel 均为 `experimental`。完整轨道方案和正式发布仍有未验收项，见[轨道验证](docs/ORBIT_VALIDATION.md)、[发布门槛](docs/ACCEPTANCE.md#正式发布门槛)与[发布权利](docs/RELEASE_RIGHTS.md)。

## 安装与启动

在仓库根目录使用 Python 3.11 与 uv 安装锁定依赖。`.venv/` 是可随时重建的
本机产物，不属于可移植源码；把整个目录复制到其它位置后，优先直接运行对应平台的
一键启动脚本，它会从当前目录加载 `src/`，检查 Python 与依赖，并在环境失效时调用
`uv sync --locked --python 3.11` 重建。

```bash
uv sync --locked --python 3.11
uv run --locked thermodensity
```

启动器在 `127.0.0.1` 上拉起本地 HTTP 服务（默认端口 8765，被占用时自动退到空闲端口），并把控制台地址打印到终端，随后用系统默认浏览器打开该页面。界面是随包分发的静态页面，不再依赖 Qt 或原生窗口；关闭终端里的进程（或在页面右上角点“退出”）即停止服务。

### TMD_ResNetModel 数据库驱动

实验模型 `tmd_resnet` 支持 300–460 km，默认从当前数据库读取历史驱动。先按[本地资产说明](src/thermodensity/models/tmd_resnet/README.md)准备权重。Git 和安装包不含权重。安装可选后端后使用以下命令启动或做本机基准核对。

```bash
uv sync --locked --extra tmd-resnet
uv run --locked --extra tmd-resnet python scripts/acceptance/benchmark_tmd_resnet.py
uv run --locked --extra tmd-resnet thermodensity
```

默认 `uv run` 可能同步移除未选择的可选依赖；使用该模型时保留 `--extra tmd-resnet`。
Apple Silicon 的原生 arm64 环境会随该选项安装 Metal。更新依赖后重启控制台，
在 TMD 运行记录的 `calculation_metadata.runtime` 或服务日志查看 `matmul=GPU:0`。
该字段记录首层矩阵乘法探测结果。驱动处理和其它模型仍可占用 CPU，小批量推理也可能比 CPU 慢。
“推理批量上限（行）”保留模型默认即可在 Apple Silicon 上按内存余量和压力自动选择。
历史网格重跑自动沿用已记录的 `max_batch_rows`。新建任务复现时可手动选择同一档位。详见[批量选择](docs/MODEL_VALIDATION.md#tmd_resnetmodel)。

每个模拟时刻需要此前 57 小时加 8 分钟的 OMNI 分钟数据，以及目标日前后各 40 天的日 F10.7。新建数据库任务默认使用「全部驱动线性插值」，需备齐相邻分钟和相邻 UTC 零时所对应的日值与居中窗口，最远用到目标日后第 41 天。居中窗口可能用到事后观测，请选择资料齐全的历史时段。缺测处理和数据库准备见[用户指南](docs/USER_GUIDE.md#tmd_resnetmodel-数据库计算)。密度与轨道模拟均可在[手动驱动文件](docs/USER_GUIDE.md#手动驱动文件)模式导入 [TMD 合成 CSV](docs/examples/tmd_resnet_orbit_synthetic.csv)。标准差与采样细节见[模型验证](docs/MODEL_VALIDATION.md#tmd_resnetmodel)。

### 一键启动与关闭

仓库根目录有四份双击脚本，按平台选一份即可。脚本会自行 `cd` 到仓库根，所有项目
路径都从脚本位置计算；可用的 `.venv` 会直接复用，缺失、跨平台或复制后失效时通过
PATH 中的 `uv` 自动重建：

| 平台 | 启动 | 关闭 |
| --- | --- | --- |
| macOS | `start-macos.command` | `stop-macos.command` |
| Windows | `start-windows.cmd` | `stop-windows.cmd` |

启动脚本等价于 `thermodensity --start`：控制台在后台运行并打开浏览器，终端窗口随即退出；若已经有实例在监听，则只打开它的页面，不会重复启动。关闭脚本等价于 `thermodensity --stop`：逐个请求 `/api/shutdown`，超时后再按进程终止，最后清理运行记录；没有实例时提示“未在运行”并正常退出。

运行状态记录在用户级 `runtime.json`（Windows `%APPDATA%\ThermoDensity Studio\runtime.json`，其它平台 `$XDG_CONFIG_HOME/thermodensity-studio/runtime.json`，可用 `THERMODENSITY_RUNTIME` 覆盖），内容含 pid、真实端口、URL、数据根与不可逆的安装副本标识；项目内数据根写成相对路径，不泄露或固化项目位置。同目录的 `instances/<pid>.json` 为每个运行中的控制台各留一条登记：`runtime.json` 会被下一次启动覆盖，而实例登记只由该进程退出时删除，因此 `--stop` 能关掉全部实例（包括记录丢失后仍在服务的那一个，以及终端里前台启动的实例），`--start` 也会接管它而不是再开一个。

```bash
uv run --locked thermodensity --start   # 后台启动并返回
uv run --locked thermodensity --status  # 打印 JSON 状态，未运行时退出码 1
uv run --locked thermodensity --stop    # 停止全部已登记实例
```

Windows 还可以生成桌面与开始菜单快捷方式：

```powershell
uv run --locked python scripts/create_windows_shortcut.py
```

脚本默认同时写入桌面与开始菜单的 `ThermoDensity Studio.lnk`（`--location desktop|start-menu|both` 可缩小范围），工作目录设为仓库根，窗口样式为最小化，图标默认取解释器自带的图标，可用 `--icon path\to\app.ico` 替换。`--dry-run` 只打印 JSON 格式的快捷方式配置，不改动系统。

常用参数包括 `--host`（仅接受 `127.0.0.1` 或规范化为该地址的 `localhost`）、`--port`（`0` 表示随机）、`--no-browser`（只起服务）、`--data-root`（只在本次会话生效，不改写已记住的默认数据根）。三个入口从同一包元数据读取版本。

```bash
uv run --locked thermodensity --version
uv run --locked thermodensity-data --version
uv run --locked thermodensity-grid --version
```

## 数据目录与备份

控制台按 `--data-root`、`THERMODENSITY_DATA_ROOT`、上次保存的路径、启动目录下的 `data/` 依次选择数据根。CLI 默认使用 `data/`，也可用环境变量指定。在「Studio设置」中可更改未被环境变量锁定的路径。偏好位置、路径规则与各目录用途见[启动与数据目录](docs/USER_GUIDE.md#启动与数据目录)。

对日常数据根，在空闲时使用应用的备份命令。恢复目标为新的目录，父目录须存在。

```bash
export THERMODENSITY_DATA_ROOT=./data
mkdir -p ./backups
uv run --locked thermodensity-data backup ./backups/latest
uv run --locked thermodensity-data verify-backup ./backups/latest
uv run --locked thermodensity-data restore ./backups/latest ./restored-data
```

备份命令会收录已保存的轨道、扰动值以及 `orbit_inputs/` 中的验证输入和标定记录。早期备份可能缺少这些文件，恢复前请核对清单并保留原件。根外文件和恢复步骤见[备份和恢复](docs/USER_GUIDE.md#备份和恢复)。

后续开发从 `main` 新建分支。5.2.0 开发基线的本机归档目录为 `../appVersion/v5.2.0/`，包含主分支历史、源码、构建包、验证记录和清理前的代码。旧版 `../appVersion/v5.1.3/` 继续保留，`../appVersion/v5.0.1/` 保留清理前的分支历史。恢复时先按备份中的 `README.md` 核验 `SHA256SUMS`，再克隆到新目录。数据库、运行结果及本地模型权重需单独保管。

升级到 5.0 前的 4.2.0 完整快照位于本机 `../appVersion/pre-5.0-4.2.0-b3e2cb3/`。该提交含旧标签 `4.2` 之后的清理及启动加速。恢复前先读快照内的 `RESTORE.md`，校验 `SHA256SUMS`，在新目录保留权限解包。旧快照 `../appVersion/v4.2/` 继续保留。两份快照仅供本机恢复，不随仓库分发。

## 测试与构建

按[贡献指南](CONTRIBUTING.md#开工前)同步锁定的开发环境后，可用[统一离线检查](docs/ACCEPTANCE.md#离线提交与合并检查)。默认完整检查需 Node、Playwright 和本机 Chrome，结果索引保存在未跟踪的 `audit/`。完整检查按[覆盖率门槛](docs/ACCEPTANCE.md#覆盖率门槛)分别验证语句、分支和合并覆盖率，结果写入 JSON 的 `coverage` 字段。仅需提交前检查时选 `--fast`。

```bash
uv run --locked --offline --no-sync python scripts/quality/check_project.py --fast
uv run --locked --offline --no-sync python scripts/quality/check_project.py
```

自动化测试使用离线 fixture 和临时数据根。`tests/web` 会在随机端口拉起真实回环服务，用 HTTP 走完模拟、比较、导出与历史流程；启动器测试覆盖参数解析、端口回退、`.cmd` 编码与快捷方式生成。验收工作流与实际历史驱动复验命令见 [验收记录](docs/ACCEPTANCE.md)。

```bash
uv lock --check
uv run --locked pytest -q -m "not native_model"  # 离线回归，不调用待核查的原生内核
uv run --locked pytest -q tests/web  # 只跑浏览器控制台与启动器
node tests/js/result-selection.cjs  # 结果多选、清空、计数和比较上限
node tests/js/density-results.cjs  # 四种密度输出、换组、迟到响应及空面板
node tests/js/view-gestures.cjs  # 滚轮/双指、平移、取消、采样坐标与释放的离线交互检查
node tests/js/chart-views.cjs  # 密度、扰动与环境图的坐标、悬停、迟到响应和 PNG 范围
node tests/js/orbit-earth.cjs  # 轨道地球坐标、海岸线与标签的离线几何检查
node tests/js/orbit-plots.cjs  # 地面底图、跨日界线分段与多分析量 UTC 联动
node tests/js/orbit-comparison.cjs  # 主要曲线/分组选看、参考残差、来源与独立 UTC 游标
node tests/js/orbit-comparison-3d.cjs  # 三维比较的 ITRS 比例、100点窗口、缺口与资源释放
node tests/js/orbit-ui.cjs  # 历史分页、比较状态/取消/失效、单条参考与辅助轨道来源
uv run --locked python scripts/acceptance/benchmark_msis_wrapper.py  # 合成内核的包装层基准，不测原生性能
uv run --locked pytest -m "not native_model" --cov=src/thermodensity --cov-report=term-missing
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src/thermodensity scripts
uv run --locked pre-commit run --all-files
uv run --locked python -m build --outdir "$(mktemp -d)"
```

可选的浏览器检查使用支持 WebGL 的本机 Chrome 和 Node 可加载的 `playwright`（本次核对为 1.62.1）。在已建好 `.venv` 的仓库根执行 `node tests/js/studio-interface.cjs`。脚本自行启动临时合成服务，核对导航、动效、键盘、布局、地图取样、双指捏合、并列球面及轨道图的拖动和缩放，结束后关闭服务。日常启动无需 Playwright。

完整测试包含原生内核。请先核实[使用条件](docs/RELEASE_RIGHTS.md)，再在符合条件的环境运行。

```bash
uv run --locked pytest -q
uv run --locked pytest -q tests/model_regression
uv run --locked pytest --cov=src/thermodensity --cov-report=term-missing
```

控制台的端到端验收通过回环服务执行，输出逐项 JSON 结论。

```bash
uv run --locked python scripts/acceptance/verify_web_console.py --json acceptance-web.json
uv run --locked python scripts/acceptance/verify_web_console.py --data-root ./restored-data
```

第二条命令仅用于已恢复到独立目录的副本。附加检查读取模型、总览和历史，打开工作区时可能初始化或迁移数据库。脚本默认保留合成结果。`--workdir` 指定临时子目录的上级目录，`--clean` 只删除本次创建的子目录。

## 常见故障

- OMNI 小时、1 分钟和 5 分钟数据在 CDAWeb 握手失败后会切到 NASA OMNIWeb 的同一产品。若两个入口都失败，本批会暂停重复连接，其他来源继续。网络恢复后选择 OMNI 和原时间段，点击“补全缺失 · 所选数据源”。官方填充值仍显示为缺测。详见[本地数据中心](docs/USER_GUIDE.md#本地数据中心)。

- 找不到 `uv` 或 Python 版本不匹配时，检查 PATH，运行 `uv python install 3.11` 后重新同步锁定环境。
- 启动后浏览器没有自动打开时，直接访问终端打印的地址（默认 `http://127.0.0.1:8765/`）。端口被占用会自动换端口，所以以打印结果为准；只想自己开浏览器就加 `--no-browser`。页面提示“本地服务已停止”说明进程已退出，重新启动即可。`thermodensity --status` 会给出真实端口与 pid。
- 双击脚本一闪而过时，在仓库根用 `uv run --locked thermodensity --start` 或 `uv run --locked thermodensity --stop` 复现以获得完整输出；`.cmd` 与 `.command` 会检查 `.venv`，失效时自动调用 `uv sync`，只有 PATH 中也找不到 `uv` 才提示手动安装。macOS 上如果系统提示“无法验证开发者”，在 Finder 里右键选择“打开”一次即可。
- 关闭脚本提示“未在运行”但页面仍可访问时，说明那个实例是用别的 `THERMODENSITY_RUNTIME`/数据根启动的；用 `--status` 核对记录路径，或直接在页面点“退出”。
- Windows 双击 `.cmd` 后一闪而过时，改用 `uv run --locked thermodensity` 在终端里启动以看到错误信息。快捷方式指向仓库当前路径，移动仓库后需重新运行 `scripts/create_windows_shortcut.py`。
- 数据根忙碌时，等待同根进程完成操作再重试。缺驱动或覆盖不足时，用数据同步页核对来源和区间。JB2008 的 Database 模式需要两份 SET 专用数据。查看数据根的 `logs/` 获取失败详情。 [用户指南](docs/USER_GUIDE.md)
- 海岸线缺失时仍可使用有经纬网的地图。可用 `CARTOPY_DATA_DIR` 指向已有的 Natural Earth 1:110m 文件目录。 [地图设置](docs/USER_GUIDE.md#密度模拟)
- 全量测试出现大批 `FileExistsError: [Errno 17] EEXIST` 且堆栈指向当前环境以外的 `sitecustomize.py` 时，说明有第三方注入模块替换了 `pathlib.Path.mkdir`，pytest 无法建立临时基准目录。用 `python scripts/check_environment.py` 查看 `Path.mkdir` 的来源；确认为注入后以 `env -u PYTHONPATH uv run --locked pytest -q` 复核。这是宿主环境问题，不改变产品行为。

## 文档

[图解操作手册 PDF（5.1.3）](docs/manual/ThermoDensity-Studio-5.1.3.pdf) · [离线网页版](docs/manual/index.html) · [5.2.0 手动驱动文件](docs/USER_GUIDE.md#手动驱动文件) · [合成试算 CSV](docs/manual/nrlmsis21-daily-synthetic.csv)

| 要做的事 | 入口 |
| --- | --- |
| 操作软件、迁移数据 | [用户指南](docs/USER_GUIDE.md) · [备份和恢复](docs/USER_GUIDE.md#备份和恢复) · [模拟结果管理](docs/REQUIREMENTS.md#模拟结果管理) |
| 准备驱动、核对结果 | [模型与驱动速查](docs/MODEL_VALIDATION.md#模型与驱动速查) · [数据字典](docs/DATA_DICTIONARY.md) · [TMD 缺测处理](docs/MODEL_VALIDATION.md#tmd-缺测处理) |
| 分析轨道 | [轨道动力学](docs/ORBIT_DYNAMICS.md) · [轨道验证](docs/ORBIT_VALIDATION.md) · [整秒取样](docs/MODEL_VALIDATION.md#nrlmsis-模型时间) |
| 开发与测试 | [工程规则](AGENTS.md) · [产品需求](docs/REQUIREMENTS.md) · [架构](docs/ARCHITECTURE.md) · [测试与验收](docs/ACCEPTANCE.md) |
| 评审输入设计 | [手动空间环境输入统一方案与 CSV 样例（设计稿）](docs/DEVELOPMENT_PLAN/MANUAL_DRIVERS.md) |
| 评估发布条件 | [未决问题](docs/OPEN_ISSUES.md) · [正式发布门槛](docs/ACCEPTANCE.md#正式发布门槛) · [发布权利](docs/RELEASE_RIGHTS.md) |
| 追溯变更 | [变更记录](CHANGELOG.md) · [构建日志](docs/BUILD_LOG.md) · [工程决策](docs/DECISIONS.md) |

历史开发计划保留当时的目标和取舍，包括 [V3 轨道模拟](docs/DEVELOPMENT_PLAN/V3.md)、[V4 TMD 接入](docs/DEVELOPMENT_PLAN/V4.md)和 [V5 控制台](docs/DEVELOPMENT_PLAN/V5.md)。对应阶段可查[轨道验证矩阵](docs/ORBIT_VALIDATION.md#阶段状态)、[4.2.0 本地验收](docs/ACCEPTANCE.md#420-本地开发基线)和 [5.0.0 界面验收](docs/ACCEPTANCE.md#500-本地开发基线)。

## 仓库、贡献与许可

- 仓库：<https://github.com/Soulboy1234/TMD_Stduio>（Issues 与 Pull Request 均在此）
- 贡献流程、提交约定与不可提交内容：[贡献指南](CONTRIBUTING.md)
- 漏洞与凭据泄漏的私有报告渠道、支持的版本：[安全策略](SECURITY.md)
- 环境变量与本地配置示例：[`.env.example`](.env.example)（真实值只放本地 `.env`，已被忽略）
- 许可：[MIT](LICENSE)（Copyright (c) 2026 Wenbo）。随包分发的第三方文件与依赖（pymsis/NRLMSIS 2.1、pyatmos/SET JB2008、three.js、Natural Earth、OMNI/GFZ/Kyoto 数据）不因本项目许可而改变，条款与署名要求见[发布权利核查](docs/RELEASE_RIGHTS.md)。
