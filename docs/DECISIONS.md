# 工程决策

- Phase 0 使用 `uv`、Python 3.11、PySide6、DuckDB 和 pydantic-settings。依赖随功能按阶段引入，构建后端采用 Hatchling。
- 数据根目录默认是启动目录下的 `data/`，可通过 `THERMODENSITY_DATA_ROOT` 指定。数据库初始化是显式操作。Phase 0 只建立 DuckDB 的 `thermodensity` 命名空间，业务迁移与 Repository 在 Phase 1 实现。
- 依赖检查由仓库本地 pre-commit 钩子调用锁定环境。GUI 自动化测试使用 Qt offscreen 平台。
- Ruff 格式化跳过 `AGENTS.md`，以保留规范中的原始代码示例。
- 仓库初始技术版本使用 `0.1.0.dev0`，正式版本标签须满足 `AGENTS.md` 的发布门槛。
