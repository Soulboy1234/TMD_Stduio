# 工程决策

- Phase 0 使用 `uv`、Python 3.11、PySide6、DuckDB 和 pydantic-settings。依赖随功能按阶段引入，构建后端采用 Hatchling。
- 数据根目录默认是启动目录下的 `data/`，可通过 `THERMODENSITY_DATA_ROOT` 指定。数据库初始化是显式操作。Phase 0 只建立 DuckDB 的 `thermodensity` 命名空间，业务迁移与 Repository 在 Phase 1 实现。
- 依赖检查由仓库本地 pre-commit 钩子调用锁定环境。GUI 自动化测试使用 Qt offscreen 平台。
- Phase 0 在 Ruff 格式化配置中排除旧 `AGENTS.md`，以保留当时的代码示例。
- 仓库初始技术版本使用 `0.1.0.dev0`，正式版本标签须满足 [正式发布门槛](ACCEPTANCE.md#正式发布门槛)。

## Phase 1

- 观测按长表保留统一带来源的修订，OMNI 宽表与空间环境指数长表以当前视图对外提供。这样每个变量可独立更新、标记质量和追溯来源。
- 现有配置路径继续沿用。DuckDB 连接显式选择 schema，避免 `thermodensity.duckdb` 的 catalog 名与 `thermodensity` schema 名冲突。
- 以 UTC 采样区间起点作为主键，原源时间单列保存。NASA 小时请求用整点边界，数据标签为半小时。Kyoto 小时标签相对整点后移 29 分 30 秒，入口按产品处理。
- NASA 与 Kyoto 通过 httpx 读取 HAPI 元数据与 CSV，其中 NASA 日 F10.7 单独使用 OMNIWeb 日列表。SET 的整文件端点采用单独快照适配器，增量窗口接口及许可明确后再注册默认同步。
- 采用 Pandas 2.x 以配合当前 DuckDB DataFrame 输出，避免其在 Pandas 3.1 的弃用警告。以后升级时需要复核 UTC 列、NULL 与 Xarray 互操作。

## Phase 2

- 规范 v1.1 采用 ModelService → DriverResolver → DriverProvider 的职责划分。Adapter 接收已解析的驱动，原生下载优先用于 Automatic。Database 复用现有数据中心及同步，Manual 只解析显式来源。迁移成本限于扩展运行表及新增模型层，Phase 1 原始归档与观测修订沿用。

- JB2008 使用 pyatmos 1.2.7 数值核和 SET 专用驱动。原生下载器更新前删除缓存文件，且组合读取忽略 dTc 时间标签。Automatic 复用现有 HTTP、解析与归档，在完整校验后原子更换清单。计算端显式传入 SET 定义的 1 基年积日。Linux 和 Windows 移植成本主要在验证 Numba/llvmlite wheel 及 JIT 行为。

- 运行记录保留软件开发版和可识别的 Git commit。从 Git 构建时将提交写入发布包，在清洁 wheel 环境查同一字段。独立 NRL 风暴核验使用临时原厂 Fortran 源码，正文仅记录结果、版本和自写参考驱动程序。


## Phase 3

- 规则网格保存两条一维坐标轴及顺序，标量时空信息和驱动可广播恢复。Phase 2 点及任意广播请求的历史结构仍可查询。DuckDB v3 仅增列和添加制品记录表。
- 计算使用已验证 Adapter 的内核与输出校验。每个全球任务只解析一次驱动，分块沿经度优先的 C 顺序复用该值。进度和取消发生在有界内核调用之间。
- NetCDF 采用 xarray 和 h5netcdf/h5py，在 Apple Silicon 直接安装 wheel，并保存带字符串元数据的四维科学变量。Parquet 用 PyArrow。Matplotlib 以 Agg 写 PNG，Cartopy 只读本机海岸线。
- 缓存为可校验的 NumPy 容器，由临时文件和原子更名发布。记录保存原始缓存运行及文件 SHA-256。成套导出先完成全部文件，再发布目录并在一个 DuckDB 事务中登记。进程被强制中止后，下次缓存查询校验历史和内容，缺少成功记录的缓存重新计算。

## Phase 4

- Qt 一次调度一个工作区操作，切换页面可继续查看界面。目录切换期间保留上一有效工作区，只有新工作区成功加载才保存路径。
- QSettings 保存桌面偏好。DuckDB 历史库仍管理驱动、任务和制品。重跑父 ID 与驱动比较保存在既有请求 JSON，沿用 Phase 3 schema。
- 历史图从校验后的结果缓存加载。浏览页限制一次渲染的行数，同时保留完整查询用于 CSV 导出。

## Phase 5

- 同根采用文件锁拒绝并发进程，进程内守卫覆盖同步和发布窗口。相较仅依赖 DuckDB 写锁，这也覆盖原始文件、SET、NPZ 与导出事务之间的间隔。通常无需替换既有目录。数据根需要在本地支持 DuckDB、文件锁和原子目录改名的文件系统上。
- 扩展下载状态需要保留 DuckDB 检查约束和关联。v4 在事务内重建有依赖的三张表并复用同一观测序列和视图。大型历史库应先制作备份并为事务重建预留空间。
- 备份采用静止窗口中的 DuckDB CHECKPOINT 和完整文件清单，降低跨存储复制的复杂度。备份期间同根任务等待或收到占用错误。恢复前原盘和目标盘需各容纳相应内容。历史绝对路径通过恢复后的数据根映射解读，数据库内保留历史来源与文件哈希。
- 缓存继续依赖成功记录校验。登记过的网格持续保留；当前自动回收仅覆盖项目可辨识的网格暂存文件。导出目录中待登记的摘要带 `.pending` 后缀，正常完成发布后保有既有的 14 件制品。根内已登记的摘要可在打开工作区时继续发布。
- 发布版号准备使用 `0.1.0.dev5`。分发包采用来源路径和文件类型白名单，保留 build hook 与 Git 修订。打包阶段不依赖清理工作区。正式发布须通过科学与权益门槛。

## 代理指引与技术文档

根 [AGENTS.md](../AGENTS.md) 承载代理红线、开发流程和任务导航。长期产品范围和 GUI 约定集中在 [需求](REQUIREMENTS.md)。接口与分层、数据与文件、模型基准、发布权利分别并入已有主题文档，验收编号、门槛及证据集中在 [验收](ACCEPTANCE.md)。这样局部改动可按任务定位对应规范。旧实施阶段、原规范与历史制品继续通过 [历史证据](ACCEPTANCE.md#历史证据) 引用。
