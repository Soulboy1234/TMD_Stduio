# 更新日志

## 未发布 · Phase 2

- AGENTS.md v1.1 定义 Automatic、Database、Manual 驱动模式及统一运行追溯。

## 未发布 · Phase 1

- 接入 NASA OMNI 的 1 分钟、5 分钟、小时与日 F10.7 产品，GFZ 3 小时/日指数及 Kyoto WDC 小时/分钟指数。
- 添加 SET JB2008 日太阳指数和小时 dTc 的快照接口，默认脱离自动同步目录。
- 加入 DuckDB schema 迁移、原始快照、观测修订、下载与覆盖记录，以及受控同步和 Pandas/Xarray 查询。

## 0.1.0.dev0

- 建立 Python 3.11 与 uv 锁定的工程环境、分层包结构和 Harness 检查。
- 添加 PySide6 最小窗口、命令行版本查询、本地配置和 UTC 滚动日志。
- 添加 DuckDB 空 schema 初始化脚本及离线单元、集成和 GUI 启动测试。
