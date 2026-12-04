# 工程决策

- Phase 0 使用 `uv`、Python 3.11、DuckDB 和 pydantic-settings。依赖随功能按阶段引入，构建后端采用 Hatchling。当时的桌面界面选用 PySide6，该选择已在 Phase 6 由浏览器控制台取代。
- 数据根目录默认是启动目录下的 `data/`，可通过 `THERMODENSITY_DATA_ROOT` 指定。数据库初始化是显式操作。Phase 0 只建立 DuckDB 的 `thermodensity` 命名空间，业务迁移与 Repository 在 Phase 1 实现。
- 依赖检查由仓库本地 pre-commit 钩子调用锁定环境。界面自动化测试不依赖显示服务器：Phase 6 起直接对回环 HTTP 服务断言。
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

## Phase 4（界面已由 Phase 6 取代）

- Qt 一次调度一个工作区操作，切换页面可继续查看界面。目录切换期间保留上一有效工作区，只有新工作区成功加载才保存路径。
- QSettings 保存桌面偏好。DuckDB 历史库仍管理驱动、任务和制品。重跑父 ID 与驱动比较保存在既有请求 JSON，沿用 Phase 3 schema。
- 历史图从校验后的结果缓存加载。浏览页限制一次渲染的行数，同时保留完整查询用于 CSV 导出。

## Phase 5

- 同根采用文件锁拒绝并发进程，进程内守卫覆盖同步和发布窗口。相较仅依赖 DuckDB 写锁，这也覆盖原始文件、SET、NPZ 与导出事务之间的间隔。通常无需替换既有目录。数据根需要在本地支持 DuckDB、文件锁和原子目录改名的文件系统上。
- 扩展下载状态需要保留 DuckDB 检查约束和关联。v4 在事务内重建有依赖的三张表并复用同一观测序列和视图。大型历史库应先制作备份并为事务重建预留空间。
- 备份采用静止窗口中的 DuckDB CHECKPOINT 和完整文件清单，降低跨存储复制的复杂度。备份期间同根任务等待或收到占用错误。恢复前原盘和目标盘需各容纳相应内容。历史绝对路径通过恢复后的数据根映射解读，数据库内保留历史来源与文件哈希。
- 缓存继续依赖成功记录校验。登记过的网格持续保留；当前自动回收仅覆盖项目可辨识的网格暂存文件。导出目录中待登记的摘要带 `.pending` 后缀，正常完成发布后保有既有的 14 件制品。根内已登记的摘要可在打开工作区时继续发布。
- 发布版号准备使用 `0.1.0.dev5`。分发包采用来源路径和文件类型白名单，保留 build hook 与 Git 修订。打包阶段不依赖清理工作区。正式发布须通过科学与权益门槛。

## Phase 6 · Windows 迁移与浏览器控制台

- 图形层放弃 PySide6，改由本地回环 HTTP 服务（`http.server.ThreadingHTTPServer`）加随包分发的静态页面承担。理由：目标平台改为 Windows，Qt 轮子与平台插件带来额外分发和许可负担，而界面本身是一次表单加图像展示；浏览器方案在两个平台上行为一致，测试可直接对 HTTP 断言，无需离屏平台插件。
- 服务只绑定 `127.0.0.1`，校验 `Host` 与请求来源，静态资源限定在包内目录并拒绝 `..`，写入体上限 8 MiB。页面不含任何跨源请求，因此不需要放宽 CORS。
- 计算、同步与导出仍走既有 Service 与 Repository，`StudioState` 只做参数校验、任务编排和响应整形；`Job` 用线程加取消令牌，同一时刻只允许一个后台任务，重复提交返回 409。前端不做科学计算，只把点击坐标映射回经纬度。
- 图形用 Agg 后端在服务端渲染并被编码为 PNG data URL 返回，避免在浏览器侧重写绘图逻辑。点选采样由后端返回 `GeoAxes` 像素包围盒，前端据此反算经纬度，仅 `plate_carree` 投影支持点选。
- 三维球面作为投影选择器里的一个显示方式，放在主显示区内，不再用独立浮层，也不再保留服务端的正射投影。原因：同时维护 matplotlib 正射与 WebGL 球面会产生两份需要对齐的色标与交互语义，而浮层同时只能看一处，主面板仍停在近半球；现在拖动、复位与色标都在同一区域完成，切回平面投影即恢复 PNG。代价是球面无法用 matplotlib 导出，`/api/map` 与导出接口对球面值直接报错，页面在球面视图下提示先切回 Plate Carrée 或 Robinson，不做静默替换。
- 球面画布绝对定位在固定高度的舞台内：canvas 的 `width` 属性会让它向父级贡献固有宽度，在窄屏把整列挤出视口，绝对定位后不再参与内在尺寸计算。≤720 px 的侧栏改为顶部横条、工具条允许换行，否则主显示区只剩一百多像素可用。
- 偏好从 `QSettings` 改为用户级 JSON 文件（Windows `%APPDATA%\ThermoDensity Studio\preferences.json`，其它平台 `$XDG_CONFIG_HOME/thermodensity-studio/preferences.json`），`THERMODENSITY_PREFERENCES` 可覆盖。这样启动器与测试都能显式指定偏好路径，也不引入额外的桌面依赖。损坏文件只告警并回退默认值。
- 一键启停做成两个薄脚本加三个入口子命令，而不是在 shell 里解析端口或用 `pkill` 猜进程：控制台自己知道 pid 与真实端口，因此由它在 `runtime.json` 里登记，`--stop` 读取后先走 `/api/shutdown`、再按 pid 兜底。这样 `--stop` 既能关掉后台实例，也能关掉在终端里前台启动的实例，且不需要管理员权限或按名字杀进程。
- 实例定位从单一记录改为“当前记录 + `instances/<pid>.json` 登记”，并保留记录作为最近实例的指针。原因：`runtime.json` 会被下一次启动覆盖，健康探测超时也会让它被当作过期记录清掉，而原进程仍在服务，于是 `--stop` 只看到“未运行”而关不掉它，`--start` 又会在新端口再起一个，最终堆积多个无法寻址的实例（2026-12-03 本机出现 8765 与 51439 两个孤儿）。登记文件由进程自己在退出时删除，`--stop` 因此能关闭全部实例；`--start` 接管健康实例而不是再开一个。判定“已关闭”改用 `/api/bootstrap` 是否仍应答，不用 pid 是否存在：已退出但未被父进程回收的进程仍会让 `kill -0` 成功，按 pid 判断会误报“无法停止”。
- `--start` 复用已有实例而不是再开一个：控制台是单用户单实例的本地服务，重复启动只会换端口并让用户困惑；复用判断同时看记录与 `/api/bootstrap` 探测，避免崩溃留下的过期记录挡住启动。
- macOS 一侧用 `.command`（Terminal 可直接执行、可加可执行位），Windows 一侧用纯 ASCII + CRLF 的 `.cmd`；平台差异（`pythonw.exe`、`DETACHED_PROCESS`、`taskkill`）全部收在 Python 里，脚本只做 `cd` 加一次调用。
- 原 Phase 4 的 `verify_phase4.py` 由 `scripts/acceptance/verify_web_console.py` 取代：同样的计算、地图、采样、导出与历史重开检查改由 HTTP 覆盖，并新增 Host 守卫、偏好落盘与停服检查。
- 二维时变剖面复用“请求对象 → 广播 `SimulationRequest` → 共享后台任务”的既有路径，不为剖面在模型内核里加分支。剖面本身就是一组定点在 `(time, latitude)` 或 `(time, longitude)` 上的规则采样，形状即采样：模型 `calculate` 的 `ravel`/`reshape(request.shape)` 与驱动 `expected_tags` 按形状广播都能直接适用，`ModelService`、驱动解析和历史 schema 无需改动。代价是剖面必须与定点序列共用同一套时间轴规则（含端点、步长整除、10,000 上限），因此把该校验抽成 `inclusive_time_axis` 供两者调用，避免两处规则各自漂移。
- 剖面不进入全球网格缓存，也不提供 NetCDF、CSV、Parquet 或 PNG 导出。`grid_resolution_deg` 与 `cache_key` 对剖面没有意义，若沿用网格语义，“打开结果”与导出目录会出现没有坐标系的伪网格。历史仍按普通广播请求保存完整坐标与驱动值，可据 `result_hash` 复核同条件重算；需要长期保存时重新运行或改用全球经纬度图导出。
- 驱动时间分辨率做成显式选择，默认 `step`，而不是把插值设为默认或让 Provider 自行决定。理由：3 小时 ap 与日值在边界处的台阶是模型对离散输入的瞬时响应，不是取数或渲染缺陷；把它抹平属于建模选择，必须在运行记录里能看出来，否则同一时刻的两次结果会因未记录的处理而无法复现。默认沿用 `step` 也保证既有缓存与既有结论不变。
- 该选择并入 NRLMSIS 的地磁活动选项成为 `storm_interp`，而不是留在共用的「驱动参数策略」面板。理由：只有 NRLMSIS 声明该能力，放在共用面板会让 JB2008 也显示一个必然报错的控件；而且用户真正要选的是「磁暴期要不要平滑」，与 `daily`/`storm` 是同一个决策。代价是失去「daily + 线性」这一组合，需要时用命令行 `--driver-interpolation linear` 表达。控制台由 `StudioState` 按选项推导请求字段，模型层用 `validate_inputs` 确认 `storm_interp` 必须搭配 `linear`，两者不一致直接报错而不静默改写。
- 线性语义统一为“在相邻两个已发布样本之间按请求时刻的进度求值”，Automatic 直接采用 pymsis `interpolate=True`，Database 用同一公式在本地实现，两者再各自核对。没有为 3 h ap 另设“档内保持、档间平滑”之类的混合规则：`ap_history` 的第 2–4 列就是同一连续函数在 `t−3h`、`t−6h`、`t−9h` 的取值，第 5–6 列因均值是线性运算而等价于先混合再平均，一条规则即可覆盖六列，无需逐列特例。
- 能力声明放在 `ModelMetadata.driver_interpolations`，由 `DriverResolver` 在分派前拦截，而不是在 Provider 里各自判断。这样新增模型只需声明能力，界面与 CLI 的报错文案统一；Manual 因为驱动已按模型时标给出而固定要求 `step`，需要插值时应直接提供插值后的值，避免出现“用户给的已经是插值值、模型又插一次”的双重处理。
- pymsis 核对使用 `BLEND_TOLERANCE = 1e-6` 而非更紧的绝对值。pymsis 用自文件起点累计的小时数取模计算插值比例，该数已达 6×10⁵ 量级，float64 分辨率使其与精确 UTC 算术相差至多约 2×10⁻⁹；实测两段各 961 个时刻的最大偏差为 2.1×10⁻¹⁰（日值）与 1.8×10⁻⁹（ap 历史列）。该容差高于算术噪声三个数量级，低于任何取错样本或错列的 O(1) 偏差六个数量级，仍能拦住真正的语义错误。
- 缓存键只在取值为 `linear` 时纳入 `driver_interpolation`。默认值不进入键可以避免为全部既有缓存生成一份内容相同的新条目；代价是若将来改变 `step` 的语义，需要显式提升缓存版本，这一点已在数据字典中写明。
- 平静参考把 NRLMSIS 的 3 h ap 历史并入日 Ap 常数，不再单独索取六个分量。理由：参考运行是合成输入，用户要表达的是「这段时间的平均活动水平」；逐档填写 3 h 历史既没有观测依据，也会让面板出现六个几乎必然相同的数字，还容易被误填成某段暴时过程。派生关系声明在 `DriverRequirement.quiet_reference_from`（`ap_history` ← `Ap`），由服务统一执行，不在前端硬编码模型名，也不改变模型层对 Manual 六分量的校验。代价是参考运行无法表达「日 Ap 低、历史档高」这类组合，需要时应用真实驱动运行或手工构造 Manual 输入；派生值仍写入运行记录并标注 `manual constant from Ap`，Automatic 与 Database 的暴时历史解析不受影响。

## 代理指引与技术文档

根 [AGENTS.md](../AGENTS.md) 承载代理红线、开发流程和任务导航。长期产品范围和 GUI 约定集中在 [需求](REQUIREMENTS.md)。接口与分层、数据与文件、模型基准、发布权利分别并入已有主题文档，验收编号、门槛及证据集中在 [验收](ACCEPTANCE.md)。这样局部改动可按任务定位对应规范。旧实施阶段、原规范与历史制品继续通过 [历史证据](ACCEPTANCE.md#历史证据) 引用。
