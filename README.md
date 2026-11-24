# ThermoDensity Studio

ThermoDensity Studio 是本地热层大气质量密度模拟与可视化工具。当前版本为 **v1.1.0 本地开发基线**。桌面可查询和同步 NASA OMNI、GFZ 与 Kyoto WDC 数据，可使用 NRLMSIS 2.1 和 JB2008 计算、比较、导出全球密度场，也可绘制固定经纬度和高度的密度 UTC 时间序列。两个模型均为 `experimental`，正式发布条件见 [验收门槛](docs/ACCEPTANCE.md#正式发布门槛) 与 [发布权利](docs/RELEASE_RIGHTS.md)。

## 安装与启动

在仓库根目录使用 Python 3.11 与 uv 安装锁定依赖。

```bash
uv sync --locked --python 3.11
uv run --locked thermodensity
```

已有本机 `ThermoDensity Studio.app` 可双击启动。它使用本仓库原路径和 `.venv/bin/thermodensity`。在新位置使用上述命令启动。三个入口从同一包元数据读取版本。

```bash
uv run --locked thermodensity --version
uv run --locked thermodensity-data --version
uv run --locked thermodensity-grid --version
```

## 数据目录与备份

GUI 首次启动时选择数据目录，之后记住上次打开的位置。CLI 默认使用当前目录的 `data/`。设置 `THERMODENSITY_DATA_ROOT` 可为桌面或 CLI 指定数据根。已有工作站可能将 GUI 指向 `appData/`。数据库、原始响应、缓存、日志和导出随各自数据根保存。继续使用现有根可以保留旧结果引用。

对日常数据根，在空闲时使用应用的备份命令。恢复目标为新的目录，父目录须存在。

```bash
export THERMODENSITY_DATA_ROOT=/path/to/data-root
uv run --locked thermodensity-data backup /path/to/new-backup
uv run --locked thermodensity-data verify-backup /path/to/new-backup
uv run --locked thermodensity-data restore /path/to/new-backup /path/to/new-data-root
```

整理前的完整工作区快照与本地开发基线 v1.1.0 的源码快照曾保存在本机 `appVersion/v0/` 和 `appVersion/v1.1.0/`，含各自跟踪文件、校验说明与解包方法。该目录受 `.gitignore` 覆盖，未随当前工作区迁移保留，当前基线不依赖它；需要历史快照时由项目负责人另行提供。日常备份和历史路径恢复参见 [用户指南](docs/USER_GUIDE.md#备份和恢复)。

## 测试与构建

自动化测试使用离线 fixture 和临时数据根。验收工作流与实际历史驱动复验命令见 [验收记录](docs/ACCEPTANCE.md)。

```bash
uv lock --check
uv run --locked pytest -q
uv run --locked pytest -q -m "not native_model"  # 不调用待核查的具体模型实现
uv run --locked pytest --cov=thermodensity --cov-report=term-missing
uv run --locked pytest -q tests/model_regression
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src/thermodensity scripts
uv run --locked pre-commit run --all-files
uv run --locked python -m build --outdir "$(mktemp -d)"
```

## 常见故障

- 找不到 `uv` 或 Python 版本不匹配时，检查 PATH，运行 `uv python install 3.11` 后重新同步锁定环境。
- 数据根忙碌时，等待同根进程完成操作再重试。缺驱动或覆盖不足时，用数据同步页核对来源和区间。JB2008 的 Database 模式需要两份 SET 专用数据。查看数据根的 `logs/` 获取失败详情。 [用户指南](docs/USER_GUIDE.md)
- 海岸线缺失时仍可使用有经纬网的地图。可用 `CARTOPY_DATA_DIR` 指向已有的 Natural Earth 1:110m 文件目录。 [地图设置](docs/USER_GUIDE.md#密度模拟)
- 全量测试出现大批 `FileExistsError: [Errno 17] EEXIST` 且堆栈指向当前环境以外的 `sitecustomize.py` 时，说明有第三方注入模块替换了 `pathlib.Path.mkdir`，pytest 无法建立临时基准目录。用 `python scripts/check_environment.py` 查看 `Path.mkdir` 的来源；确认为注入后以 `env -u PYTHONPATH uv run --locked pytest -q` 复核。这是宿主环境问题，不改变产品行为。

## 文档

- [用户指南](docs/USER_GUIDE.md) · [架构](docs/ARCHITECTURE.md) · [数据字典](docs/DATA_DICTIONARY.md)
- [模型驱动与验证](docs/MODEL_VALIDATION.md) · [发布权利](docs/RELEASE_RIGHTS.md)
- [代理指引](AGENTS.md) · [产品需求](docs/REQUIREMENTS.md) · [测试、验收与发布门槛](docs/ACCEPTANCE.md)
- [未决问题](docs/OPEN_ISSUES.md) · [构建日志](docs/BUILD_LOG.md) · [决策](docs/DECISIONS.md) · [变更记录](CHANGELOG.md)
