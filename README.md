# ThermoDensity Studio

ThermoDensity Studio 是本地热层大气质量密度模拟与可视化工具。当前版本为 **v1.2.0 本地开发基线**。浏览器控制台可查询和同步 NASA OMNI、GFZ 与 Kyoto WDC 数据，可使用 NRLMSIS 2.1 和 JB2008 计算、比较、导出全球密度场，也可绘制固定经纬度和高度的密度 UTC 时间序列。两个模型均为 `experimental`，正式发布条件见 [验收门槛](docs/ACCEPTANCE.md#正式发布门槛) 与 [发布权利](docs/RELEASE_RIGHTS.md)。

## 安装与启动

在仓库根目录使用 Python 3.11 与 uv 安装锁定依赖。

```bash
uv sync --locked --python 3.11
uv run --locked thermodensity
```

启动器在 `127.0.0.1` 上拉起本地 HTTP 服务（默认端口 8765，被占用时自动退到空闲端口），并把控制台地址打印到终端，随后用系统默认浏览器打开该页面。界面是随包分发的静态页面，不再依赖 Qt 或原生窗口；关闭终端里的进程（或在页面右上角点“退出”）即停止服务。

Windows 双击入口是仓库内的 `launcher/ThermoDensity Studio.cmd`，它用 `.venv\Scripts\pythonw.exe -m thermodensity` 启动，因此不会留下常驻控制台窗口。要生成桌面与开始菜单快捷方式：

```powershell
uv run --locked python scripts/create_windows_shortcut.py
```

脚本默认同时写入桌面与开始菜单的 `ThermoDensity Studio.lnk`（`--location desktop|start-menu|both` 可缩小范围），工作目录设为仓库根，窗口样式为最小化，图标默认取解释器自带的图标，可用 `--icon path\to\app.ico` 替换。`--dry-run` 只打印将要执行的 PowerShell 片段，不改动系统。macOS 与 Linux 上等效做法是把 `uv run --locked thermodensity` 放进自选的启动器。

常用参数：`--host`、`--port`（`0` 表示随机）、`--no-browser`（只起服务）、`--data-root`（只在本次会话生效，不改写已记住的默认数据根）。三个入口从同一包元数据读取版本。

```bash
uv run --locked thermodensity --version
uv run --locked thermodensity-data --version
uv run --locked thermodensity-grid --version
```

## 数据目录与备份

控制台首次启动时选择数据目录，之后记住上次打开的位置（保存在用户级 `preferences.json`，Windows 为 `%APPDATA%\ThermoDensity Studio\preferences.json`，macOS/Linux 为 `$XDG_CONFIG_HOME/thermodensity-studio/preferences.json`；可用 `THERMODENSITY_PREFERENCES` 指向其它文件）。CLI 默认使用当前目录的 `data/`。设置 `THERMODENSITY_DATA_ROOT` 可为控制台或 CLI 指定数据根，此时页面上的“切换数据根”入口会被锁定。数据库、原始响应、缓存、日志和导出随各自数据根保存。继续使用现有根可以保留旧结果引用。

对日常数据根，在空闲时使用应用的备份命令。恢复目标为新的目录，父目录须存在。

```bash
export THERMODENSITY_DATA_ROOT=/path/to/data-root
uv run --locked thermodensity-data backup /path/to/new-backup
uv run --locked thermodensity-data verify-backup /path/to/new-backup
uv run --locked thermodensity-data restore /path/to/new-backup /path/to/new-data-root
```

整理前的完整工作区快照与本地开发基线 v1.1.0 的源码快照曾保存在本机 `appVersion/v0/` 和 `appVersion/v1.1.0/`，含各自跟踪文件、校验说明与解包方法。该目录受 `.gitignore` 覆盖，未随当前工作区迁移保留，当前基线不依赖它；需要历史快照时由项目负责人另行提供。日常备份和历史路径恢复参见 [用户指南](docs/USER_GUIDE.md#备份和恢复)。

## 测试与构建

自动化测试使用离线 fixture 和临时数据根。`tests/web` 会在随机端口拉起真实回环服务，用 HTTP 走完模拟、比较、导出与历史流程；启动器测试覆盖参数解析、端口回退、`.cmd` 编码与快捷方式生成。验收工作流与实际历史驱动复验命令见 [验收记录](docs/ACCEPTANCE.md)。

```bash
uv lock --check
uv run --locked pytest -q
uv run --locked pytest -q -m "not native_model"  # 不调用待核查的具体模型实现
uv run --locked pytest -q tests/web  # 只跑浏览器控制台与启动器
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
uv run --locked python scripts/acceptance/verify_web_console.py --data-root /path/to/data-root
```

第二条命令在合成用例之后追加一次真实数据根的只读检查（模型注册表、总览告警、运行历史）。脚本默认保留临时数据根以便查看导出物，加 `--clean` 则在结束时删除。

## 常见故障

- 找不到 `uv` 或 Python 版本不匹配时，检查 PATH，运行 `uv python install 3.11` 后重新同步锁定环境。
- 启动后浏览器没有自动打开时，直接访问终端打印的地址（默认 `http://127.0.0.1:8765/`）。端口被占用会自动换端口，所以以打印结果为准；只想自己开浏览器就加 `--no-browser`。页面提示“本地服务已停止”说明进程已退出，重新启动即可。
- Windows 双击 `.cmd` 后一闪而过时，改用 `uv run --locked thermodensity` 在终端里启动以看到错误信息；`.cmd` 在缺少 `.venv` 时会提示先执行 `uv sync --locked --python 3.11`。快捷方式指向仓库当前路径，移动仓库后需重新运行 `scripts/create_windows_shortcut.py`。
- 数据根忙碌时，等待同根进程完成操作再重试。缺驱动或覆盖不足时，用数据同步页核对来源和区间。JB2008 的 Database 模式需要两份 SET 专用数据。查看数据根的 `logs/` 获取失败详情。 [用户指南](docs/USER_GUIDE.md)
- 海岸线缺失时仍可使用有经纬网的地图。可用 `CARTOPY_DATA_DIR` 指向已有的 Natural Earth 1:110m 文件目录。 [地图设置](docs/USER_GUIDE.md#密度模拟)
- 全量测试出现大批 `FileExistsError: [Errno 17] EEXIST` 且堆栈指向当前环境以外的 `sitecustomize.py` 时，说明有第三方注入模块替换了 `pathlib.Path.mkdir`，pytest 无法建立临时基准目录。用 `python scripts/check_environment.py` 查看 `Path.mkdir` 的来源；确认为注入后以 `env -u PYTHONPATH uv run --locked pytest -q` 复核。这是宿主环境问题，不改变产品行为。

## 文档

- [用户指南](docs/USER_GUIDE.md) · [架构](docs/ARCHITECTURE.md) · [数据字典](docs/DATA_DICTIONARY.md)
- [模型驱动与验证](docs/MODEL_VALIDATION.md) · [发布权利](docs/RELEASE_RIGHTS.md)
- [代理指引](AGENTS.md) · [产品需求](docs/REQUIREMENTS.md) · [测试、验收与发布门槛](docs/ACCEPTANCE.md)
- [未决问题](docs/OPEN_ISSUES.md) · [构建日志](docs/BUILD_LOG.md) · [决策](docs/DECISIONS.md) · [变更记录](CHANGELOG.md)
