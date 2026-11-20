# ThermoDensity Studio

ThermoDensity Studio 面向本地热层大气质量密度模拟与可视化。当前为 Phase 0，提供 PySide6 桌面入口、可配置的本地运行目录和日志，以及 DuckDB 空 schema 初始化。数据获取、模型和科学计算按 [实施计划](docs/IMPLEMENTATION_PLAN.md) 分阶段验收。

## 安装与启动

首选测试平台为 macOS Apple Silicon。需要 Git、Python 3.11 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。如没有 Python 3.11，可先执行 `uv python install 3.11`。在仓库根目录执行：

```bash
uv sync --locked --python 3.11
uv run --locked python scripts/check_environment.py
uv run --locked thermodensity --version
uv run --locked python scripts/init_database.py
uv run --locked thermodensity
```

也可使用 `uv run --locked python -m thermodensity` 启动。桌面窗口显示版本、数据目录和日志目录。数据库初始化脚本可以重复运行。它在数据库文件内建立 `thermodensity` 空 schema。

## 本地数据与日志

默认数据根目录是启动目录下的 `data/`。应用启动和数据库脚本会按需创建 `raw/`、`processed/`、`db/`、`cache/`、`exports/`、`logs/`。默认数据目录不纳入 Git。

- 使用 `THERMODENSITY_DATA_ROOT` 为 GUI 与脚本指定同一个数据根目录。相对路径从命令的工作目录解析。
- 通过 `THERMODENSITY_LOG_LEVEL` 选择 `DEBUG`、`INFO`、`WARNING` 或 `ERROR`。默认 `INFO`。
- 数据库文件为 `db/thermodensity.duckdb`。日志位于 `logs/`，包含 `app.log`、`download.log`、`model.log` 和 `error.log`。下载与模型日志会随对应模块接入开始记录事件。

## 测试与构建

```bash
uv lock --check
uv run --locked pytest -q
uv run --locked pytest --cov=thermodensity --cov-report=term-missing
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src/thermodensity scripts
uv run --locked python -m build
uv run --locked pre-commit run --all-files
```

可执行 `uv run --locked pre-commit install` 安装本地提交钩子。自动化测试仅使用临时本地目录和 Qt offscreen 平台。

## 故障排查

- 找不到 `uv` 时，按官方安装说明安装并确认命令已加入 PATH。
- 安装时若选到系统 Python，执行 `uv sync --locked --python 3.11`。可运行环境检查脚本核对架构、版本和已安装的依赖。
- GUI 在无桌面会话中无法正常显示时，可用 `thermodensity --version` 或运行 GUI 自动化测试验证安装。桌面启动应在可用的图形会话中执行。
- 数据目录或数据库初始化失败时，核对数据根目录权限、数据库文件是否能被 DuckDB 打开，以及是否有其他进程占用文件。日志目录可写时，在 `logs/error.log` 查看技术细节。

[架构](docs/ARCHITECTURE.md) · [开发日志](docs/BUILD_LOG.md) · [待核查事项](docs/OPEN_ISSUES.md)
