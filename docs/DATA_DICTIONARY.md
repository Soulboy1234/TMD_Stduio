# 数据字典

Phase 0 初始化 DuckDB 文件及名为 `thermodensity` 的空 schema。Phase 1 按 `AGENTS.md` 第 4.4 节建立 OMNI 观测、空间环境指数、数据覆盖、下载任务、模型运行、实际模型输入和应用设置表，并在这里登记字段、单位、坐标、时间分辨率、质量及来源。

- 运行时文件位置由 `THERMODENSITY_DATA_ROOT` 决定。
- 数据库连接采用 UTC。业务时间戳、填充值、数据修订和原始文件追溯规则将随 Phase 1 的迁移与产品核验落地。
