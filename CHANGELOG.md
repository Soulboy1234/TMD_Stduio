# 更新日志

## 未发布 · Phase 3（0.1.0.dev3）

- 提供 5°、2°、1° 全球规则网格和可取消的后台分块任务。每个模型固定 UTC 的实际驱动只解析一次。
- 增加可校验的数值缓存、缓存来源链接及 DuckDB v3 文件哈希记录。
- 支持同网格比较、共用色标、绝对差、相对差和对数比。新增非 GUI CLI 和 NetCDF、CSV、Parquet、300 dpi PNG、JSON 摘要。
- 使用 GFZ 与 SET 历史归档完成固定 2° 的 NRLMSIS 2.1 和 JB2008 实际计算及科学文件回读。

## 未发布 · Phase 2.0（0.1.0.dev2）

- AGENTS.md v1.1 定义 Automatic、Database、Manual 驱动模式及统一运行追溯。
- 接入 NRLMSIS 2.1 与 JB2008 的单点、广播及分块计算，记录实际输入和质量。
- 使用独立 NRL Fortran 和 Orekit 基准验证，并完成 GFZ 与 SET 实时源的同点比较。
- 评估 DTM2013 及 DTM2020 两个变体，在注册表显示待核查状态。

## 未发布 · Phase 1

- 接入 NASA OMNI 的 1 分钟、5 分钟、小时与日 F10.7 产品，GFZ 3 小时/日指数及 Kyoto WDC 小时/分钟指数。
- 添加 SET JB2008 日太阳指数和小时 dTc 的快照接口，默认脱离自动同步目录。
- 加入 DuckDB schema 迁移、原始快照、观测修订、下载与覆盖记录，以及受控同步和 Pandas/Xarray 查询。

## 0.1.0.dev0

- 建立 Python 3.11 与 uv 锁定的工程环境、分层包结构和 Harness 检查。
- 添加 PySide6 最小窗口、命令行版本查询、本地配置和 UTC 滚动日志。
- 添加 DuckDB 空 schema 初始化脚本及离线单元、集成和 GUI 启动测试。
