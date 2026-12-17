# 架构

## 技术栈与分层

Windows 是首要目标平台，同时保持 macOS/Linux 可移植性。已完成的验证集中在 macOS，其他平台的实测缺口见[发布与交付](OPEN_ISSUES.md#发布与交付)。优先选择平台原生 wheel，必须编译的 Fortran 组件应隔离。安装与质量检查使用 uv、pytest、pytest-cov、Ruff 和 mypy，实际依赖及版本以 [项目配置](../pyproject.toml) 和 [锁文件](../uv.lock) 为准。

应用以 Python 3.11、本地回环 HTTP 服务和 DuckDB 为基础。入口通过 `app` 组装依赖，代码采用 `src/thermodensity/` 布局。

| 层 | 包 | 职责 |
| --- | --- | --- |
| 界面 | `web` | 回环 HTTP 服务、JSON 接口、偏好持久化与随包分发的静态页面 |
| 应用与服务 | `app`、`services` | 装配配置、日志、控制台和数据 CLI。数据查询返回 Pandas 或 Xarray |
| 领域 | `core`、`data/types.py`、`data/quality.py` | 配置、异常、日志、UTC 时间、原始和标准化观测、质量规则 |
| 数据源与归档 | `data/providers`、`data/ingestion` | OMNI、GFZ、Kyoto 和 SET 快照接口，HTTPS 客户端和内容寻址原始存档 |
| 同步 | `data/synchronization.py`、`data/coverage.py` | 校验、缺口规划、刷新、重试、入库后复查 |
| 持久化 | `data/database`、`data/repositories` | 版本化 DuckDB schema、事务写入、观测修订、覆盖区间及模型运行查询 |
| 模型适配 | `models` | 统一契约、注册表、具体科学内核和单位转换 |
| 驱动解析 | `models/drivers` | Provider 注册和模式分派，校验驱动及构造实际来源 |
| 轨道动力学 | `orbit` | 状态与坐标变换、卫星参数、力模型、积分、终止事件和轨道比较，见[轨道模拟分层](#轨道模拟分层) |
| 后台任务 | `workers` | 与界面无关的线程执行、进度回调、取消令牌和异常传递 |
| 科学计算与输出 | `compute`、`visualization`、`export` | 全球网格、缓存、同网格比较、独立地图和科学文件写入 |

科学处理使用 NumPy、Pandas 和 xarray。轨道传播使用 SciPy 的 DOP853，坐标变换使用 PyERFA。NRLMSIS 和 JB2008 分别使用 pymsis 和 pyatmos，TMD_ResNetModel 使用可选的 TensorFlow 和 tf-keras。DTM 适配器尚未启用。HTTP 通过 httpx 获取和解析 HAPI，自建有界退避。归档和导出使用 DuckDB、PyArrow、h5netcdf/h5py，绘图使用 Matplotlib/Cartopy，PNG 以 Agg 后端在服务端生成后编码为 data URL 返回浏览器。配置使用 pydantic-settings，日志使用 Python logging。

图形层只负责交互、输入和展示：浏览器页面调用 JSON 接口，接口再通过 Service 使用领域对象和业务能力。前端不得拼接 SQL，也不得自行推导科学量；图形层与 Service 均禁止直接读取数据库表或调用第三方模型函数，Adapter 禁止查询 DuckDB 或管理项目数据源。业务 SQL 由 Repository 封装。数据下载、数据库、计算、绘图和界面必须保持模块分工。

## 启动与数据流

`thermodensity` 与 `python -m thermodensity` 启动控制台：前后台入口先核对监听参数，将 `localhost` 直接映射为 `127.0.0.1`，其他非指定值在读取配置、复用实例或打开工作区前拒绝。HTTP 服务构造时再次核对。前台进程读取配置并打开工作区，再在 `127.0.0.1` 上监听（默认 8765，被占用时回退到空闲端口），打印地址并用系统默认浏览器打开，随后进入 `serve_forever`。

启动器只在提供 HTTP 服务的进程中装配工作区和科学计算依赖。Matplotlib、Cartopy 在首次绘图时加载。macOS 主线程先加载 pyproj，避免短生命周期的请求线程首次导入它后，后续 Git 子进程无法读取版本信息。

同一入口有三个生命周期子命令，供仓库根的双击脚本调用：`--start` 检查 `runtime.json` 与实例登记，已有健康实例时只打开它的页面（必要时补写丢失的记录），否则以 `start_new_session`（Windows 为 `DETACHED_PROCESS`）拉起子进程 `--no-browser` 服务，输出追加到 `<数据根>/logs/console.out`，轮询状态记录和子进程退出状态，子进程早退立即返回日志，慢启动仍有 45 秒就绪窗口；`--stop` 关闭全部已登记实例，逐个先请求 `/api/shutdown`，超时后按 pid 终止并清除登记；`--status` 打印记录与实时探测结果，未运行时退出码为 1。前台运行同样会在绑定端口后登记，进程退出时只删除指向自己的那一条。状态默认位于用户配置目录（`runtime.json`），可用 `THERMODENSITY_RUNTIME` 覆盖；项目内数据根写成相对启动目录的路径，安装副本只保存由包目录计算的 SHA-256 标识，不保存源码绝对路径。单个记录不足以定位实例：它会被下一次启动覆盖，也会因进程被杀而残留，因此每个控制台另写 `instances/<pid>.json`，只有该进程退出时才删除；`--stop` 与 `--start` 都以这份登记为准，关闭与否按 `/api/bootstrap` 是否仍应答判断，而不是按 pid 是否可见（已退出但未被回收的进程仍会被 `kill -0` 视为存在）。Windows 快捷方式、`.cmd` 与 macOS `.command` 从脚本位置确定项目根，强制导入当前 `src/`，并在 `.venv` 无效时用 `uv sync` 重建。`thermodensity-data` 提供产品目录、离线检查和在线同步。数据库脚本与数据 CLI 用相同配置、日志和 schema 迁移。`thermodensity-grid` 提供无界面模拟和导出。控制台按[启动与数据目录](USER_GUIDE.md#启动与数据目录)的顺序选择工作区。

DataService 的查询默认返回当前修订，也可请求全部修订。Pandas 时间列含 UTC 时区。Xarray 用单一 `observation` 维度保留多个来源、产品与分辨率，时间用 `datetime64` 并标注 UTC。 [历史同步与覆盖](DATA_DICTIONARY.md#历史同步与覆盖)

下载错误携带结构化 `endpoint_unavailable` 标记，仅对连接/握手失败使用。
单个缺口按既定策略重试耗尽后，本轮停止后续缺口网络请求，复查数据库并保留已有观测。
[`DatabaseDriverReader`](../src/thermodensity/models/drivers/database.py) 对未访问窗口仍做本地覆盖检查，需刷新但未刷新的数据继续标为 `stale`，
不因提前终止绕过质量策略；下一次显式运行可以重新尝试连接。
TMD 的 `drivers/tmd_current.py` 合并重叠请求，在缺少端点的一侧通过仓库定位候选分钟，
再经 Reader 获取同产品原始值与来源。`screening.py` 对有样本的历史保留有效均值，
仅为缺失当前值和空历史窗口做双侧线性补缺。Resolver 只豁免 TMD 专用派生源，原始来源质量仍校验。

TMD 开启同步时通过 `DatabaseDriverReader.session()` 复用客户端。若补齐时更新了 OMNI 记录，Provider 会从最终快照重读各字段和插值端点，确保实际输入与来源修订一致。只有 IMF 和太阳风六个量允许保留异常分钟及其来源供模型筛选。覆盖报表仍区分缺时间标签与已归档的坏样本。筛选规则及核验方法见[缺测处理](MODEL_VALIDATION.md#tmd-缺测处理)和[补缺审计](DATA_DICTIONARY.md#tmd当前分钟补缺审计)。

## 统一模型接口与注册表

JB2008 的[依赖检查](../src/thermodensity/models/jb2008_backend.py)在驱动解析前核对发行版本、模块来源、Numba 和 llvmlite 的可发现性、两个子包入口及常量与数值文件的路径和指纹。首次计算时[私有包](../src/thermodensity/models/_pyatmos127/__init__.py)复查目录，保留上游的相对导入。该路径不执行 pyatmos 顶层初始化，不写进程环境变量，不注册全局兼容模块。校验失败时仅停用对应模型，仍可读取既有历史。[选择依据](DECISIONS.md#jb2008-依赖隔离)

模型须经 [DensityModel](../src/thermodensity/models/base.py) 契约提供 `get_metadata()`、`validate_inputs(request, drivers)` 和 `calculate(request, drivers)`。模型身份和版本由元数据提供。适配层声明有效高度，在超出范围时阻止计算或给出明确警告，严禁静默外推或将外推标记为正常结果。单位转换与其单元测试要求见 [时间坐标与单位](DATA_DICTIONARY.md#时间坐标与单位)。

| 对象 | 约定 |
| --- | --- |
| `ModelMetadata` | 默认驱动模式 `default_driver_mode`（一般 Automatic，TMD 为 Database）、ID、名称、模型及包版本、引用和代码来源、有效高度、驱动、可选输出、状态、许可和验证信息。还声明 `supported_driver_modes`、`native_automatic_supported`、`driver_provider`、`provenance_capability` 和 `driver_interpolations` |
| `SimulationRequest` | UTC、地理坐标、几何高度、模型 ID、驱动模式、驱动时间插值、质量策略及模型选项。支持 NumPy 广播，标量是零维请求 |
| `DriverMode`、`DriverRequirement` | 模式及实际输入的名称、单位、时间标签、有效范围和维度。完整窗口由模型声明 |
| `DriverInterpolation` | `step`、`minute_linear`（TMD）或 `linear`。模型元数据声明可用取样方式与 `default_database_interpolation` |
| `ModelDrivers`、`ResolvedDrivers`、`DriverProvenance` | 实际太阳和地磁驱动，解析后带模式、Provider、时间、来源和质量 |
| `ValidationReport` | 缺失或无效输入及越界错误、数据质量警告、是否允许计算 |
| `DensityField` | 标量或广播结果，含密度、可用温度和组分、请求坐标、模型版本及驱动来源 |

需要在分块前确定资源相关参数的适配器可提供 `resolve_grid_options(options, points)`。
网格执行器在每次网格计算开始时调用一次，传入原始选项和最大块点数。
返回的选项仅用于该次计算的所有分块，原始请求保留，适配器在结果元数据中记录实际参数。

GUI 模型选择从 [ModelRegistry](../src/thermodensity/models/registry.py) 动态读取。每个模型至少展示名称和版本、可用状态、许可、有效高度、所需输入、最近验证状态、参考文献和代码来源。模型和状态证据见 [模型验证](MODEL_VALIDATION.md)。

## 驱动模式与解析

ModelService 从 ModelRegistry 选择 Adapter，使用 DriverResolver 按声明分派给 Provider，完成驱动及质量校验，再调用 Adapter 校验与计算。Provider 负责获取和刻画数据，下载成功后仍须独立验证质量。缺项、错误或不支持的模式必须明确报错，禁止静默切换模式或混用未经核验的来源。每次运行保存实际输入、来源和质量。 [运行追溯](DATA_DICTIONARY.md#模型运行追溯)

| 模式 | 驱动来源 |
| --- | --- |
| Automatic | NRLMSIS 和 JB2008 的默认模式，使用各自的 Provider 及缓存，可联网。TMD 不提供此模式 |
| Database | TMD 的默认模式。密度任务与轨道冻结前的驱动准备均可按设置补齐后重新验证或只查本地。积分和冻结重放只读快照。JB2008 采用 [专用 SET 数据准备流程](MODEL_VALIDATION.md#将-set-数据显式写入-database) |
| Manual | 验证用户明确提供的全部参数或文件，包括值、单位、时间标签和维度。任务创建时复制并冻结数组快照；多分量参数必须显式给出完整宽度 |

模型原生缓存独立于历史数据库。DuckDB 保存可长期查询的研究资料，也可供后续空间环境分析与机器学习使用。 [历史同步](DATA_DICTIONARY.md#历史同步与覆盖) · [模型与驱动速查](MODEL_VALIDATION.md#模型与驱动速查)

驱动时间插值由 `SimulationRequest.driver_interpolation` 携带，`DriverResolver` 在分派前核对该值是否在模型元数据的 `driver_interpolations` 内，Provider 再按值决定取数窗口。控制台 TMD 本地历史库通过每个模型的 `driver_interpolation` 字段选择[驱动时间取样](MODEL_VALIDATION.md#tmd-驱动时间取样)，独立于 `options.current_gap`。控制台、网格 CLI 和 `ModelService.calculate` 新建数据库任务时采用模型声明的默认值，TMD 为 `linear`。直接构造底层请求仍默认 `step`，历史任务按已保存的选择重放。密度任务在 Provider 内对原生窗口结果取样。沿轨任务冻结原生节点后由传播器各阶段取样，避免重复插值。

两页用 [manual-drivers.js](../src/thermodensity/web/static/manual-drivers.js) 管理彼此独立的文件草稿。模型列定义、模板和解析共用 [manual_csv.py](../src/thermodensity/services/manual_csv.py)。[manual_files.py](../src/thermodensity/services/manual_files.py) 只接收内容。每工作区最多暂存 32 份、合计 64 MiB，闲置两小时后失效，切换工作区时丢弃。

[共享设置组件](../src/thermodensity/web/static/model-options.js)按同一份 bootstrap 模型元数据、选项帮助及显隐规则生成两页表单和请求。两页各自持有草稿。注册表的 `selectable_options` 排除内部内存和整秒策略，校验仍由相同的模型选项集合约束。轨道使用 `environment.synchronize` 和 `environment.quality`，冻结前按工作区偏好、数据源和模型能力再次限制同步，冻结后的求值禁止同步。未声明策略的旧轨道请求沿用原规则。

- `POST /api/manual/template` 按当前手动模型和时段启动任务，返回 ZIP 名称和 Base64 内容。每份 CSV 随附逐列中文 README，轨道限一个模型。
- `POST /api/manual/import` 按偏移顺序分块上传，每块最多 2 MiB。完成后返回临时标识、表头和原件摘要。原轨道独立导入接口保留 2 MiB 整文件上限。
- `POST /api/manual/preview` 与运行请求接受 `manual_files[]`。密度页仅接收按模型绑定的 CSV，拒绝内联 `manual` 文件。预览返回 202，校验不写入归档。提交时复核模型、选项、摘要、用途和覆盖，解析与模板生成在可取消的任务内完成。密度在每列独立有效节点之间插值后转换为带模型时间标签的 ManualValue，轨道将各列的有效节点转换为线性 Parameter，按阶段 UTC 求值。两者使用相同的原单位插值与整数舍入。运行记录和缓存保留本次说明。详见[CSV 规则](DATA_DICTIONARY.md#轨道环境输入-csv)。

NRLMSIS 把 `storm` 与线性映射合成一个地磁活动取值 `storm_interp`，由 `StudioState` 按模型选项推导请求字段，模型层再用 `validate_inputs` 确认两者一致；命令行用 `--driver-interpolation` 覆盖，缺省时同样按选项推导。`step` 保持已发布样本直到下一个边界；`linear` 需要额外的后继样本，故 Provider 会多读一日 F10.7 与 Ap、多读一个 3 h bin，并按 `models/drivers/interpolation.py` 的 `day_fraction`、`bin_fraction`、`blend` 求值。Automatic 直接采用 pymsis `interpolate=True` 的结果，再用本地 CSV 行独立复算逐项核对，偏差超过 `BLEND_TOLERANCE` 即报错；该容差只吸收 pymsis 以累计小时数取模造成的浮点噪声。文件层取样后，Manual Provider 收到已准备的模型值，保持 `step` 以免重复插值。JB2008 不使用 storm_interp。启用线性时，各参数来源的 `interpolation_status` 记为 `time_linear`，`method` 以「linear time interpolation between the two bracketing samples;」开头并保留原参数说明。两种线性取样均将该字段纳入缓存键，阶梯方式继续沿用旧键。

## 全球任务与导出

任务须校验模型、有效高度和驱动质量，解析驱动（按设置同步缺口），构建网格并在后台数组化计算。大网格须分块以限制中间数组内存，可用纬度条带或网格块。检查输出维度、有限性、正值和合理数量级后才登记并通知界面展示。 [网格规范](REQUIREMENTS.md#全球网格) · [数值守卫](MODEL_VALIDATION.md#2-全球网格)

`GridRequest` 封装标量 UTC、几何高度和规则网格。 `SimulationService` 复用 ModelService 的注册表、请求检查、Resolver 和 Adapter 校验。已验证的标量与向量驱动沿经纬网块广播。 `run_grid` 按 C 顺序采样，调用现有 Adapter 并装配各二维科学变量。原有点和任意广播入口继续可用。

`SimulationService.create_task(requests, manual_drivers, progress=callback)` 返回一次性 `SimulationTask`。CLI 可直接执行 `task.run()`，控制台的 `Job` 在线程中调用同一接口。Manual 数组在任务创建边界深复制并设为只读，缓存键、分块计算和追溯均使用同一快照，调用者随后修改原数组不会改变任务。 `Progress` 包含阶段、任务累计完成量、总量、当前模型和 run_id，回调在工作线程中触发，`Job` 把它折叠进状态快照供页面轮询。 `task.snapshot` 可线程安全读取， `result(timeout)` 和 `exception(timeout)` 供任务完成后查询。 `cancel()` 在驱动调用返回、计算块边界、等待缓存锁或提交前生效。当前块和第三方网络调用按本身机制完成。一次多模型任务的运行以 task_id 关联，各模型单独提交。

`PointTimeSeriesRequest` 封装固定 WGS84 地理经纬度、几何高度、UTC 起止时间和显式步长，产生一维广播 `SimulationRequest`。`TimeSeriesService` 通过共享的 `ModelService` 为每个模型解析完整时轴的驱动、执行 Adapter 并记录运行；控制台从不直接调用该 Service，只经由 `StudioState` 与 `Job`。该路径不使用全球网格缓存，也不在绘图层插值或填补驱动。`draw_time_series` 只接受时间轴、空间位置和高度完全对齐的一个或多个 `DensityField`。

`SectionTimeSeriesRequest` 在显式 UTC 轴上把固定经度（或固定纬度）与所选 5°、2°、1° 网格的纬度（或经度）轴广播成 `(time, latitude)` 或 `(time, longitude)`，`SectionService` 与 `TimeSeriesService` 共用同一后台任务实现。剖面不写入全球网格缓存。时序与剖面输出保存在 `density_results`，可通过[面板数据下载包](DATA_DICTIONARY.md#面板数据下载包)导出。每次运行按 `SimulationRequest` 记录完整时轴、剖面线、实际驱动值与时标。`draw_section` 以 `pcolormesh` 为每个模型绘制一个面板，共用 `jet` 色标及 log₁₀/线性范围，标题、UTC 横轴、经纬度纵轴与密度色标由同一模块生成；`GET /api/section` 经 `StudioState` 返回 PNG data URL。

[网格任务](../src/thermodensity/services/simulation_service.py)先解析、校验实际驱动，再调用 [cache_key](../src/thermodensity/compute/cache.py) 计算缓存键。普通网格可在输入和版本一致时复用。TMD 为每次运行生成独立键，只保留制品供历史回读。字段和分块规则见[全球网格与科学文件](DATA_DICTIONARY.md#全球网格与科学文件)。

输入或版本变化必须使不兼容的已有缓存失效。命中须重新核对数值哈希、文件哈希和原始成功记录。缓存制品采用 `缓存键-运行 ID.npz` 的不可变路径；同键重算不会覆盖仍被旧运行引用的字节。旧版 `缓存键.npz` 可读，但其缺失只会在 schema v5 标记为不可用，禁止把新结果冒充旧结果。进程内同键并发共用同一份已完成缓存。数据库写入沿用串行事务。正常取消与写入异常会清理本次暂存文件。中断可能留下待核验制品，必须以登记和哈希判定是否完整。

`compare_fields(a, b)` 对齐完整坐标后返回绝对差、相对差和对数比。 `draw_map(request, fields, ...)` 返回独立 Matplotlib Figure 与海岸线状态。 `GridExportService(history).export(fields, output_root, ...)` 从运行记录核验数值和坐标，写入临时目录，完成后一次发布并登记 SHA-256。绘图和文件输出适合在工作线程发起。 [历史与文件定义](DATA_DICTIONARY.md#模型运行追溯)

## 控制台任务与工作区

- 请求带有 `Origin` 时，按完整的回环地址和服务端口核对来源。轨道后台任务把取消令牌和进度回调传给同步驱动提供方。取消预览不发布临时轨迹，正式传播仍按原规则保存已接受的部分结果。
- 控制台取得启动信息后，通用 API 请求附带 `X-Workspace-Id`。服务端将 POST 的工作区检查与受理放在同一临界区。过期标识返回 409，页面丢弃切换前的迟到响应。切换时先打开候选工作区并恢复列表，再原子写入偏好，最后发布服务并释放原连接。失败时释放候选连接。
- `POST /api/settings` 只接受非空对象。`source` 和 `model` 可分别或同时指定，须精确匹配当前工作区产品来源和注册表中的模型标识。存在任一标识时必填布尔值 `enabled`，同时指定时共用这一开关。没有标识时禁止附带 `enabled`。布尔值 `auto_sync` 和已知参数名的无重复数组 `parameter_order` 可以单独或同批提交。未知字段、非法类型或组合返回 400，整批不生效。全部通过后一次替换偏好文件，写入成功才更新内存，原文件中的历史条目不做清理。
- 环境查询完成后返回 `workspace_id` 和 `query_id`，按完成顺序保留四个快照。探针、CSV 和 ZIP 使用这对标识。只在未带标识的旧查询记录无歧义时兼容旧请求。模拟页完整下载、时序和剖面比较下载核验 `workspace_id`、`kind`、有序 `result_ids` 及按组展开的 `run_ids`。只指定类型的旧时序或剖面下载请求要求同类仅剩当前一组。
- 密度模型通过 `database_sync_source` 声明 Database 补齐来源。请求、全局偏好与对应来源均允许时，才在新任务和重跑中开放同步。未声明的模型默认不自动补齐。运行时不能修改来源开关与自动补齐偏好。
- 模拟页从新建、历史打开或重跑任务回执获取 `workspace_id`、`result_id`、类型和各字段的 `run_id`。页面逐一对照当前结果库，按原顺序核验。失败时清空图和取样，提示重新选择。完成回调不再读取或改写共享活动组。手动选组时 `POST /api/results/select` 带工作区、组和逗号分隔的有序运行标识，兼容只提交组号的旧请求。网格图面按组号绘制，点查询按此图返回的 `sample_run_ids` 取样。
- 每次打开数据根生成新的 `workspace_id`，即使切回同一目录也会变化。时序和剖面页用该标识、`result_id` 和有序的 `run_ids` 请求所选结果、图面和扰动输入。单客户端省略全部选择字段的旧读取路径保留。提交 `POST /api/perturbation` 还须按本页来源传入 `workspace_id`、`result_id`、该模型的 `run_id`、`model` 和 `reference`。仅凭当前活动组不能写入。服务在同一临界区核对工作区、组、模型和运行并登记任务，后续按该组计算、显示和持久化，失效时拒绝任务。

- `DesktopWorkspace` 在启动时初始化目录和 DuckDB 并组装模型、数据、历史与导出服务。接口层通过服务调用，SQL 由 Repository 执行。`Preferences` 以 JSON 文件保存数据根、模型启用偏好、源启用偏好、Database 下载开关与参数列表顺序。环境变量显式锁定控制台数据根。运行期间暂停切换目录，新的工作区加载成功后才更新路径和服务。
- [时间输入提示](../src/thermodensity/web/input_errors.py)沿用原解析器。环境查询与下载按 `TimeWindow` 检查左闭右开区间，定点时序和剖面保留首尾均参与采样的规则。对已识别的时间错误，HTTP 或后台任务的 `error` 返回中文，`diagnostic` 单独保留底层原因。轨道校验只取首个对应错误的原因，不将整份输入拼进提示。完整模型字段保留原值，显示层用 [ModelOptions](../src/thermodensity/web/static/model-options.js) 统一状态及已知说明。
- `Job` 在独立线程运行同步接口，把阶段、进度、日志和异常转发给页面的轮询端点（`/api/job`）。同一服务进程一次运行一个后台操作，第二个请求返回 409。取消通过 `Event` 在模型块、下载或正式提交边界生效。部分成功的模型照常保留结果和历史。打开历史时先读取候选结果和预览。发布和取消共用任务锁，接受取消后原有选择、结果库和扰动值不变，进入提交阶段后拒绝取消。退出时请求 `/api/shutdown`，收到成功回执且连续两次无法连接才显示服务已停止。仍能响应时提示重试，探测超时或断连且缺少回执时提示无法确认。
- 跟踪已提交的任务时，页面只对同一 ID 的状态 GET 做有限重试。正常间隔 300 ms，连续失败依次等待 0.5、1、2、4、8 秒，成功读到运行状态后重新计数。支持 `AbortSignal.timeout` 的浏览器为单次查询设置 15 秒超时。耗尽重试后保留最后任务并锁定新提交，显示状态未知和重新查询入口。若服务明确返回 `job: null`，释放该 ID 的控件并提示查历史。迟到的旧 ID 响应丢弃，终态后处理失败不重放，取消与提交均不自动重试。
- `DesktopDataService` 聚合观察范围、最新覆盖区间、按 UTC 日的覆盖日历、任务和原始文件证据，复用 DataService 和 DataSynchronizationService。图表按各产品的原始时间间隔检测缺口并断线，各来源、产品和分辨率单列。JB2008 Database 的 SET 准备窗口来自驱动时间规则。历史下载偏好与 Automatic 缓存策略独立。
- `HistoryService` 从原请求及驱动记录恢复网格，通过缓存文件哈希、数值哈希和缓存所有者校验结果。重新打开历史结果无需解析当前数据源。重新运行则走当前 Resolver 和缓存校验，把父运行 ID 和驱动证据变化写入已有 request JSON。
- `web/render.py` 直接调用共享 `draw_map`、`draw_time_series` 与 `draw_section`，以 Agg 后端渲染 PNG 并编码成 data URL。地图接口同时返回每个 `GeoAxes` 的像素包围盒，页面据此把点击位置反算为经纬度，再按环绕经度选择最近格点；只有 `plate_carree` 的包围盒能线性反算经纬度，因此 `pick` 仅在该投影为真，Robinson 与球面都提示改用坐标输入。三维球面不经过该接口，见下文纹理与画布两条。数据预览用 `browse_figure` 按参数逐行生成子图：行序取自用户保存的参数顺序（未列出的按名称追加），每行一个参数，标题为参数名，纵轴标注单位，来源/产品/采样率进入图例行，各行共用同一 UTC 轴并按查询起止时刻固定 x 范围。横轴使用自定义等步长定位器（1 小时至 1 年，按窗口跨度选取，锚定到整日或步长网格），跨月跨年不插入额外间隔；刻度格式化为月份/日期两行，年份只出现在首个刻度和跨年刻度。无记录时不返回图片。`browse_view` 同时返回每个绘图区在 PNG 中的像素包围盒与查询窗口；`GET /api/browse/probe` 用内存中的 series 和 `nearest_observation()`（跳过断线标记、超过 1.5 倍采样间隔视为无数据）回答悬停时刻的最近样本，页面据此叠加参考线与浮窗。导出沿用同一投影、变换和手动范围，差异图保持独立的对称范围。
- `web/library.py` 提供当前数据根的比较窗口：按 `grid`、`series`、`section` 分别保留最近 8 组已完成的 `outcome`（数组留在内存，避免为了重绘再解析 NPZ），每组带稳定 ID、标签与摘要。`ResultLibrary.select()` 按请求顺序解析 ID，重复、缺失或跨类型都抛 `ValueError`；`describe()` 生成「时刻 · 高度 · 分辨率 · 模型数」这类标签以及比较所需的 UTC、高度、剖面方向与固定坐标。`web/state.py` 通过 HistoryService 持久化新完成的模拟组。启动或切换数据根时读取最近的非回收站组，校验输出，跳过并记录数值无法恢复的组。网格校验与展示共用同一条运行记录。时序和剖面先按保存的请求校验坐标、输出形状和数值哈希，用这些数据生成列表。服务端默认候选组在加入列表前读取完整驱动，遇到损坏记录就回退到上一组。其他时序和剖面首次使用时才从原工作区读取逐点驱动。读取时核对已登记的输入哈希是否发生变化，重算数值哈希，恢复完整来源和驱动曲线。校验失败时不切换到该组。完整记录与页面摘要随结果组复用，导出仍保留逐点数据。打开历史不重复写入。`GET /api/library?kind=` 返回组列表、保留上限与各类比较上限；模拟和比较页据此填充选择器。页面启动或切换工作区时忽略服务端的默认组，不请求结果详情与图面。会话内的选择与服务端恢复的结果库独立。
- `StudioState._comparison_selection()` 解析 `a`/`b` 两个「结果组 ID:模型 ID」引用：两组齐全时校验类型、网格（`shape`、经纬度数组逐点相等）后返回两个场；只给 `a` 时返回单场并提示。仅在兼容旧客户端的无参请求中退回最新结果组。浏览器页面等待选定 A 后才请求网格比较。`_comparison_titles()` 只在跨结果组且 UTC 或高度不同时返回分面标题，`map_view`/`globe_*_view` 据此在每格写明各自的时刻与高度，并只提供并列视图；差值视图在 `require_aligned` 不成立时明确报错，不静默降级。`series_compare_view()` 叠加多组曲线（颜色按模型、线型按结果组，各曲线保留自身 UTC），`section_view()` 按组逐分面，`MAX_SERIES_GROUPS`、`MAX_COMPARISON_GROUPS`、`MAX_SERIES_CURVES` 是唯一的上限来源。
- 时序与剖面的差值视图走同一套内核，只在渲染层分叉：`/api/series?results=…&view=diff:<key>` 与 `/api/section?results=…&view=diff:<key>` 由 `series_difference_view()`、`section_difference_view()` 出图，`_difference_pairs()` 按模型逐一调用 `compare_fields()` 取同一掩膜下的 `Difference`，因此屏蔽点数、公式与单位与网格差值图一致。时序与剖面的差值都由显式 A/B 模型引用（`a`/`b`，形如「结果组 ID:模型 ID」）决定：`StudioState._result_refs()` 解析这两个引用（时序与剖面共用），缺省时优先配同一模型跨两组，其次取同组前两个模型；`_series_pair_problem()` 与 `_section_pair_problem()` 只要求这两份结果 `require_aligned()` 成立，因此 A、B 可来自不同结果组或同一结果组的两个模型，不再要求两组模型集合一致；剖面另用结果组元数据先判定同方向、同固定坐标与同分辨率，好让报错指明是哪一项。`series_difference_view(..., single_pair=True)` 与 `section_difference_view(..., single_pair=True)` 只画一条 `A − B` 曲线或一栏差值剖面，标题写两个模型名，诊断行写清两侧的模型与结果组。只有叠加或分面视图可用时，`diff:*` 请求返回写明原因的中文 `ApiError`，页面收到后回落一次 `overlay`/`panels` 重试，而不是把面板留在报错状态。差值是线性纵轴加零基准线（`draw_series_difference()`），剖面用对称 `Normalize(−limit, limit)` 的 `RdBu_r` 发散色标（`draw_section_difference()`），极性与扰动图共用 `DIVERGING_COLORMAP`。`_pair_analysis()` 用同一 `deviation_summary()` 对 A/B 生成两行统计，时序与剖面只传入不同的计数名词（采样点 / 剖面格点），公式、参照、掩膜与未对齐时的措辞因此完全一致（`_series_analysis()`、`_section_analysis()` 是它的两个入口）；`quantity=perturbation` 时 `_series_perturbation_payload()` 读已保存的 Δρ 记录，默认交 `series_perturbation_view()` 以线性零基准线叠加，`diff:*` 则走 `compare_perturbations()` 与 `series_perturbation_difference_view()`，只画 A/B 一条 Δρ 差值曲线；剖面的同一参数走 `_section_perturbation_payload()`，并列分面由 `section_perturbation_view()` 复用 `draw_perturbation_deltas()`，差值由 `section_perturbation_difference_view()` 复用同一对称色标。`compare_perturbations()` 是密度内核的有符号版本：绝对差保留负值，相对差除以 `|Δρ_B|`（密度恒正，故与密度公式逐点相同），对数比取 `log10(|Δρ_A| / |Δρ_B|)`；`perturbation_summary()` 是 `deviation_summary()` 的有符号版本，供 `_pair_analysis(quantity=perturbation)` 生成同一张两行表。两者都按 A/B 取记录（缺记录的模型只点名、不补零）；剖面另要求两份记录对应的剖面几何一致，否则色标会把坐标差异误读成扰动差异。
- 图内文字只用默认字体可渲染的字符（拉丁字母、单位符号、`·`）：PNG 由 Agg 与 DejaVu Sans 渲染，未注册中文字体时中文会变成方框。因此比较页跨结果组的分面标题、剖面分面标题与差值图纵轴说明使用可渲染的字符，需要中文解释的内容放在 `diagnostics` 行；`ResultEntry.figure_label` 是专供图内使用的标签（`describe()` 的 `short_label` 仍保留中文措辞给结果选择器）。数据预览页在检测到系统中文字体（`_cjk_font()`）时才使用中文刻度。
- `web/provenance.py` 为页面把运行记录投影成摘要：标量原样保留，`request` 的坐标与 `inputs` 的逐点驱动数组只给 `count`/`valid`/`min`/`max`/`median` 与嵌套 `shape`，时间标签只给 `count`/`first`/`last`，来源记录最多保留 8 条并显式记 `omitted`。整份记录加上 `per_point_arrays: "summarized"` 与说明，完整数组仍由 DuckDB 运行历史与导出文件承担。这一投影是为解决 193 采样 × 2° 剖面运行记录 41 MB JSON 被页面字符串化成 68 MB 文本节点、布局阻塞导致的界面假死；页面侧另有 `MAX_CODE_CHARS` 上限兜底。
- `compute/comparison.py` 的 `deviation_summary(reference, candidate)` 在配对格点上聚合 `candidate − reference`：参照对象是 B，方向与 `compare_density()` 的 `A − B` 及相对差分母一致。两个函数共用 `_pair_masks()`，因此图、统计表与点查询对非有限值、负密度、零分母和百分比溢出采用同一套掩膜；零分母只从相对族剔除，绝对差仍保留。聚合使用缩放后的均值、RMS 与中位数，避免接近 float64 上限时溢出；有效点为零时五个指标均为 `None`，不以零填充。`single_deviation()` 是同一规则的单点版本。`StudioState._comparison_analysis()` 把 A/B 两行、参照模型、公式、有效点/屏蔽原因与说明组装进 `/api/results?page=comparison` 的 `analysis`，仅在 A、B 未按 UTC、高度、经纬网和单位对齐时置 `aligned=false` 且不返回统计行。`/api/sample` 收到 `page=comparison` 时在密度与驱动之间追加绝对/相对偏差两列（未对齐或仅 A 时填 `—`），模拟页请求不带该字段，仍返回原来的三列。页面把 `analysis.rows` 渲染成分组表，交换 A/B 后参照随新的 B 更新。
- `visualization/globe.py` 把同一个 `DensityField` 烘成三维视图用的纹理，不另起一套绘图：先按纹理尺寸对网格做双线性重采样（经度按 ±180° 环绕），再在 `set_global()` 的 Plate Carrée 轴上一次 `imshow`，输出 2048×1024 的 2:1 等经纬 PNG。色标、Natural Earth 海岸线与 30° 经纬网都取自 `density_map` 的同一组常量，因此球面与导出的 PNG 不会各自漂移。这里不用 `pcolormesh`：1° 网格会产生上千条单元边线，在纹理尺寸下显现为条纹。`render_difference_texture()` 复用同一烘焙路径，掩膜值用 `colormaps[...].with_extremes(bad=...)` 落在中性灰上，与差值 PNG 的掩膜色一致。`GET /api/globe` 经 `StudioState.globe_payload` 复用地图的 `scale` 与手动上下限，按 `(视图, run_id 组合, scale, limits)` 缓存至多 8 份结果，返回 `textures[]`（每项含 data URL、模型名、模型 ID 与 run ID）、色标刻度与颜色、`kind`、`difference`、UTC、高度与经纬网标注；单模型返回一项，并列视图返回两项，差值视图返回一项并置 `kind="difference"`。取色因此在服务端完成，页面只负责采样，颜色不依赖浏览器对色图的实现。二维接口只接受 `plate_carree` 与 `robinson`：`/api/map` 与导出收到其他投影值时报错，页面在球面视图下也明确提示先切回平面投影，不做静默替换。
- 球面是主显示区的一种视图，不是独立窗口：「密度模拟」与「多模型比较」各有一块球面面板，结构相同、各自持有控制器。`app.js` 用 `data-globe-*` 钩子定位舞台、画布、标注层、图例与复位按钮，按 `textures[]` 的长度显示一个或两个舞台；并列时每个舞台一个 `Globe3D` 实例，数量减少时把多出来的实例 `dispose()`。每次切换自增一个请求序号，迟到的 PNG 或纹理响应会被丢弃；切回平面投影只隐藏面板并保留控制器，旋转角度留在原处，尺寸变化由每个舞台自己的 `ResizeObserver` 重算。
- `render.py` 的 `local_mean_solar_time()` 由经度推地方平太阳时：UTC 加经度 × 4 分钟，另给 `day_offset`，供页面在跨日界时显式标注 ±1 天；`_globe_annotations()` 把这些标注连同 `meridians`（每 30°）、`parallels`（±30°、±60°、0°）与说明文字一并下发。球面标注不打进纹理：`static/globe3d.js` 按球面法线算出每个标注的锚点，逐帧用相机矩阵投影到画布，再以 `1/d` 为该相机距离下的地平线阈值淡入淡出，转到球背面即隐藏。经纬网本身是半径 1.002 的 `Line` 组，靠深度缓冲被球体遮挡，赤道与本初子午线用更高不透明度加亮。
- 首次打开三维视图时按需导入本地 `three.module.min.mjs`，失败可重试。密度、轨道及演化比较共用该模块。`static/globe3d.js` 用 three.js r155 把该纹理贴到球面，片元着色器按球面法线反算经纬度取色而非用 UV：地理内容随球面固定，也不会有镜像 UV 的意外；光照在视图空间（`normalMatrix`）计算，旋转时高光不随球面漂移，并加一条亚 LSB 抖动消除 8 位输出的明暗分带。拖动统一走 Pointer Events 与 `setPointerCapture`，鼠标和触控共用同一段代码；垂直角度限制在 ±78° 以免越过极点，松手后按最后一帧位移给初速、以 `pow(DECAY, delta/16.7)` 做帧率无关的衰减直至停止，静止时不重绘。画布绝对定位在固定高度的舞台上，既不向布局贡献固有宽度，也避免窄屏被挤出容器；相机距离按容器短边取 `1/sin` 再留 6% 余量。three.js 与控制器脚本在首次切到球面时才注入，`dispose()` 释放渲染循环、几何、材质、纹理、经纬网与标注元素。纹理经 `NoColorSpace` 直通，球面颜色与平面图逐像素一致。

- `services/perturbation_service.py` 只做平静参考与差值，不碰数据层：`reference_inputs()` 按当前运行实际使用的驱动（来源是 `field.driver_metadata` 与模型声明的 `DriverRequirement`）生成可编辑常量，默认取该驱动曲线的中位数并夹到声明范围内，`dTc` 取 0；`DriverRequirement.quiet_reference_from` 非空的分量不单独输入，其常数在两轮计算后直接复制源驱动的默认值（与驱动顺序无关），源驱动不在本次运行中时退回独立输入；`resolve_inputs()` 校验提交值并回写实际取值，派生分量不要求提交、也不接受与源值不一致的单独取值，`manual_values()` 用 `expected_tags` 在模型自己的时标上铺常量数组（派生分量的来源版本记为 `manual constant from <源驱动>`），来源记为 `data_source=user`、`product_id=quiet-reference`、`quality_flags` 含 `synthetic`、`not_predicted`、`not_interpolated`，因此不会被质量策略当作缺测拦截；`quiet_request()` 保留全部坐标，只把驱动模式改为 Manual、插值改为 `step`、关掉自动同步，并把 `storm_interp` 还原为 `storm`（常量驱动下混合没有意义，不应声称发生过插值）。`run_reference()` 经 `ModelService.run_with_drivers()` 重算并照常登记一次 Manual 运行，`perturbation_delta()` 在核对形状、UTC 轴、空间坐标与模型一致后返回 Δρ。`web/perturbation.py` 把 `DriverTrace` 压成前端曲线：阶梯驱动只保留每个平台的首尾端点（否则上千个重复点会挤满画布），压缩按全部分量判断、任一分量变化即保留该点，超过 1500 点按等步长抽稀并置 `truncated`；向量驱动保留全部分量（`component_values`），前端按分量各画一条曲线，颜色区分模型、线型区分分量。`StudioState.perturbation_inputs()` 返回窗口、每模型曲线与参考值默认值，`start_perturbation()` 在提交线程先校验再交给 `Job`。算完后 `PerturbationStore` 把 Δρ、参考运行 ID、实际常量与统计写到当前数据根的 `perturbations/`：每条记录一个 JSON 清单和一个 `.npy`，清单含源运行 ID、模型、形状、剖面轴/固定坐标/分辨率、坐标指纹与数组 SHA-256，数组先落盘、清单后替换，读取时重算指纹并校验哈希。`self.perturbations` 按源运行 ID 索引；`_perturbation_payload()` 对当前场先查内存、再按运行 ID 从磁盘恢复，`draw_perturbation_deltas()` 只画形状已核对的数组，读取失败或指纹不一致时在诊断行点名，不套用旧值。新运行不必靠“清空即失效”来保证正确性：旧记录留在原运行键下，新结果不会匹配到它；切换数据根时清空内存并重建指向新根的存储。`GET /api/perturbation/inputs` 与 `POST /api/perturbation` 是唯一入口。

## 存储与并发

后台任务必须支持进度、取消和异常传递。`Job` 以轮询状态对象对外暴露进度，取消令牌贯穿同步接口。取消后须释放资源并记录状态。DuckDB 采用单写者或受控写入。任何并行读取须符合 DuckDB 连接及线程安全要求，当前实现受同根串行守卫约束。

DuckDB schema 迁移向前执行，迁移与版本记录在同一事务内提交，保留现有命名空间和用户数据。网络操作在数据库事务外执行。进程突然终止时，可能留下原始快照或 `running` 状态，重开时重新识别中断任务与已提交覆盖。 [DuckDB 结构](DATA_DICTIONARY.md#duckdb-结构)

数据层使用每个规范化数据根的进程间文件锁。正常连接、同步计划到入库、模型计算到运行登记、导出及备份采用相同的锁。同进程以可重入锁串行处理同根操作，不同数据根拥有独立的锁。GUI 使用既有工作线程。项目锁在进程退出时由系统释放，DuckDB 同时提供自身数据库锁。pymsis 原生缓存属于其 Python 环境。

备份在同根锁内打开数据库并执行 CHECKPOINT，核验 WAL 和被引用文件，逐文件保存清单，然后在目标卷同目录内发布。恢复在新根的临时相邻目录核验后再迁移 schema。路径映射保留原库中的来源证据。默认导出目录在重启时通过登记和 SHA-256 完成待发布的摘要。缺少成功历史的 NPZ 在下一次计算时按既有缓存检查处理。缓存回收先以历史引用为边界。 [设计决策](DECISIONS.md) · [恢复指南](USER_GUIDE.md#备份和恢复)

## 日志与错误

`core/logging.py` 配置 UTC 滚动日志，至少有 `app.log`、`download.log`、`model.log`、`error.log`。每个工作区以规范化数据根注册独立处理器和引用计数，任务通过上下文绑定工作区；并行工作区的记录不得串写。关闭或初始化失败只释放本工作区，不能移除其他活动工作区的处理器。记录时间、级别、模块、任务 ID 和可用的错误上下文，禁止记录密码、密钥和其他敏感信息。模型计算须记录耗时和内存异常。客户端需提供清楚的错误提示，同时留存诊断堆栈供排查。尚未验证的长期资源上限见 [未决事项](OPEN_ISSUES.md)。

## 轨道模拟分层

本地科学输入由 `OrbitAssets` 接收分块、校验哈希、解析与保存。HTTP 接口只接受上传编号和内容摘要。导入及[科学验证](ORBIT_DYNAMICS.md#标定和独立检验)由可取消 Job 执行。`orbit_validation_service` 预检所选条件，调用内核试算标定，按组串行调用原运行服务保存检验轨迹。已解析的输入只在当前验证任务内共享，重跑重新核对文件。单独的标定记录可供后续运行引用，无需更改历史表结构。

`orbit/` 为无网络、无数据库的状态/坐标、卫星参数、环境协议、力、DOP853、事件与比较内核。`ModelService.prepare_orbit_evaluator` 在运行前冻结适配器、解析器及 Manual 输入；`orbit_environment_service` 在阶段求值时复用原驱动和模型验证，不反复查库或创建模型运行记录。`OrbitService` 编排预检、任务、历史和导出，`OrbitStore` 分块写入科学文件，`OrbitRunRepository` 管理 schema v6 索引和 schema v9 最小创建台账。

沿轨环境在积分前通过既有 ModelService/DriverResolver 冻结对应时段输入，或接收上传的 Manual 序列；阶段计算只读内存快照，输出点保存实际驱动。`ModelMetadata.orbit_driver_cadence_s`、`orbit_linear_drivers` 和 `orbit_integer_drivers` 声明原生节点、线性及整数取样能力；保存并重建快照时保留原 Provider 与追溯完整性。契约见[轨道环境](ORBIT_DYNAMICS.md#卫星和环境)。

`ModelMetadata.orbit_model_options` 声明沿轨默认模型选项，由环境服务与用户显式选项合并并冻结；`orbit_warnings` 进入页面、预检和运行清单。模型时间策略仍由适配器执行，不改变传播器的真实阶段 UTC。具体 MSIS 整秒近似见 [NRLMSIS 模型时间](MODEL_VALIDATION.md#nrlmsis-模型时间)。

NRLMSIS 元数据在适配器实例内准备一次，避免每阶段扫描包的发行元数据。环境服务只保留上一组驱动解析结果，以实际值和完整模型时间标签的精确元组作比较；完全相同时复用只读驱动及其既有质量证据。任一值或日/3 h 标签变化立即重新解析，线性值不舍入；每阶段仍构造真实时空请求，执行高度和模型专属校验并调用内核，不以整秒或位置桶缓存密度。来源随冻结配置预建，不跨运行共享。

TMD 的 `Runtime.bind_orbit` 在预热时复用 TensorFlow 具体函数，七层固定掩码由单次运行持有，在矩阵乘法实际使用的设备上一次创建。
积分器内部试步可调用 `sample_stage`。TMD 在每个阶段按真实 UTC 取样，58 个冻结驱动分量全部精确相同时，仅复用已验证的数值数组。
线性取样对已校验的冻结节点按阶段 UTC 求值，数值变化时更新物理量数组。
时空请求、高度校验、特征编码、推理仍逐次执行。正式输出仍走 `sample`，按实际时标生成完整来源与质量记录。
其它模型保持原求值路径。

`static/orbit-plots.js` 只展示保存样本：地面视图复用离线底图，轨迹跨 ±180° 断开；多分析量按自身单位/尺度分面，共用真实 `elapsed_s` 横轴，点击定位最近的原始 UTC 样本。数据或勾选集合变化时重建图，播放时只移动游标，不重复创建背景图和曲线路径。

`services/orbit_comparison.py` 在比较 Job 中只读完整保存样本，校验可选参考 CSV、
规范化 UTC、计算共同点差值/统计、核对控制条件并携带来源哈希。显示抽稀在统计后
执行，保留端点/极值及隐藏缺测、经度跨界的断线信息。`static/orbit-comparison.js`
复用绘图组件展示曲线、统计、来源与联动游标；不在页面计算科学差值。
三个单轨视图共享当前记录，历史列表按页读取，代次与请求序号防止旧响应覆盖新选择；
比较状态区分未配置、就绪、准备、计算、成功、失效、失败和取消。输入修订号、工作区代次与
任务 ID 共同约束比较完成回调；输入变化保留上次结果但禁用导出，源记录移除/工作区切换清理。
`app.js` 的 Job 状态同步比较进度和忙碌按钮，本地取消只操作已登记的比较任务 ID。
比较绘图控制器保留显示量集合与游标，改名重绘沿用显示状态；比较入口隐藏单轨信息与播放器。
单条参考评估在请求层复用 A ID 作为 B，展示层隐藏重复 B 与 A−B 指标，导出保留原统计并附加
`assessment_scope`。无阻力辅助任务独立记录来源/任务 ID/代次，完成后只刷新历史，由用户填入
比较选择；迟到完成不会打开其他工作区的记录。科学口径见[比较契约](ORBIT_DYNAMICS.md#轨道演化比较与参考评估)。

环境对照由 `OrbitService.context` 固定已保存运行的实际时窗，再经
`services/orbit_context.py` → `DataService` → Repository 只读查询本地 AE、SYM-H、F10.7。
`POST /api/orbit/context` 复用后台 Job/409/取消；显示抽稀和完整 JSON 下载均不在请求
线程查询大量数据。逐圈、逐日统计在 Job 中读取或重算，并原子保存来源绑定的独立缓存；
全局任务结束后恢复排队的均值读取，按任务 ID、记录 ID 与工作区代次拒绝旧回调。
前端每个来源/产品用自身 UTC 节点、缺口标记绘制，共用轨道
时间轴；查询结果与运行驱动快照分别保留。科学语义见
[环境观测对照](ORBIT_DYNAMICS.md#环境观测对照)。

`web/orbit.py` 只通过 Service 操作，长操作复用现有 Job/409/取消机制；工作区统一装配 OrbitService。轨迹引用独立于 grid/series/section 结果库。前端使用本地 Three.js 展示保存样本，导出使用独立 Cartopy 绘图。完整契约及当前限制见 [轨道动力学](ORBIT_DYNAMICS.md#文件比较与服务)。

## 结果下载与可恢复删除

`ResultArchiveService` 将捕获的原始场及计算证据打包，`StudioState` 经
`result_download` Job 调度并传递取消令牌；下载不调用模型、不重新解析驱动。
`ResultLifecycleService` 校验整批运行 ID，由 `ResultLifecycleRepository` 事务性写入 schema v7 回收站标记，
两个运行 Repository 在列表中排除这些记录。恢复只移除标记，轨道索引恢复不会
重新显示仍在回收站的运行，原文件/哈希和关联始终保留。

`POST /api/results/restore` 每批接受一种类型的 1–100 个运行 ID。按规范化 UUID 首次出现顺序分类，`restored` 仅含本次事务确实移除回收标记的运行，`already_active` 为已活动，`not_found` 为不存在。`duplicates` 按出现顺序保留每一次额外重复。已活动和不存在均按幂等处理，非法 ID 或已彻底删除的运行会拒绝整批，返回 400。内存结果库只更新实际恢复的 ID。

会话 `ResultLibrary` 的删除组另有有界保留（最多 3×各类型保留数），仅在组中
全部运行都已恢复后重新入库；切换工作区同时清空活动与删除组。重启后按新工作区的历史和回收站状态恢复比较窗口。

`POST /api/results/purge` 要求 `confirm` 为 `permanently_delete`。管理页通过 `selection` 提交确认时勾选的全部运行 ID，键为 `model`、`orbit` 或两者，值为该类非空、无重复的 UUID 数组。全选也只提交已选 ID，后续移入回收站的其他记录不在范围内。旧的 `kind` 和 `run_ids` 单类别请求仍限 1–100 条，不能与 `selection` 混用。

一次确认对应一个 `result_purge` 后台 Job、一个暂存清单和一次数据库事务。任务结果的 `selection` 供界面按类型刷新。`ResultPurger` 持工作区锁，先完整校验选择、工作区
路径和共享文件引用，再将待删文件移入同卷私有暂存；数据库事务提交前的失败或取消
回滚所有已移动文件，提交后清理暂存。每次打开工作区先恢复未提交暂存或清理已提交
暂存，再加载轨道索引。仓储负责查询共享文件引用、检查提交状态，在同一事务内复核回收标记并写入清除结果。选择已失效会回滚，恢复清单缺少选择时保留暂存并报错。备份服务只保留 `CHECKPOINT` 与设置 schema 的维护操作。分层检查见 [SQL 静态检查](../scripts/quality/check_service_sql.py)。
schema v8 的 result_purges 保存最小 ID 墓碑，防止误恢复。
轨道记录删除；DuckDB 外键限制下，模型只保留必需检索字段，清空输入、重放、输出
及驱动证据并隐藏记录，物理科学文件按引用清理。根外文件、原始观测和仍被其他运行
引用的文件保留；内存中包含已彻底删除运行的结果组也永久移除。

轨道模拟的展示名/存储名由 `orbit/naming.py` 统一生成，`OrbitStore` 兼容旧 UUID
目录，以独立 display.json 保存改名；原输入/科学制品哈希保持不变。目录和导出命名
及序号的契约见[轨道文件规则](ORBIT_DYNAMICS.md#文件比较与服务)。

`static/result-controls.js` 在每个结果图旁挂载图片和完整数据下载入口，保留
比较页的结果组及 A/B 选择。SVG 下载嵌入本地底图，WebGL 下载先同步渲染并合成
可见刻度标签。轨道/密度页限制可用高度，左右列各自 overflow/overscroll，窄屏
改为上下两个独立滚动区。科学格式见 [数据字典](DATA_DICTIONARY.md#面板数据下载包)。
