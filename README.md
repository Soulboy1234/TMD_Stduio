# ThermoDensity Studio

ThermoDensity Studio 是本地热层大气质量密度模拟与可视化工具。当前版本为 **v4.2.0 本地开发基线**（本地快照 `4.2`）。本版增加结果分组恢复与批量管理，修复驱动校验、地图取样和长时段轨道显示问题，见[更新日志](CHANGELOG.md)。浏览器控制台可查询和同步 NASA OMNI、GFZ 与 Kyoto WDC 数据，可使用 NRLMSIS 2.1 和 JB2008 计算、比较、导出全球密度场，也可绘制固定经纬度和高度的密度 UTC 时间序列、时变剖面与交互球面，并对结果计算相对平静参考的扰动值。三个模型均为 `experimental`，正式发布条件见 [验收门槛](docs/ACCEPTANCE.md#正式发布门槛) 与 [发布权利](docs/RELEASE_RIGHTS.md)。

另有正在实施的「轨道模拟」开发增量：三种初值、离线耦合传播、单页展示、比较、历史和科学导出。当前完整 v3 尚未验收，支持范围见 [轨道用户指南](docs/USER_GUIDE.md#轨道模拟开发增量) 与 [阶段证据](docs/ORBIT_VALIDATION.md)。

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

实验模型 `tmd_resnet` 默认使用 Studio 数据库构建驱动，当前限 300–460 km。所需代码、参考与真实权重已复制到
`src/thermodensity/models/tmd_resnet/`，运行不依赖外部研究目录。
安装可选后端后启动，选择模型、UTC 和位置即可，无需手工驱动文件。库中需有目标时刻之前57小时加8分钟的 OMNI 分钟量，以及目标日前后各40天的 OMNI 日 F10.7；缺测按全局补齐开关处理，不能构造完整输入时明确报错。手工情景仍可用于对照：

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

IMF和太阳风历史均值只用OMNI原生1分钟数据，先剔除填充值、坏质量和非法物理值，
再用有效样本求均值；有效/剔除数量随运行保存，当前值或整窗无有效样本时默认用双侧有效观测线性补缺，无双侧端点或选择严格模式时报错。
[手工 JSON](docs/examples/tmd_resnet_manual.json) 为作者 Notebook 常量构造的合成情景，
可在密度模拟 Manual 模式导入，对应 UTC 2008-08-08 12:00、400 km。
本轮统计与导出包含标准差，页面密度图默认显示均值。完整说明见
[模型验证](docs/MODEL_VALIDATION.md#tmd_resnetmodel)。本地权重不在 Git/发行包中，
其它安装需要用户按 `assets.json` 提供该权重；模型维持 experimental。轨道模拟已支持 Database 和 Manual，见[试跑方法](docs/USER_GUIDE.md#轨道模拟开发增量)。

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

脚本默认同时写入桌面与开始菜单的 `ThermoDensity Studio.lnk`（`--location desktop|start-menu|both` 可缩小范围），工作目录设为仓库根，窗口样式为最小化，图标默认取解释器自带的图标，可用 `--icon path\to\app.ico` 替换。`--dry-run` 只打印将要执行的 PowerShell 片段，不改动系统。

常用参数：`--host`、`--port`（`0` 表示随机）、`--no-browser`（只起服务）、`--data-root`（只在本次会话生效，不改写已记住的默认数据根）。三个入口从同一包元数据读取版本。

```bash
uv run --locked thermodensity --version
uv run --locked thermodensity-data --version
uv run --locked thermodensity-grid --version
```

## 数据目录与备份

控制台首次启动时选择数据目录，之后记住上次打开的位置（保存在用户级 `preferences.json`，Windows 为 `%APPDATA%\ThermoDensity Studio\preferences.json`，macOS/Linux 为 `$XDG_CONFIG_HOME/thermodensity-studio/preferences.json`；可用 `THERMODENSITY_PREFERENCES` 指向其它文件）。项目内目录保存为相对启动目录的路径，复制项目后会自然指向新副本；项目外目录保留绝对路径。CLI 默认使用当前目录的 `data/`。设置 `THERMODENSITY_DATA_ROOT` 可为控制台或 CLI 指定数据根，此时页面上的“切换数据根”入口会被锁定。数据库、原始响应、缓存、日志和导出随各自数据根保存。继续使用现有根可以保留旧结果引用。

对日常数据根，在空闲时使用应用的备份命令。恢复目标为新的目录，父目录须存在。

```bash
export THERMODENSITY_DATA_ROOT=./data
uv run --locked thermodensity-data backup ./backups/latest
uv run --locked thermodensity-data verify-backup ./backups/latest
uv run --locked thermodensity-data restore ./backups/latest ./restored-data
```

整理前的完整工作区快照与本地开发基线 v1.1.0 的源码快照曾保存在本机 `appVersion/v0/` 和 `appVersion/v1.1.0/`，含各自跟踪文件、校验说明与解包方法。该目录受 `.gitignore` 覆盖，未随当前工作区迁移保留，当前基线不依赖它；需要历史快照时由项目负责人另行提供。日常备份和历史路径恢复参见 [用户指南](docs/USER_GUIDE.md#备份和恢复)。

## 测试与构建

自动化测试使用离线 fixture 和临时数据根。`tests/web` 会在随机端口拉起真实回环服务，用 HTTP 走完模拟、比较、导出与历史流程；启动器测试覆盖参数解析、端口回退、`.cmd` 编码与快捷方式生成。验收工作流与实际历史驱动复验命令见 [验收记录](docs/ACCEPTANCE.md)。

```bash
uv lock --check
uv run --locked pytest -q
uv run --locked pytest -q -m "not native_model"  # 不调用待核查的具体模型实现
uv run --locked pytest -q tests/web  # 只跑浏览器控制台与启动器
node tests/js/result-selection.cjs  # 结果多选、清空、计数和比较上限
node tests/js/density-results.cjs  # 四种密度输出、换组、迟到响应及空面板
node tests/js/view-gestures.cjs  # 滚轮/双指、平移、取消、采样坐标与释放的离线交互检查
node tests/js/orbit-earth.cjs  # 轨道地球坐标、海岸线与标签的离线几何检查
node tests/js/orbit-plots.cjs  # 地面底图、跨日界线分段与多分析量 UTC 联动
node tests/js/orbit-comparison.cjs  # 主要曲线/分组选看、参考残差、来源与独立 UTC 游标
node tests/js/orbit-comparison-3d.cjs  # 三维比较的 ITRS 比例、100点窗口、缺口与资源释放
node tests/js/orbit-ui.cjs  # 历史分页、比较状态/取消/失效、单条参考与辅助轨道来源
uv run --locked python scripts/acceptance/benchmark_msis_wrapper.py  # 合成内核的包装层基准，不测原生性能
uv run --locked pytest --cov=thermodensity --cov-report=term-missing
uv run --locked pytest -q tests/model_regression
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src/thermodensity scripts
uv run --locked pre-commit run --all-files
uv run --locked python -m build --outdir "$(mktemp -d)"
```

控制台的端到端验收不打开浏览器，直接对回环服务发请求，并打印逐项 JSON 结论：

```bash
uv run --locked python scripts/acceptance/verify_web_console.py --json acceptance-web.json
uv run --locked python scripts/acceptance/verify_web_console.py --data-root ./data
```

第二条命令在合成用例之后追加一次真实数据根的只读检查（模型注册表、总览告警、运行历史）。脚本默认保留临时数据根以便查看导出物，加 `--clean` 则在结束时删除。

## 常见故障

- OMNI分钟驱动在CDAWeb握手超时时，会明确切换至NASA OMNIWeb同产品下载；备用入口也连接失败则在重试耗尽后停止本轮后续缺口。已入库数据保留，网络恢复后重跑只补缺口。官方填充值仍会报告为缺测，不能把“下载成功”等同于模型窗口完整。

- 找不到 `uv` 或 Python 版本不匹配时，检查 PATH，运行 `uv python install 3.11` 后重新同步锁定环境。
- 启动后浏览器没有自动打开时，直接访问终端打印的地址（默认 `http://127.0.0.1:8765/`）。端口被占用会自动换端口，所以以打印结果为准；只想自己开浏览器就加 `--no-browser`。页面提示“本地服务已停止”说明进程已退出，重新启动即可。`thermodensity --status` 会给出真实端口与 pid。
- 双击脚本一闪而过时，在仓库根用 `uv run --locked thermodensity --start` 或 `uv run --locked thermodensity --stop` 复现以获得完整输出；`.cmd` 与 `.command` 会检查 `.venv`，失效时自动调用 `uv sync`，只有 PATH 中也找不到 `uv` 才提示手动安装。macOS 上如果系统提示“无法验证开发者”，在 Finder 里右键选择“打开”一次即可。
- 关闭脚本提示“未在运行”但页面仍可访问时，说明那个实例是用别的 `THERMODENSITY_RUNTIME`/数据根启动的；用 `--status` 核对记录路径，或直接在页面点“退出”。
- Windows 双击 `.cmd` 后一闪而过时，改用 `uv run --locked thermodensity` 在终端里启动以看到错误信息。快捷方式指向仓库当前路径，移动仓库后需重新运行 `scripts/create_windows_shortcut.py`。
- 数据根忙碌时，等待同根进程完成操作再重试。缺驱动或覆盖不足时，用数据同步页核对来源和区间。JB2008 的 Database 模式需要两份 SET 专用数据。查看数据根的 `logs/` 获取失败详情。 [用户指南](docs/USER_GUIDE.md)
- 海岸线缺失时仍可使用有经纬网的地图。可用 `CARTOPY_DATA_DIR` 指向已有的 Natural Earth 1:110m 文件目录。 [地图设置](docs/USER_GUIDE.md#密度模拟)
- 全量测试出现大批 `FileExistsError: [Errno 17] EEXIST` 且堆栈指向当前环境以外的 `sitecustomize.py` 时，说明有第三方注入模块替换了 `pathlib.Path.mkdir`，pytest 无法建立临时基准目录。用 `python scripts/check_environment.py` 查看 `Path.mkdir` 的来源；确认为注入后以 `env -u PYTHONPATH uv run --locked pytest -q` 复核。这是宿主环境问题，不改变产品行为。

TMD Database 的IMF/太阳风当前缺测或历史空窗默认用双侧有效 OMNI 分钟观测线性补缺，本地跨度不限。有原始有效分钟的历史窗口仍只平均有效值。结果页标注插值参数和 UTC。详见[模型验证](docs/MODEL_VALIDATION.md#tmd_resnetmodel)。

## 文档

- [v4 TMD 接入计划](docs/DEVELOPMENT_PLAN/V4.md) · [v4.2.0 本地验收](docs/ACCEPTANCE.md#420-本地开发基线)

- [v3 轨道模拟开发计划](docs/DEVELOPMENT_PLAN/V3.md) · [轨道动力学](docs/ORBIT_DYNAMICS.md) · [轨道验证](docs/ORBIT_VALIDATION.md)
- [用户指南](docs/USER_GUIDE.md) · [架构](docs/ARCHITECTURE.md) · [数据字典](docs/DATA_DICTIONARY.md)
- [模型驱动与验证](docs/MODEL_VALIDATION.md) · [发布权利](docs/RELEASE_RIGHTS.md)
- [代理指引](AGENTS.md) · [产品需求](docs/REQUIREMENTS.md) · [测试、验收与发布门槛](docs/ACCEPTANCE.md)
- [未决问题](docs/OPEN_ISSUES.md) · [构建日志](docs/BUILD_LOG.md) · [决策](docs/DECISIONS.md) · [变更记录](CHANGELOG.md)

## 仓库、贡献与许可

- 仓库：<https://github.com/Soulboy1234/TMD_Stduio>（Issues 与 Pull Request 均在此）
- 贡献流程、提交约定与不可提交内容：[贡献指南](CONTRIBUTING.md)
- 漏洞与凭据泄漏的私有报告渠道、支持的版本：[安全策略](SECURITY.md)
- 环境变量与本地配置示例：[`.env.example`](.env.example)（真实值只放本地 `.env`，已被忽略）
- 许可：[MIT](LICENSE)（Copyright (c) 2026 Wenbo）。随包分发的第三方文件与依赖（pymsis/NRLMSIS 2.1、pyatmos/SET JB2008、three.js、Natural Earth、OMNI/GFZ/Kyoto 数据）不因本项目许可而改变，条款与署名要求见[发布权利核查](docs/RELEASE_RIGHTS.md)。
