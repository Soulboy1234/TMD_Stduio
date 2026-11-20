# 架构

应用以 Python 3.11、PySide6 和 DuckDB 为基础。入口通过 `app` 组装依赖，代码采用 `src/thermodensity/` 布局。

| 层 | 包 | 职责 |
| --- | --- | --- |
| 界面 | `gui` | PySide6 窗口，后续数据和模拟页面经应用服务读写 |
| 应用与服务 | `app`、`services` | 装配配置、日志、桌面和数据 CLI。数据查询返回 Pandas 或 Xarray |
| 领域 | `core`、`data/types.py`、`data/quality.py` | 配置、异常、日志、UTC 时间、原始和标准化观测、质量规则 |
| 数据源与归档 | `data/providers`、`data/ingestion` | OMNI、GFZ、Kyoto 和 SET 快照接口，HTTPS 客户端和内容寻址原始存档 |
| 同步 | `data/synchronization.py`、`data/coverage.py` | 校验、缺口规划、刷新、重试、入库后复查 |
| 持久化 | `data/database`、`data/repositories` | 版本化 DuckDB schema、事务写入、修订和覆盖区间查询 |
| 模型与后台 | `models`、`workers` | 后续接入统一模型和后台任务 |
| 科学计算与输出 | `compute`、`visualization`、`export` | 后续实现全球网格、缓存、比较和科学数据导出 |

## 启动与数据流

`thermodensity` 与 `python -m thermodensity` 调用桌面入口。`thermodensity-data` 提供产品目录、离线检查和在线同步。数据库脚本与数据 CLI 用相同配置、日志和 schema 迁移。GUI 目前仍是 Phase 0 窗口。

1. 调用者提供来源、产品、带时区的时间窗口和可选参数。覆盖 Repository 将请求对齐至产品采样点，按参数从当前观测查出有效、缺失与近期过期区间，并记录检查。
2. 离线直接返回覆盖。在线将缺口与过期区间合并后按产品窗口上限分块。手动模式请求整个指定区间。Provider 在已选区间内可同时获取同产品的其他字段。
3. 网络层执行超时、响应大小上限、请求间隔及瞬时失败退避。接收响应后，以临时文件和原子改名保存内容寻址快照。Provider 按明确字段、单位、时间与源填充值标准化数据。校验失败的响应与任务错误关联，便于复核。
4. Repository 在一个事务写入快照引用、任务及观测修订。下载失败保留已有数据并记录错误。所有下载任务结束后复查实际覆盖。
5. 查询默认返回当前修订，可请求全部修订。Pandas 时间列含 UTC 时区。Xarray 用单一 `observation` 维度保留多个来源、产品与分辨率，时间用 `datetime64` 并标注 UTC。

## 存储与并发

DuckDB 的迁移前进执行，每个版本及应用记录在同一事务提交。Phase 0 的已有命名空间和已有用户表保留。写入以进程内锁串行化，网络操作在数据库事务以外。跨进程竞争由 DuckDB 的文件锁报告。历史观测、当前视图和检查记录的字段见 [数据字典](DATA_DICTIONARY.md)。

日志使用 UTC、级别、模块名和任务 ID。原始数据默认保存在 Git 忽略的本地数据目录。同一产品的重复响应共享归档内容，任务记录分别保留。进程异常终止时，可能留下可诊断的 `running` 记录或已归档但尚未关联的响应。下次同步依据已提交观测重新规划缺口。
