# 更新日志

## 2026-12-04 · 导航结构调整

- 一级导航调整为「密度模拟」「多模型比较」「环境参数预览」「模型管理」「数据源管理」「Studio设置」六项，顺序与文案同步更新；「数据源与同步」更名为「数据源管理」，原「环境数据预览」更名为「环境参数预览」。
- 「总览」与「运行历史」不再是独立一级导航项，合并到 Studio设置页内，以页面顶部的两个分区切换；两分区共用当前数据根，进入页面时仍按原逻辑加载总览或运行历史数据。
- 导航目标统一为 `data-page`，设置页新增 `showSettingsTab()` 与「总览 / 运行历史」分区样式，支持鼠标点击与左右方向键切换，并同步 `aria-selected` 与键盘焦点。模拟、比较、预览、模型与数据源的接口和功能未改动。

## 2026-11-24 · v1.2.0 迁移到 Windows 与浏览器控制台

- 界面层由 PySide6 桌面窗口改为本地回环 HTTP 服务加随包分发的静态单页。`thermodensity` 启动后在 `127.0.0.1` 监听（默认 8765，占用时回退空闲端口），打印地址并用系统默认浏览器打开；`--host`、`--port`、`--no-browser`、`--data-root` 控制监听与浏览器行为。
- 删除 `ThermoDensity Studio.app`、`src/thermodensity/gui/`、`workers/qt_worker.py`、`tests/gui/` 与 `scripts/acceptance/verify_phase4.py`；移除 `PySide6` 依赖，包依赖集不再包含 Qt。
- 新增 `src/thermodensity/web/`：`StudioState` 承接原七个页面的全部业务调用，`Job` 在独立线程执行并对外暴露阶段、进度、日志与终态，`server` 提供 `/api/*` 路由与 Host/Origin 校验，`render` 以 Agg 后端把地图与时间序列渲染成 PNG data URL。
- 七个功能页在浏览器中等价可用：密度模拟（网格与定点时间序列）、多模型比较（并列图与绝对/相对/对数差值）、模型管理、运行历史（详情、打开、重跑）、总览、环境数据浏览（含 CSV 导出）、数据源与同步（检查、补齐、更新、重试、SET 准备窗）。
- 地图点选采样改为后端返回 `GeoAxes` 像素包围盒、前端反算经纬度，行为与原画布一致；手动色标、投影与 log₁₀/线性变换沿用共享 `draw_map`。
- 一次性 `--data-root` 只作用于本次会话，不会覆盖已记住的默认数据根。
- 偏好从 `QSettings` 改为用户级 JSON（`%APPDATA%\ThermoDensity Studio\preferences.json` 或 `$XDG_CONFIG_HOME/thermodensity-studio/preferences.json`），支持 `THERMODENSITY_PREFERENCES` 覆盖；损坏文件只告警并回退默认值。`THERMODENSITY_DATA_ROOT` 继续锁定数据根。
- 仓库根新增四个双击脚本：`start-macos.command`、`stop-macos.command`、`start-windows.cmd`、`stop-windows.cmd`。启动脚本以 `thermodensity --start` 在后台拉起服务并打开浏览器，关闭脚本以 `thermodensity --stop` 先请求 `/api/shutdown`、超时再按进程终止；两者都自行 `cd` 到仓库根、只用 `.venv`，缺少环境时给出同步命令，失败时保留窗口显示原因。
- 新增运行状态记录 `runtime.json`（pid、真实端口、URL、数据根，`THERMODENSITY_RUNTIME` 可覆盖）：`--start` 用它复用已在运行的实例，`--stop` 用它关闭实例（包括在终端里前台启动的那个），`--status` 以 JSON 打印状态并在未运行时返回非零退出码。
- Windows 启动入口统一为 `--start`：`launcher/ThermoDensity Studio.cmd` 与 `scripts/create_windows_shortcut.py`（PowerShell 写桌面/开始菜单 `.lnk`，工作目录指向仓库根，最小化窗口，`--dry-run` 可预览）都走同一套逻辑。
- 新增 `tests/web/`（HTTP 级控制台流程、偏好、启停生命周期、快捷方式与静态资源一致性共 24 项）与 `scripts/acceptance/verify_web_console.py`（10 项端到端检查，可追加真实数据根只读复验）。全量离线测试 169 通过、22 项原生后端用例按标记跳过。
- 文档同步：README、需求、架构、用户指南、验收、决策、发布权利、交接报告均按浏览器控制台与 Windows 入口改写；原“Phase 4 原生桌面”证据标注为已退役。

## 2026-12-04 · v1.3.0 本地开发基线

本节汇总 v1.2.0 之后完成的功能与修复。它是本地开发基线，不是正式发布：MVP 清单仍为 45/46（D.7 因 NRLMSIS 2.1 与 JB2008 的注册状态均为 `experimental`、正式使用与分发许可待确认而未勾选），[正式发布门槛](docs/ACCEPTANCE.md#正式发布门槛) 中的干净环境安装、完整全球网格、多模型对比、NetCDF 元数据、目标平台实测与最终验收报告尚未全部执行。相关缺口见 [验收](docs/ACCEPTANCE.md) 与 [发布权利](docs/RELEASE_RIGHTS.md)。

- 平静参考不再单独索取 MSIS 的 3 h ap 历史：`DriverRequirement` 新增 `quiet_reference_from` 声明派生关系（NRLMSIS 的 `ap_history` ← `Ap`），参考运行的六个历史分量统一取日 Ap 常数，表示该时段稳定的平均活动水平。扰动面板只保留 `F10.7`、`F10.7_81d`、`Ap` 三个输入并注明推导关系；派生分量不要求提交，旧页面若提交不同数值会被明确拒绝，派生值的来源记为 `manual constant from Ap`。pymsis 仍收到 7 个 ap 输入值（均等于 Ap 常数），storm-time 开关不变；Automatic/Database 的真实暴时历史解析与 20 个 bin 的核对未改动。新增派生复制、源驱动缺失回退与冲突拒绝的测试，离线全量 281 通过。
- 修复扰动值面板驱动图的纵轴刻度：原先直接把带 8% 余量的绘图边界当刻度标签，`Ap` 显示 `-0.52`、`F10.7` 显示 `187.1` 等并非数据值的数字。现按该行真实最小/最大值以 1/2/5×10ⁿ 取整生成至多 4 个刻度，绘图范围取首末刻度，网格线与数值一一对应（实测 F10.7 125–183 → 120/160/200，Ap 11–29 → 10/20/30）。`ap_history` 的 6 个分量现各画一条曲线（颜色区分模型、线型区分分量），行标题注明分量数，参考值卡片说明常数填入全部分量、MSIS 共收到 7 个 ap 输入。核对确认 MSIS 的 `aps` 未被简化：storm 模式 7 列由日 Ap 与 6 个历史分量组成（真实 GFZ ap 复算为 `[12, 22, 7, 9, 12, 6.125, 5.125]`），daily 模式按 pymsis 要求复制日 Ap，平静参考以常数填满 6 个分量；新增 daily 模式的 7 列回归测试。
- 密度模拟的定点时间序列与两种时变剖面下方新增「扰动值」面板，用于对比多模型的扰动计算结果。扰动值定义为当前结果减去平静参考：参考运行保留同一 UTC 轴、高度与经纬度，只把该模型实际使用的每个空间环境驱动换成用户给定的常数，按 Manual 模式由同一模型内核重算并单独登记，因此差异只来自驱动。面板上部按参数分行绘制本时间段内各驱动的曲线，行首标注参数名与单位，同一行内每个模型一种颜色，悬停浮窗给出时刻、模型、参数名与数值；下部每个模型一张参考值卡片，默认取窗口内中位数、`dTc` 按无磁暴修正取 0，提交前按模型声明的范围与单位校验，越界、非数字或非整数 `dTc` 直接拒绝。点「计算」后返回 Δρ 图（一维为沿 UTC 的曲线含 0 基准线，二维为每模型一栏的剖面，共用对称 `RdBu_r` 色标）与统计表（最小、最大、均值、中位数、RMS），诊断行注明参考运行 ID 与实际常量。模型侧新增 `DriverTrace` 与 `base.driver_traces()`，`ModelService.run_with_drivers()` 在返回密度场的同时给出实际驱动；`services/perturbation_service.py` 负责参考输入、常量 Manual 驱动、`quiet_request`（保留坐标、`storm_interp` 还原为 `storm`）与 Δρ；`web/perturbation.py` 压缩阶梯曲线（保留平台端点）并在超过 1500 点时抽稀；新增 `GET /api/perturbation/inputs` 与 `POST /api/perturbation`，结果变化时清空已算扰动值。用户常数来源记为 `data_source=user`、`product_id=quiet-reference`、`quality_flags` 含 `synthetic`/`not_predicted`/`not_interpolated`，不会被质量策略当作缺测，也不得当作观测引用。新增 `tests/unit/test_perturbation.py`（20 项）与 `tests/web/test_perturbation_console.py`（7 项）。
- 密度模拟新增显式的驱动时间插值，入口是 NRLMSIS「地磁活动」下拉里的 `storm_interp`：磁活动输入与 `storm` 完全相同（pymsis 开关 −1），但 F10.7、F10.7_81d、日 Ap 与 20 个 3 小时 ap 在相邻两个已发布样本之间按请求时刻的进度过渡，用于消除采样间隔小于 3 小时时边界处的竖直台阶；`daily`、`storm` 仍按阶梯保持到下一个边界。请求字段 `driver_interpolation` 由控制台按模型选项推导，命令行用 `--driver-interpolation` 覆盖（缺省同样按选项推导），模型层用 `validate_inputs` 要求 `storm_interp` 必须搭配 `linear`，不一致直接报错。Manual 因驱动已按请求时刻给出而拒绝，JB2008 未声明该能力。Automatic 采用 pymsis `interpolate=True` 并用本地 CSV 行独立复算三个日值与六个 ap 历史列，Database 用同一公式在本地实现；线性时各参数来源记 `interpolation_status=time_linear`、`method` 以「linear time interpolation between the two bracketing samples;」开头。缓存键仅在取值为线性时纳入该字段。新增 `tests/unit/test_driver_interpolation.py` 与 Automatic 的线性集成测试；真实 CelesTrak 缓存上 3 小时档边界的 log₁₀ 变化中位由 0.0084 降到 0.0018 dex，与档内 0.0019 一致。
- 密度模拟新增两种二维时变剖面：「固定经度 · 纬度–时间剖面」横轴为 UTC、纵轴为地理纬度，「固定纬度 · 经度–时间剖面」横轴为 UTC、纵轴为地理经度，颜色表示质量密度。固定经度（−180°～180°）或固定纬度（−90°～90°）与剖面格点（5°/2°/1°）在「空间」组填写，起止时刻与步长沿用「时间」组，起止时刻都参与采样，单次上限 10,000 个时刻、总点数上限 200,000。新请求对象 `SectionTimeSeriesRequest` 复用广播 `SimulationRequest` 与共享后台任务，驱动值按 `(time, axis)` 广播、进度总数等于采样点数，`ModelService`、驱动解析与历史 schema 未改动。绘图在 `visualization/density_section.py`，按半步长取时间边界、以 ±90°/±180° 作坐标端点，`suptitle` 给出起止时刻、固定经度或纬度与几何高度，面板标题、轴标签与横向色标沿用 `jet`、log₁₀/线性切换和多模型共用色标；新增 `GET /api/section`，剖面不写入网格缓存也不提供 NetCDF、CSV、Parquet 或 PNG 导出。新增 `tests/unit/test_section.py`、`tests/integration/test_section_tasks.py` 与控制台剖面流程测试。
- 密度模拟的主显示区新增「球面」视图：投影选择器选中「球面」后，当前单高度密度场直接以可旋转球面显示在原地图位置，不再弹出独立窗口。鼠标与触控共用 Pointer Events，水平与垂直角度同时响应；松手后按拖动速度惯性旋转并自行停止，垂直角度限制在 ±78°，静止时不重绘；「复位」或 `Home` 回到 0°E、0°N。球面沿用地图的密度变换与手动色标，色标、Natural Earth 海岸线与 30° 经纬网由 `visualization/globe.py` 烘成 2048×1024 的等经纬纹理（`GET /api/globe`，按 `(run_id, scale, limits)` 缓存至多 6 份），球面与平面图颜色一致；着色器按球面法线取色、光照在视图空间计算，旋转时地理内容与高光均不漂移。切回平面投影即恢复 PNG，旋转角度保留。球面不需要单独入口按钮，也不再保留服务端正射投影；球面不支持点击采样与导出，页面与接口均提示先切回 Plate Carrée 或 Robinson。three.js r155 以 MIT 许可随包分发（`static/vendor/`，含许可文本），首次切到球面才加载。并列视图下显示第一个模型并在色标下方注明。
- 窄屏布局：≤720 px 时侧栏折成顶部横条、隐藏顶栏的数据根路径、工具条改为换行、状态栏不再挤压，主显示区获得整宽；球面画布随面板宽度自适应。

- 重构「模型与驱动模式」的说明层级：Automatic、Database、Manual 改为各模型共用的基础说明，不再在 Automatic 中混写不同模型的操作；每个模型的驱动模式下方新增「本模型」补充，分别说明 NRLMSIS 的 pymsis/CelesTrak、GFZ Fobs/Ap 与 Manual JSON 要求，以及 JB2008 的 SET 快照、SOLFSMY/DTCFILE 与 9 个 Manual 驱动。原有信息完整保留，说明随驱动模式切换。

- 「模型与驱动模式」新增随选择变化的说明：驱动模式与模型内部选项下方以 11 px 小字说明当前选项是什么、适用场景、对密度结果的影响及与同组选项的区别；NRLMSIS 地磁活动明确 daily（日 Ap）与 storm（60 小时 ap 历史）的差异，并注明模型默认值与 Manual 的例外。说明由 `/api/bootstrap` 的 `mode_help` 与 `option_help` 提供，新增模型时补充对应条目即可。

- 移除密度模拟面板底部的「准备 JB2008 的 SET 历史数据」快捷入口：SET 数据准备统一在「数据源与同步」页选择 JB2008 后通过全量下载或补全完成。同步清理对应的前端函数、事件绑定、样式与用户指南；`POST /api/sync/windows` 接口保留，供脚本或其他调用方使用。

- 密度模拟解除「一次最多两个模型」的限制：界面勾选、`POST /api/simulation` 与导出均接受任意数量的唯一模型，空选择提示改为「请选择至少一个模型」。两个模型时仍生成并列图、差值图与比较 NetCDF；三个及以上模型按模型逐个显示与导出，不生成双模型比较制品。

- 密度模拟页的模拟输入面板按「时间」「空间」「模型与驱动模式」重新分组：时间组含起始/终止时刻与步长，空间组含几何高度、全球网格与可选经纬度；与当前输出无关的字段改为可见但置灰并附说明，不再整块隐藏。模型改为先勾选、再展开该模型的驱动模式与内部选项，取消勾选时收起但保留已选模式，兼容 NRLMSIS 2.1 与 JB2008 并为新增模型留出扩展位置。原折叠的「数据质量策略」与「允许 Database 自动补齐」合并为常驻展开、不可折叠的「驱动参数策略」子面板。参数校验、默认值、Manual 预览与提交载荷不变；同时修复面板重绘后模型内部选项被重置为「模型默认」的问题。

- 环境数据预览横轴重做：改用自定义等步长定位器，按窗口跨度在 1 小时至 1 年之间取整步长并锚定到整日或步长网格，跨月跨年不再出现 12-22 直接跳到 01-01 的 10 天空档；刻度改为「月份 / 日期」两行，年份只出现在首个刻度和跨年刻度；底部裸「UTC」改为「时间（UTC）」，与 DuckDB UTC 连接、series 的 UTC 时标及表格保持一致。图表悬停新增竖直参考线与浮窗：后端返回每行绘图区的像素包围盒与查询窗口，新增 `GET /api/browse/probe` 从内存 series 就近取值（跳过断线标记，超过 1.5 倍采样间隔视为无数据），浮窗显示 UTC 日期时间、参数单位与各来源数值，来源时刻不同时在数值后标出时刻。

- 环境数据预览的参数列表支持拖动排序：每行右侧新增拖动手柄，拖动时浮起当前行、淡化原位并用蓝色插入线标出落点，列表边缘自动滚动；放下后立即调用 `/api/settings` 保存 `parameter_order`，失败时提示。也可聚焦手柄用上下方向键调整。顺序写入用户偏好并在下次查询时决定子图行序，未列出的参数按名称追加；勾选状态、搜索过滤与绘图数据不变。同时修复预览页在非活动状态下仍显示在其他页面下方的问题。
- 修复「环境数据预览」时间序列横轴画不全：`browse()` 原先对整次查询统一取 `head(100_000)`，两个月、5 个参数的 473,888 条只能画到 12 月中旬，靠后的参数还可能整段被截掉。现在按查询窗口绘制全部记录（表格仍为前 1,000 行，CSV 仍为全量）。图表 x 范围固定为所选起止时刻，不再按数据末端自动缩放；所有子图共用一个 `AutoDateLocator`/`ConciseDateFormatter` 与同一 x 范围，刻度位置一致，数据不足处保留空白而不裁剪区间。新增 100,010 行不截断与 xlim/刻度对齐测试。

- 重做「环境数据预览」页（原「环境数据浏览」）：筛选区与结果区分栏，时间区间、快捷区间、来源/产品/采样率、参数与操作按钮统一为 34 px 高、7 px 圆角和一致间距。参数由 `select multiple` 改为带搜索、全选/清空与已选计数的复选框列表，空选仍表示全部参数。图表按参数逐行生成子图，每行标注参数名、单位、来源/产品/采样率图例，各行共享底部 UTC 横轴；无记录时不再返回空白图。后端把 `browse_view` 拆出可测试的 `browse_figure`，`Series` 携带参数名与图例标签，结果行顺序跟随所选参数。新增 `tests/unit/test_browse_render.py` 与静态资源断言，`tests/web` 与 `tests/unit` 共 119 项通过。

- 修复双击 `stop-macos.command`（等价于 `thermodensity --stop`）关不掉正在运行的面板：此前 `--stop` 只读 `runtime.json`，而该记录会被下一次启动覆盖、也会在健康探测超时后被当作过期记录清掉，仍在服务的控制台于是变成没有登记、无法寻址的孤儿进程，脚本只打印“未在运行”便退出。现在每个控制台在 `runtime.json` 旁另写 `instances/<pid>.json`，`--stop` 关闭全部已登记实例并报告数量，`--start` 接管健康实例、清理无响应的旧实例而不是另起一个；`--status` 增加 `instances` 计数。判定实例是否关闭改用 `/api/bootstrap` 是否仍应答，避免把已退出但未被回收的进程误判为“仍在运行”。状态记录改为原子写入，部分写入不会让整条记录读成“没有实例”。

- 修复同步页“数据覆盖图”不显示：改为按 UTC 日从 DuckDB 聚合的 GitHub 贡献图式小方块网格（周一为行、按周排列，颜色表示当日已存采样点相对应有采样点的比例），打开页面即可看到已有数据的覆盖情况，不再依赖某次同步任务的返回结果。新增 `GET /api/sync/coverage`；下载、补全、检查任务无论成功、失败或取消都会自动重读覆盖图，重复下载不会叠加；无记录、读取失败分别给出空态与可重试的错误提示，GET 请求统一 `no-store` 并丢弃过期响应。移除同步任务载荷里的 PNG 覆盖图。
- 同步页把“全量下载时间段”和“补全下载时间段”合并为单个“下载时间段（UTC，左闭右开）”，全量、补全、覆盖检查与四个操作按钮共用这一设置。
- 修复 NRLMSIS Automatic 在射电暴日中止整段时序的问题：2024-07-30 的观测 F10.7 为 400.7 sfu，pymsis 按文档以该日已发布 `F10.7_OBS_CENTER81`（221.6）替换并在内存标记 `INT`，旧校验把该替换当作插值，要求显式允许插值才能计算。现在只接受与该已发布替换值一致的结果，来源记为 `interpolation_status=substituted` 并带 `substituted` 质量标识，运行告警为 `F10.7 驱动：射电暴替换`，不再受 `allow_interpolated` 约束。来源 CSV 自身标为 `INT`/`PRD` 的样本仍分别按 `allow_interpolated`/`allow_predicted` 拒绝，非正、非有限或缺失观测继续拒绝；质量策略拒绝插值时补充原因与放行方式。
- `scripts/check_environment.py` 增加 `PYTHONPATH` 与 `Path.mkdir` 来源报告，用于识别使 pytest 临时目录出现大批 `EEXIST` 的外部注入；README 补充判别方式。产品行为未变。
- 修正数据字典来源对象的哈希字段名，由 `source_hash` 改为代码实际字段 `file_hash`。
- 清理根目录 7 个 `.handover-*` 隔离目录（426 MiB 自动化临时产物），核查并删除迁移遗留的 `前项目隐藏文件/`；两个真实数据根未改动。
- 旧版本快照 `appVersion/v0`、`appVersion/v1.1.0` 经负责人确认未随迁移保留、无需恢复；README 与验收记录改为如实说明，不再假定其存在。D.7 与 S6.1 的模型使用依据核查暂缓，两个后端保持 `experimental`。
- 恢复迁移副本缺失的 Git 基线、忽略规则、pre-commit 和构建修订链；全量 178 项测试及质量检查通过，发行包重新包含正确的提交修订。模型实验状态与 D.7 结论不变。
- 新增项目接管报告与下一阶段开发计划，登记当前副本的证据口径、风险清单和 Phase 6 工作分解。 [接管报告](docs/PROJECT_HANDOVER.md) · [开发计划](docs/NEXT_PHASE_PLAN.md)
- 桌面模拟页新增固定经纬度和几何高度的 UTC 密度时间序列，支持一至两个模型、显式小时步长以及对数/线性纵轴。
- 修复 Manual 输入快照、NRLMSIS 风暴 ap 六分量、过期驱动拒绝和同键缓存重算的追溯一致性。
- 修复逐参数来源、预测质量冲突、UTC 精度与 JB2008 Manual dTc 校验。
- 损坏底图可降级到经纬网；多工作区日志隔离；CLI 可重试 SET 任务；历史选择不再混用旧任务。
- 普通离线测试以 `native_model` 标记隔离两个待核实后端，微小密度比较使用零绝对容差。
- 桌面总览按运行展示校验警告及驱动质量提示，可同时查看运行错误和下载失败。
- 新增 D.7 本机研究专项验收入口，核对模型注册状态、已核对后端和具体研究使用依据。记录 NRLMSIS 2.1 与 JB2008 的核查缺口，D.7 仍待完成。 [验收记录](docs/ACCEPTANCE.md#2026-11-24--d7-本机研究核查)

## 2026-11-22 · v1.1.0 本地开发基线

- 精简代理指引，集中维护产品需求、技术说明和带稳定编号的验收及发布条件。 [代理指引](AGENTS.md) · [验收](docs/ACCEPTANCE.md)

- 清理经 v0 核验的历史验收目录，补充按成员提取旧证据的方法。 [清理记录](docs/BUILD_LOG.md#2026-11-22--data-历史开发与验收文件清理)

## 2026-11-22 · v1.0.0 本地开发基线

- 实际解包核验整理前完整 v0 快照，新增本机数据、归档与启动器的 Git 忽略规则。
- 将项目包版本更新至 1.0.0，归并开发文档并集中可复现的验收脚本。
- 延续 NRLMSIS 2.1 和 JB2008 的 experimental 状态，正式发布条件仍待满足。 [验收记录](docs/ACCEPTANCE.md)

## 未发布 · Phase 5（0.1.0.dev5）

- sdist 和 wheel 使用文件白名单，保留构建提交信息。在独立环境验证从 wheel 和 sdist 安装后启动桌面与两种 CLI。
- 下载任务区分成功、失败、用户取消和进程中断。既有错误信息保留。项目同步和 SET 快照增加限流及响应体截断处理。
- 每个数据根实施跨进程互斥。项目缓存和导出可辨别是否登记成功，已登记导出的摘要可在重启后核对并完成发布。
- 新增 `thermodensity-data backup`、`verify-backup` 和 `restore`。备份保全历史网格与追溯，恢复可在异路径离线打开原运行。
- 固定点容差及两套 2° 历史场复验通过。模型继续登记为 experimental。详见 [Phase 5 验收](docs/ACCEPTANCE.md#phase-5-稳定性和原-mvp-审计)。

## 未发布 · Phase 4

- 双模型完成后默认在模拟页并排绘图，共用色标。仍可切换单模型视图。全球地图和导出 PNG 改用 `jet`。
- 修复桌面默认日期过近导致 NRLMSIS Automatic 驱动被拒。默认预留中心均值所需的历史观测窗口，预报输入被拒时显示具体原因。
- 新增中文桌面工作区，支持选择数据根、双模型独立驱动模式、后台计算与取消。
- 全球地图支持投影、手动色标、格点查值和同条件模型比较。后台导出 NetCDF、CSV、Parquet、300 dpi PNG 和 JSON。
- 桌面新增数据总览、环境数据浏览、逐源同步开关、缺口检查和失败任务重试。
- 模型管理保留许可、验证和启用偏好。历史支持离线重开、缓存校验、单独记录重跑及驱动修订。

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
