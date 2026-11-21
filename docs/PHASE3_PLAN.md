# Phase 3 实施计划

以 Phase 2 验收提交 `6735334` 为基线。Apple Silicon、macOS 27、uv 0.13.9 管理的 Python 3.11.18 下，78 项基线测试全部通过。Phase 2 点计算、广播入口及独立回归容差继续纳入全量测试。

| 增量 | 接口和文件 | 先行测试及验收 |
| --- | --- | --- |
| 1. 全球计算与 NetCDF | `core/grid.py` 声明规则坐标和固定 UTC/高度请求。 `ModelService.prepare` 共享请求与驱动校验。 `compute/grid_runner.py` 分块调用原适配器。 `export/netcdf.py` 写入科学变量与坐标 | 先以 NRLMSIS 实际内核输出 91×180 场，验证点坐标和 NetCDF 四维数值回读，再接入 JB2008 并验证温度、尾块及不同分块 |
| 2. 任务与持久化 | `SimulationService` 编排任务、解析一次时变驱动和运行记录。 `workers/compute_worker.py` 提供结果、异常、进度和协作式取消。 `compute/cache.py` 原子保存与校验结果。 Repository 记录网格、来源、缓存源运行和文件校验和 | 测试首块前取消、中途取消、内核异常、损坏与并发缓存、驱动/选项/质量变更和 Phase 2 库升级，检查旧历史及失败恢复 |
| 3. 比较、导出与 CLI | `compute/comparison.py` 校验同网格并计算三类差值，`visualization/density_map.py`、`export/` 和 `app/simulation_cli.py` 拆分绘图、导出与入口 | 小数组核对公式、符号、错位和掩码。回读 CSV/Parquet、解码 PNG 并检查 dpi，验证无海岸线时离线运行。查验文件 SHA-256 和摘要 |
| 4. 实测与交接 | 独立忽略目录、验收脚本、README 与架构/追溯/验证/风险文档。生成 `docs/PHASE3_ACCEPTANCE.md` | 实际运行 2025-01-01T12:00:00Z、400 km、2° 的两个内核，核对真实来源、网格坐标、点回归、导出、缓存、耗时和内存。完成锁检查、pytest、覆盖率、Ruff、mypy、pre-commit 与构建 |

每个增量在提交前检查 diff，按职责使用 Conventional Commit。实际驱动、缓存、数据库和导出留在 Git 忽略目录。0.5° 开放留待相应性能实测。Phase 4 使用后台任务接口接入 Qt 信号。
