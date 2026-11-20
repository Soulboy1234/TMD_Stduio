# 实施计划

以 `AGENTS.md` 第 11 节的 Harness 和第 12 节的阶段顺序为准。每阶段先固定接口与验收条件，再编写测试、实现、复核和提交。自动化测试使用本地临时目录、fixture 或 mock。

## Phase 0 项目初始化

| 增量 | 主要文件 | 验收条件 |
| --- | --- | --- |
| 环境与工程骨架 | `pyproject.toml`、`uv.lock`、`.gitignore`、`.pre-commit-config.yaml`、`scripts/check_environment.py`、`src/thermodensity/` | Python 3.11 新环境可按 README 安装，锁文件校验通过，入口可输出版本 |
| 配置与日志 | `core/config.py`、`core/exceptions.py`、`core/logging.py`、`app/bootstrap.py` | 可配置本地路径及日志级别，基于 UTC 记录四类日志，初始化错误有清晰提示 |
| 本地数据库 | `data/database/schema.py`、`scripts/init_database.py` | DuckDB 中可重复初始化空 schema，重开后仍可查询 schema，异常退出保留已有文件 |
| 最小桌面窗口 | `app/main.py`、`gui/main_window.py` | PySide6 可启动、显示版本和本地路径、正常关闭 |
| 工程验收 | `tests/`、`README.md`、`docs/BUILD_LOG.md` | pytest、覆盖率、Ruff、mypy、发行包构建与新环境验证通过，形成一个阶段提交 |

## 后续阶段

1. Phase 1 建立 DuckDB 业务表、迁移与 Repository。先核对 OMNI 小时产品并制作离线 fixture，随后按规范接入高分辨率 OMNI、GFZ、Kyoto HAPI 和 JB2008 驱动。验证质量标记、修订追溯、覆盖和缺口补齐，最后执行小时间窗手动实时 smoke test。
2. Phase 2 定义统一模型接口和注册表。先核查许可、驱动定义与独立参考值，再验证 NRLMSIS 2.1 和 JB2008。DTM2013 与 DTM2020 各自通过许可和回归门槛后启用。
3. Phase 3 实现全球网格、分块、进度与取消、缓存、模型差值和科学数据导出。验收 2° 网格的 91 × 180 结果及元数据。
4. Phase 4 从最小窗口扩展交互页面，验证模拟、对比、数据浏览与同步、模型管理及运行历史。
5. Phase 5 按最终验收清单验证稳定性、备份恢复、断网行为、安装与文档，再决定是否发布。
