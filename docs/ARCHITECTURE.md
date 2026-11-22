# 架构

应用以 Python 3.11、PySide6 和 DuckDB 为基础。入口通过 `app` 组装依赖，代码采用 `src/thermodensity/` 布局。

| 层 | 包 | 职责 |
| --- | --- | --- |
| 界面 | `gui` | PySide6 页面、地图画布、用户设置与任务信号 |
| 应用与服务 | `app`、`services` | 装配配置、日志、桌面和数据 CLI。数据查询返回 Pandas 或 Xarray |
| 领域 | `core`、`data/types.py`、`data/quality.py` | 配置、异常、日志、UTC 时间、原始和标准化观测、质量规则 |
| 数据源与归档 | `data/providers`、`data/ingestion` | OMNI、GFZ、Kyoto 和 SET 快照接口，HTTPS 客户端和内容寻址原始存档 |
| 同步 | `data/synchronization.py`、`data/coverage.py` | 校验、缺口规划、刷新、重试、入库后复查 |
| 持久化 | `data/database`、`data/repositories` | 版本化 DuckDB schema、事务写入、观测修订、覆盖区间及模型运行查询 |
| 模型与后台 | `models`、`workers` | 模型契约、适配器、注册表、驱动 Provider 和可取消的后台模拟任务 |
| 科学计算与输出 | `compute`、`visualization`、`export` | 全球网格、缓存、同网格比较、独立地图和科学文件写入 |

## 启动与数据流

`thermodensity` 与 `python -m thermodensity` 调用桌面入口。`thermodensity-data` 提供产品目录、离线检查和在线同步。数据库脚本与数据 CLI 用相同配置、日志和 schema 迁移。`thermodensity-grid` 提供无界面模拟和导出。桌面首次启动选择工作区，之后按环境变量或持久偏好加载。

1. 调用者提供来源、产品、带时区的时间窗口和可选参数。覆盖 Repository 将请求对齐至产品采样点，按参数从当前观测查出有效、缺失与近期过期区间，并记录检查。
2. 离线直接返回覆盖。在线将缺口与过期区间合并后按产品窗口上限分块。手动模式请求整个指定区间。Provider 在已选区间内可同时获取同产品的其他字段。
3. 网络层执行超时、响应大小上限、请求间隔及瞬时失败退避。接收响应后，以临时文件和原子改名保存内容寻址快照。Provider 按明确字段、单位、时间与源填充值标准化数据。校验失败的响应与任务错误关联，便于复核。
4. Repository 在一个事务写入快照引用、任务及观测修订。下载失败保留已有数据并记录错误。所有下载任务结束后复查实际覆盖。
5. 查询默认返回当前修订，可请求全部修订。Pandas 时间列含 UTC 时区。Xarray 用单一 `observation` 维度保留多个来源、产品与分辨率，时间用 `datetime64` 并标注 UTC。

## 存储与并发

DuckDB 的迁移前进执行，每个版本及应用记录在同一事务提交。Phase 0 的已有命名空间和已有用户表保留。写入以进程内锁串行化，网络操作在数据库事务以外。跨进程竞争由 DuckDB 的文件锁报告。历史观测、当前视图和检查记录的字段见 [数据字典](DATA_DICTIONARY.md)。

日志使用 UTC、级别、模块名和任务 ID。原始数据默认保存在 Git 忽略的本地数据目录。同一产品的重复响应共享归档内容，任务记录分别保留。进程异常终止时，可能留下可诊断的 `running` 记录或已归档但尚未关联的响应。下次同步依据已提交观测重新规划缺口。

## Phase 2 模型计算与驱动

ModelService 从 ModelRegistry 选择 Adapter，使用 DriverResolver 按声明的模式解析驱动，再调用 Adapter 的输入验证与计算。坐标和结果遵循 NumPy 广播，标量是零维请求。驱动模式与历史数据同步独立管理。

| 模式 | 驱动来源 |
| --- | --- |
| Automatic | 优先采用第三方包原生驱动获取和缓存，必要时使用可信官方 Provider |
| Database | 使用 Phase 1 查询服务和可选同步，读取指定来源的已校验数据 |
| Manual | 验证显式输入的参数值、单位、时间标签和维度 |

现有模型运行表迁移后记录请求、计算环境和实际驱动。无法核实的元数据如实记录。


## Phase 3 全球任务与导出

`GridRequest` 封装标量 UTC、几何高度和规则网格。 `SimulationService` 复用 ModelService 的注册表、请求检查、Resolver 和 Adapter 校验。已验证的标量与向量驱动沿经纬网块广播。 `run_grid` 按 C 顺序采样，调用现有 Adapter 并装配各二维科学变量。温度单位为 K，组分数密度为 m⁻³。Phase 2 的原有点和广播入口同时可用。

`SimulationService.create_task(requests, manual_drivers, progress=callback)` 返回一次性 `SimulationTask`。CLI 可直接执行 `task.run()`，Qt 可在 QThread 中调用同一接口。 `Progress` 包含阶段、任务累计完成量、总量、当前模型和 run_id，回调在工作线程中触发，可转发为 Qt 信号。 `task.snapshot` 可线程安全读取， `result(timeout)` 和 `exception(timeout)` 供任务完成后查询。 `cancel()` 在驱动调用返回、计算块边界、等待缓存锁或提交前生效。当前块和第三方网络调用按本身机制完成。一次多模型任务的运行以 task_id 关联，各模型单独提交。

缓存先验证实际驱动，由计算包版本、Git、计算源码 SHA-256、网格、时空输入、模型选项、来源和质量共同确定。命中须重新核对数值哈希、文件哈希和原始成功记录。进程内同键并发共用同一份已完成缓存。数据库写入沿用串行事务。正常取消与写入异常会清理本次暂存文件。

`compare_fields(a, b)` 对齐完整坐标后返回绝对差、相对差和对数比。 `draw_map(request, fields, ...)` 返回独立 Matplotlib Figure 与海岸线状态。 `GridExportService(history).export(fields, output_root, ...)` 从运行记录核验数值和坐标，写入临时目录，完成后一次发布并登记 SHA-256。绘图和文件输出适合在工作线程发起。 [历史与文件定义](DATA_DICTIONARY.md#模型运行追溯)


## Phase 4 桌面任务与工作区

- `DesktopWorkspace` 在后台初始化目录和 DuckDB 并组装模型、数据、历史与导出服务。GUI 通过服务调用，SQL 由 Repository 执行。QSettings 保存数据根、模型启用偏好、源启用偏好与 Database 下载开关。环境变量显式锁定桌面数据根。运行期间暂停切换目录，新的工作区加载成功后才更新路径和服务。
- `DesktopWorker` 在 QThread 运行同步接口。Qt 信号进入主线程，后者更新进度和画布。同一窗口一次运行一个后台操作。取消后等待模型块、下载或正式提交边界确认结果。部分成功的模型照常保留结果和历史。关闭窗口等待在途操作完成后销毁窗口。
- `DesktopDataService` 聚合观察范围、最新覆盖区间、任务和原始文件证据，复用 DataService 和 DataSynchronizationService。图表按各产品的原始时间间隔检测缺口并断线，各来源、产品和分辨率单列。JB2008 Database 的 SET 准备窗口来自驱动时间规则。历史下载偏好与 Automatic 缓存策略独立。
- `HistoryService` 从原请求及驱动记录恢复网格，通过缓存文件哈希、数值哈希和缓存所有者校验结果。重新打开历史结果无需解析当前数据源。重新运行则走当前 Resolver 和缓存校验，把父运行 ID 和驱动证据变化写入已有 request JSON。
- `MapPane` 在 Qt 交互画布中调用共享 `draw_map`，投影反算得到地理坐标后按环绕经度选择最近格点。导出在 QThread 以 Agg 绘制，密度图沿用同一投影、变换和手动范围。差异图保持独立的对称范围。

## Phase 5 数据根协调与备份

数据层使用每个规范化数据根的进程间文件锁。正常连接、同步计划到入库、模型计算到运行登记、导出及备份采用相同的锁。同进程以可重入锁串行处理同根操作，不同数据根拥有独立的锁。GUI 使用既有工作线程。项目锁在进程退出时由系统释放，DuckDB 同时提供自身数据库锁。pymsis 原生缓存属于其 Python 环境。

备份在同根锁内打开数据库并执行 CHECKPOINT，核验 WAL 和被引用文件，逐文件保存清单，然后在目标卷同目录内发布。恢复在新根的临时相邻目录核验后再迁移 schema。路径映射保留原库中的来源证据。默认导出目录在重启时通过登记和 SHA-256 完成待发布的摘要。缺少成功历史的 NPZ 在下一次计算时按既有缓存检查处理。缓存回收先以历史引用为边界。[设计决策](DECISIONS.md) · [恢复指南](USER_GUIDE.md#备份和恢复)
