# 开发日志

## 2026-11-20 · Phase 0 项目初始化

- 环境检查确认 macOS 27.0 arm64、Python 3.11.18、Apple Git 2.54.0，项目所在卷约有 1.2 TiB 可用空间。验收期间在独立临时工具环境使用 uv 0.13.9。
- 初始化 Git 与 `src` 布局。使用 uv 锁定运行与开发依赖，配置 pytest、Ruff、mypy 及本地 pre-commit 检查。
- 桌面入口提供 `--version` 和 PySide6 最小窗口。校验数据路径及日志级别，四类日志使用 UTC 时间、模块和任务 ID。
- 数据库脚本创建本地 DuckDB 的空 `thermodensity` schema。两次运行、重开数据库、保留已有表和错误文件均已验证。
- 阶段分支为 `feature/phase-0-bootstrap`，提交使用 `chore(project): bootstrap Phase 0 engineering foundation`。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| `uv sync --locked --python 3.11`、`uv lock --check` | 全新虚拟环境安装成功，锁文件一致 |
| `uv run --locked pytest -q` | 13 通过、0 失败、0 跳过 |
| `uv run --locked pytest --cov=thermodensity --cov-report=term-missing` | 13 通过、0 失败，当前应用包语句覆盖率 100% |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 通过 |
| `uv run --locked mypy src/thermodensity scripts` | 28 个源文件通过 |
| `uv run --locked pre-commit run --all-files` | Ruff lint、格式检查、mypy 三个钩子通过 |
| `uv run --locked python -m build` | sdist 与 wheel 构建成功，在独立目录安装 wheel 后通过版本查询和数据库初始化 |
| `uv run --locked thermodensity --version`、`uv run --locked python scripts/init_database.py` | 版本为 `0.1.0.dev0`，数据库脚本重复执行成功 |
| macOS 原生 Qt 和离屏 GUI | Cocoa 窗口在全新环境打开并关闭，离屏测试核对版本与本地路径 |

### 待核查与 Phase 1

平台实测覆盖 macOS Apple Silicon。Windows、Linux 和项目许可证仍待确认。Phase 1 从 DuckDB 业务表、迁移与 Repository 开始，随后核对 OMNI 小时产品元数据并落地离线 fixture。其他来源和模型许可见 [待核查事项](OPEN_ISSUES.md)。
