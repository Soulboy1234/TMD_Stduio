# 开发日志

各条记录对应当次提交、运行环境和输入。早期记录按阶段追加，可从下列入口定位。现行标准见[测试与验收](ACCEPTANCE.md)，版本变化见[更新日志](../CHANGELOG.md)。

| 阶段 | 记录入口 |
| --- | --- |
| 5.1.2 整改 | [两项 P3 整改](#2026-12-17-两项-p3-整改) · [八项 P2 整改](#2026-12-17-八项-p2-整改) · [十一项 P1 整改](#2026-12-17-十一项-p1-整改) · [五项 P0 整改](#2026-12-17-五项-p0-整改) |
| 5.1.2 审查 | [全面审查与故障复验](#2026-12-16-全面审查与故障复验) · [问题和关闭条件](AUDIT_5_1_2.md) |
| 5.x | [5.1.2 基线与 TMD 选项](#2026-12-16-统一-tmd-选项并固定-512-开发基线) · [TMD 密度模拟取样与中文选项](#2026-12-16-tmd-密度模拟取样与中文选项) · [轨道分析与 TMD 取样](#2026-12-16-轨道分析与-tmd-取样) · [星下点放大与平台接口](#2026-12-16-星下点放大与平台接口) · [平台宣传片三分钟版](#2026-12-16-平台宣传片三分钟版) · [高层大气与卫星轨道](#2026-12-16-高层大气与卫星轨道审片) · [5.1.1 基线](#2026-12-16-固定-511-开发基线) · [5.1.0 基线](#2026-12-15-固定-510-开发基线) · [控制台](#2026-12-14-500-控制台) · [5.0.1 基线](#2026-12-15-固定-501-开发基线) · [覆盖率补强](#2026-12-15-基于-501-的覆盖率补强) · [结果管理](#2026-12-15-模拟结果分列和回收站全选) · [轨道窗口](#2026-12-15-轨道比较遮挡与原始点窗口) |
| 4.x | [TMD 接入](#2026-12-11--tmd_resnetmodel-v4-接入方案) · [4.0.0 基线](#2026-12-13--v400-本地开发基线) · [4.2.0 基线](#420-本地开发基线) |
| 3.x | [轨道增量](#2026-12-08--v3-轨道开发增量) · [时变驱动](#2026-12-09--轨道时变环境驱动序列输入与分析分组) · [物理计算审查](#2026-12-10--310-物理计算审查与缺陷修复) |
| 初始阶段与 1.x、2.x | [初始化](#2026-11-20--phase-0-项目初始化) · [1.0.0 基线](#2026-11-22--v100-本地开发基线) · [浏览器控制台](#2026-11-24--windows-迁移与浏览器控制台) · [2.1.0 基线](#2026-12-08--v210-本地开发基线与-github-同步) |

## 2026-12-17 两项 P3 整改

基于 `8b09615`。采用临时数据根、合成输入、macOS、Python 3.11 和 Chrome 159。测试串行执行，降低进程优先级并限制常用数值库线程。代码、截图、哈希和提交后检查的本机复验记录见 `audit/p3-5.1.2-20261217/`。

- UI-07　修复前模型管理显示 `available`，环境查询相等区间显示 `The start must precede the end`。修复后[浏览器回归](../tests/js/helpers/status-and-time.cjs)检查四种模型状态、用户停用、中文验证说明、原始详情和总览。[时间测试](../tests/web/test_time_feedback.py)区分非法日期、缺时区、精度、倒序、同一时刻的异时区写法及允许单点的密度输出，并核对同步请求和后台任务的诊断。
- CO-07　[初版分镜保留记录](promo/README.md)登记原图、讨论稿、两处历史入口和恢复方法。两份原件与 `04e91c4` 的 Git 对象及 SHA-256 一致。仅向临时目录提取旧版。分别改动临时配图、分镜、CO-07 编号和链接目标，[文档回归](../tests/unit/test_document_links.py)均能检出。未执行迁移或删除。
- 兼容性　用 `aa6b35e`、`8de7c22` 和 `8b09615` 分别生成带网格、时序、剖面、扰动、导出和轨道的合成工作区。旧历史、旧备份、异根恢复和再次备份回读通过。每版 29 个科学文件重算前哈希不变。两向长剖面另做 16 次交叉开档，输入和结果哈希、驱动曲线、CSV、NPZ 和 PNG 一致。

未修改模型计算、依赖锁、数据结构、历史记录或发布条件。未启动真实 TMD 推理、其他原生模型或外部下载。CO-05 的上游与原生核查继续见[待核查事项](OPEN_ISSUES.md#首轮全面审查)。

## 2026-12-17 八项 P2 整改

基于 `8de7c22`。本机证据保存在 `audit/p2-5.1.2-20261217/`，含隔离复验报告、数值和图像、提交后统一检查记录。沿用 5.1.2、原锁文件、数据库结构和模型等级。使用 macOS、Python 3.11、Chrome 159、临时工作区和合成输入。

- ST-02、ST-03　[历史取消](../tests/web/test_history_cancel.py)将候选读取、响应准备和最终切组分开。单条和整组在提交前取消保留旧结果，提交后拒绝取消。[退出回执](../tests/js/helpers/shutdown-feedback.cjs)检查未送达、丢失、服务存活、超时与已停止。独立本地实例另核对正常关闭和丢失回执。
- UI-04、UI-05、UI-06　[覆盖边界](../tests/web/test_source_coverage_window.py)按实际产品的右端点计算。仅含三小时样本的时段终于次日零点，消除多出的 21 小时。[浏览器回归](../tests/js/helpers/coverage-and-views.cjs)遍历 360 至 430 像素明暗主题，核对长名称、双模型、放大图例和锁按钮。48 张基础图和 136 个断点无整页横向溢出。Safari 未启用远程自动化，非持久 WKWebView 另做抽查。
- CO-06　分离网格、缓存、剖面、绘图与球面重用。无绘图的双模型 193 × 91 剖面重放 60 轮，旧版末轮 RSS 约 1,228 MiB，大型重复 JSON 入库后仍有本机分配器残留。[独立存储模块](../src/thermodensity/data/repositories/section_storage.py)只折叠精确重复的轴。新路径末轮约 432 MiB，36 至 60 轮约 431 至 432 MiB。此结论限指定负载，未设全局内存上限。
- [两向剖面回归](../tests/integration/test_section_tasks.py)覆盖空间差异、旧记录和损坏输入。另做 16 次新旧版本交叉重启与异根恢复，固定相同提交标识后输入、结果、曲线、CSV、NPZ 和 PNG 的哈希逐项相同。旧版导出的原始 JSON 形状差异见[数据字典](DATA_DICTIONARY.md#时变剖面运行)。
- CO-04　[启动检查](../tests/web/test_runtime_failures.py)在子进程退出时及时报告。占用指定端口的实测从约 45 秒降至约 1 秒。保留默认端口回退、复用、慢启动和停止。Windows 弹窗仅模拟。
- CO-05　[离线三维模块](../tests/js/helpers/three-runtime.cjs)覆盖冷启动、失败重试和跨视图重用。[JB2008 依赖预检](../tests/integration/test_jb2008_dependencies.py)仅检查可发现性，异常时不解析驱动，现存历史仍可读取。pyatmos 对 `pkg_resources` 的上游依赖及原生基准继续列入[待核查事项](OPEN_ISSUES.md#首轮全面审查)。

本地授权 TMD 权重使用合成输入，八项核对通过，冻结驱动与回放一致。独立 dTc 复算 824,362 组零偏差。三个固定轴 24 小时数值参考共 435 点，最大位置差小于 0.000007 m、速度差小于 0.000000008 m/s。未执行 NRLMSIS 和 JB2008 原生调用或联网采集。

## 2026-12-17 十一项 P1 整改

基于 `759da66`，优先复现和修复[双标签页下载](../tests/web/test_download_identity.py)。专项使用 macOS、Python 3.11、Chrome 159 和隔离的合成数据。未变更数据库结构、依赖、版本或模型等级。本机专项和提交后统一离线复验记录保存在 `audit/p1-5.1.2-20261217/`。

- UI-02、UI-03　修复前 A 页 Kp 下载成 ap，三点序列下载成五点。修复后 [Chrome 回归](../tests/js/studio-interface.cjs)核对异参数、异时段、迟到响应、读数和包内记录，时序、两向剖面及比较结果按组与运行顺序核对。
- ST-01、ST-05　[故障与并发测试](../tests/web/test_workspace_transition.py)覆盖候选载入、只读、空间不足、过期请求及 A→B→A。故意延迟旧库读取，修复前得到新库 200，修复后返回 409。切换成功时清空任务、历史、日志和重试状态。
- ST-08、SCI-05　[导出恢复](../tests/integration/test_export_recovery.py)和[轨道清单](../tests/orbit/test_manifest_integrity.py)覆盖单层、双层、异根、登记前后中断、缺摘要及损坏。旧版轨道和备份双向读取，旧文件字节不变。损坏文件保留，阻止把不完整的已登记网格打包为完好备份。
- SCI-02、SCI-04、CO-01　[输入及剖面](../tests/web/test_simulation_inputs.py)覆盖四种输出、预览和重开。非零亚微秒、输出名和类型错误在建任务前拒绝。两向合成剖面的空间中位数为 120、130，原始全窗参考中位数为 120，旧首列算法得到 85。
- CO-02　[停用源测试](../tests/web/test_source_policy.py)覆盖新建、重跑及切根。停用 GFZ、OMNI 后合成驱动本地解析成功，缺测明确失败，拦截器记录联网调用为零。同步修复 ST-04，错误开关或组合设置校验失败时整份偏好保持不变。
- WEB-01　[地图与切根回归](../tests/js/helpers/workspace-integrity.cjs)检查预览、PNG 像素和摘要。未应用和失败导出哈希相同，响应乱序保留最后成功的线性色标。工作区断言等待实际总览和结果刷新，替代会在持续请求时超时的整页空闲条件。

对 `54caaf4` 执行 66 项定向回归、48 个 Chrome 基础场景和 136 个断点测量，未发现新增布局指标差异。旧版三个结果组及新旧备份均在隔离副本重开，原件哈希不变。TMD 本地授权权重的八项对照、三种取样及固定轨道参考通过。24 轮和另 60 轮压力测试分别恢复并核对 48 和 120 个文件。扩展测试 RSS 分段中位数从 942 增至 1,400 MiB，仍跟踪 CO-06。未调用实时源及 NRLMSIS、JB2008 原生内核。Safari 远程自动化不可用，系统 WebKit 仅作补充。

统一检查首次发现 Chrome 辅助模块位于独立脚本目录，违反入口清单约束。移至 `tests/js/helpers/`，仍由 `studio-interface.cjs` 运行全部场景，另两项轨道分页测试的合成清单只含轨迹摘要，提前触发新校验。为其补齐五个配套文件及摘要，保留原分页、边界、峰值及缺项拒绝断言。未改检查脚本和验收门槛。复验以本机 `gate/full-final.json` 的提交和实测结果为准。

## 2026-12-17 五项 P0 整改

以 `aa6b35e` 的[首轮报告](AUDIT_5_1_2.md)为依据，在 macOS arm64、Python 3.11.18、Chrome 159 上先复现再修复。以下为隔离专项实测，数据均为合成，TMD 另用获准的本机权重。完整离线检查以 `scripts/quality/check_project.py` 单独记录，本机证据位于 `audit/p0-5.1.2-20261217/`。未改依赖、数据库结构、模型级别或既有运行记录。

- SCI-03　源场和参考场使用相同的实际采样参数。原先切换压力后有 87/360 或 224/360 个点非零。本机 Metal 上，首次计算和跨进程重开共 24 对等驱动剖面，密度与标准差逐点相同。合成入库的 180 点时序等驱动为零，单改参考 F10.7 后每点均非零。模拟三档内存压力，未耗尽实际内存。[离线配对回归](../tests/integration/test_tmd_perturbation.py)
- SCI-01　六组跨年边界中原有四组未通过。修复后密度、沿轨和冻结重放覆盖升降两种斜率、端点及半整数前后 1 微秒，均与 Decimal 半入参考一致。未调用默认原生大气内核。[驱动回归](../tests/orbit/test_environment_drivers.py)
- UI-01　Chrome 双标签页实测定点时序和两向剖面，交错重绘、计算和重开后保留各自的 3 点、5 点窗口与参考 ID。旧写请求须补齐选择参数。[跨页与写失败联合回归](../tests/web/test_perturbation_selection.py)
- ST-07　[发布与备份回归](../tests/integration/test_perturbation_integrity.py)覆盖模拟空间不足、子进程在三个发布阶段退出、损坏数组和旧清单。另用原版程序生成三类扰动及备份，在独立副本重算和异根恢复，原件哈希不变。进程中断可能留未引用的版本文件，备份跳过这类临时结果。旧软件的清除功能不识别新数组名，应使用当前版本管理。
- CO-03　[环境导出回归](../tests/web/test_browse_publication.py)固定时钟验证同秒两份 CSV 的时间及数值，四个线程竞争同一路径仅一个成功。先暂存完整文件，再通过同目录硬链接独占发布。文件系统不支持硬链接时导出会报错，不回退到覆盖写入。

## 2026-12-16 统一 TMD 选项并固定 5.1.2 开发基线

基于 `97b274f`，归档[5.1.2 变更](../CHANGELOG.md#512--2026-12-16--开发基线)。密度和轨道模拟共用 TMD 选项顺序、中文名称和取值。悬停说明区分本地历史库、轨道手工序列和密度手工输入。沿轨每次只推理一个位置，批量随采样次数显示，不向传播器提交网格批量设置。

新建 TMD 本地历史库任务及新导入的轨道驱动序列默认[全部驱动线性插值](MODEL_VALIDATION.md#tmd-驱动时间取样)。分钟缺测处理独立。已指定的取样方式和原有冻结快照保持原规则。未改模型权重、输出间隔或历史数据。复核[未决事项](OPEN_ISSUES.md)，沿用实验等级和[正式发布门槛](ACCEPTANCE.md#正式发布门槛)。

- 调整默认值前，专项测试在命令行、历史回放、后继节点、密度与轨道输入比对、轨道 CSV 导入五处复现旧行为。调整后，驱动单元、隔离数据库和网页请求测试共 33 项通过。Node 轨道表单及 Chrome 双页控件比对通过，逐项核对顺序、默认选择、悬停说明和提交字段。
- 使用本机 TMD 权重及隔离库的合成 OMNI 输入，关闭联网和缺测补齐。分别按阶梯、仅分钟线性、未指定模式三种方式计算。围绕 2025-01-01 零时选取 9 个时刻，比较密度和轨道模拟的 1,566 个物理驱动分量，最大绝对差为 0。该测试验证取样一致性，未评估模型精度。
- 通过 Chrome 提交三种 TMD 定点时序和一次默认取样的 67 秒合成轨道，轨道输出间隔 1 秒。默认方式下 00:00:30 UTC 的 SYM-H 为 −96 nT，F10.7 为 120.028125 sfu。在 1440、700、390 px 宽度核对七个帮助提示。脚本和截图保存在本机 `audit/tmd-options-512-20261216T110253Z/`。
- macOS arm64、Python 3.11.18。使用 `uv lock --check --offline`、`uv sync --locked --offline --inexact` 和 `uv pip check` 核对本包版本，原有 105 个第三方依赖版本不变。三个命令行入口、运行时和安装包版本均为 5.1.2。
- `python -m build --no-isolation` 生成 sdist 和 wheel，临时环境安装 wheel 后逐一核对相对本地 5.1.1 主分支的 27 个源码及静态资源文件。两个包均不含本机权重或数据库。[离线合并检查](ACCEPTANCE.md#离线提交与合并检查)的干净提交记录按版本和提交哈希保存于本机 `audit/`。

## 2026-12-16 全面审查与故障复验

从 `main` 的 `04e91c4` 建立 `docs/audit-5-1-2`，另核对 `9948db0` 两份文档的差异。仅登记[审查结果](AUDIT_5_1_2.md)和[未决事项](OPEN_ISSUES.md#首轮全面审查)。本机独立数据根及审查目录 `audit/5.1.2-review-20261216/` 存放报告、截图、日志和数值证据。未改源码、配置、数据库结构、依赖或历史制品。

- 在干净基线上运行 `uv run --locked --offline --no-sync python scripts/quality/check_project.py`，15 步通过。非原生 pytest 1,100 项通过，28 项未选。语句、分支和合并覆盖率分别为 98.50%、94.93% 和 97.66%。另以本机锁定环境构建 sdist 和 wheel，复核修订号、资源及 CLI 版本。
- Chrome 八页 48 个基础场景，另测关键断点和非空结果。Safari 抽查地面回放、网格和历史。两次连续负载分别为 24、60 轮。合成轨道最长 90 天。TMD 使用获准本机权重和合成驱动。按既定容差复验三组 24 小时 Orekit 固定参考。
- 专项复现五个 P0，涉及 TMD 参考批量、JB2008 舍入、跨页结果归属、扰动持久化和 CSV 覆盖。当前未通过科学与数据保全验收。默认原生后端、独立实星样本、在线源及其他目标平台的实测缺口保留。文档交付复核使用同一入口的 `--fast` 选项。

## 2026-12-16 TMD 密度模拟取样与中文选项

基于 `e2dd15f`，为[密度模拟](USER_GUIDE.md#tmd_resnetmodel-数据库计算)的全球网格、定点时序和两种剖面增加与轨道模拟一致的[驱动时间取样](MODEL_VALIDATION.md#tmd-驱动时间取样)。新建本地历史库任务默认仅对分钟驱动插值，另保留阶梯和全部线性。分钟缺测处理、上游插值质量筛选和联网补齐独立。先在原生节点筛选和聚合，再插值物理量。手工文件按目标时刻直接使用，历史任务沿用原记录。

- 六项控件使用中文名称、取值及上下文说明，手工模式下收起两项数据库设置。Chrome 检查悬停、切换、提交与恢复，另在 1440、700、390 px 宽度逐项核对采样次数、种子、批量选项的键盘帮助。
- 先用合成数据复现取样模式缺失，核对相邻分钟、跨日、恰逢节点、空间广播、缺后继节点及严格补缺策略。保存取样权重和原始质量记录，页面收起长时序的逐时刻端点。补缺警告标记实际受影响的请求时刻。
- 在隔离数据库使用合成 OMNI 驱动和本机 TMD 权重，开启严格缺测策略，关闭联网。以 2025-01-01 零时为中心，选前 30 秒至后 67 秒间 9 个时刻，在赤道零经度、400 km 逐项比较密度和沿轨模拟的驱动。三种模式各 522 个值，共 1,566 个值，最大绝对差为 0。该检查只比较输入，两种任务的随机采样方式不同。
- 另从 Chrome 实际提交三次 TMD 定点时序任务，取消接受上游插值，三种模式均完成。00:00:30 UTC 的 SYM-H 阶梯取 −186 nT，两种线性取 −96 nT。仅分钟线性的 F10.7 为 120 sfu，全部线性为 120.028125 sfu。试跑脚本、截图和读数保存于本机 `audit/tmd-density-sampling-20261216T104032Z/`。复核[未决问题](OPEN_ISSUES.md)，实验模型的独立科学验证与分发限制不变。
- `python -m build --no-isolation` 生成 sdist 和 wheel。核对 12 个改动的源码和界面文件，安装包不含本机权重或数据库。
- `python scripts/quality/check_project.py` 完整离线检查通过。pytest 1,100 项通过、0 项失败，按项目范围排除 28 项原生模型测试。语句覆盖率 98.50%，分支 94.93%，综合 97.66%。10 个 Node 脚本（含 Chrome 交互）及隔离控制台验收通过。本地记录为 `audit/check-20261216T104032263145Z.json`。

## 2026-12-16 轨道分析与 TMD 取样

在 `9881e04` 的 5.1.1 开发基线上按[轨道统计定义](ORBIT_DYNAMICS.md#逐圈时间平均)整理分析列表。逐点、逐圈、逐日三组按相同的物理量顺序排列，实际模型驱动与本地对照观测分列。相邻完整圈或 UTC 日的均值相减，下降为正。仅阻力高度采用参考高度 a−R，损失与仅阻力半长轴损失相同。WGS84 椭球高的有无阻力差需另跑无阻力对照。旧轨迹可重算统计，不改写原始运行。

[TMD 轨道模拟](USER_GUIDE.md#用-resnet-试跑一圈)新建数据库方案默认对分钟驱动和历史均值做线性插值。全部驱动线性插值还包括相邻 UTC 零时的 F10.7 和居中 81 日均值。分钟缺测处理独立，保留原有冻结快照的阶梯取样。输出间隔和模型权重不变，不对密度结果做平滑。复核[轨道验证未决项](OPEN_ISSUES.md#轨道验证)，本次不变更正式验收状态。

- 用隔离数据库、合成 OMNI 输入及本机 TMD 权重做逐秒短弧检查。沿用合成 400 km 圆轨道，开启阻力，缺测报错，CPU、30 成员、种子 0。2025-01-01 00:00 起三次各保存 121 点，SYM-H 从 −186 变到 −6 nT。第 59 秒至第 60 秒的密度差绝对值依次为 2.587×10⁻¹³（阶梯）、1.812×10⁻¹⁵（仅分钟线性）、1.828×10⁻¹⁵（全部线性）kg/m³。
- 当日 23:59 至次日零时再做两次各 61 点检查，核对两项太阳输入。仅分钟线性的 F10.7 末两点为 120、201 sfu，全部线性为 200.9990625、201 sfu。这些数字仅验证合成样例的取样行为，不评估真实轨道精度。
- 首轮离线回归有 3 个取消场景失败。恢复打开轨迹前的取消检查，补全导出夹具和绘图前取消检查。导出 PNG 直接读所需原始列，避免受交互预览的点数上限影响。补测非零时起算的 UTC 日界及四天 5,761 点逐分钟导出。分析和存储边界测试 36 项通过。
- 隔离 Chrome 用两天合成轨道验证 31 个完整圈、2 个完整 UTC 日及统计下载，检查 1440、700 和 390 px 宽度。运行 `python -m build --no-isolation` 生成 sdist 和 wheel，核对 17 个改动的源码及静态文件，包内未包含本机模型权重或数据库。
- `python scripts/quality/check_project.py` 离线检查通过。pytest 1,093 项通过、0 项失败，按项目范围排除 28 项原生模型测试。语句覆盖率 98.49%，分支 94.80%，综合 97.62%。10 个 Node 脚本（含 Chrome 端到端）及隔离控制台验收通过。本机记录为 `audit/check-20261216T101503385101Z.json`。

## 2026-12-16 星下点放大与平台接口

在 `f1bb3a9` 的[三分钟版](PROMO_STORM.md#平台宣传片三分钟版)中移除 CHAMP 日均降轨柱状图和对应讲解，恢复“在平台内做实验，用接口接入新模型”的三栏流程。加快曲线展开，用同一终点的地球视图衔接二维地面轨迹。成片、片段、逐秒对照和复现脚本保存在本机 `audit/champ-tmd-track-511/`，保留上一版。复核[轨道验证未决项](OPEN_ISSUES.md#轨道验证)和[使用范围](RELEASE_RIGHTS.md)。本次只提交文档。

- 复核上一版 5.1.1 控制页的 9 份轨道任务和 19 个密度场，包括 TMD 的 Metal GPU 记录。在隔离控制页重新比较平静与磁暴两条轨道，核对 5,761 个共同 UTC 样本，采集 67 幅放大画面和二维地面轨迹。核验两组终点经纬度、时间和投影位置。半长轴的阻力项相差 978.44 m，终点椭球高相差 1,044.08 m，两星下点的 WGS84 地表距离为 133.55766 km。
- 比对 `9c947f7` 与 `f1bb3a9` 对应的两次本机短弧任务。核验原始文件哈希和 1,201 个逐秒样本。两次整分的 8 项分钟驱动当前值相同，分钟内分别采用保持前值和线性插值。相邻一秒最大密度变化由 0.05361948 降至 0.00111144，单位为 10⁻¹² kg/m³。交互图验证整分读数、时间滑块和两种时间窗。没有改变软件默认设置。
- 旁白与纯配乐版均为 178 秒，1920 × 1080，30 帧／秒。各自完整解码 5,340 帧并核对音轨，检查拖动段 391 帧和缩放段 129 帧的标记。通过 30 段字幕核对、19 镜头审片导航、音轨切换和循环播放检查。
- `Rerun.sh --check`、`Rebuild.sh --check` 通过。`Rebuild.sh --frames` 数据和时间标记一致，5,325 帧字节相同，余下 15 帧的单帧平均通道绝对差均低于 0.089（8 位色阶）。1,546 份本机文件的 SHA-256 复核通过。另检查文档链接、轨道验证编号、服务 SQL、Git 差异和离线快速质量门禁。

## 2026-12-16 平台宣传片三分钟版

在 `9c947f7` 上沿用 5.1.1 开发基线，完成[平台宣传片三分钟版](PROMO_STORM.md#平台宣传片三分钟版)。复核[轨道验证未决项](OPEN_ISSUES.md#轨道验证)与[使用范围](RELEASE_RIGHTS.md)。本次仅提交文档，成片、逐镜审片页、脚本和证据保存在本机 `audit/champ-tmd-511/`，原审片目录与应用配置不变。

- 在隔离的本机控制页实际提交 9 次轨道任务，包含 8 次 TMD 和 1 次无阻力参考。另提交两幅比较网格和片尾 17 个时刻的密度计算。TMD 运行均核对 Metal GPU 矩阵计算记录、模型选项和输入。继承本机已核验的 OMNI 日值派生设置，保留缺口记录。分钟驱动与独立特征核对的最大差为零。
- 检查同一初态、全部驱动分量、阻力量纲与 WGS84 转换。逐秒弧段 1,201 个时刻，最大步长减半后高度相同。长弧 5,761 个时刻，分开核对半长轴阻力项、终点高度差和星下点地表距离。复核原 CHAMP 实验 37 份存档资料、8,641 个共同分钟样本和完整圈日均趋势。原解算提交 `30172e7` 的 `src/` 与本次相同。
- 中文旁白与纯配乐两版各 178 秒，1920 × 1080，30 帧／秒。完整解码各 5,340 帧，逐帧核对时间戳和拖动段 391 帧的卫星及滑块位置。核对 29 段字幕与旁白。试播 18 个分镜的导航、单镜循环及同进度音轨切换。
- 本机 `Rerun.sh --check` 和 `Rebuild.sh --check` 通过。`Rebuild.sh --frames` 独立重建的数据、时标和标记一致，5,338 帧字节相同，另两帧各有 51、372 个像素的细微差异。校验 1,457 份本机文件。检查文档链接、轨道验证编号、服务 SQL、Git 差异和离线快速质量门禁。

## 2026-12-16 高层大气与卫星轨道审片

基于 5.1.1 开发基线 `91e4100` 制作[高层大气与卫星轨道](PROMO_STORM.md#高层大气与卫星轨道)。采用隔离工作区和本机科研配置，复核[轨道验证未决项](OPEN_ISSUES.md#轨道验证)及[使用范围](RELEASE_RIGHTS.md)。只提交文档，网页控制、模拟产物、音视频和复现脚本留在本机。未改动用户数据库、已有影片、权重、应用配置或发布状态。

- 在本机 Chrome 5.1.1 控制页填入自定义卫星参数，提交 TMD 短弧、最大步长减半复核、无阻力对照、NRLMSIS 历史地磁和持续平静假设五次运行。核对运行清单、初态、太阳输入及两套地磁序列。核验 WGS84 高度与星下点地表距离。
- 在控制台执行 TMD 全球模拟，项目服务另算同高双球、两个精确点和逐分钟定点序列。TMD 运行记录确认本机 Metal GPU。使用已核验的本地内核、日值派生记录和缺测策略，未修改产品默认值。
- 在新控制台重新载入并比较既有 CHAMP 长弧，原实验为 `30172e7`，与本次基线的 `src/` 相同。按共同 UTC 重算模型间距、各模型相对 GFZ 定轨的三维偏差及两段完整圈日均趋势。保留阻力系数校准与训练样本重叠限制。
- 中文旁白与纯配乐各 228 秒、1920 × 1080、30 帧／秒。解码两版各 6,840 帧，逐帧检查时标和拖动段 391 帧的卫星与滑块。36 条旁白字幕与台本相符。独立重建图表字段、时标和标记一致，图像序列有 9 帧局部边缘出现像素差异。复核入口为本机 `audit/champ-511/Rebuild.sh --check` 和 `Rerun.sh --check`。

## 2026-12-16 固定 5.1.1 开发基线

基于 `fix/hide-unavailable-simulation-models` 的 `30172e7` 固定 5.1.1，归档[模型筛选变更](../CHANGELOG.md#511--2026-12-16--开发基线)。版本调整只改本包元数据和文档。复核[未决事项](OPEN_ISSUES.md#发布与交付)，沿用原有实验等级和[正式发布门槛](ACCEPTANCE.md#正式发布门槛)。

- macOS arm64、Python 3.11.18、uv 0.13.14。离线缓存不足以重新解析全部依赖，沿用既有锁定结果，仅更新本包版本。`uv lock --check --offline`、`uv sync --locked --offline --inexact` 和 `uv pip check` 通过。核对同步前后 105 个第三方包，版本均未变化。
- 项目配置、锁文件、已安装包、运行时以及 `thermodensity`、`thermodensity-data`、`thermodensity-grid` 三个入口的 `--version` 均为 5.1.1。[离线合并检查](ACCEPTANCE.md#离线提交与合并检查)使用干净提交，检查记录按版本与提交哈希保存在本机 `audit/`。

## 2026-12-16 模拟页面隐藏不可用模型

在 `fix/hide-unavailable-simulation-models` 分支基于 `249ffc5` 修改[密度模拟](../src/thermodensity/web/static/app.js)、[轨道模拟](../src/thermodensity/web/static/orbit.js)和[科学验证](../src/thermodensity/web/static/orbit-science.js)。按[当前用途](REQUIREMENTS.md#浏览器页面)筛选已启用模型。停用草稿所选的沿轨模型后提示重新选择，保留原配置。模型管理、历史记录、接口、驱动和计算未改动。

- macOS arm64、Python 3.11.18 下执行 `pytest -q -m "not native_model" tests/web`，209 通过、0 失败。9 个纯 Node 入口和 `node tests/js/studio-interface.cjs` 全部通过。Chrome 159 使用临时工作区和合成模型，先复现不可用项出现在密度页，再验证三处选择器、Database 限制、全部停用和逐个恢复。
- 复核[未决问题](OPEN_ISSUES.md)和[轨道验收范围](ORBIT_VALIDATION.md#验收编号与证据索引)。本次只验证界面筛选，未运行原生模型或访问真实数据源。

## 2026-12-16 十一月磁暴双星评估

在 `docs/november-2003-dual-orbit` 分支基于 `f447984` 完成[选例后的评估](PROMO_STORM.md#2003-年-11-月事件评估)。
本次只提交方法、核验范围及待确认事项。报告、观测、逐点结果和内部统计保留在本机隔离目录。
没有改动应用代码、默认高度区间、个人数据库、成片或解说，未对外发布。

- [回算方法](ORBIT_VALIDATION.md#2003-年-11-月双星回算)区分同点背景、轨道相位匹配和按传播位置更新密度。采用 2003 年 11 月 17–25 日 UTC，校准与留出验证后另算独立六天窗口，保留九天连续结果。
- 2026-12-16 核对前述[覆盖核查](#2026-12-16-强磁暴事件覆盖核查)列出的驱动、Mehta 与 ESA 数据、[GFZ CHAMP RSO v01](https://doi.org/10.5880/GFZ_ORBIT/RSO/L06_G_v01)、[JPL GNV1B RL02](https://isdc-data.gfz.de/grace/Level-1B/JPL/INSTRUMENT/RL02/2003/) 和 [EGM96](https://icgem.gfz.de/tom_longtime)。原始文件摘要与 EOP 单列。Data provided by the European Space Agency. 按[发布权利](RELEASE_RIGHTS.md)限定本地科研。
- 首轮研究脚本限制 GPU。移除限制后在 Metal 上核对项目服务的 67 项输入、逐点与固定掩码输出、两种时长的研究再积分及独立短弧。保留矩阵实际设备、运行编号与插值标志，不用默认采样和固定掩码的差值衡量硬件偏差。
- 回读并渲染 17 页 PDF，检查 18 个链接注释、逐点扰动公式、沿轨有效点、位置向量与距离汇总、固定掩码复核和压缩包摘要。执行 `git diff --check`、`scripts/quality/check_project.py --fast` 以及文档链接、轨道验证标识、服务 SQL、TMD 数据库服务与筛选集成五个离线测试模块。快速检查通过，33 项测试通过、0 项失败。

## 2026-12-16 强磁暴事件覆盖核查

在 `docs/storm-census-2002-present` 分支基于 `f7b3552` 开展[下一轮选例](PROMO_STORM.md#2002-年以来的强磁暴选例调查)。仅读本机档案，另在隔离目录查指定事件的产品。没有运行模型、更新成片、改动数据库或改变自动驱动策略。报告和明细仅供本地科研，不提交输入文件、卫星统计或 PDF。

- 2026-12-16 核查项目 OMNI2 小时档和 [Kyoto WDC](https://wdc.kugi.kyoto-u.ac.jp/dstdir/index.html) 的 30 个月表。2002-01-01 00 时至 2026-12-16 00 时 UTC 共 218,761 个连续小时。Dst ≤ −170 nT 共 172 小时，按连续性列 21 段。相邻达标标签间隔不超过 24 小时归到同组，共 19 组。2021 年起含暂定、速报值。并列最低者先用首小时，再复核次小时。遵循 [WDC 数据使用与署名要求](https://wdc.kugi.kyoto-u.ac.jp/wdc/Sec3.html)。
- 核查 [NASA OMNI](https://omniweb.gsfc.nasa.gov/html/omni_min_data.html) HRO v01 月档或项目同名留档。2024 年 8 月、10 月用 [HRO2](https://omniweb.gsfc.nasa.gov/form/omni_min_def.html) v01 单列复核，未与旧档拼接。以 T 为最低小时起点，六项行星际参数按原标签统计 [T−6 h, T+6 h) 与 [T−24 h, T+96 h) 缺口。另查 TMD 延迟、历史空窗与日通量，沿用 12 月 15 日留存的 CelesTrak SW-All 和 SET 8_1_0、DTCFILE 快照检查自动输入。仅作[模型驱动](MODEL_VALIDATION.md)覆盖筛查。
- 卫星资料采用本机 [Mehta CHAMP](https://doi.org/10.1002/2016SW001562) 和 [VirES HAPI](https://vires.services/hapi/) 的 GRACE、GRACE-FO 与 Swarm DNS 产品，另查 [GFZ RSO](https://dataservices.gfz.de/10.5880/gfz_orbit/rso/gfz-rapid-science-orbits) 定轨。高度与密度分开核验。Data provided by the European Space Agency. 按[使用条件](RELEASE_RIGHTS.md)限定内部科研。选择事件后仍须复核发布许可、质量标志及定轨来源。
- 复核 21 行总表、低谷窗口 15,120 个分钟标记与 708 条交叠缺口，检查全部 17 页 PDF 的文字、链接和渲染。执行 `git diff --check`、`scripts/quality/check_project.py --fast` 与文档链接、轨道验证标识、服务 SQL 三个离线测试模块。快速检查通过，10 项离线测试通过、0 项失败。逐条比对 PDF 回读时间与明细，708 条均一致。

## 2026-12-15 十月磁暴三模型审片

在 `docs/promo-champ-three-models` 分支基于 `c4f0d6b` 完成[三模型版](PROMO_STORM.md#十月磁暴三模型版)和密度报告。本机隔离科研目录保留输入摘要、冻结记录和成片。仅提交文档，未变更应用、默认质量策略、用户数据库或设置，未对外发布。

- 2026-12-15 参照 [NASA CDAW](https://cdaw.gsfc.nasa.gov/CME_list/dst100/) 与 [Kyoto 最终 Dst](https://wdc.kugi.kyoto-u.ac.jp/dst_final/200210/index.html)，按项目 OMNI2 的 78,888 个小时筛查 2002–2010 年。Dst ≤ −100 nT，相邻达标点相距不超过 24 小时则合并，得到 35 组。对每组最低值日期前一日及前两日开始的五天窗口核对输入。按 [NASA OMNI 分钟原档](https://omniweb.gsfc.nasa.gov/html/omni_min_data.html) CDF v01 复核 70 窗，仅 2002-09-30 起的一窗同时满足六项太阳风与 IMF 联合覆盖至少 95%、最长缺口不超过 30 分钟、峰前后各 6 小时无缺口、Mehta 连续。10 月 1 日 Dst 最低 −176 nT，4 日另有 −146 nT。
- 模型和数据须分别遵守[使用条件](RELEASE_RIGHTS.md)。按[原版内核复核](RELEASE_RIGHTS.md#2026-12-14-官方内核复核)检查摘要。pymsis 0.13.0 Automatic 使用本地 CelesTrak SW-All 原档，81 日均值涉及 8 月 30 日一条 INT，默认质量策略拒绝，本次研究进程明确允许源方插值。JB2008 由应用 Automatic 读取 SET 8_1_0 与 DTCFILE，保留 1B11 来源码。项目 OMNI 在线同步超时，改用 NASA SPDF CDF 原档，经项目规范化及归档入隔离库。OMNI2 逐日验证 24 小时一致后派生日值，共 86 日。TMD 在 7,201 个分钟标签中有 285 个需当前值线性补缺，最长 19 分钟，历史窗口均有有效样本。
- 采用 [Mehta 等的 Nn](https://doi.org/10.1002/2016SW001562) 与 [GFZ RSO L06_G v01](https://doi.org/10.5880/GFZ_ORBIT/RSO/L06_G_v01)。时间标签与 UTC 差 13 秒，按位置匹配确认。NRLMSIS 2.1、JB2008、TMD 的 43,200 点同点密度 MAPE 分别为 15.29%、24.54%、4.62%。固定同一轨迹和掩码，换用[旧研究](ORBIT_VALIDATION.md#champ-与-grace-a-沿轨密度和传播回算)的本机分钟文本复得 TMD 3.98%。与训练集可能重合。五个种子的分钟抽样 MAPE 为 4.56% 至 4.66%，未做多种子轨道收敛验收。
- 5.1.0 OrbitService 使用同一 GFZ 初始状态，J2、共转阻力、520 kg、0.87 m²、Cd 2.2，DOP853 最大步长 60 秒。TMD 固定 30 成员、种子 0，分段首个试步取段长与最大步长的小值，保留自适应拒步。平静对照只改日 Ap 和六项历史量为 4。四次传播均至 10 月 5 日 00:00:17 UTC。逐分钟验证 ITRS 与 GCRS 间距，按各自路径重算三模型密度并与输出核对。三种历史方案相对 GFZ 的末端三维距离分别为 75.979、58.036、79.216 km。简化力模型下的位置差不单独衡量密度精度。
- 复录查询、两张全球网格、轨道操作及比较。沿用[前版音源和许可记录](#2026-12-15-磁暴地磁对照审片)，用相同 Qwen3-TTS 声线补录并重新混音。两版均解码 5,310 帧与 177 秒立体声，192 帧拖动跟踪通过，22 段旁白、25 条字幕，片尾十秒无旁白。报告十页按页检查渲染和文本，核对经度链 64,169 点和定点 721 个时刻。
- 从交付压缩包的 CSV 重新计算同点误差、定点极差与三组间距，和报告及成片数据一致。`python scripts/quality/check_project.py --fast` 的 3 项检查通过。`pytest -q -m "not native_model" tests/unit/test_document_links.py tests/unit/test_orbit_validation_ids.py tests/unit/test_service_sql.py` 共 10 项通过。复核[未决问题](OPEN_ISSUES.md)，保留分钟资料修订、训练重合及力模型适用范围风险。

## 2026-12-15 磁暴地磁对照审片

在 `docs/promo-density-control` 分支基于 `e94a5b6` 完成[地磁对照版](PROMO_STORM.md#地磁对照版)。五天对照运行、实录、音视频与数值留在本机科研目录。仅提交文档，未更改应用代码和用户设置，未发布。

- 使用 5.1.0 开发版轨道服务及[已核对的原版科研内核](RELEASE_RIGHTS.md#2026-12-14-官方内核复核)，核对接口和参数摘要。沿用 CHAMP 初值、卫星参数、力模型、历史太阳驱动与地球定向参数。在隔离目录分别设置平静地磁假设和历史输入，完成五天传播，再把最大步长减半复算。四次均到达目标时刻。按 7,201 个共同 UTC 对照 ITRS 与 GCRS 间距、阻力半长轴贡献、旧版历史轨道及软件显示。数值一致性与实际轨道精度分开解释。
- 新录两条轨道的选择、定位和三维放大操作。模型间比较与 GFZ 定轨评估沿用[前版实录](#2026-12-15-磁暴全流程实录审片)。两版新片均为 177 秒，逐版解码 5,310 帧及双声道音频，抽查 12 个时间点和片尾播放。旁白版滑块与位置点核对 192 帧，0 项失败。22 段中文旁白、25 条字幕，最后十秒无旁白。
- 2026-12-15 查阅 [Qwen3-TTS CustomVoice](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) 和 [MLX 4 位版本](https://huggingface.co/mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-4bit) 模型卡，标示 Apache-2.0。隔离环境使用内置男声合成。原创配乐采用 [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) 的 CC0-1.0 乐器采样，核对文件摘要。未使用参考片音轨。原有[验证与发布限制](OPEN_ISSUES.md#发布与交付)不变。
- `python scripts/quality/check_project.py --fast` 的 3 项检查通过。`pytest -q -m "not native_model" tests/unit/test_document_links.py tests/unit/test_orbit_validation_ids.py tests/unit/test_service_sql.py` 共 10 项通过、0 项失败。未运行全量测试。

## 2026-12-15 磁暴全流程实录审片

在 `docs/promo-storm-feature` 分支基于 `66c8ec1` 完成[完整实录审片](PROMO_STORM.md#完整实录审片)。录制 5.1.0 开发版 Chrome 控制台并复用 C 版连续操作原始帧。普通话合成旁白和纯配乐两版均为 175 秒。媒体、读数和审片记录仅存本机，未对外发布。只提交文档，未改变产品配置、源码或用户档案。

- 在独立数据副本上通过软件查询五天 OMNI 分钟记录。用本机科研配置实际计算两张 TMD 全球格网及一条 90 分钟轨道。沿用[历史回算](#2026-12-15-低轨卫星五天历史回算)的驱动映射，在隔离进程中使用逐日核验过的 OMNI 逐时 F10.7 派生日值。片中说明线性补缺。复查两份格网的形状、网格均值与色标，短轨 181 个位置与 5.0.1 归档相同。
- 核对两段五天归档、输入摘要和运行清单，分别在 ITRS 与 GCRS 重算同一 UTC 的位置间距。对照 GFZ CHAMP RSO v01 及软件参考轨道评估的 7,201 个共同分钟样本。保留模型各自驱动与案例边界，未调用当前版本的 NRLMSIS 或 JB2008 内核。原有[许可与验证问题](OPEN_ISSUES.md#发布与交付)不变。
- 两版均为 1920 × 1080、30 fps、H.264 和双声道 AAC。逐版解码检查 5,250 帧时间戳、175 秒声音和 12 个抽查时间点，在 Chrome 验证片尾播放。旁白版另核对连续拖动的 192 帧，卫星点与滑块位置检查全部通过。外置字幕 32 条。
- `python scripts/quality/check_project.py --fast` 的 3 项检查通过。`pytest -q -m "not native_model" tests/unit/test_document_links.py tests/unit/test_orbit_validation_ids.py tests/unit/test_service_sql.py` 共 10 项通过、0 项失败。未运行全量测试。

## 2026-12-15 跟随操作实录

在 `docs/promo-follow-camera` 分支基于 `b85eecb` 重新录制[45 秒操作样片](PROMO_STORM.md#45-秒跟随操作样片)。用 5.1.0 开发版和隔离工作区录制完整窗口、操作特写与回到全景的过程。保留 A、B 两版。C 版只存本机，含配乐与片尾许可说明，未配旁白或对外发布。

- 对照[历史回算](#2026-12-15-低轨卫星五天历史回算)目录与清单核对三份 5.0.1 科研归档的哈希、初值及卫星参数。TMD 短时段演示滑块联动，保留历史驱动补缺说明。两条五天轨道按全部共同 UTC 重新核对 GCRS 间距，峰值时刻和读数与软件相符。未重跑模型或更改用户数据。[许可和验证未决项](OPEN_ISSUES.md#发布与交付)不变。
- 连续拖动的 43 个不同 UTC 均与原始样本一致，反向拖回同一时刻时核对屏幕位置。成片 1920 × 1080、30 fps、H.264 和双声道 AAC。解码核对 1350 帧的时间戳，在拖动的 192 帧内逐帧核对预期位置上的卫星点和滑块，全部通过。Chrome 抽查 12 个时间点及片尾播放。
- `python scripts/quality/check_project.py --fast` 的 3 项检查通过。`pytest -q -m "not native_model" tests/unit/test_document_links.py tests/unit/test_orbit_validation_ids.py tests/unit/test_service_sql.py` 共 10 项通过、0 项失败。仅改文档，未运行全量测试。

## 2026-12-15 轨道回放操作实录

在 `docs/promo-studio-capture` 分支从 `8879e4b` 录制[操作样片](PROMO_STORM.md#40-秒操作样片)。用隔离工作区和 5.1.0 开发版的本机控制台，在 Chrome 中实际选择模型、输入参数、打开记录、拖动游标、旋转缩放和比较轨迹。未修改应用代码、用户配置或历史记录，未下载数据或重新运行模型。

- 复核[五天历史回算](#2026-12-15-低轨卫星五天历史回算)中两份 5.0.1 科研运行的清单、文件哈希和控制条件。以全部共同 UTC 的 GCRS 位置复算三维间距，峰值时刻和读数与界面一致。核对回放采集的 70 个不同 UTC 与存档采样时刻。模型间距不能直接用作实测定位误差或磁暴的净影响。
- 分段采集 300 帧软件界面，按动作节奏剪辑。配乐、指针提示和镜头推拉在后期加入。两个版本各 40 秒，H.264 1920 × 1080、30 fps、AAC 双声道。各解码 1200 帧并核对时间戳，Chrome 各抽查 12 个时刻及片尾播放。仅在本机保留样片，未配旁白或公开发布。[第三方使用范围](RELEASE_RIGHTS.md#权利与分发要求)和[发布未决项](OPEN_ISSUES.md#发布与交付)维持原状。
- `python scripts/quality/check_project.py --fast` 的 3 项检查通过。`pytest -q -m "not native_model" tests/unit/test_document_links.py tests/unit/test_orbit_validation_ids.py tests/unit/test_service_sql.py` 共 10 项通过、0 项失败。仅改动文档，未运行全量测试。

## 2026-12-15 《磁暴过后，它在哪里？》动效导演稿

在 `docs/promo-storm-motion` 分支从 `77ecfe6` 修订[分镜和配乐方案](PROMO_STORM.md)。将五天历史回算、模型间距与定轨参考对照作为主线。上一稿保留在原处，新版不使用合成结果。复核[既有研究来源](#2026-12-15-低轨卫星五天历史回算)、[模型使用范围](RELEASE_RIGHTS.md#权利与分发要求)与[轨道验证未决项](OPEN_ISSUES.md#轨道验证)。不修改应用或发布状态。

- 只读核对两段 CHAMP 历史科研存档。六份主运行均核对 manifest、制品哈希、控制条件、初末时间和每分钟共同样本。在 ITRS 和 GCRS 分别计算模型间距，按各日末端核对相对 GFZ 参考的距离。未调用原生内核或更新数据源。
- 带读数的台本、160 秒配乐、动态分镜与 40 秒剪辑仅在本机 `audit/promo-storm-v2/` 保存，未录旁白或对外发布。动效为已有输出的重新绘制。Chrome 核对 12 段跳转、三种模型配对、拖动与缩放、逐点播放、100 秒揭晓和 6 种视窗宽度。H.264 样片 1600 × 900、24 fps、960 帧、一条音轨，检查 12 个解码时刻和片尾播放。
- `pytest -q -m "not native_model" tests/unit/test_document_links.py tests/unit/test_orbit_validation_ids.py tests/unit/test_service_sql.py` 共 10 项通过、0 项失败。`python scripts/quality/check_project.py --fast` 的 3 项检查通过。文档变动未执行合并全套测试。

## 2026-12-15 《95 分钟后》宣传片讨论稿

基于 5.1.0 开发基线 `ff5adac`，在 `docs/promo-storyboard` 整理[分镜、中文旁白与配乐脚本](PROMO_STORYBOARD.md)及四格预览。复核[模型接入契约](ARCHITECTURE.md#统一模型接口与注册表)、[轨道比较](USER_GUIDE.md#轨道演化比较)、[许可](RELEASE_RIGHTS.md#权利与分发要求)与[未决问题](OPEN_ISSUES.md)。本次未改变任何模型、数据或发布状态。

- 在临时数据根使用离线合成适配器，实拍模型管理、环境预览、密度双球面及轨道比较。合成 A 和无阻力轨道有 571 个共同 UTC 样本，末点三维间距与两条 ITRS 位置之差的模一致。数值只用于分镜，未运行原生密度模型、读取用户工作区或同步实时源。
- 本机 `audit/promo-510-discussion/` 留存 150 秒原创配乐与带时间轴的 12 幅静帧讨论稿，不随仓库提交。Chrome 离线核对 12 段跳转、6 种视窗宽度和 110 秒处音画切换。未录制旁白，未对外发布。
- `pytest -q -m "not native_model" tests/unit/test_document_links.py tests/unit/test_orbit_validation_ids.py tests/unit/test_service_sql.py` 通过 10 项，失败 0 项。`python scripts/quality/check_project.py --fast` 通过锁文件、提交钩子及差异格式 3 项检查。仅文档与示意图变动，未执行合并全套测试。

## 2026-12-15 固定 5.1.0 开发基线

在 `fix/orbit-validation-510` 的 `b625680` 上将项目版本和锁文件中的本包版本同步至 5.1.0，归档[更新日志](../CHANGELOG.md#510--2026-12-15--开发基线)。未调整第三方依赖、数据库结构、模型可用等级或[正式发布门槛](ACCEPTANCE.md#正式发布门槛)。

- macOS arm64、Python 3.11.18，`uv lock --check --offline`、`uv sync --locked --offline --inexact`、`uv pip check` 通过。只更新本包，保留已安装的可选后端。项目元数据、锁文件、已安装包、运行时版本与三个 CLI 的 `--version` 均为 5.1.0。
- [合并检查](ACCEPTANCE.md#离线提交与合并检查)使用干净提交，证据按版本和提交哈希保存在本机 `audit/`。仅同步仓库变更，不随版本提交本地输入、权重、备份或构建包。

## 2026-12-15 轨道输入、同轨比较与备份核查

从 `feat/orbit-gravity-calibration-validation`（`472c663`）建立 `fix/orbit-validation-510`。审查自 `main`（`0758001`）以来的变动，重点核对轨道输入、估计与检验分界、取样路径、表单及恢复。复核[轨道验证未决项](OPEN_ISSUES.md#轨道验证)和[资料使用范围](RELEASE_RIGHTS.md#轨道验证资料)。本次未改原生模型、数据根或用户归档。

- 新增断言先复现 8 项 Python 失败和 Node 空值提交失败。按 SP3-d 固定列解析地固系，拒绝错位拼接和非法秒字段。把独立检验的卫星与时间检查放入预检，预检和运行共用评估配置。明确区分按 B 的位置重新求值与原路径回放，简化密度来源名称的选择逻辑。
- 备份收录 `orbit_inputs/`，核对内容摘要并排除分块上传和临时文件。用隔离数据根验证恢复后输入、标定内容和选择器摘要一致，损坏输入不能生成新备份。表单分别校验轨道三分量、卫星参数、恒密度和数值积分输入，允许显式零值。
- macOS arm64、Python 3.11.18 下运行 `pytest -q -m "not native_model" tests/integration/test_backup.py tests/orbit/test_replay.py tests/orbit/test_environment_drivers.py tests/web/test_orbit.py`，84 通过、0 失败，1 项原生测试未选。`node tests/js/orbit-ui.cjs` 和 `node tests/js/studio-interface.cjs`（Chrome 159）通过，验证无效分量未发出请求及合成标定流程。

## 2026-12-15 轨道可选重力场、密度回放与标定

- 由两星研究基线增量实现[科学验证](USER_GUIDE.md#重力场实测密度和弹道系数标定)。保留 J2、中心引力、原始卫星参数和既有比较。新增本地 EGM96、IERS、SP3 及状态和密度 CSV，首段估计 K 倍率，独立检验、逐日重置、原参数对照和模型对照。标定与输入只存工作区，版本号不变。
- 先做球谐交叉检查，再以隔离工作区复用两星本地资料。发现 SP3 原生节点与标定分界错位，改为插值前裁去后续定轨点。按新规则重算两星，记录[检验段结果](ORBIT_VALIDATION.md#2026-12-15-产品内独立检验)。未改原始资料、历史库或分发包。
- 自动化仅用离线输入。新增矩阵条件、标定独立性、归档与复用、分块导入、日重置、密度原生节点、极点、时间和单位校验，以及浏览器操作检查。首轮综合覆盖率 96.37%，补足边界用例，沿用原验收门槛。风险见[轨道验证](OPEN_ISSUES.md#轨道验证)。
- 在干净提交 `10df8fc` 运行 `python scripts/quality/check_project.py --json <报告路径>`，报告为 passed，15 项检查全部返回 0。Python 离线 1077 通过、0 失败、28 项原生模型测试按现有范围未选。语句 98.46%、分支 94.63%、综合 97.57%，轨道语句 99.03%、分支 96.32%。10 组 Node 测试、Chrome 159 浏览器及控制台检查通过。另在隔离环境手工验证两星文件导入和 90 分钟对照。未运行原生模型、实时源或 Windows 验收。

## 2026-12-15 两星沿轨密度和实测驱动传播

从 `fcd3b64` 建立 `research/champ-grace-density-propagation`，工作区起始干净。
按先筛选强磁暴、再核对两星时间和原高度、比较三模型、验证实测密度传播及留出时段的顺序执行。
[回算证据](ORBIT_VALIDATION.md#champ-与-grace-a-沿轨密度和传播回算)记录了驱动缺口、
训练重叠、重力场和等效阻力假设。更新[未决事项](OPEN_ISSUES.md#轨道验证)。
本机隔离目录 `audit/champ-grace-replay/` 保留脚本、来源指纹、逐点结果及交互报告。
按[使用范围](RELEASE_RIGHTS.md)仅提交验证文档，没有改动生产代码或用户数据库。

- macOS arm64、Python 3.11.18。`pytest -q -m "not native_model" tests/unit/test_tmd*.py tests/integration/test_tmd*.py tests/orbit tests/web/test_orbit.py tests/web/test_orbit_names_and_purge.py` 共 408 通过，0 失败。
- 另行使用实际模型和观测进行本地科研回算。核对 SP3 GPS 时标、位置与速度、直接积分、
  60 / 90 阶重力加速度和步长收敛。Chrome 1200 和 390 像素宽度检查报告图像、
  22 个本地文件链接、时间窗、峰值和键盘读数。未扩展产品导入或传播功能。

## 2026-12-15 CHAMP 沿轨密度复核

从 `42c09e2` 的五天研究记录出发，按作者提供的 2023、2024 年两篇论文和 API v3 沿轨 Notebook 核查。
使用本地真实权重、Mehta 密度、建模矩阵和索引、作者旧输出及原研究的冻结环境，对照[同点密度与传播输出](ACCEPTANCE.md#champ-同点密度复核)。
保留原 Sutton 对照及传播结果。只更新验证记录和未决事项，未改变运行代码、数据或模型状态。

- macOS arm64、Python 3.11.18、TensorFlow 2.18.1、tf-keras 2.18.0、GPU:0。在隔离根离线回放。
  2026-12-15 查阅 [NASA SPDF 高分辨率 OMNI 说明](https://omniweb.gsfc.nasa.gov/html/HROdocum.html)，按分钟起点核对
  `OMNI_HRO_1MIN` 的 v01 CDF 标签。遵循[本地科研使用与分发范围](RELEASE_RIGHTS.md#权利与分发要求)。
  本机 `audit/champ-resnet-check/` 保留报告、指纹、脚本和统计，未提交观测、模型制品或个人路径。
- `pytest -q -m "not native_model" tests/unit/test_tmd*.py tests/integration/test_tmd*.py tests/orbit tests/web/test_orbit.py tests/web/test_orbit_names_and_purge.py` 共 408 通过，0 失败。
  真实权重对照单独执行。复核[模型与数据未决项](OPEN_ISSUES.md#模型与数据)，保留训练期重叠和历史驱动版本限制。

## 2026-12-15 低轨卫星五天历史回算

基于 `e4b92fa` 在隔离目录通过项目的轨道服务和比较函数进行本机科研试验。以定轨产品的首个共同历元位置和速度初始化，使用 IERS B 地球定向参数，连续传播五天。固定各段气动参数，采用相同的中心引力、J2 和共转大气假设。按共同 UTC 比较三维位置和参考轨道 RTN 分量，另核对分圈衰减、关闭阻力的对照及反演密度。未调整应用代码、数据库结构或模型注册状态。

- 2026-12-15 查阅 [GFZ CHAMP RSO v01](https://doi.org/10.5880/GFZ_ORBIT/RSO/L06_G_v01)、[Sutton v2.3](https://doi.org/10.5281/zenodo.13287614)、[ESA Swarm 定轨](https://swarm-disc.github.io/product-catalogue-tools/SW_SP3xCOM_2_.html)和[密度](https://swarm-disc.github.io/product-catalogue-tools/SW_DNSxACC_2_.html)。Data provided by the European Space Agency (ESA). 原始数据、内部报告、统计和模型结果仅保留在本机，适用[既有研究与分发限制](RELEASE_RIGHTS.md)。
- 研究脚本通过独立接口调用 NRLMSIS 2.1 和 JB2008 官方原版内核。NRLMSIS 有一段因居中窗口内的极端通量触发 GFZ 检查，整段改用冻结的 CelesTrak 历史驱动并交叉核对。TMD 使用本地权重和 OMNI 分钟数据，逐日核对小时档中 24 条相同的 F10.7 后标记为派生日值，显式记录线性补缺及其覆盖范围。
- macOS arm64、Python 3.11.18 运行 `pytest -q -m "not native_model" tests/orbit tests/web/test_orbit.py tests/web/test_orbit_names_and_purge.py`，287 通过，0 失败。核对 SP3 的 GPS 时标、位置与速度单位、参考历元、地固与惯性系位置差范数、积分步长及输出指纹。复核[未决问题](OPEN_ISSUES.md#轨道验证)。本次本机研究没有扩展界面导入能力，原生沿轨验收、预报可得性和独立精度评估仍待完成。

## 2026-12-15 轨道比较播放和卫星标记

从 `7302c67` 建立 `feat/ui-orbit-comparison-playback`。修改 [比较视图](../src/thermodensity/web/static/orbit-comparison.js)、[三维标记](../src/thermodensity/web/static/orbit-comparison-3d.js)和[共用播放逻辑](../src/thermodensity/web/static/orbit-plots.js)。单轨与比较分别计时。两图保留真实位置和原始点窗口，放大实心点、补齐白边并将外环线宽减半。传播、统计和导出未改动。

- macOS arm64、Python 3.11.18 运行 `pytest -q -m "not native_model" tests/web/test_orbit.py tests/web/test_orbit_names_and_purge.py tests/orbit`，287 通过、0 失败。5 个轨道 Node 入口、手势回归和 `node tests/js/studio-interface.cjs` 通过。按显示 UTC 核对原始位置，在 390 像素宽的 Chrome 159 中检查两点和白边的屏幕尺寸。
- 用隔离工作区的合成恒密度轨道测试 5 小时、5 秒采样的 3601 个点。模拟间比较保留 286 个显示点。给窗口请求增加 320 毫秒延迟，播放到第 104 个显示点时，两图均显示 02:00 UTC 对应的原始第 1342–1441 点，检查期间没有空白或错位窗口。核对放大至 8 倍和 64 倍时的标记、单条及两条模拟与合成参考的播放、仅高度变化时地面点重合。
- 复核[未决问题](OPEN_ISSUES.md)。本次为离线界面验证，真实轨道、原生模型和跨平台验证范围未变。完整离线检查按[验收流程](ACCEPTANCE.md#离线提交与合并检查)在交付提交上另存本机证据。

## 2026-12-15 轨道播放与审计文件归档

从 `4c9cb78` 建立 `fix/orbit-playback-and-audit-archive`。用 3 小时、60 秒输出的合成恒密度轨道在 Chrome 159 复现。原默认 10× 下，点击后 1.2 秒仍在起点，6.2 秒时仅前进一个样本。播放中拖至索引 120 后跳回索引 1，停在末点再点播放仍停在末点。

- [播放器](USER_GUIDE.md#轨迹和分析)默认每秒推进 5 个显示点，时间倍速按实际模拟秒数推进。三维和地面图共用原始样本标出最近经过的轨迹，沿用原有断线规则。未修改传播、模型、结果文件或导出数据。
- macOS arm64、Python 3.11.18 上运行 `pytest -q -m "not native_model" tests/web/test_orbit.py tests/web/test_orbit_names_and_purge.py tests/orbit`，287 通过、0 失败。5 个轨道 Node 入口、手势回归和 `node tests/js/studio-interface.cjs` 通过。检查 WebGL 中卫星的实际位移、地面轨迹和 100 点窗口、UTC、暂停、跳转、倍速和重播。
- 在隔离浏览器中将 181 个合成样本的显示游标抽稀为 19 点，原始窗口请求额外延迟 340 毫秒。播放期间窗口从第 2–101 点推进至第 32–131 点，未观察到空白帧，暂停后迟到的响应未移动游标。
- 核对 Git 跟踪、代码引用、链接及文件占用后，将 `audit/` 已有的 403 个本地文件（52,643,663 字节）移到仓库同级的 `appArchivedFile/audit/`，相对路径和逐文件 SHA-256 均一致。保留空的默认检查目录，本次检查用 `--json` 单独留档。
- 复核[未决问题](OPEN_ISSUES.md)，原生模型、真实轨道和跨平台验证的范围未变。完整离线检查按[验收流程](ACCEPTANCE.md#离线提交与合并检查)在交付提交上另存本机证据。

## 2026-12-15 文档逐项核对与整合

以 `7e405c7` 为基线，按[文档入口](../README.md#文档)核对原有 27 个受跟踪文件。16 份 Markdown 中，MSIS 沿轨专项说明的诊断、策略和测试范围分别并入[工程决策](DECISIONS.md#2026-12-08--msis-沿轨使用当前整秒模型时间)、[模型时间](MODEL_VALIDATION.md#nrlmsis-模型时间)和[轨道验证](ORBIT_VALIDATION.md#msis-沿轨时间验证)。V3–V5 保留原计划，现行验收与历史实测分区查阅。

- 按适配器、服务和页面核对模型模式、TMD 补缺和缓存、轨道快照、重跑与结果管理。区分环境对照曲线与实际驱动，保留科学验证和发布限制。未改动模型、服务、数据库、构建配置或测试。
- 9 份 JSON 证据和 2 份合成示例保留原路径与字节。核对 Orekit 参考指纹、TMD 权重标识和示例结构。历史 CPU 与 GPU 结果按各自后端和采样条件解读。
- 在隔离数据根运行 `uv run --locked --offline --no-sync python -B -m pytest -q -p no:cacheprovider -m "not native_model"`，选择文档链接、轨道验收编号、TMD 单元及集成、MSIS 时间取样和数据库迁移，106 项通过，0 失败。统一检查的 `--fast` 模式通过锁文件校验、全部本地钩子及 Git 差异检查。未访问实时数据源或执行原生模型。提交后的完整离线检查按[验收流程](ACCEPTANCE.md#离线提交与合并检查)另存本机证据。

## 2026-12-15 轨道比较遮挡与原始点窗口

从干净的 `feat/ui-simulation-result-management`（`10216e1`）建立 `fix/ui-orbit-comparison-windows`。按[轨道展示要求](REQUIREMENTS.md#轨道模拟)将二体预览、单轨、模拟间比较和参考评估的三维图与地面图默认设为「最近 100 点」。[全部点](ORBIT_DYNAMICS.md#地面轨迹的投影路径)按需读取原始坐标，避开标量抽稀和概览路径简化。沿用原有 UTC、传播、统计与导出口径。

- 修复后画轨道的白色描边、密集点和三维深度写入遮挡其他轨道的问题。比较图分层绘制线型和同 UTC 的实心点、圆环，保留真实坐标。支持[定位最大分离与放大到当前点](USER_GUIDE.md#如何看轨道分离)。
- 运行 `python -m pytest -q -m "not native_model" tests/orbit tests/web/test_orbit.py tests/web/test_orbit_names_and_purge.py`，287 通过，0 失败。20,003 个合成保存点跨三页逐点核对，验证原始索引、缺口、超界、比较缓存失效与错误处理。六个轨道及手势 Node 入口和快速质量检查通过。
- Chrome 159 在隔离数据根通过 `node tests/js/studio-interface.cjs`，核对预览、121 点模拟比较、两种窗口、缩放及重新比较。另以 5 小时、5 秒输出、恒密度 4×10⁻¹² 和 8×10⁻¹¹ kg/m³ 的两条合成轨道检查桌面与 390 px 视图。3,601 个共同点对应 286 个分析游标，最大三维距离约 42,572 m 时两图显示第 3,502 至 3,601 点，放大可分辨两个位置，切换全部点后计数均为 3,601。
- 未使用真实观测、原生模型或用户工作区数据。复核[未决问题](OPEN_ISSUES.md)，无新的科学验证或许可结论。完整离线检查按[验收流程](ACCEPTANCE.md#离线提交与合并检查)另存本机证据。

## 2026-12-15 模拟结果分列和回收站全选

从干净的 `feat/ui-comparison-model-labels`（`ce6c7a3`）建立 `feat/ui-simulation-result-management`。按[模拟结果管理需求](REQUIREMENTS.md#模拟结果管理)移除比较与轨道数据页重复的批量删除面板，保留比较选组、轨道历史选择和单条操作。管理页读取一次完整的分页历史，按输出及剖面方向分别计数、选择和删除，未分类记录另列。

- 按[结果管理契约](ARCHITECTURE.md#结果下载与可恢复删除)扩展彻底删除请求。一次确认只提交勾选的运行 ID，密度与轨道共用一个后台任务和事务，保留原有恢复清单格式、共享文件保护和旧请求兼容性。未修改数据库结构、模型计算或驱动。
- 离线专项 `pytest -q -m "not native_model"` 覆盖 `test_orbit_names_and_purge`、`test_result_recovery`、`test_console_boundaries` 和 `test_backup`，59 通过，0 失败，1 项原生测试未选。合成的 101 条密度和 1 条轨道记录验证跨类别删除、失效回滚及未勾选记录保护。
- Node 的 `result-selection`、`density-results` 和 `orbit-ui` 通过，含一次提交 202 条记录和按类型刷新。Chrome 159 的 `studio-interface` 在临时工作区验证四类密度记录、勾选隔离、取消与确认、跨类别清空和窄屏排版。另用合成历史查看了未分类列表。快速检查通过。交付提交的完整离线检查按[验收流程](ACCEPTANCE.md#离线提交与合并检查)另存本机证据。
- 复核[未决问题](OPEN_ISSUES.md)，已有归档、许可及科学验证事项无变化。所有删除实验仅针对合成记录，未使用实际工作区数据。

## 2026-12-15 比较图例和参照模型

从干净的 `test/coverage-501`（`d068720`）建立 `feat/ui-comparison-model-labels`。按[比较显示规则](REQUIREMENTS.md#多模型比较)统一轨道演化、全球网格与球面、时序、剖面和扰动值的名称。保留选择与交换控件的 A/B、模型和运行 ID、计算公式及单位。比较结果携带轨道记录保存的模型名。旧结果保留原标签，原有控制条件、参考来源和未计算密度的说明继续可见。

- 修正时序和剖面比值沿用减号的问题。跨组剖面各选一个模型时按比较顺序使用实际字段。时间序列仍展示全部所选组，交换时同模型的后缀跟随选定记录。合成剖面验证长公式在 110 dpi 图面内完整显示。
- 离线专项 `python -m pytest -q -m "not native_model"` 覆盖轨道演化、轨道审计、控制台、结果库、时序、剖面和网格比较，195 通过，0 失败。Node 的 `chart-views`、`orbit-comparison`、`orbit-comparison-3d` 和 `orbit-ui` 均通过。`node tests/js/studio-interface.cjs` 在 Chrome 159 验证地图、球面、参照行、同模型长模拟名、改选后保留旧图、重新比较和 390 / 1440 px 布局。`verify_web_console.py --clean` 12 项通过，0 失败。Ruff、格式、mypy 与差异检查通过。
- 浏览器和 HTTP 验收只使用临时数据根、合成轨道与替代模型。未接入真实源或运行原生模型。复核[未决问题](OPEN_ISSUES.md)，现有科学与许可事项无变化。完整离线检查按[验收流程](ACCEPTANCE.md#离线提交与合并检查)在交付提交上另存本机证据。

## 2026-12-15 基于 5.0.1 的覆盖率补强

从干净的 `main`（`0758001`）建立 `test/coverage-501`。保留 5.0.1 版本号、科学算法、数据库结构和现有 28 项原生测试的选择范围。未调整数值容差或新增覆盖率豁免。完整检查按[覆盖率门槛](ACCEPTANCE.md#覆盖率门槛)判定语句、分支及合并覆盖率，未启用 CI。

使用 `python -m pytest -q -m "not native_model" --cov=thermodensity --cov-branch` 对照。基线 783 通过，补强后首轮 1,037 通过，均为 0 失败、28 项原生测试未选。两次均统计 146 个源文件，coverage.py 报告的排除行数均为 65。此前显示的 91% 是基线语句覆盖率取整值。下表为首轮实测，不合并分组测试计数。

| 范围 | 基线语句 | 补强后语句 | 基线分支 | 补强后分支 |
| --- | ---: | ---: | ---: | ---: |
| 整体 | 90.97% | 98.49% | 79.80% | 94.77% |
| 科学计算 | 96.68% | 100.00% | 84.85% | 98.48% |
| 核心数据结构 | 96.36% | 100.00% | 87.34% | 99.37% |
| 轨道动力学 | 93.26% | 99.24% | 79.46% | 97.29% |
| 大气模型与驱动 | 86.55% | 98.99% | 76.21% | 96.77% |
| 数据下载与数据库 | 93.64% | 99.06% | 83.24% | 96.09% |

整体合并覆盖率由 14,600/16,513（88.42%）升至 16,137/16,528（97.63%）。复核时追加 OMNI 日界与字段顺序、驱动单位、轨道中途取消、TMD 缺测和已清理记录的回归，相关定向测试 159 通过。门槛脚本 21 项通过，覆盖临界值取整、分支缺失、错误计数、源码缺失、报告损坏和重点目录单独退化。交付提交的完整结果以干净工作区运行 `scripts/quality/check_project.py` 生成的本机证据为准。

- 计算与轨道使用合成 SI 输入，检查经纬网格、单位、驱动来源、闰秒、地球定向参数边界、阻力等价性、数值积分失败和部分结果恢复。模型适配器使用替代内核。网络响应由本地 fixture 或 MockTransport 提供，数据库、备份和导出均在临时数据根验证。
- 空间不足通过模拟剩余空间为零或直接抛出 I/O 异常验证，未填充磁盘。备份和恢复在复制前中止，索引失败恢复文件，取消导出不留下半成品。控制台测试将请求上限临时设为 4 字节，复现拒绝 5 字节请求后下一次请求误报 501 的问题。拒收时关闭连接后，同一客户端可正常重试。
- 官方程序仅独立运行一轮。沿用[已核查的原版材料](RELEASE_RIGHTS.md)，NRLMSIS 2.1 本机 Fortran 构建通过 4 个 NRL 参考点，JB2008 原版 Fortran 通过 3 个 Orekit 参考点，后者最大相对误差约 `6.87e-7`。本轮未将原版验证等同于默认 Python 包的身份与发布核查，既有 3 项包身份断言问题见[未决问题](OPEN_ISSUES.md)。
- 按[作者授权](RELEASE_RIGHTS.md#tmd_resnetmodel-本地接入授权)，以真实权重运行[单次密度评测](../scripts/acceptance/benchmark_tmd_resnet.py)。GPU、TensorFlow 2.18.1、tf-keras 2.18.0 下，作者特征、均值与标准差、种子重放、分块、固定掩码及分布对照全部通过。10、30、60 成员各重复 12 次。作者合成常量场景在 400 km、30 成员、种子 0 时密度均值为 `2.33092343e-12 kg/m³`，标准差为 `1.10509447e-13 kg/m³`。该对照未验证真实大气预报精度，未提交权重、训练数据或上游构建产物。

## 2026-12-15 将 5.0.1 主分支作为后续开发基线

以 `main`（`d4d9b6d`）为起点，仅补充版本归档与开发入口说明。项目元数据、锁文件和安装版本均为 5.0.1。后续从同步后的 `main` 新建任务分支。[版本备份](../README.md#数据目录与备份)按 `HEAD.txt` 定位本次提交，Git bundle 保存清理前的分支和标签，源码及构建包只在本机留档。

同步前确认本地另外 51 个分支和 GitHub 两个非默认分支均已合入，未发现开放的 PR。Git 对象检查、差异检查及原子推送预检通过。与 GitHub 快照 `d082f10` 相比仅有文档变化，三份 TMD 参考文件与远端已有的 `4.0` 对象一致。未加入模型权重、用户数据或环境，也不改变[发布条件](ACCEPTANCE.md#正式发布门槛)。

本次离线验证覆盖 CLI、启动器版本、文档、轨道验收编号、服务层 SQL 和检查脚本，23 项通过、0 失败。合并前的完整检查见[上次合并记录](#2026-12-15-本地提交钩子与主分支合并)。

## 2026-12-15 本地提交钩子与主分支合并

本工作区已安装 pre-commit 4.7.0。默认命令路径中缺少 uv，钩子使用仓库本地的 `.git/tds-tools/uv` 0.13.14（已核对签名和包内哈希）。未改全局环境。使用最小系统路径运行 `git hook run pre-commit`，4 组检查通过。另在无远端的临时副本中调用同一钩子，失效的 README 标题链接使提交退出 1，HEAD 未变。改为有效链接后提交成功。

在干净的 `snapshot/5.0.1`（`d082f10`）上运行[完整离线检查](ACCEPTANCE.md#离线提交与合并检查)，15 步全部通过。非原生 pytest 783 通过、0 失败，28 项原生测试未选，语句覆盖率 91%。9 个 Node 入口、Chrome 合成流程和 12 项隔离控制台检查通过。

本地 `main` 从 `c62d6ee` 快进至 `d082f10`，合入 26 个提交，覆盖此前尚未合入的 11 个分支。核对全部 52 个本地分支与远端 3 个分支的提交，均已包含在主分支历史中。保留原分支与标签，未推送，未更改 CI。原生模型、实时源及正式发布条件未在本次验证范围内。

## 2026-12-15 固定 5.0.1 开发基线

从干净的 `fix/orbit-provenance-and-harness`（`537d1c6`）建立 `snapshot/5.0.1`。将项目元数据和锁文件中的本包版本同步到 5.0.1，归档[本轮更新](../CHANGELOG.md#501--2026-12-15--开发基线)。保留 5.0.0 及此前历史证据，未改运行源码、依赖版本或数据库结构。

旧环境的版本检查返回 5.0.0。离线缓存不足以重新解析全部可选依赖，保留原锁定版本，仅更新本包条目。`uv lock --check --offline`、`uv sync --locked --offline` 和 `uv pip check` 均通过。隔离环境中项目和锁文件、安装元数据、运行时及三个 CLI 入口均为 5.0.1。

`pytest -q -m "not native_model" tests/integration/test_cli.py tests/web/test_launcher.py::test_version_command_prints_without_touching_storage tests/unit/test_document_links.py` 8 项通过。[快速检查](ACCEPTANCE.md#离线提交与合并检查)与推送预检通过。GitHub 以开发快照分支同步，保留主分支与原有标签。未创建正式标签或 Release。

同步前核对公开远端已有的 `4.0` 标签（`8116ef2`）。其中三份 TMD 参考文件的路径和 Git 对象与本次快照一致。模型权重、Notebook 与本地数据未纳入增量。[权利核查](RELEASE_RIGHTS.md#tmd_resnetmodel-本地接入授权)和独立精度验证仍未完成。

## 2026-12-15 审计整改 F09 离线门禁及跨版本核对

[原治理决策](DECISIONS.md#仓库治理与元数据)保留本地质量门。新增[统一入口](ACCEPTANCE.md#离线提交与合并检查)、提交前契约检查及 PR 证据字段。未改用户 Git 钩子、远程配置或版本，未补写历史审查结论。

1. 使用 `ac31ce9` 的归档在无远端的临时仓库安装 pre-commit 4.7.0。旧配置分别允许失效锚点、重复 V07、服务直接执行 SQL 三次真实提交。换新配置后同三项提交分别退出 1、HEAD 保持不变，有效锚点提交退出 0。独立检查覆盖不存在的程序、非零退出、版本变化和完整入口清单。
2. `pytest -q -m "not native_model" tests/unit/test_{project_gate,document_links,orbit_validation_ids,service_sql}.py` 17 通过。审查补测时，未跟踪脚本同路径改动、外部覆盖率文件和 Python 环境隔离两项先失败，修复后通过。快速入口执行锁文件、4 个本地钩子和差异检查，全部通过。未核验远端审核与分支保护。
3. 在隔离根用 `bdf7d56` 创建 2 组 4 次合成密度运行、2 次合成轨道运行，先移入回收站 3 条。当前代码经三次独立进程重开、恢复和再次回收恢复。8 张表历史字段与数组、历史和可见组均符合预期。4 个 NPZ、2 个 NetCDF、12 个 JSON 的 SHA-256 全部相同。轨道索引清单 JSON 的键顺序会重排，旧版本重开对照同样如此，逻辑值一致。未接触用户实际历史库。

## 2026-12-15 审计整改 F08 轨道验收编号

依据[原矩阵](DEVELOPMENT_PLAN/V3.md#10-验证矩阵与验收证据)更正[证据索引](ORBIT_VALIDATION.md#验收编号与证据索引)，区分 V06 双模型对照、V07 伪第三模型及不可用模型、SRC-01 真实源端到端核验。原计划表与历史日志保留。同步验收及待核查清单，未把合成结果提升为真实源验收。

旧索引及三处引用检查先有 4 项失败、1 项通过。新测试对重复编号和混用措辞做负控。`pytest -q -m "not native_model" tests/unit/test_orbit_validation_ids.py tests/unit/test_document_links.py tests/orbit/test_services.py::test_generic_third_model_24h tests/web/test_orbit.py::test_orbit_http_run_history_compare_and_export` 8 项通过。

## 2026-12-15 审计整改 F07 结果仓储与第三阶段验收

第三阶段已完成 F05 `100c5c5`、F06 `4d98115`、F11 `8b690dc`。[仓储](../src/thermodensity/data/repositories/result_lifecycle.py)收拢回收、恢复、清除和引用查询，服务保留工作区锁、取消、共享文件判断、暂存及失败回滚。原索引和表结构不变。审查另发现过期选择和空恢复清单的边界，均先复现后加保护，空清单不清理暂存。

- `python scripts/quality/check_service_sql.py` 在迁移前定位 17 处越层调用，迁移后通过。测试覆盖别名、动态参数、批处理和备份例外。静态规则不能穷尽反射和运行时分派，仍须审查。
- `pytest -q -m "not native_model" tests/unit/test_service_sql.py tests/web/test_result_controls.py tests/web/test_orbit_names_and_purge.py tests/integration/test_backup.py tests/integration/test_database.py tests/integration/test_workspace_processes.py` 49 通过，1 项原生测试未选。包含事务提交失败、取消、暂存恢复、旧库迁移与备份后恢复。Ruff、mypy、Node 结果选择及差异检查通过。

## 2026-12-15 审计整改 F11 本机启动范围

按[浏览器页面](REQUIREMENTS.md#浏览器页面)明确的地址约束，前后台启动及 HTTP 构造共用 [console_host](../src/thermodensity/web/runtime.py)。保留本地别名，直接使用数字地址。其他输入在启动副作用前拒绝。状态查询与停止操作保持原行为。

使用模拟绑定和实例复用，`tests/web/test_console_binding.py` 在旧代码 14 项失败。修复后 `pytest -q -m "not native_model" tests/web/test_console_binding.py tests/web/test_launcher.py` 29 项通过，包括默认端口冲突与指定端口行为。真实启动测试只使用回环地址和隔离配置。

## 2026-12-15 审计整改 F06 回收站恢复计数

[恢复接口](ARCHITECTURE.md#结果下载与可恢复删除)按事务删除的标记确认恢复，沿用原有批次上限和已彻底删除时的整批拒绝。[控制台](../src/thermodensity/web/static/result-controls.js)按实际变更刷新，显示多批结果和跳过原因。无数据库迁移。

旧版重开后对缺失、已活动、混合、重复的请求均回显输入，Python 专项 6 失败、1 通过，界面在无变化时也报告成功。修复后 `pytest -q -m "not native_model" tests/web/test_result_controls.py tests/web/test_orbit_names_and_purge.py` 27 通过，`result-selection.cjs`、`chart-views.cjs`、`density-results.cjs` 三个 Node 入口通过。

## 2026-12-15 审计整改 F05 任务状态恢复

[控制台](../src/thermodensity/web/static/app.js)按任务 ID 限次重试状态 GET，保留[明确的状态未知和手动重查入口](ARCHITECTURE.md#控制台任务与工作区)。可取消阶段仍能请求取消。旧响应、终态显示异常、已结束的提交和其他页面替换原任务均单独处理。跨页丢失任务时同步释放轨道比较控件。

- `node tests/js/density-results.cjs` 在旧代码首次查询失败后没有 500 ms 重试，另复现丢失任务后轨道页仍锁定。修复后模拟时钟、响应乱序、重复点击、立即完成与单次下载均通过。
- `node tests/js/studio-interface.cjs` 使用 Chrome、Playwright、隔离合成模型及独立测试时段。旧版遇一次 503，8 秒内仍未恢复。修复后完整入口通过，覆盖单次 503、连接断开、连续六次失败后切页及手动重查、在途取消。每例只提交一次，重查保持原 ID。未更改后台计算或取消接口。

## 2026-12-15 审计整改 F03 起始圈界与第二阶段验收

F04 `26b4e16`、F10 `771ad6e` 后修复[升交点判定](../src/thermodensity/orbit/propagation.py)。在同一时间容差内合并起始重复根，保留真实短首段，详见[圈界规则](ORBIT_DYNAMICS.md#逐圈时间平均)。未改引力、阻力、EOP、积分精度或既有文件。

- 旧版直接传播 10 例中 7 例失败，服务 15 例中 6 例失败。新增回归初跑 11 失败、6 通过。再用 z = −0.6 mm、vz = 6000 m/s 复现临界处多记一圈。修改后 `pytest -q -m "not native_model" tests/orbit/test_node_crossings.py` 19 项通过，涵盖等价角、笛卡尔扰动、正逆赤道、下降方向、偏心率和短段。联合传播、服务、审计、分析和状态回归 103 项通过。
- 同批独立探针直接传播 10/10、服务 15/15 完成，冻结重跑 44 列相同。27 项物理检查全部与原证据一致。400 km 合成圆轨道 24 h 最大位置差约 3.07×10⁻⁶ m、速度差约 3.40×10⁻⁹ m/s。
- 并行开发期间一次扩展测试因运行和重放间代码指纹变化而拒绝重放，196 通过、1 失败。保留校验，使用固定第二阶段源码副本重跑 `pytest -q -m "not native_model" tests/orbit tests/integration/test_tmd_resnet_database_service.py`，197 通过。真实源、原生验证与历史数据筛查不在此次实测内。

## 2026-12-15 审计整改 F10 传播位置误差预算

[传播测试](../tests/orbit/test_propagation.py)三处位置比较改为纯绝对预算，保留原阈值，见[轨道验证](ORBIT_VALIDATION.md#2026-12-15-传播回归的误差预算)。默认相对误差会放过 0.1 m 反例，先加负控出现 3 次失败。明确 `rtol=0` 并禁止 NaN 相等后，`pytest -q -m "not native_model" tests/orbit/test_propagation.py` 18 项通过，包含三档阈值内外对照。未改传播器或数据。

## 2026-12-15 审计整改 F04 沿轨驱动质量

从第一阶段 `bdf7d56` 建 `fix/orbit-provenance-and-harness`。第二阶段依次处理 F04、F10、F03，第三阶段处理 F05、F06、F11、F07，最后核对 F08、F09。各项先在改动前复现，再修复验证。全程使用隔离临时根、锁定环境、离线合成源和模型替身。

- [来源筛选](../src/thermodensity/services/orbit_driver_quality.py)按 UTC 与分量定位有效端点，[轨道环境](../src/thermodensity/services/orbit_environment_service.py)保留冻结验证告警。原快照、驱动值、质量策略、数据库和旧结果均不改写。无法逐点归属的来源保留[范围标记](DATA_DICTIONARY.md#轨道科学文件)。
- 合成 GFZ 跨午夜复测中，日 Ap 的 32、80、80 分别标最终、临时、临时。整窗只有一条 Ap 临时告警，全最终对照没有临时告警。旧版三个点全部混标，整窗漏警。
- `pytest -q -m "not native_model" tests/orbit/test_environment_drivers.py tests/integration/test_tmd_resnet_database_service.py tests/unit/test_document_links.py` 39 通过，覆盖 Automatic、Database、冻结重读、等值插值、81 日窗口、6 分量 ap、7 分量 TMD 和 JB2008 dTc。新增用例在修复前检出 10 处失败。Node 的 `orbit-plots.cjs`、`orbit-ui.cjs` 先复现范围和分量误读，再通过游标、下载读数、摘要和历史切换验证。

## 2026-12-14 审计整改 F02 坐标输入与第一阶段验收

承接 F01 的 `5d0783c`，在同一分支完成第二项 P1。原版 Chrome 逐键输入纬度 `35e`、经度 `120e` 时，浏览器标记 `badInput` 但返回空字符串，分别捕获错误的纬度 0°、经度 0° 请求。接口另能把布尔值和缺失的剖面固定坐标当成数字。先复现再修复，保留[定点时序的可选坐标](REQUIREMENTS.md#密度模拟)和合法零值。

- [浏览器](../src/thermodensity/web/static/app.js)先判断输入完整性，再区分留空与数值，保留用户精度。计算、Manual 预览、剖面和两页取样复用校验。设置刷新和地图重绘保留草稿。窄屏复核发现错误提示会在修正后遮住计算按钮，先补重试用例，再让对应提示随编辑消失。[HTTP 入口](../src/thermodensity/web/state.py)先校验坐标，再存上传文件和创建任务。
- [Chrome 回归](../tests/js/studio-interface.cjs)逐键检查无效输入，不发请求、不新增历史，保留上一组结果。5 组合法时序各 2 个时刻，逐值回读零度、负数、边界、高精度和留空默认值。另查 1366、390、320 像素宽度，出错字段有焦点，修正后可直接重试。在旧代码创建 3 条合成时序，关闭服务后用新代码打开并绘图，比较完整历史及驱动详情，4 次非法请求前后均一致。旧版已存零值无法推断输入意图，未自动修订。
- 在 `e51ad09` 源码副本和修复版上运行同一批专项测试。命令为 `pytest -q -m "not native_model" tests/orbit/test_environment_drivers.py tests/orbit/test_msis_time_sampling.py tests/web/test_orbit.py tests/web/test_console.py -k "forecast or coordinates or zero_coordinate"`。旧版 28 失败、6 通过，修复后 34 通过（F01 26 项、F02 8 项）。
- `pytest -q -m "not native_model" --cov=thermodensity --cov-report=term-missing` 共 716 通过，0 失败，28 项原生测试未选，Python 语句覆盖率 91%。最后调整提示后复跑 `tests/web/test_console.py tests/web/test_library.py tests/unit/test_document_links.py`，70 通过。[README](../README.md#测试与构建)的 10 个 JS 入口通过，含 Chrome 158 和 Playwright 1.62.1。Three.js 传统脚本原有弃用提示仍在。`verify_web_console.py --clean` 12 项通过。
- `uv lock --check --offline`、`uv pip check`、Ruff、格式、mypy、`pre-commit run --all-files` 和 `git diff --check` 通过。临时目录中 `python -m build --no-isolation` 成功，sdist 与 wheel 的源码、类型标记和静态资源合计 167 个文件均与工作树一致，其中静态文件 22 个。未调整版本、依赖或模型状态。原生模型使用条件及跨平台实测仍见[待核查事项](OPEN_ISSUES.md)。

## 2026-12-14 审计整改 F01 轨道预报输入

从干净的 `fix/ui-orbit-result-summary`（`e51ad09`）建 `fix/phase1-forecast-and-coordinates`，保留当前控制台基线。第一阶段限定 F01、F02，先在旧代码复现两项问题，再分别修复、回归和提交。使用 macOS arm64、Python 3.11.18、锁定依赖、隔离临时数据根和离线合成输入。未读取用户工作区数据或运行真实模型。

1. 原代码的两份合成 OMNI 库只改变中心日后 40 天的通量。签发为 2024-12-31 18:00 UTC，运行从 2025-01-01 00:00 UTC 开始。两份预报都通过，TMD 输入的 81 日均值从 120 变为 160 sfu。使用回显替身，只验证输入。另以合成 GFZ 行检验 NRLMSIS 的实际驱动解析。预报专项最终用例在旧版服务层 17 失败、2 通过，HTTP 层 6 失败、1 通过。
2. [共享校验](../src/thermodensity/services/orbit_environment_service.py)和[轨道服务](../src/thermodensity/services/orbit_service.py)在求值前执行[预报规则](ORBIT_DYNAMICS.md#外部预报的签发与可得性)。旧版配置仍可解析，提示来源限制，转为历史回算须显式操作。未改数据库结构、计算公式或文件格式。Manual 仍需用户核实来源，[预报产品核查](OPEN_ISSUES.md)保留。
3. 在两个原始临时库中重新打开并导出 4 条旧运行。ZIP 内 24 个原制品均与清单哈希相符，28 个原轨道文件（含清单）逐字节未变。带或不带快照的违规预报均被拦截。重新历史回算的均值仍为 120 和 160 sfu，每次 3 个合成输出点均与基线一致。此项验证不涉及真实观测误差。
4. `pytest -q -m "not native_model" tests/orbit/test_environment_drivers.py tests/orbit/test_msis_time_sampling.py tests/web/test_orbit.py -k forecast` 26 通过。扩大至 `tests/orbit tests/web/test_orbit*.py tests/integration/test_tmd_resnet_manual.py tests/unit/test_document_links.py` 共 185 通过。Node 单轨界面 20 组通过。Chrome 验证两种旧快照的摘要、复制、拒绝预检与显式转换。切换记录时，载入完成前点复制可能取得上一条已显示的记录，须待目标记录加载后再复制，此并发边界留待单独处理。Ruff、格式、mypy 和 `git diff --check` 通过。

## 2026-12-14 轨道结果摘要与按需查看

从干净的 `feat/ui-contextual-help-and-driver-defaults`（`3e326e6`）建立 `fix/ui-orbit-result-summary`。原页面将存储名、状态、时段、结束代码、整组告警和采样拼成一个段落。底部的两段原始字段分别来自游标处的轨道样本和本次积分诊断，后续任务日志还会覆盖诊断。

### 调研和修正计划

2026-12-14 参考 [GOV.UK Design System 的 Details 指南](https://design-system.service.gov.uk/components/details/)（在线版，[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)）和 [HTML 交互元素规范](https://html.spec.whatwg.org/multipage/interactive-elements.html#the-details-element)（Living Standard，2026-12-13，[文档 CC BY 4.0](https://html.spec.whatwg.org/multipage/acknowledgements.html#ipr)）。保留影响结果判断的关键信息。沿用本页的原生折叠控件，便于键盘和触屏查看。未引入第三方代码或素材。

1. 核对 [OrbitService](../src/thermodensity/services/orbit_service.py) 和[轨道驱动契约](ORBIT_DYNAMICS.md#卫星和环境)。先用 [Chrome 回归](../tests/js/studio-interface.cjs) 复现长告警占满结果栏，再用 [JS 用例](../tests/js/orbit-ui.cjs) 检查状态、分页、缺失值和切换。
2. 在 `index.html` 和 `orbit.css` 将视图切换放在摘要上方。[orbit-results.js](../src/thermodensity/web/static/orbit-results.js) 用已保存字段生成中文摘要，按参数保留原文和微秒 UTC。历史清单只有告警文本，摘要只识别已有明确措辞，其余逐条保留在说明中。各参数影响的时刻可能重叠，不累加。交互见[如何读单轨结果](USER_GUIDE.md#如何读单轨结果)。
3. 在 `orbit.js` 统一清理已保存结果及预览的旧读数。展开时才生成物理量列表或原始诊断 JSON。预览导出保留原假设和状态。`result-controls.js` 按可见摘要生成轨道图注。未修改模型、驱动、历史存储或完整科学文件。

### 验证

macOS arm64、Python 3.11.18、Node 26.13.0、Playwright 1.62.1 和 Chrome。使用隔离临时数据根、离线合成轨迹和模拟告警。未打开用户原始数据或调用真实驱动。

- 用 7,201 个合成点和 27 条说明做前后对照。在 1440 × 950 视窗，地面图上缘距结果面板顶部从约 705 降至 345 CSS 像素。390 × 900 下从约 1,352 降至 442 像素。另查 320 像素窄屏、浅深色、键盘逐项展开和 PNG 图注。修复切到窄屏时选项卡高亮短暂撑宽页面，复测通过。
- `uv run --locked python -m pytest -q -p no:cacheprovider -m "not native_model"` 684 通过，0 失败，28 项原生测试未选。更新脚本加载次序断言后复测 `tests/web tests/unit/test_document_links.py`，135 通过，0 失败。前端脚本语法及 [README](../README.md#测试与构建) 的 10 个 JS 入口通过，含单轨 18 组和 Chrome 回归。Three.js 原有传统脚本弃用提示仍在。`verify_web_console.py --clean` 12 项通过，0 失败。
- `uv lock --check --offline`、`uv pip check`、`pre-commit run --all-files` 三个钩子和 `git diff --check` 通过。临时目录内 `python -m build --no-isolation` 成功，wheel 内 22 个静态文件与源码逐字节相同。复核[未决问题](OPEN_ISSUES.md)，现有科学验证、分发及跨平台事项未变。

## 2026-12-14 驱动策略默认全选与按需说明

从干净的 `fix/empty-start-and-figure-colors`（`26a4ec9`）建立 `feat/ui-contextual-help-and-driver-defaults`。仅在 `app/` 工作。目标是缩短表单、保留关键信息，同时让触屏和键盘用户也能发现说明。

### 设计取舍与计划

只让标题响应悬停缺少可见提示，触屏也没有稳定的悬停操作。给每个复选框都加图标会让相邻选项难以扫读。采用名称旁的带圈问号，同一组共用的说明合并，模型特有说明跟随当前选项。保留单位、状态、限制、来源、覆盖与删除风险。

2026-12-14 查阅以下在线资料，仅参考交互原则，未引入第三方代码或素材。

- IBM Carbon [Tooltip](https://www.carbondesignsystem.com/building-blocks/core/components/tooltip/guidelines) 和 [Toggletip](https://www.carbondesignsystem.com/building-blocks/core/components/toggletip/guidelines) 在线版，页面未标单独版本号。参考悬停或聚焦预览、点击固定阅读与边缘避让。[项目许可 Apache 2.0](https://raw.githubusercontent.com/carbon-design-system/carbon/main/LICENSE)。
- Ant Design [Tooltip](https://ant.design/components/tooltip-cn/) 6.x 中文在线文档。参考组合触发、进出延时和自适应位置。[项目许可 MIT](https://raw.githubusercontent.com/ant-design/ant-design/master/LICENSE)。
- [WCAG 2.2 SC 1.4.13](https://www.w3.org/WAI/WCAG22/Understanding/content-on-hover-or-focus.html) 及 [W3C 2023 文档许可](https://www.w3.org/copyright/document-license-2023/)。支持移入说明、持续阅读和按 Esc 关闭。

1. 先在 [HTTP 和页面测试](../tests/web/test_console.py) 验证初始五项全选，原表单失败。为 `index.html` 的插值与预报两项补上 `checked`，复验通过。保留请求按实际勾选读取的逻辑，接口缺省、命令行、全局下载开关及模型时间插值不变。
2. 在 [context-help.js](../src/thermodensity/web/static/context-help.js) 和 `app.css` 实现共享提示，在 `index.html`、`app.js`、`orbit.css` 与 `orbit-comparison.js` 接入静态和动态说明。问号与输入标签分开，用 `aria-describedby` 关联本地说明。首次截图发现提示遮住下方输入框，调整为优先向上显示，空间不足时换边，长内容可滚动。操作见[用户指南](USER_GUIDE.md#控制台布局与动效)。
3. 在 [Chrome 回归](../tests/js/studio-interface.cjs) 核对键盘、悬停、点击、触控、切换输出与比较类型、轨道勾选状态和实际提交请求。复核[未决问题](OPEN_ISSUES.md)，原有授权、后端验证和平台事项不变。

### 本机验证

macOS arm64、Python 3.11.18、Node 26.13.0、Playwright 1.62.1 和 Chrome。使用临时数据根和离线合成模型，不访问用户数据或在线驱动。

- 同一 1440 × 960 视窗、两个合成模型、首个模型展开并提供一个带说明的合成选项。改前表单滚动高度 1,223 CSS 像素，改后 988，减少 235。另查浅色桌面、深色窄窗、跨页关闭、选项变化和空说明隐藏。7 种窗口尺寸（320 × 280 至 1680 × 1090）下 8 页共 56 组布局、14 个说明位置均未越界，矮窗用 Page Down 可滚动阅读。触控为浏览器模拟，未实测实体触屏、Safari、Windows 或 Linux。
- `uv run --locked python -m pytest -q -p no:cacheprovider -m "not native_model"` 684 通过，0 失败，28 项原生模型测试未选。JS 语法与 [README](../README.md#测试与构建) 的 10 个测试入口均通过。Three.js 已有的传统脚本弃用提示仍在。回环服务 `verify_web_console.py --clean` 12 项通过，0 失败。
- 最后细化 TMD 窗口补缺说明并在帮助按钮的无障碍名称里注明模型。复跑 `tests/web` 和文档链接测试 135 通过，0 失败，Chrome 回归通过。
- `uv lock --check --offline`、`uv pip check`、`pre-commit run --all-files` 三个钩子及 `git diff --check` 通过。`python -m build --no-isolation` 在临时目录生成 sdist 和 wheel，包内 21 个静态文件与源文件逐字节相同。

## 2026-12-14 启动空界面与图面配色

从干净的 `fix/figure-pan-zoom`（`c8e730e`）建立 `fix/empty-start-and-figure-colors`。先用隔离工作区保存四种合成输出并重开。原页面会请求当前结果，切换输出时又回退到首组，比较页自动选网格或勾选最近两组。平面图的白色边缘、浅蓝展示框和球面下载的浅色填充分属三个绘制环节。

### 方案与实施

1. 按[密度模拟](REQUIREMENTS.md#密度模拟)和[多模型比较](REQUIREMENTS.md#多模型比较)分开处理列表与选择。保留服务端恢复、校验和旧接口。浏览器初始只读列表，任务完成、手动选组与历史打开才显示结果。更换数据根立即清空选择和图。修复单独选 A 时按两个标签拼接诊断导致请求失败，以及将时序和剖面选组数量上限当作地图色标上下限的问题。
2. 在 `app.css` 和 `web/render.py` 统一平面预览外缘与展示框为 `#edeeed`。球面使用 `#070d18`，图例区使用 `#101927`。`result-controls.js` 按展示区实际颜色合成 PNG。未改模型、驱动、数据色标、图轴与科学文件导出。使用方法见[用户指南](USER_GUIDE.md#控制台布局与动效)。

2026-12-14 查阅下列在线资料，仅参考设计原则，未引入第三方代码或素材。

- [IBM Carbon 色彩说明](https://carbondesignsystem.com/elements/color/overview/)与 [CesiumJS Scene](https://cesium.com/learn/cesiumjs/ref-doc/Scene.html) 在线版，页面未标单独版本号。参考中性灰层次和无天空盒时的黑色场景底色。两项目代码分别见 [Carbon 许可](https://raw.githubusercontent.com/carbon-design-system/carbon/main/LICENSE)和 [Cesium 许可](https://raw.githubusercontent.com/CesiumGS/cesium/main/LICENSE.md)，均以 Apache 2.0 为主。
- [Matplotlib 3.11.2 色图说明](https://matplotlib.org/stable/users/explain/colors/colormaps.html)和[许可](https://matplotlib.org/stable/project/license.html)，区分数据编码与背景。[WCAG 2.2 SC 1.4.3](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)及 [W3C 文档许可](https://www.w3.org/copyright/document-license/)，普通文字对比度参照 4.5∶1。

### 本机检查

macOS arm64，Python 3.11.18，Node 26.13.0，Playwright 1.62.1 和 Chrome。只用临时数据根与离线合成模型。

- 依次进入四种输出与三类比较，网络记录只有初始化、任务状态和列表请求。手动选组、清空、同一页面内切回、打开运行历史、在有记录和空工作区之间往返均通过。核对 1480 像素桌面与 390 像素窄窗、单球、双球、时序、两种剖面和扰动输入。浅深主题下，平面图边缘、球面下载 PNG 的角像素分别与对应背景相同。按相对亮度计算，地图提示文字对比度 6.20∶1，球面图例文字 10.41∶1。
- `python -m pytest -q -p no:cacheprovider -m 'not native_model'` 初次回归 682 通过，0 失败，28 项原生测试未选。补测先选 A 后选 B，单独选 A 的地图曾返回 HTTP 400。修复后新增测试通过，复跑 `tests/web` 133 通过，0 失败。
- `node --check` 和 [README](../README.md#测试与构建) 列出的 10 个 JS 测试入口均通过，含 [结果选择](../tests/js/density-results.cjs)和 [Chrome 实测](../tests/js/studio-interface.cjs)。既有 Three.js 传统脚本弃用提示仍在。回环服务 `verify_web_console.py --clean` 12 项通过，0 失败。
- `pre-commit run --all-files` 三项通过，`uv lock --check --offline`、`uv pip check` 和 `git diff --check` 通过。`python -m build --no-isolation` 成功构建源码包和 wheel，wheel 内 20 个静态文件逐字节核对通过。本次未在其他系统或实体触屏上复核。既有[未决问题](OPEN_ISSUES.md)仍保留。

## 2026-12-14 图面拖动与缩放

从干净的 `feat/5.0-studio-interface`（`d2aaba2`）建立 `fix/figure-pan-zoom`。先核对[图面要求](REQUIREMENTS.md#地图)，再用合成位图、SVG 和随包 Three.js 复现。原先双指平移在放大前就被边界截断，1 倍下将右指从 200 移到 300 像素，左指 100 像素处的内容偏移了 100 像素。三维视图丢弃缩放中心，固定的旋转步长又随相机靠近而被放大。在 800×440 的离线轨道场景，偏心目标放大到 2 倍后偏离指针 232.8 像素。

按共享手势、图面接入、浏览器验收的顺序实施。二维手势合并中点位移与缩放后再限制边界，三维图通过相机投影缩放并按指针射线与球面的交点计算旋转。时序、剖面、扰动、环境和轨道曲线支持独立视野。修正拖动后吞掉点击、悬停坐标与缺测显示、过时请求覆盖新图、读数遮挡及图旁 PNG 的裁剪和分辨率。未改动模型、输入驱动、数据库和科学文件导出。操作见[用户指南](USER_GUIDE.md#图面操作)。

本机 macOS arm64、Python 3.11.18、Node 26.13.0、Playwright 1.62.1 与 Chrome。使用隔离数据根和离线合成数据，未运行原生模型。

- `node --check` 与 [README](../README.md#测试与构建) 的 10 个 JS 测试入口均通过。Chrome 检查地图、地面轨迹和曲线 2、4、8 倍偏心缩放及平移，误差均小于 0.15 CSS 像素。Chromium 触摸事件复测静止手指锚点。并列 WebGL 球面验证标注跟随、左右键操作、两球独立和 390 像素窄屏折行。Three.js 投影断言覆盖 8 倍时的旋转和平移，误差小于 0.000001 CSS 像素。
- 额外在 Chrome 以两倍设备像素比核对 1440 和 390 像素宽度的七个新增位图和画布入口，2 倍下平移 (+10, −7) 像素与输入一致。核对图旁 PNG 范围、模拟间比较和单条、两条参考曲线。实体触屏和 Safari 触控板待实机复核，见[未决问题](OPEN_ISSUES.md)。Three.js 传统脚本的弃用提示仍存在。
- 单轨二体预览切换到 GCRS 和近 100 点后保留 2 倍视野，三维 PNG 下载成功。用固定种子在 Node 离线几何桩中交叉核对位图和 SVG，7,000 次缩放与 1,000 次尺寸变化后的画面位置误差小于 0.000001 CSS 像素。
- `python -m pytest -q -p no:cacheprovider -m 'not native_model'` 最终 682 通过，0 失败，28 项原生测试未选。文档更新期间链接检查曾报告缺少本节标题，补齐后单项与全套复验均通过。`python -m build --no-isolation --outdir <临时目录>` 成功生成源码包和 wheel，包内 20 个静态文件与工作区逐字节相同。
- `python scripts/acceptance/verify_web_console.py --workdir <临时目录> --json <临时报告> --clean` 通过 12 项，0 失败。`pre-commit run --all-files` 的 Ruff、格式和 mypy 三项均通过。`uv lock --check --offline`、`uv pip check` 和 `git diff --check` 通过。

## 2026-12-14 5.0.0 控制台

### 基线与恢复

原分支 `fix/console-startup-latency` 的工作区干净，版本 4.2.0，提交 `b3e2cb3cd61d707db31f5f6f8dd66a3a9f947c7a`。本机升级前归档见 [数据目录与备份](../README.md#数据目录与备份)。完整归档含 Git、本地环境、数据、权重和未跟踪文件，范围限于项目目录。校验清单的 7 项全部通过。在空目录保留权限解包，逐项核对 34,011 个普通文件的摘要、长度、权限以及 5,262 个目录、3 个符号链接。Git 完整性检查、独立 bundle 克隆以及 HEAD 核对通过。开发后复查 `data/` 下全部 903 个普通文件，文件集合、SHA-256、长度与权限均未变。

### 实施与边界

按[调研与方案](DEVELOPMENT_PLAN/V5.md)在 `feat/5.0-studio-interface` 完成八页改版。保留原有本地 HTTP 服务、计算、数据库、时间与单位规则、地图色标、文件导出。更新静态页面和本地矢量资源，补充窄屏跳转、侧栏和分段选择动画、减弱动态效果、模型详情、空状态与轨道键盘操作。修复并列球面的下载布局、图面解码时过早启用采样，以及清除轨道后残留的游标提示。详见[用户指南](USER_GUIDE.md#控制台布局与动效)。复核[未决问题](OPEN_ISSUES.md)，既有权利、模型验证与平台限制不变。仅本地开发基线，未打正式标签。

### 本机验收

macOS 27.2.1 arm64，Python 3.11.18。使用临时数据根、离线 fixture 和合成模型，未调用第三方原生模型。以下为本次执行结果。

| 检查 | 结果 |
| --- | --- |
| `python -m pytest -q -p no:cacheprovider -m 'not native_model'` | 682 通过，0 失败，28 项原生测试未选。新增 SVG 路由检查前的单独覆盖率运行有 681 项通过，覆盖率 91%。 |
| `python scripts/acceptance/verify_web_console.py --workdir <临时目录> --json <临时报告> --clean` | 12 项通过，0 失败。含页面、访问限制、初始化、网格、时序、扰动、剖面、导出、历史、偏好、重开和退出。 |
| `node --check` 和逐个运行 `tests/js/` 的 9 个测试入口 | 语法及全部入口通过，0 失败。包括新增的 [Chrome 回归](../tests/js/studio-interface.cjs)，覆盖快速切页、侧栏、日志、键盘、四种输出、双合成模型制图、差值和采样。Three.js 仍有现存的传统脚本加载弃用提示。 |
| `pre-commit run --all-files`、`uv lock --check --offline`、`uv pip check` | Ruff、格式和 mypy 三项通过，锁文件及已安装依赖一致。 |
| `python -m build --no-isolation --outdir <临时目录>` | 源码包、wheel 均构建成功，检查包内版本、Git 修订号及 20 个静态文件与构建工作区一致。三个命令行入口均报告 5.0.0。 |

使用 Chrome 158 的桌面与窄窗模式，在 320 至 1920 像素的 11 组窗口尺寸下检查八个工作区，共 88 组布局与导航检查通过。macOS WKWebView 在 1366 × 840 和 390 × 840 下复查 16 组页面切换、版本及横向溢出，全部通过。另查看浅深色、增强对比度、二维图与双球面、合成二体轨道预览和地面轨迹。未在 Windows、Linux 或真机触屏验收。

在无头 Chrome 的 1440 × 900 空工作区内，每轮触发九次切页、分段切换及侧栏收展，每次采集约 300 毫秒的 `requestAnimationFrame` 间隔。首次与其他图形检查并行时有一次约 166.6 毫秒的间隔。随后独立运行三轮，每轮 171 个样本，中位数 16.7 毫秒，95 分位数 16.8 毫秒，没有超过 50 毫秒的间隔。模拟系统减弱动态效果后没有活跃的界面动画。这组数据只反映本机交互采样，不代表重负载绘图或其他设备的帧率。

## 2026-12-14 控制台启动优化

- 以 `fc922c2` 为基线。主耗时来自两组历史三模型剖面的逐点驱动，启动时连同其它历史一起解析了约 3300 万个 UTC 标签。另有启动器与服务进程重复导入科学计算依赖、网格重复查库，以及没有字体缓存时 Matplotlib 扫描系统字体。
- 保留每类最近 8 组和原有数值、网格文件及所有者校验。按需读取时序和剖面驱动，按组复用摘要。单次数组转换时用有界缓存复用重复的 UTC 解析结果。未迁移 schema，未更改驱动值、时间规则或计算公式。详见[启动与数据流](ARCHITECTURE.md#启动与数据流)和[工作区](ARCHITECTURE.md#控制台任务与工作区)。

### 本机启动实测

macOS arm64、Python 3.11.18。手工性能核查使用本机约 5.2 GiB DuckDB 及相关输出的临时副本，包含网格 2 组、时序 1 组、剖面 2 组，首屏为网格。配置、运行登记、日志与字体缓存均隔离，未调用模型内核。使用已有字体缓存，分别执行三次 `./start-macos.command --no-browser --port 0`，取中位数。每轮均先启动新服务，再复用、退出。就绪时间计到脚本确认服务应答并返回。首图时间累计到首页、初始化、任务、结果、列表及地图接口依次返回，不含外部浏览器启动和页面绘制。

| 测量项 | 修改前 | 修改后 |
| --- | ---: | ---: |
| 空数据根启动到就绪 | 1.75 秒 | 0.80 秒 |
| 历史副本启动到就绪 | 22.85 秒 | 1.64 秒 |
| 历史副本启动到首图返回 | 22.95 秒 | 1.88 秒 |
| 首图返回后服务进程驻留内存 | 8.25 GiB | 552 MiB |
| 再次执行启动脚本复用服务 | 0.89 秒 | 0.14 秒 |

- 对照复核了三类结果列表、当前结果及驱动面板响应的摘要哈希，首张地图响应也一致。单独测量同一组大剖面，首次选取含摘要生成从 5.40 秒降至 3.95 秒，再读从 5.47 秒降至 0.014 秒。首次使用仍需内存解析完整驱动，长会话与 Windows 性能待复核。
- 另做两项单次核查。在独立副本中仅将两组网格移入该副本的回收站，改由大剖面作为首屏，启动到就绪 4.74 秒，首图返回 6.32 秒。使用原网格首屏、全新字体缓存时，启动到就绪从 31.89 秒降至 1.83 秒，首图返回从 31.99 秒降至 10.47 秒，仍含首次字体扫描。

### 回归检查

- 隔离环境执行 `python -m pytest -p no:cacheprovider -q -m "not native_model"`，681 项通过，0 项失败，28 项原生模型测试未选。回归覆盖启动器依赖、首次绘图、网格单次读取、重启后的结果顺序、未打开组的删除与恢复、驱动和数值损坏时的回退、延迟读取期间输入哈希变化、UTC 精度、摘要和原始数据导出。
- 合成工作区执行 `verify_web_console.py --clean`，12 项通过。8 份 Node 回归脚本及 1 份辅助文件执行成功。Ruff、格式检查、mypy 155 个文件、`uv lock --check --offline`、`uv pip check`、`pre-commit run --all-files` 和 Git 差异检查通过。执行 `python -m build --no-isolation` 构建 sdist 和 wheel，wheel 中的 144 个 Python 源文件与工作区逐字节一致。

## 2026-12-14 4.2 备份与项目清理

### 版本和恢复演练

- 本地开发快照 `4.2` 指向 `bea9e7d`，包版本 4.2.0。下列清理在快照之后进行。未推送或发布。
- 源码仓库同级的 `appVersion/v4.2/` 内有完整归档、源码 ZIP、Git bundle、改版本前的工作区 ZIP、两种构建件、清单和恢复说明。全量归档涵盖 `app/` 的本地数据、迁移副本、原始审查、模型资产、Git 和虚拟环境，不含工作区外的偏好与数据。
- 在临时位置解压，按清单逐一核对 34,439 个文件的 SHA-256、大小、权限和 3 个链接的目标。9 项归档及说明通过 SHA-256 校验。源码 ZIP 内 324 个文件与当时的工作区相同。Finder 留在 `.git/refs/` 的 `.DS_Store` 触发无效引用警告，原始文件保存在完整包中。按恢复说明移出后，恢复副本与当前仓库的 `git fsck --full --no-dangling` 均通过。从 bundle 另行克隆，提交与标签一致。

### 审核与清理范围

| 范围 | 处理结果 |
| --- | --- |
| 324 份版本控制文件 | 检查源码引用、注册表、静态页面、脚本和测试入口、配置、文档及构建清单。保留动态注册和回调、旧库迁移、历史结果兼容、第三方许可及参考依据。未发现能安全整份删除的受跟踪文件。 |
| 模型与数据 | CLI、数据服务与模型驱动共用同步策略。去掉已由 IMF 筛选分支处理的重复 Bx 判断，保留坐标说明。原始响应、SET 清单、轨道和扰动文件复用已有的原子写入或 SHA-256 校验。 |
| 备份与验收工具 | 新增回归测试先在临时目录复现还原后缺少轨道文件、清理验收目录误删已有文件。将已保存的轨道与扰动结果纳入日常备份，排除未完成的暂存文件。发布结果与备份共用数据根锁。验收清理仅作用于新建子目录。 |
| 控制台与绘图 | 删除无读取方的状态、空元素、失效样式和多余参数。复用剖面坐标与时序绘制逻辑。修正 TMD 补缺提示。 |
| 脚本与说明 | 合并 Windows 快捷方式预览和创建配置，移除退役的 Qt 检查，回收基准脚本临时目录。更正数据根选择、切换与恢复、跨组比较、可选后端、备份范围和验收命令。保留计划时点、验收记录、离线样本和来源。 |
| 本地产物 | 从工作区清理 225 份字节码、43 份工具缓存及覆盖率产物、14 份 Finder 缓存，共 34,657,471 字节。将本机审查、配置、备份示例与检查输出加入忽略规则。对数据根、迁移副本、原始审查、权重和参考文件共 1,987 份逐一核对哈希，全部不变。 |

### 本次验证

- macOS arm64、Python 3.11.18，隔离 HOME、配置、数据根和测试缓存。运行 `python -m pytest -q -m "not native_model"`，668 项通过，0 项失败，28 项原生测试未选。新增用例覆盖同步策略单位、TMD 补缺提示、轨道与扰动恢复、验收目录保留。文档测试覆盖 25 份 Markdown，包括模板和样本说明。
- 合成环境执行 `verify_web_console.py --clean`，12 项通过。另用 `thermodensity-data` 的 backup、verify-backup 和 restore 演练，再以独立恢复副本执行附加验收，13 项通过，读取 16 条运行记录。合成恒密度 `verify_orbit.py --days 0.01` 完成并输出 16 个样本。
- 9 个第一方 JS 文件语法检查通过。Node 执行 8 份回归脚本及 1 份辅助文件，均成功。Three.js r155 仍提示全局构建已弃用。8 张合成剖面和时序图清理前后的 RGBA 哈希完全一致。Chrome 无头模式在 500、900、1440 CSS 像素宽度下，核对密度与轨道页静态布局的 86 和 137 个元素，尺寸、位置和相关样式均一致。此项不涵盖真实 WebGL 交互。
- `uv lock --check --offline`、`uv pip check`、Ruff、格式检查、mypy 154 个文件、`pre-commit run --all-files`、Git 差异检查通过。原审查脚本单独检查，原审查清单 152 项哈希全部匹配。用 `python -m build --no-isolation` 构建 sdist 与 wheel，161 个随包源文件和资源均与对应工作区逐字节一致。
- 未调用待核实的原生模型。清理不改变[实验等级与未决条件](OPEN_ISSUES.md)。旧日常备份缺少的结果不自动补回。旧轨道仍按原规则核对冻结重跑的代码与版本身份。


## 4.2.0 本地开发基线

- 在 `38f7f30` 上保留工作区已有的修复、V3 计划迁移和新增回归测试。以本地快照 `4.2` 固定清理前版本。原始审查目录、数据和模型权重留在本机，不纳入 Git。
- macOS arm64、Python 3.11.18。只更新包版本，锁定依赖未变。三个命令行入口均报告 4.2.0。`uv lock --check --offline`、`uv pip check`、Ruff 检查和格式检查、mypy 154 个文件及 Git 差异检查通过。
- 隔离数据根运行 `python -m pytest -q -m "not native_model"`，664 项通过，28 项原生模型测试未选。Node 执行 8 份测试及 1 份辅助脚本，回环控制台离线验收 12 项通过。原始审查清单 152 项哈希匹配。范围见[本地验收](ACCEPTANCE.md#420-本地开发基线)。

## 2026-12-14 ResNet 长时段轨道结果展示

- 用隔离目录中的五天历史模拟副本复现。7201 个原始样本中，端点和已标记的输入边界共 6691 个，原页面固定请求 3000 点，接口返回 HTTP 400。改用[自动选点和分页](ORBIT_DYNAMICS.md#服务与结果视图)，保留显式数值预算的校验。未改动传播、模型、文件格式或历史数据。
- 回环 HTTP 读取副本返回 200，全部 7201 点的 45 列与原始 NetCDF 逐项一致。浏览器核对三维、地面、密度和标准差曲线，游标可到达末点。离线合成测试另覆盖每分钟输入边界、30 秒间隔输出时的非边界密度峰值、跨页合并及切换记录时忽略迟到响应。浏览器仍需在内存中合并各页，未对 180 天的最长时段做压力测试。
- 在现有开发工作区用隔离数据根运行 `python -m pytest -q -m "not native_model"`，664 项通过，28 项原生模型测试未选。Node 运行 `tests/js/*.cjs` 9 个脚本通过，`scripts/acceptance/verify_web_console.py` 12 项通过。Ruff 检查、格式检查、mypy 154 个文件和 Git 差异检查通过。模型验证和[未决问题](OPEN_ISSUES.md)的范围不变。

## 2026-12-14 审查后修复

- 基于 `7eeb557`，覆盖数据源、驱动、模型、轨道传播与冻结、地图取样、网格导出和文档链接。按已有目录结构修复 V3 链接。各反例与残余风险见[修复验证](ACCEPTANCE.md#410-审查后修复验证)和[待核查事项](OPEN_ISSUES.md)。
- macOS arm64，Python 3.11.18。将 HOME、配置、Matplotlib、测试缓存和数据根隔离到临时目录。离线运行 `python -m pytest -q -m "not native_model"`。空缓存与复制本地 Natural Earth 底图的两个独立环境各通过 662 项，各未选 28 项原生模型测试。空缓存附加覆盖率采集时，阻断原生调用的测试插件已提前导入模型模块，未将覆盖率百分比用作验收证据。原先未标记的射电暴替换用例保留全部断言，显式区分真实后端和合成内核两条路径。后者仍解析原始 CSV 并核对传参。本轮未执行待核实的原生密度后端。
- Node 执行 `tests/js/*.cjs` 共 9 个脚本通过。运行 `python scripts/acceptance/verify_web_console.py --json <临时目录>/web.json` 12 项通过。执行 `uv lock --check --offline`、`uv pip check`、`pre-commit run --all-files`，Ruff、格式与 mypy 154 个源文件通过。用 `python -m build --no-isolation --outdir <临时目录>` 生成 sdist 和 wheel，包内 Python 和 JS 与源码一致。
- 原审查脚本在隔离目录复测，原审查清单的 152 项 SHA-256 全部匹配。未改动原报告、用户数据库、历史结果、模型权重或依赖。保留 81 日 F10.7 历史处理，不宣称预报能力或正式发布条件已满足。

## 2026-12-14 模拟结果批量选择

- 在管理页、回收站、轨道历史、运行历史和多模型比较共用批量选择控件。比较保留组数限制，批量移入和恢复按类型分批。操作见[用户指南](USER_GUIDE.md#面板下载删除与高度设置)。
- 离线运行 `python -m pytest -q tests/web`，114 项通过。补充剖面方向提示后重跑脚本、页面、导航与历史相关检查，11 项通过。Node 运行 `tests/js/*.cjs`，9 个脚本通过。Chrome 使用临时数据根核对各列表、混合回收站、恢复和比较选择，模拟 205 条记录验证请求分批 100、100、5。

## 2026-12-14 密度展示切换与模拟结果管理

- 四种密度输出各自选择近期组，切换时同步图表、取样和驱动。新增模拟结果管理页，分页读取运行记录，复用回收站及后台清理服务。见[用户指南](USER_GUIDE.md#面板下载删除与高度设置)。
- 隔离数据根使用合成样例。运行 `python -m pytest -q tests/web tests/integration/test_model_runs.py tests/integration/test_grid_tasks.py`，129 项通过。Node 运行 `tests/js/*.cjs`，8 个脚本通过。变更 Python 文件 Ruff 检查与格式检查通过，`mypy src/thermodensity scripts` 154 个文件通过。
- Chrome 回环验证四种输出、网格换组、时序组删除及恢复、轨道历史删除后确认彻底清理、管理页勾选删除密度记录。未操作实际用户数据。

## 2026-12-14 地图与轨道视图交互锁

- 在共享手势模块中按解锁状态挂载和释放手势监听，覆盖密度图、球面、轨道地面图及三维轨迹。交互见[地图](REQUIREMENTS.md#地图)。
- 离线运行 `python -m pytest -q tests/web`，113 项通过。Node 运行 `tests/js/*.cjs`，7 个脚本通过。Chrome 在本地独立图片测试页验证锁定滚动、点击解锁、缩放、拖拽、重新锁定保留视野和模拟触屏滚动。Git 差异检查通过。

## 2026-12-14 密度结果恢复与本机工作区迁移

- DuckDB v10 记录密度结果组。已有网格按任务归组，新时序和剖面保存数值数组，打开时复核结果哈希。模型管理、模拟和轨道选项按可用性排序，保留模型原有状态。
- 本机确认旧工作区包含目标已有的全部 145 条模型记录，保留两侧原件，在副本上迁移并使用工作区重定位标记。偏好改为相对路径 `data`，日志位于 `data/logs`。校验 854 个原始数据文件和 33 条网格结果。重启后读取 191 条模型运行、3 条轨道记录和最近 8 组网格。旧版 142 条成功的非网格运行缺少原始输出，保留运行记录。
- 项目 Python 3.11 环境运行 `python -m pytest -q -m "not native_model"`，601 项通过，27 项原生模型测试未选。补充旧库升级和切回数据根验证后，重跑 `tests/web/test_library.py tests/web/test_console.py`，52 项通过。离线 `scripts/acceptance/verify_web_console.py` 12 项、Node 的 7 个测试脚本、Ruff、mypy 和 Git 差异检查通过。

## 2026-12-14 控制台界面统一

- 七个页面共用 36 px 单行控件、按钮最小高度、边框、焦点和面板间距。调整比较页和设置页标题顺序。
- 启动默认时刻和区间见[浏览器页面](REQUIREMENTS.md#浏览器页面)。保留观测质量门槛和预报来源要求。覆盖图显示后滚动到最新一周。
- 本机缺少 uv，使用项目现有 Python 3.11 虚拟环境。新增回归断言先复现 42 天偏移和固定轨道日期，修改后执行 `python -m pytest -q tests/web`，109 项通过。Node 运行 `tests/js/*.cjs` 全部 7 个脚本通过，修改的 3 个脚本均通过语法检查。Ruff 检查和格式检查、state.py 的 mypy 检查及 `git diff --check` 通过。
- `python scripts/acceptance/verify_web_console.py` 离线验收 12 项通过。独立临时数据根下用 Chrome 检查 390、1024、1440 px 宽度的七页，单行控件实测 36 px，主区无横向溢出。核对 10 个时间字段及切页保留编辑。用合成跨年覆盖响应验证首次打开、重新进入、切换来源与刷新后均到达最右端，允许手动左滚。未下载观测或运行原生模型。

## 4.1.0 本地合并

2026-12-14，`main` 从 `d5a4372` 快进到 `codex/resnet-orbit-performance` 的
`25d1f63`，共 21 个提交。同步项目版本、锁文件、README、更新日志与[验收范围](ACCEPTANCE.md#410-本地开发基线)。
保留工作区原有的计划文件移动，不纳入版本提交。

- `pytest -q -m "not native_model"` 598 通过、0 失败，27 项原生模型测试未选择。7 个 Node 脚本通过。
- `uv lock --check --offline`、Ruff 检查和格式、mypy、Git 差异空白检查通过。
- `uv build --offline --no-build-isolation` 构建源码包和 wheel 成功，wheel 元数据版本为 4.1.0。
- 复核未决问题，沿用实验性模型限制，仅记录本地开发快照。

## 2026-12-14 · 沿轨 ResNet 推理性能

分支 `codex/resnet-orbit-performance`，基线 `0313296`。保留原有计划文件移动。
分析积分器调用与 TensorFlow 开销，改为每个任务绑定一次设备掩码和前向函数。
内部试步只复用精确相同的驱动数值，输出点保留完整证据。未修改积分设置、随机策略或权重。
隔离目录和真实权重的[性能对照](ACCEPTANCE.md#resnet-沿轨推理性能)显示耗时中位数减少约 43%。
`pytest -q tests/orbit tests/web/test_orbit*.py tests/unit/test_tmd*.py tests/integration/test_tmd*.py`
共 228 通过、0 失败。Ruff 检查和格式、mypy、Git 差异空白检查通过。
复核未决问题，科学验证、许可和跨设备性能边界不变。

## 2026-12-14 · ResNet 轨道模拟

分支 `codex/resnet-orbit`，基线 `8116ef2`。仅修改当前源码库，保留工作区原有计划文件移动。
在本机后端与权重可用时开放实验性 TMD_ResNetModel。按运行冻结七层掩码，支持 Database 分钟窗口和
Manual 序列，记录后端与采样签名，保存和展示密度标准差。见[验收](ACCEPTANCE.md#resnet-沿轨传播)。
另用[示例 CSV](examples/tmd_resnet_orbit_synthetic.csv)和 28.5° 模板初值，在隔离目录做 95 分钟真实权重传播，
预检通过，运行及冻结重跑分别耗时 8.69 s、8.83 s，五项保存量逐点一致。全部驱动为合成测试输入。

- 先复现入口禁用。项目虚拟环境 `python -m pytest -q -m "not native_model"` 596 通过，27 未选。
- 加入 CSV 用例和冻结后端变更保护后，`pytest -q tests/orbit tests/web/test_orbit*.py tests/unit/test_tmd*.py tests/integration/test_tmd*.py` 227 通过，0 失败。
- 图表数量断言随新增标准差更新，并检查旧记录缺值与新曲线。Node 运行 `tests/js/orbit*.cjs` 五个脚本通过。
- `ruff check .`、`ruff format --check .`、`mypy src/thermodensity scripts` 和 Git 差异空白检查通过。
- 保持 experimental。多种子收敛、独立科学验证和分发许可见[未决问题](OPEN_ISSUES.md)。

## 2026-12-14 · 4.0.0 许可与独立对照

分支 `codex/tmd-long-gaps`，基线 `e11aa88`。复核[使用条件](RELEASE_RIGHTS.md#2026-12-14-官方内核复核)并按[对照验收](ACCEPTANCE.md#400-官方内核对照复核)完成隔离测试。
使用临时数据库及只读归档，未改动运行依赖、生产数据、既有计划文件移动或测试。双官方内核对照 24 通过、3 项版本断言失败。
新增文档链接、样本数、输入文件指纹、Git 差异检查及 pre-commit 通过。
确认远端 main 为 `d5a4372`，无 v4.0.0 标签。未满足正式发布前提，未合并、打标签或推送。

## 2026-12-13 · v4.0.0 本地开发基线

分支 `codex/tmd-long-gaps`，起点 `c39969b`。保留工作区原有开发计划文件移动，未纳入本次提交。
审查以 TMD 驱动、随机采样、网格与重跑、模型偏差统计、轨迹显示和科学文件为重点。

修复前已复现网格分块重复播种、重跑缺失批量上限、微小合法样本被累计差抹去、
手工零风速未拒绝、标量比较失败、极值相对差溢出和中位数精度丢失。
运行时警告按错误处理时，轨迹弦距计算在本机矩阵乘法处失败。地面和空间轨迹现用逐行点积，
独立测试改用逐分量乘积求和，保持 10 m 误差门槛。

- `pytest -q -m "not native_model" -W error::RuntimeWarning` 595 通过，0 失败，0 警告（132.91 s）。依据发布权利核查，27 项第三方原生测试未执行。
- `pytest -q tests/orbit tests/web -W error::RuntimeWarning` 227 通过，0 失败。
- `uv lock --check --offline`、`pre-commit run --all-files`、7 个 Node 脚本、`git diff --check` 与 `uv build --offline` 通过。
- 临时环境从 wheel 安装后版本 4.0.0，源码与 wheel 的控制台离线验收各 12 项通过。两种构建件均未包含本地权重、Notebook、作者参考代码或数据库。
- 实权重对照与 NetCDF 结果见[本地验收](ACCEPTANCE.md#400-本地开发基线)。科学基准、权利与跨平台缺口见[未决事项](OPEN_ISSUES.md)。


## 2026-12-13 · Apple Silicon 按内存选择 TMD 推理批量

分支 `codex/tmd-long-gaps`，基线 `97b1816`，保留已有开发计划移动。
新增 [batching.py](../src/thermodensity/models/tmd_resnet/batching.py)，按
[可回收页估算与压力等级](MODEL_VALIDATION.md#tmd_resnetmodel)选档。网格分块共享一次选择，
每个推理子批检查取消。控制台默认自动，支持六档固定重放。测试使用离线快照和模拟后端。
本机 64 GiB M5 Max，探测时约 38 GiB 空闲加非活跃页，正常压力，大任务选中 61,440 行。
原有 91×181 手工合成剖面、30 成员真实权重试验中，固定 32,768 行重现上次输出，
自动与显式 61,440 行结果逐值一致。两档中位时间分别为 1.32 和 1.36 秒，未见稳定加速。

另重复离线 author_features.json 首行，种子 0，实权重预热后交替两轮，
每轮至少 2 秒且至少 3 次，记录中位耗时。每约 150 ms 采样整机 GPU 忙碌率，排除前 0.8 秒。
1,024 点×60 成员从 32,768 调至 61,440 行，两轮分别 237→189、254→197 ms，
平均忙碌率约 76%→95%。16,384 点×30 成员分别 1.515→1.539、1.524→1.479 秒，
平均忙碌率约 87%→96%。另实测 122,880 和 163,840 行未见持续提速。
数据仅代表本机，受并发活动影响，不代表含驱动和其它模型的总耗时。

`.venv/bin/python -m pytest -q` 615 通过、16 警告。真实权重脚本 `benchmark_tmd_resnet.py --repeats 3`
临时输出验收通过。Ruff、mypy、Node 语法检查、锁文件和 Git 差异检查通过。
确认模拟已结束后在原端口重启控制台，HTTP 200 且启动接口返回六档。未决科学基准与授权无变化。

## 2026-12-13 · TMD 原生 Dropout 按点批量推理

分支 `codex/tmd-long-gaps`，基线 `5f040e6`，保留已有开发计划文档移动。
运行时与适配器启用[批量采样 v2](MODEL_VALIDATION.md#tmd_resnetmodel)，记录 32,768 行上限。
新旧随机序列不同，v1 保留用于对照。新增 9 项离线测试修复前失败，覆盖 10/30/60 个成员、
位置顺序、尾批、播种及调用次数。全量 `.venv/bin/python -m pytest -q` 605 通过、16 警告。
`uv lock --check`、Ruff 检查及格式、`mypy src/thermodensity scripts`、`git diff --check` 通过。

M5 Max，真实权重与合成输入。验收脚本 `benchmark_tmd_resnet.py --repeats 3` 通过原作者
逐次及批量对照、两轮各 64 组分布检验、不同种子与 2,185 个相同点跨子批互异及重放检查。
单点 30 成员中位 1,148 → 154 ms。沿用下节手工剖面，两个独立进程输出均值与总体标准差
逐字节一致。另重复离线 author_features.json 首行，固定种子 0、外块 16,384、30 成员，
预热后各运行至少 5 秒且不少于 3 次。采样内核中位耗时 1,024 点 913 → 122 ms，
16,471 点 2,395 → 1,501 ms。按约 150 ms 间隔读取 IOAccelerator Device Utilization，
去掉首 0.8 秒，整机均值分别 19.6% → 73.8%、51.8% → 85.8%。含其它进程活动，
仅供本机参考，不含驱动与绘图。空闲控制台已原端口重启，HTTP 200。独立基准仍待核验。

## 2026-12-13 · TMD 在 Apple Silicon 上启用 Metal

分支 `codex/tmd-long-gaps`，基线 `de083fa`。保留用户的开发计划文档移动。
原环境 TensorFlow 2.20 仅发现 CPU，隔离加载 Metal 1.2 缺少动态库。
更新 arm64 macOS 的可选依赖及锁文件，按 NumPy 2.0 类型声明补全绘图数组类型与浮点乘数。
运行时记录首层矩阵乘法设备，按块回传成员。新增单测在原代码失败。
Metal 图模式的 64 批 predict 只有一组统计量，原统计验收失败。
改用模型级即时执行后两轮 64 批均互异且通过原容差，详见[模型验证](MODEL_VALIDATION.md#tmd_resnetmodel)。

本机 M5 Max、Python 3.11.18，以真实本地权重和手工合成驱动验证，未使用真实观测。
`scripts/acceptance/benchmark_tmd_resnet.py --repeats 3` 以临时输出通过作者对照、
重放、分块和统计检查，实测 `matmul=GPU:0`。另用两个独立进程分别隐藏和启用 GPU，
以手工 JSON 常量构造 2008-08-08 12:00–13:30 UTC 每分钟、400 km、经度 0°、
纬度间隔 1° 的剖面，91×181 点、种子 0、30 次采样。驱动已解析后第二次调用适配器，
CPU 8.23 秒（进程 CPU 时间 113.81 秒），GPU 1.98 秒（进程 CPU 时间 1.97 秒）。
各自重放一致，跨设备均值、总体标准差最大相对差分别 1.94×10⁻⁶、1.82×10⁻⁵ 以内。
仅供本机性能参考，不含数据库、其它模型和绘图。单点 GPU 调度开销可能超过收益。

`uv lock --check`、`uv pip check`、Ruff 检查和格式、`mypy src/thermodensity scripts`
及 `git diff --check` 通过。离线 `.venv/bin/python -m pytest -q` 596 项通过，
有 pyatmos 弃用及轨迹矩阵运算警告。确认任务完成后重启单个控制台，端口与数据根保持不变，
任务接口响应 HTTP 200。独立科学基准和发布许可仍按[未决问题](OPEN_ISSUES.md)跟踪。

## 2026-12-13 · TMD 长缺测与空历史窗口

分支 `codex/tmd-long-gaps`，基线 `6da5651`。保留原有开发计划文档移动。
先复现 180 分钟上限、历史空窗与历史缺标签问题，再更新筛选、邻域查询、来源校验和结果提示。
验收要求双侧端点、部分窗口有效均值、空窗口可计算、原始观测不变、模拟 UTC 可追溯。
核对作者 API v3 的 dataIO 和 useOB global repeatedly Notebook，算法差异见[模型验证](MODEL_VALIDATION.md#tmd_resnetmodel)。

自动化仅使用离线样本。新增测试在修复前有 3 项失败。修复后 `.venv/bin/python -m pytest -q`
595 通过、0 失败，既有 pyatmos 弃用警告 1 条。Ruff lint/format、mypy、Node 语法及
view-gestures 12 组检查通过。用隔离网格记录验证提示含六量、UTC，无插值时隐藏。

真实权重、既有 OMNI 数据库临时副本、关闭同步，未写用户原库。旧版复现模型 UTC
2024-05-09 22:48 当前 Bx 超出搜索上限、2024-05-10 12:00 第三历史窗 180 个填充值。
新版两个时刻 400 km、经纬度 0° 均成功。Bx 双侧观测为 05-09 22:38 和 05-10 07:47 UTC，
跨度 549 分钟。后一个时刻按原 TMD 请求使用 400 km、2°、1024 点分块，
91 × 180 点全部正且有限，密度范围 3.23247e−12 至 9.45334e−12 kg/m³，状态 partial，
Bx 第三、四历史窗标为插值。这里只验证链路，未评估缺测区间的真实物理误差。

## 2026-12-11 · TMD当前缺测显式线性补缺

分支 `feat/tmd-current-linear-fill`，基线`6b56997`，保留用户原文档移动。
计划/最小增量：专属可选缺标签读取→有限双侧端点查找→纯当前线性补缺/历史隔离→
来源与质量记录→离线与真实权重对照→检查、提交及空闲实例加载。
验收要求原生OMNI1min、双侧最近有效端点、物理量线性权重、逐参数独立、原始记录不改，
历史仅筛原始异常后均值，默认不因可补的坏当前值终止整组。

新增`drivers/tmd_current.py`复用Reader查库/同步和来源裁剪。原有Reader默认严格不变，
只有TMD六量允许缺标签交纯窗口层审查；当前缺标签可补，非当前历史缺标签仍拒绝。
补充邻域先本地、再遵从全局同步开关按1/5/30/180分钟扩展，每侧上限180分钟；
现有有效当前值不触发额外查邻域，已存坏分钟不反复下，缺少双侧不外推。

`screening.py` v2在原物理单位只补当前，既不回写也不把补值用作后续端点/历史；
保存逐点端点UTC/值/权重/跨度/补值/质量和原来源URL/哈希/修订。派生源为Studio、
derived/interpolated/filled，驱动partial。模型选项current_gap默认linear，可选error。
Resolver只认可已授权的TMD Database六量当前派生来源，不全局打开插值；原始端点及历史
插值/预测/stale等限制仍逐源校验。UI与警告披露规则、补缺量，文档同步。

只读用户既有OMNI+隔离Service+项目真实权重：12:04缺测点已成功补齐，
密度/标准差与等价Manual逐位相等；连续6分钟组全部完成。原始用户数据和历史未改，
本次无实时下载；补缺仍是近似，不将其误差计入MC Dropout标准差。
[验收与证据](ACCEPTANCE.md#tmd当前分钟线性补缺)。

最终 `.venv/bin/pytest -q`：594通过、0失败（140.25 s），仅既有pyatmos弃用警告。
Ruff lint/format、mypy153源文件、pre-commit、105包锁检查与sdist/wheel构建通过，
wheel内已核对新增端点读取模块。自动化只用离线fixture/mock，真实归档smoke单列。


## 2026-12-11 · TMD当前分钟缺测与覆盖图诊断

分支 `fix/tmd-missing-minute-diagnostics`，基线 `1bba50b`，保留原有文档移动。
文件计划/验收：只读核对用户失败分钟和官方1min原文，澄清覆盖图计数口径，
错误补足剔除原因/延迟对应UTC，离线回归并提交；不改变科学窗口或补缺规则。

只读查询用户归档HAPI和原始CSV，2024-05-09 12:04 UTC的IMF三分量、SW N/V/T
均为各自fill token；当日实时OMNIWeb `omni_min`同分钟也全为填充值。附近5min有值
不能替代此1min输入。数据覆盖图原本统计已存时间标签，包含fill，且合并已有多分辨率产品，
原“覆盖完整”图例容易误读，已改为存储密度并明示质量/分辨率限制。
缺测报错增加逐原因计数与模型UTC/8分钟延迟。源记录未写入、删除或替换，
[只读实测证据](evidence/tmd_current_fill_2026-12-11.json)与自动化离线测试分离。

`.venv/bin/pytest -q tests/unit/test_tmd_minute_screening.py tests/integration/test_tmd_screened_database.py tests/web/test_console.py tests/web/test_model_driver_defaults.py`：
60通过、0失败，21.63 s。新增源fill原因及延迟UTC错误回归通过；
`node --check`、Ruff lint/format、mypy/pre-commit全通过。本次未重跑全量/构建，
最近全量578通过为上一阶段历史结果。模型仍experimental；当前缺测不能构造合法输入。

## 2026-12-11 · TMD IMF/太阳风逐分钟异常筛选

分支 `fix/tmd-minute-screening`，基线 `6c081c4`，原有文档移动保留。
文件计划/最小增量：带原异常分钟的专属读取→逐参数筛选/前缀和有效均值→来源和逐窗计数→
旧读取/质量回归→真实权重对照与文档。验收为六量只读1min OMNI，异常不参与小时平均分母，
原记录保留，不能用小时/5分钟数据替代，不插值补零或误删真实磁暴峰值。
代码/Git/测试构建均在 `app/`；环境、磁盘、可选后端和模型权重沿用本日核验。

从项目内作者dataIO核实IMF/N/V/T填充值→NaN→nanmean原规则，训练Notebook的输入分布过滤
属于归一化后训练样本选择，不用作逐分钟统计峰值阈值。新筛选算法ID为
`omni_1min_valid_mean_v1`，沿用原适配器宽防错界限，并筛非有限、坏质量和N/V/T非正值。
当前及6个历史窗口均保留，六量独立筛选；有效分母、剔除UTC/原因/原来源与修订进入method JSON，
摘要/最低有效比例进入运行元数据与警告，发生筛选时标partial。当前或整窗无有效点仍拒绝。

通用Reader默认严格不变；TMD六量显式保留已存档坏样本，只同步缺标签或需刷新的stale窗口，
避免反复重下官方填充值；坏数据不写回、不删除。其它质量策略和SYM-H/AE/太阳日值要求不变。

- `.venv/bin/pytest -q`：578通过、0失败，133.14 s，仅1个既有pyatmos弃用警告。
- 新增纯窗口/实际DuckDB测试及原严格Reader/stale回归通过；无实时源进入自动化。
- 真实权重+隔离合成驱动，179/180有效分钟案例与Manual输入的密度均值/标准差逐位一致。
- Ruff lint/format、mypy152源文件、pre-commit、105包锁校验、sdist/wheel构建通过。
- [验收与证据](ACCEPTANCE.md#tmd-1分钟历史样本筛选)。用户数据根、原始记录和权重未改动。


## 2026-12-11 · 修复TMD驱动下载CDAWeb握手超时

分支 `fix/omni-driver-download`，基线 `b70dc78`。保留用户已有的开发计划文档移动。
文件计划为OMNIWeb原HRO备用传输、连接故障结构化标记、同步/驱动读取提前终止、TMD会话复用、
离线回归与真实小窗口smoke。验收是同产品/单位/节律恢复下载，源与缺测可追溯，不反复等待每个缺口。
代码、Git、测试/构建均在 `app/`，平台和Python沿用本日核验，无依赖/权重变动。

读取实际运行日志确认CDAWeb `/hapi/info` 每次25 s、最多3次尝试，失败后仍继续下一分钟缺口。
NASA原HRO说明与表单核查了`omni_min`/`omni_5min`、参数/坐标/单位/填充值及小时查询边界。
增加严格解析的备用传输：仅默认官方HAPI连接失败后切换，原数据URL/字节/哈希/修订归档；
不替换modified/definitive变体、时间平均或填补缺测。一次TMD准备共享客户端和Provider，
避免每个参数重新握手主入口。连接重试耗尽停止剩余缺口并复查覆盖，未访问stale窗口仍标stale。

隔离临时数据库真实1分钟smoke成功（SYM-H覆盖完整），同分钟IMF/太阳风为源填充值，保持missing。
用户原始数据、缓存/结果和代理/DNS均未改动。最新运行任务已由用户取消；部署前再确认无活跃任务。
[实测与15项新增回归](ACCEPTANCE.md#omni-驱动下载故障修复)。

最终 `.venv/bin/pytest -q`：561通过、0失败（126.60 s），仅既有pyatmos弃用警告。
新增专项15项全部通过；Ruff lint/format、mypy151源文件、pre-commit、105包锁校验与
sdist/wheel构建通过。实际控制台任务为cancelled，部署仅针对该闲置实例并沿用原数据根。



## 2026-12-11 · TMD ResNet 默认数据库驱动

分支 `feat/tmd-resnet-database`，基线 `675d399`；原有文档移动未改动。
文件计划为纯UTC窗口函数、专属Database Provider、元数据默认模式及Service/HTTP/CLI/UI入口，
再补离线驱动/实际DuckDB/入口测试、真实权重对照和文档。最小验收为无手工文件即可按UTC
在当前数据库构建全部67列；缺分钟/日值/非法值须停止，源、质量及窗口可追溯。
仍在 `app/` 开发，Python3.11.18、macOS arm64、磁盘与权重沿用本日首轮核验。

新增 `models/drivers/tmd_resnet.py`，通过既有DataService/DatabaseDriverReader和OMNI同步服务
取得1分钟SYM-H、AE、GSM IMF、太阳风和OMNI日F10.7。构建当前+六段57小时均值、IMF/SW
8分钟延迟、太阳居中81日均值；不混用小时数据/GFZ Fobs，不以插值或尾随均值填缺。
按唯一UTC/合并窗口批读，前缀和聚合；源修订、端点、样本数和质量均保留。

`default_driver_mode` 加在ModelMetadata末尾，TMD设Database；Service.calculate、HTTP/CLI
省略模式按元数据解析，UI优先选择该默认值，显式Manual和其它模型默认保持原行为。
太阳准备Notebook复制到模型内并登记指纹。其输入文本未注明产品，明确采用现有OMNI
1 AU调整日值并保留训练来源待核警告；精确UTC取代原代码的浮点DOY补偿，末6秒不纳入
未来分钟，理由见决策。仍experimental，未开放Automatic或完整轨道传播。

- `.venv/bin/pytest -q`：546通过、0失败，121.62 s，仅1个既有pyatmos弃用警告。
- 新增离线/集成覆盖真实DuckDB、缺分钟/太阳端点、质量、取消、跨年/闰日、末秒、空间复用、
  Service/HTTP/CLI默认，普通测试不加载真实权重、不访问外网。
- 手动模型环境：真实权重+隔离数据库合成驱动，数据库/手工结果逐位相等，均值
  1.6466484824816386e−12、标准差8.615624349213708e−14 kg/m³；默认点算走Database。
- 最终专项36项通过；Ruff lint/format、mypy150源文件、pre-commit钩子、105包锁校验、
  JS语法、sdist/wheel构建通过。资产与差异检查均通过。
- [验收与证据](ACCEPTANCE.md#tmd-resnet-数据库默认驱动)。未修改用户数据库、研究原件或既有文档移动。


## 2026-12-11 · TMD ResNet 手工真实权重与轨道单点批量实测

分支 `feat/tmd-resnet-manual`，基线 `08e812b`。开始时已有用户的
`docs/DEVELOPMENT_PLAN.md` 删除和 `docs/DEVELOPMENT_PLAN/V3.md` 未跟踪移动，原样保留。
全部开发、Git、测试、构建在 `app/`；本机 arm64、Python 3.11.18、可用空间约 1.1 TiB。
计划/最小增量为模型子包及本地资产→Manual Service 和均值/标准差→同掩码批量基准；
验收要求真实 HDF5、原作者逐列/统计对照、数值等价及独立计时，不依赖根研究目录。
作者本轮明确授权本地复制/接入/测试，分发与独立科学验证不据此关闭。

已复制代码、两个参考 Notebook 和 108,111,384 字节权重到模型子包，SHA-256 与 V4 一致。
代码参考只规范行尾空白并保留源/副本指纹；Notebook/权重本地忽略。可选后端锁为 TF 2.20.0 / tf-keras 2.20.1。
直接加载原图，不改权重；Manual 仅限 300–460 km，保持 experimental；错误单位/窗口/宽度/
非正对数输入拒绝。默认 30 次、种子0；结果含总体标准差及运行配置，贯通哈希/缓存回读/
NetCDF/表格/下载，兼容旧文件。随机网格的缓存复用暂停，完整轨道能力继续关闭。

真实手工单点均值/标准差为 2.3013148864110313e−12 / 1.231030683457419e−13 kg/m³，
原作者同序列结果通过预设容差。两位置同掩码串行/整批/尾批、精确重放、pilot/holdout
分布对照均通过。最终独占性能测试中 K=10/30/60 的整批中位为 2.474/3.107/3.966 ms，
相对同掩码逐成员约 9.17/15.12/21.34×；非完整轨道性能结论。
[详细验收](ACCEPTANCE.md#tmd-resnet-手工单点与批量采样) ·
[完整实测 JSON](evidence/tmd_resnet_manual_2026-12-11.json)。

验证记录：

- 初轮 `.venv/bin/pytest -q`：524 通过；补齐 fixture/导出/历史检查后，
  最终 `pytest --cov=thermodensity --cov-report=term-missing -q`：527 通过、0失败，
  覆盖率91%，156.11 s；仅1个既有 pyatmos/pkg_resources 弃用警告。TMD专项18项通过。
- 真实权重脚本：本机 CPU、每条计时路径 12 轮；不发网络请求，Service 使用临时数据根。
- `uv lock --check`：105 包解析通过；Ruff lint/format、mypy（149 源文件）、
  pre-commit全钩子、`git diff --cached --check`通过；13处新增文档链接/锚点有效。
- `python -m build --no-isolation --outdir <临时目录>`：sdist/wheel均成功；
  6项本地资产尺寸/哈希校验通过、无软链接，模型注册不导入TensorFlow。
- 未修改用户数据库、历史缓存/导出、研究原件或既有文档移动；未推送/发布。


## 2026-12-11 · V4 轨道单点批量 Dropout 可行性

只读核对随附 HDF5 的 7 个 Dropout 节点与 DOP853 的阶段求值入口。
同层宽合成网络以相同掩码比较 30 次单行与一次 30 行计算，最大绝对差约 9.1×10⁻⁶，
12 轮中位耗时分别为 8.13 和 1.42 ms。实验使用随机权重，真实模型传播性能待测。
[V4 方案](DEVELOPMENT_PLAN/V4.md) 增加两种组批方式、任务内掩码策略及验收对照。

## 2026-12-11 · TMD_ResNetModel V4 接入方案

基线 `f890502`。对照作者的 67 列 noDaily 模型、项目注册入口、Manual 与 OMNI Provider、
网格结果装配和缓存签名，编写 [V4 接入方案](DEVELOPMENT_PLAN/V4.md)。
方案选择模型子包，规定原代码复用位置、时标、物理单位、随机推理与独立验收方法。
本次检查计划中的相对链接与章节锚点、源文件及 HDF5 指纹，另查文档空白差异。
交付范围为设计，真实权重推理、独立基准及适用范围核定列入后续阶段。

## 2026-12-11 · 修复近100点误用抽稀样本造成的断续

分支 `fix/orbit-recent-raw-samples`，基线 `19f673a`；开始时工作区干净。
macOS、项目 Python 3.11.18、磁盘可用约1.1 TiB，全部开发与 Git 操作在 `app/`。
文件计划：比较窗口 Service、单轨原始窗口查询、两类地面/三维渲染及公共请求加载器、
离线/HTTP 回归与说明。验收条件是窗口使用最多100个连续原始样本，不能以分析抽稀点
跨接轨道或靠放宽稀疏阈值掩盖问题；真实缺测、参考时间缺口及地图跨界仍断线。
最小增量依次为原始窗口读取、前端取样替换、稀疏显示游标回归和浏览器长轨道复现。

根因是上一版窗口从全时段标量极值抽稀后的 `columns` 取100点，并以原始采样适用的
周期/30阈值断线。48 h合成恒密度轨道的原始输出为60 s，共2881点；模拟间比较仅保留
1131个分析点，最大间隔900 s；单条参考仅562点、最大1260 s，均超过185.121 s阈值。
此前测试用等间隔显示节点，覆盖了点数却未覆盖真实抽稀后的间隔，因而未检出该问题。

比较 Job 现在保留一份工作区内的原始共同 UTC 轨迹窗口快照，以临时ID查询；显示游标
先映射回原始共同索引，再返回最多100行。数据不重复塞入比较 JSON，不调用模型、不
修改原科学文件。单轨同步增加从保存文件按游标读取连续100点的只读查询，ITRS/GCRS
均使用该窗口，二体预览直接用原始节点。原始不足100点时全取，开头向后补齐。
前端两种图共享窗口读取，合并快速游标请求，最多缓存8个窗口；过期ID/非法游标/删除
来源报错，读取失败不回退至抽稀点，迟到响应和已销毁视图不得回写。保留原稀疏阈值、
真实缺测、日期变更线和极区断线，完整轨道图、统计、来源及科学导出保持原口径。

| 检查 | 本次结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m "not native_model"` | 482通过、0失败、27取消选择，110.58 s |
| 最后 `pytest -q tests/orbit tests/web/test_orbit.py -m "not native_model"` | 126通过、0失败，33.29 s |
| 五份 Node 检查 | orbit-earth 10、orbit-plots 16、orbit-comparison 15、orbit-comparison-3d 8、orbit-ui 12组通过 |
| 回归重点 | 1 s原始点在分析抽稀后最大间隔超过稀疏阈值，读取仍是连续100原始点；仅2个显示节点仍绘制99条三维连接；真实600 s参考缺口仍保留；过期ID、非法时间、快速请求/迟到响应/销毁及读取错误覆盖 |
| 质量与构建 | Ruff lint/format、mypy、75包锁校验、JS语法、`git diff --check`及sdist/wheel通过 |
| 隔离浏览器 | 模拟间、单条/双条synthetic参考及单轨窗口均为原始2782–2881/2881的100点；地面98条连接、2段，仅在日期变更线断开；三维目视为完整弧段；起点1–100、快速End→Home正确，error日志为空 |

本次只用临时数据根和合成恒密度/参考，未改用户数据库、原始结果、历史归档或依赖。
使用既有临时uv执行钩子/锁校验，验收后关闭测试服务器和页面。复核OPEN_ISSUES：
本次为取样与显示缺陷修复，不增加真实观测、原生模型、EOP、平台或发布精度结论。

## 2026-12-11 · 三维比较、经纬分离读数与100点窗口

分支 `feat/orbit-comparison-3d-windows`，基线 `f8c1b44`；开始时工作区干净。
macOS、项目 Python 3.11.18、可用磁盘约1.1 TiB；全部开发与 Git 操作在 `app/`。
文件计划：比较 Service 的地固位置/完整三维显示路径、独立三维渲染器、比较交互及生命周期、
对应几何/Node/HTTP 测试和文档。验收条件：经纬分离不能被坐标舍入掩盖，三种比较范围
均有真实高度的三维图，两种图独立选择全部/近100个显示点，断线、统计和来源保持正确。
最小增量依次为 WGS84→ITRS 与显示路径、前端窗口与三维视图、离线回归和实际 WebGL 验收。

### 经纬分离核查

用隔离合成5 h、89°恒密度对照（4e−12与4e−11 kg/m³，非观测）复核：终点经差
−0.007379199°、纬差0.189975299°，三维距离22542.610 m；完整区间最大绝对经差
6.636127536°（极区经度敏感）、纬差0.189975299°。原服务已有非零差值，完整路径叠加与
六位有效数字坐标可能掩盖同 UTC 分离。页面改为8位小数坐标并直接显示当前差值/距离与
完整样本角差极值；不修改传播器，不把合成数值视为用户所选记录的结果。

### 三维比较与显示窗口

服务用 ERFA 将保存的 WGS84 经纬高转为 ITRS 米制 xyz，参考不需要速度；完整路径在标量
抽稀前独立生成，最大10 m弦距、仅保留原始顶点、缺测及稀疏分段，长轨迹分块限制简化工作量。
前端新增等比例三维图、离线自然色地球/海岸线/经纬标签、A/B/参考颜色、同 UTC 连线、旋转/
缩放与显隐。地面及三维图分别选全部/近100个显示点，开头向后补齐、途中/终点向前取100点；
短结果全部显示。默认全部路径使用完整共同样本独立几何，近100点使用比较显示节点，
不改变完整统计或科学导出。缺测/稀疏处分段，地面另保留极区及日期变更线断线。
改名重绘保留窗口/相机；离开页面、切换工作区、重算或删除引用时释放纹理、几何、标签、
动画、ResizeObserver 和 WebGL，迟到回调不恢复旧场景，加载失败可重试。

### 本次验证

| 检查 | 本次结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m "not native_model"` | 480通过、0失败、27取消选择，113.28 s |
| 最后 `pytest -q tests/orbit tests/web/test_orbit.py -m "not native_model"` | 124通过、0失败，32.76 s |
| 五份 Node 离线脚本 | orbit-earth 10、orbit-plots 16、orbit-comparison 13、orbit-comparison-3d 8、orbit-ui 12组通过；Three.js既有弃用提示保留 |
| pre-commit / `uv lock --check` / JS语法 / `git diff --check` | Ruff lint/format、mypy通过，75包锁定不变 |
| `python -m build --no-isolation --outdir <临时目录>` | sdist/wheel成功 |
| 隔离浏览器 | 真实WebGL加载；三种范围、旋转/缩放/显隐、窗口独立、起点1–100及终点118–217的100个地图点通过；离开/返回画布数0/1，1280/700/440 px无横向溢出，error日志为空 |

仅用合成轨道/参考、临时数据根与测试服务器，未改用户数据库或历史制品，验收后关闭页面
和服务器。沿用系统临时目录已有uv执行质量钩子，未改依赖。复核OPEN_ISSUES：真实观测、
原生V06/V07、完整EOP、目标平台和发布权利事项无新结论，保留原状态，不创建正式标签。

## 2026-12-11 · 轨道比较物理量与地面轨迹

分支 `feat/orbit-comparison-quantities-tracks`，基线 `e326e01`，开始时工作区干净；
macOS、项目 Python 3.11.18、磁盘可用约 1.1 TiB。源码、Git、测试与构建均在 `app/`。
文件计划为比较 Service 与绘图 JS/CSS、通用地面底图、对应离线/HTTP 回归和需求/契约/指南。
验收条件是与分析面板一致的多选方式、不含空间环境驱动、各量单位/缺测正确、地面图涵盖
模拟间及单条/两条参考评估，且地图不使用标量抽稀点跨接轨迹。最小增量依次为服务字段、
选择栏与地图、离线测试和隔离浏览器验收。

完成内容：服务统一提供 28 项物理量目录，读取完整保存数据并生成 A/B 叠加、差值、密度比
和全共同样本统计；周期角采用最短有符号差并保留跨界断线，旧可选字段和奇异角留空。
3 项逐圈统计复用派生缓存，只保留共同区间内完整圈，保留各自圈中点 UTC，不相减；
响应记录转换后的横轴 epoch/秒数偏移。比较物理量常驻左栏，窄屏折叠为上下布局。
地面路径在标量抽稀前按全部共同节点分别生成，保留日期变更线、极区和稀疏分段；
地图复用离线底图/经纬网，支持不同颜色/线型、显隐、放大/缩小、全球视图及点击/UTC 游标
联动，单条参考不重复 B。图例、来源、哈希及完整统计随 JSON 保留。

| 检查 | 本次结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m "not native_model"` | 478 通过、0 失败、27 取消选择，112.35 s |
| 最后 `pytest -q tests/orbit tests/web/test_orbit.py -m "not native_model"` | 122 通过、0 失败，31.97 s |
| 四份 Node 离线脚本 | orbit-earth 10、orbit-plots 16、orbit-comparison 10、orbit-ui 12 组通过；沿用 Three.js 弃用提示 |
| `pre-commit run --all-files` | Ruff lint、format、mypy 全部通过 |
| `uv lock --check` / JS 语法 / `git diff --check` | 通过，75 包锁定不变 |
| `python -m build --no-isolation --outdir <临时目录>` | sdist/wheel 成功 |
| 隔离浏览器 | 5 h、89°、301 个原始节点的两条合成恒密度轨道；模拟间 64 项、单条参考 35 项、双条参考 68 项；逐圈各 2 个完整圈点；选量/显隐/缩放/UTC 联动正常，1440/700/440 px 无横向溢出，error 日志为空 |

本轮沿用系统临时目录已有的 uv 0.13.13 执行钩子与锁校验，未改依赖。试验使用临时数据根
和显式合成参考，验证后关闭测试服务器/页面；未改用户数据库、原始结果或历史归档。
复核 OPEN_ISSUES：本轮只扩展已保存轨道的比较与显示，真实参考精度、V06/V07、完整 EOP、
目标平台和发布权利无新结论，仍保持原状态，不创建正式标签。

## 2026-12-11 · 轨道演化比较交互重做

用户批准执行前一轮设计计划。分支 `feat/orbit-comparison-workflow`，基线 `d5a4372`；
开始时工作区干净。macOS、项目 Python 3.11.18，磁盘可用约 1.1 TiB。源码、Git 与验证
均在 `app/`，未修改用户数据根、历史档案或数据库。文件计划：轨道 HTML/CSS、交互与
比较绘图、通用绘图颜色、全局 Job 状态接入、下载入口、离线 JS 用例及需求/契约/指南。
最小增量依次为输入与状态、结果分组/独立游标、离线与浏览器验证。

### 完成范围

- 模拟间比较与参考评估分段切换，参考可选单条或两条；卡片展示保存记录的名称、模型、
  实际 UTC 与状态，独立刷新与交换。单条内部复用 A ID，但展示不重复 B 或 A−B 指标。
- 统一主按钮、进度、按任务 ID 取消、失败重试、忙碌禁用。输入变化标记上次结果失效、
  禁止导出，源记录删除或工作区切换清理；迟到任务不可覆盖当前选择。
- 默认三张演化图/两张参考残差图，其余按组选看；完整统计、控制条件与来源分别展开，
  取消 300px 嵌套滚动。独立 UTC 滑块、前后点及曲线点击联动，选图/改名保留游标。
  A/B/参考颜色固定、图例使用模拟名；比较页隐藏单轨播放器、样本、复制/导出按钮。
- 无阻力生成显式选择冻结请求来源，完成后手动用于 A/B，不自动打开为单轨当前结果；
  保留部分结果提示和跨工作区防护。JSON 保留服务的全部统计并标注评估范围。

### 本次验证

| 检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m "not native_model"` | 476 通过、0 失败、27 取消选择，105.24 s |
| 四份 Node 离线脚本 | orbit-earth 10 项、orbit-plots 16 组、orbit-comparison 7 组、orbit-ui 12 组通过 |
| 前端 `node --check` / `git diff --check` | 通过 |
| `pre-commit run --all-files` | Ruff lint、Ruff format、mypy 全部通过 |
| `uv lock --check` | 75 包锁定一致 |
| `python -m build --no-isolation --outdir <临时目录>` | sdist 与 wheel 成功 |
| 浏览器人工检查 | 隔离的合成恒密度 A/B、单条/两条合成参考、JSON 导出、辅助轨道生成/填入、选图/游标与失效状态通过；1440px/700px/440px 核对无横向溢出，无脚本错误 |

环境说明：系统 PATH 没有 uv，在系统临时目录从已缓存的官方 PyPI wheel 安装 uv 0.13.13，
仅用于既有质量钩子及锁校验，未修改项目依赖或虚拟环境。浏览器本轮仅使用合成样本，
沿用 Three.js 既有弃用提示。复核 OPEN_ISSUES：原生模型、真实参考精度、完整 EOP、
目标平台与发布权利事项无变化，仍保持 experimental。

## 2026-12-10 · 固定 3.1.1 并整合 main

用户授权固定版本、合并 main 并同步 GitHub。开始时工作区干净，分支
`fix/orbit-display-and-saved-averages` 为 `4809038`；本地 main 与 origin/main
均为 `6ee898d`，当前分支比 main 多三个开发提交。建立 `release/3.1.1`
统一纳入模拟命名/回收站、轨道演化比较和显示/逐圈缓存修复。

文件计划为 pyproject.toml、uv.lock、README、SECURITY、CHANGELOG 与验收文档。
验收要求：元数据、锁文件、安装后运行时和三个 CLI 均为 3.1.1；完整非原生
离线回归、前端检查、质量钩子和临时目录构建通过；审查差异后快进合并 main，
正常推送 origin/main 并核对远端提交。所有源码、Git 和验证操作均在 app/。

复核 OPEN_ISSUES：本轮仅固定和整合现有开发基线，既有原生模型、真实轨道、
完整 EOP、目标平台与第三方权利事项无变化。保留 experimental 与既有发布
门槛，不创建正式标签；不修改用户配置、数据库、缓存和科学结果。

### 本次验证

| 检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m "not native_model"` | 476 通过、0 失败、27 取消选择，107.63 s；不计为原生模型验证 |
| `pre-commit run --all-files` | Ruff lint、Ruff format、mypy 全部通过 |
| 四份 Node 离线脚本 | orbit-earth、orbit-plots、orbit-comparison、orbit-ui 全部通过；保留 Three.js 既有弃用提示 |
| 五份前端脚本 `node --check` | app、orbit、orbit-earth、orbit-plots、orbit-comparison 全部通过 |
| `uv lock --check` / `uv sync --locked --offline` | 75 包锁定一致；只修改项目锁定版本，依赖解析未变 |
| 运行时与三个 CLI `--version` | 全部为 3.1.1 |
| `python -m build --no-isolation --outdir <临时目录>` | sdist 和从 sdist 构建的 wheel 成功，两个包元数据均为 3.1.1 |
| `git diff --check` | 通过 |

环境说明：锁定同步移除了原先额外安装在项目虚拟环境内的 uv，首次质量钩子因此
无法启动；在系统临时目录用缓存 wheel 安装 uv 0.13.13 并补入工具 PATH 后，
三项钩子重跑全部通过。未修改质量规则或业务代码。本轮未重复浏览器人工验收，
相关界面证据沿用下方三个开发增量的历史记录。

## 2026-12-10 · 轨道显示窗口、逐圈统计缓存与按日命名

分支 `fix/orbit-display-and-saved-averages`，基线 `e158286`；开始时工作区干净。
macOS、项目 Python 3.11.18，磁盘可用约1.1 TiB。仅在当前 `app/` 修改和验证。
文件计划：轨道 JS/HTML 与绘图控制器、逐圈分析 Service、命名 Repository/迁移，
对应离线回归、字段契约及使用说明。最小增量依次为窗口修复、缓存/任务恢复、按日计数。

### 三维轨道近100点切换

根因是游标初始为0时旧窗口取 [0,1)，无法形成轨迹线，并且旧计算在后续会取101点。
共享窗口函数精确取最多100点，前序不足时向后补齐；验证起点、中间、末点、短结果、
全部与仅卫星模式。浏览器使用1441点的合成恒密度轨道，确认起点短窗口与旋转后的轨迹。

### 地面轨迹显示选项

新增独立全部/近100点窗口。全部模式保留完整原始投影路径；近100点取显示样本，
样本点始终可见，跨日界线、极区和时间稀疏处断线，避免大斜线。仅更新路径/样本，
不重建底图。Node 验证点数、路径切换、游标、断线与底图复用；浏览器切换时路径
节点数为100与1055（完整模式包含独立投影简化及分段）。

### 逐圈平均缺失检查、修复与储存评估

原实现只在内存保留均值，打开结果会清空；任务忙碌时自动读取直接返回且不再继续。
旧任务回调还可能清掉新请求的 pending 状态。现在任务忙碌时排队，结束自动读取；
任务 ID、run ID、工作区代次共同保护迟到结果。勾选/再选记录会读取统计；显式按钮重算。
首次读取后保存独立来源/版本/内容哈希绑定的原子缓存；缺失/损坏/失配自动重建，
不调用密度模型或传播器，不改写原制品。覆盖重开 Service、强制重算、损坏/错误来源、
旧无缓存结果与科学文件哈希失配拒读。下载和ZIP使用相同统计口径。

隔离根中一日合成400 km轨道、60 s输出、1441样本、16统计行（15完整圈）：
trajectory.nc 为882999 B，缓存9344 B（9.125 KiB），逻辑文件开销1.0582%。
按此日样本线性估计一年约3.3 MiB，每圈增量约0.5 KiB外加固定来源/单位说明；
体量小，采用首次计算后持久缓存。原科学文件SHA-256保持一致。
浏览器三项逐圈量均出图，读取到15个完整圈；控制台error日志为空。

### 默认日期与三位组序号

默认 `RunYYYYMMDDNNN`，如 `Run20261210001`，序号至少三位，1000不截断。
日期取任务开始时本地日，自定义名和保存的部分结果计组数。schema v9创建台账
回填现有索引，改名/恢复不重复计数，彻底删除仍保留最小创建记录；次日归001。
v8升级前已彻底删除的运行没有原创建时刻，不能追溯所属日，契约明确此限制。
页面运行前刷新自动名称，保留用户自定义名称。测试涵盖默认/自定义、跨日、删除、
恢复幂等、旧schema迁移与超过999组。

### 本次验证

- `.venv/bin/python -m pytest -q -m "not native_model"`：474通过、0失败、27取消选择。
- 最终相关回归：`tests/web/test_orbit_names_and_purge.py tests/orbit/test_analysis.py` 21通过，
  `tests/web/test_orbit.py` 7通过；包含随后补齐的999→1000序号与HTTP强制重算参数。
- Node：orbit-plots 16组、orbit-ui 6组、orbit-earth 10组、orbit-comparison 3组检查通过。
  app/orbit/orbit-plots脚本语法检查通过；Three.js既有弃用提示保留。
- Ruff lint/format、mypy（143个源/脚本文件）及最终pre-commit三项通过；`uv lock --check`
  锁定75包不变；`git diff --check`通过。初始shell缺少uv，临时目录安装CLI后重跑钩子通过，
  未改项目依赖或用户全局环境。
- 最终sdist/wheel在临时目录构建成功，应用仍为3.1.0开发基线。
- 浏览器验证使用隔离根，三维起点短窗口可见轨迹；地面全部/近100点可切换；三项逐圈
  均值出图，显示15个完整圈，控制台error日志为空。测试页面和服务已关闭。

全部试验使用临时数据根与合成输入，未改用户数据库/历史结果。
复核OPEN_ISSUES：不新增原生模型、真实轨道或发布权利结论，既有V06/V07等未决项不变。


## 2026-12-10 · 轨道记录选择、轨道演化比较与经纬度分析

分支 `feat/orbit-evolution-comparison`，基线 `303b334`；起始工作区干净。
按当前 `app/` 开发，不读取或并入历史归档。文件计划为 OrbitService/独立只读比较
Service、轨道 HTML/JS/CSS、离线 Python/Node/HTTP 回归及对应科学契约和使用说明。
验收按以下三项分别核对；传播器、密度内核及原科学文件不改写。

### 三个视图的模拟记录选择

三维轨迹、地面轨迹、轨道分析顶部增加结果选择器及刷新按钮，共享当前保存记录；
切换清理旧地球资源、地图控制器和逐圈/环境分析缓存，保留物理量勾选。历史按 500
条分页读取，不再仅展示前 100 条。工作区代次和请求序号拒绝迟到响应，删除或切换
工作区会清理引用。Node 模拟 501 条历史、快速交叉请求及删除/工作区生命周期。

### 轨道演化比较与参考评估

将原方案比较的 JSON 展示改为轨道演化曲线与指标表：A/B 高度、经度、纬度和沿轨
密度叠加，三维分离、高度/最短经度/纬度/半长轴差及 B 定义的 RTN。控制条件逐项
核对，保留各运行科学警告；异条件、相同记录、部分结果和单个共同 UTC 均说明。
精确共同 UTC 的全量有效样本先做统计，再生成端点/极值显示抽稀及断线；统计列含
有效样本、均值/偏差、RMSE、最大绝对值与共同终点值。改名同步比较标题，修改选择
使旧比较失效，失败/取消退出“正在比较”提示。既有同轨密度 API 保留兼容。

参考 CSV 显式要求 WGS84 经纬度/椭球高、带时区的 UTC、来源/版本/精度说明及
实测/数值/合成用途。后台限制 UTF-8/2 MiB、严格列/坐标/有限值/时间顺序；不自动
猜单位、填补、插值或外推。两模拟与参考使用同一组三方共同 UTC，分别计算地理坐标
残差和 WGS84 地固三维距离，保留来源及原字节 SHA-256。来源/观测属性仅为用户声明，
不独立认证，不把残差直接当成密度模型误差。模板仅含表头，参考文件只用于任务。

### 轨道分析的卫星经纬度

增加经度（东正）和纬度（北正）复选物理量，单位为度，复用独立纵轴、真实 UTC、
多图游标/点击联动，经度跨 ±180° 断线。Node 验证跨日界线、当前点值、多量叠加及
比较图的来源转义、非观测标记、缺测值和共享游标。

### 本次验证证据

新增 15 项 Python 测试，以隔离工作区和合成离线轨道验证全量统计/极值、最短经度差、
控制条件、来源哈希、时区等价、无共同点、取消/自身比较、导入错误及原文件保全。
三维参考距离另以赤道同经线高度差 1000 m、对跖点直径独立核对。
HTTP 回归同时检查新资源、三个记录入口及参考评估的任务/JSON 结果。

隔离浏览器使用 2 小时、4e-12 / 8e-12 kg/m³ 的两条合成恒密度轨道，不读取用户数据。
实测三维记录打开、地面/分析切换记录、经纬度勾选、12 张演化图及游标联动；再上传
明确为 synthetic 的参考 CSV，得到 16 张图及两组参考残差。121 个共同点，较大密度
轨道相对另一条的末端空间距离约 385.984 m；参考复制自其中一条，该条参考残差为零。
这仅验证功能，非真实模型/星历精度证据。浏览器 error 日志为空，窄屏面板可独立滚动。

| 检查 | 结果 |
| --- | --- |
| 轨道/HTTP/命名与删除专项（中间增量） | 124 通过、0 失败 |
| 完整非原生离线套件（最终复验） | `pytest -q -m 'not native_model'`：472 通过、0 失败、27 取消选择，103.07 s |
| Node 地球 / 绘图 / 比较 / UI 生命周期 | 10 / 14 / 3 / 5 组通过 |
| Ruff lint / format、mypy | 通过，226 个 Python 文件格式、143 个源/脚本文件 |
| uv 锁校验、pre-commit、sdist / wheel | 全部通过，临时目录构建 3.1.0 源码包及 wheel |
| 文档链接/锚点及 git diff --check | 243 个本地链接/标题锚点及差异检查通过 |

复核并更新 OPEN_ISSUES：参考轨道导入已提供开发能力，但真实星历、有精度说明的观测、
原生双模型沿轨、完整 EOP 和平台验收缺口继续保留。版本保持 3.1.0，未创建正式标签。

## 2026-12-10 · 轨道模拟命名、历史改名与回收站彻底删除

分支 `feat/orbit-names-trash-purge`，基线 `6ee898d`；开始时 main 干净。
实施范围为轨道请求/展示、OrbitService/Store/Repository、导出和下载、结果生命周期、
schema 迁移及控制台。文件计划和验收为：名称可输入/修改，默认按全量历史递增，
组合存储名包含实际 UTC 起止、模型及完成标签，旧 UUID 结果可打开；彻底删除须
确认并限回收站选择，共享/根外文件受保护，取消及失败可回滚，旧科学文件哈希保全。

### 命名与历史

- 将名称输入移到模板选择之后，默认 Run1、Run2 等；编号由数据库的全量轨道记录
  和已清除墓碑计数生成，包含回收站历史，不受 100 条界面分页影响，也不因彻底
  删除而复用。自定义名不随模板、高度或历史刷新被覆盖，未应用的配置 JSON 保留。
- 数据与历史页增加所选历史名称输入与保存按钮，历史/比较选择及已打开结果同步
  改名。创建名和展示名分开：原 request.json、manifest.json、trajectory.nc 和全部
  科学文件字节不变，display.json 保存可变展示名；索引可从文件恢复最新名称。
- 新结果目录为 storage_name 加 UUID，ZIP 为同一组合名加导出 UUID。
  storage_name 使用安全模拟名、实际起止 UTC、模型名和完成标签，关闭阻力时
  明确未计算密度。保留完整 1–200 字符展示名，文件名按字节截短并移除非法字符。
  原 UUID 目录继续可读，只有用户主动改名时才调整目录，未批量迁移旧数据。
- 名称修改校验空白/控制字符并持工作区锁，文件或索引更新失败回滚；后续复制与
  下载使用当前名称，原输入仍可追溯。历史已生成的 ZIP 不追写。

### 彻底删除

- 两个结果回收站都增加红色「彻底删除所选 · 不可恢复」，一次至多 100 条同类
  记录，二次确认后通过 result_purge Job 执行；API 同样要求明确确认标记。
- 先核对整批回收站 ID，再收集受管目录和文件。共享缓存、已登记制品和完整下载包
  在最后引用删除前保留；源运行的扰动文件随源运行清理，其他源运行的独立扰动保留。
  原始观测、根外文件、备份和用户下载到其他位置的副本不参与清理；损坏且无法关联
  的下载包不猜测删除并告警。符号链接和工作区越界路径拒绝。
- 所有文件先同卷移动到 .result-purge 私有暂存，提交前取消/故障回滚所有移动及
  数据库变更，提交后删除暂存。提交后清理失败保留告警并在重开工作区时重试；
  启动先处理暂存，再恢复轨道索引，避免误恢复已删除记录。
- schema v8 新增 result_purges 最小墓碑。轨道索引物理删除；DuckDB 不支持在同一
  事务删除子行后删除受外键约束的模型父行，因此模型保留必需索引身份但清空重放、
  输出和输入证据，所有业务读取隐藏该记录。没有削弱原数据库外键约束。
  内存结果组彻底移除，恢复及重复移入回收站均拒绝已清除的 ID。

### 验证与边界

新增 `tests/web/test_orbit_names_and_purge.py` 七项离线测试，使用独立临时根，覆盖
默认编号/自定义名、旧目录兼容、改名原字节保全和重建、ZIP 名称及原输入、确认与
只删回收站限制、目录/导出清理、拒绝恢复、共享缓存/下载包的最后引用、提交失败、
开始前与移动后取消、清理重试、未提交中断恢复、符号链接以及 v7→v8 历史保全。

既有轨道/HTTP/数据库专项先运行 115 通过；新增专项最终 7 通过、0 失败。
完整非原生离线套件曾两次完成 455 / 457 通过、0 失败、27 取消选择，最后的
共享包清理收紧另经专项验证；最终交付复验结果记录于下表。

隔离浏览器预置两条合成历史（一条在回收站）：默认 Run3，输入自定义名后切换
近极轨模板名称保留；历史改名更新列表和结果标题，新模拟保持自定义名并保存完整
组合标签。确认弹窗及彻底删除入口可见，合成回收站样本清理后为空；页面控制台
error 日志为空。整个流程只操作本次合成临时工作区，未使用用户数据根或原服务。

复核 OPEN_ISSUES：模型状态、真实源/原生沿轨、平台和正式发布缺口未变化。
本次不改动力学或原生模型，版本保持 3.1.0，本轮功能记在未发布区，不创建正式标签。

| 交付检查 | 本次结果 |
| --- | --- |
| 完整离线 `pytest -q -m 'not native_model'` | 457 通过、0 失败、27 取消选择，98.78 s |
| 随后墓碑读取拦截补强：轨道、HTTP、结果管理、数据库专项 | 122 通过、0 失败，32.37 s |
| 最终命名/删除专项（含可选索引元数据清空） | 7 通过、0 失败 |
| Ruff lint / format、mypy、pre-commit | 全部通过；224 个 Python 文件格式、142 个源/脚本文件 |
| `node tests/js/orbit-earth.cjs` / `orbit-plots.cjs`、三份受影响 JS 语法 | 10 / 12 组及语法检查通过，保留既有 Three.js 弃用提示 |
| sdist / wheel 临时目录构建 | 成功，保持 3.1.0 |
| 文档相对链接/标题锚点、`git diff --check` | 通过 |

最终针对旧拷贝与元数据保全的补强只影响删除/展示路径；上述专项逐项复核。
没有将原生模型的取消选择计为通过，未操作用户真实数据，也未执行真实网络同步。

## 2026-12-10 · 3.1.0 先合并本地 main 再同步 GitHub

用户明确授权合并，并要求先完成本地再同步远端。开始时工作区干净，
本地 main 与 origin/main 均为 `8ca03b5`，修复分支为 `be69158`，领先 17 个提交。
先 `git fetch origin` 确认远端未变化，再在本地执行 `git switch main` 与
`git merge --ff-only codex/physics-audit-3.1.0`，无冲突快进到 `be69158`。
main 设置跟踪 origin/main；随后同步 GitHub，保留全部原始提交，不强制推送。

GitHub 连接器权限调整后，已成功读取并更新用户创建的 PR #1，补齐功能、验证
和未决说明，原 403 已解除。PR：<https://github.com/Soulboy1234/TMD_Stduio/pull/1>。
本次将 SECURITY 的“待合入 main”改为当前 main 基线并补记流程，源代码和依赖
与已测修复分支一致。科学测试沿用同日 `15842ac` 的 **450 通过、0 失败、27 取消选择**，
本次不重跑科学计算；交付核对文档差异、质量钩子、3.1.0 版本与远端 main 提交一致性。
既有原生沿轨和发布验收缺口保持原状，未创建正式标签或 Release，未修改用户数据。

## 2026-12-10 · 3.1.0 GitHub 分支同步

用户明确授权更新 GitHub。推送前工作区干净，远端 main 为 `8ca03b5`，
本地修复分支 `codex/physics-audit-3.1.0` 为 `15842ac`，包含其后 16 个提交。
`git fetch origin` 和 `git diff --check origin/main..HEAD` 通过；
`git push -u origin codex/physics-audit-3.1.0` 成功，网页比较确认 16 个提交、94 个文件。
保留完整历史，未强制推送、改写 main、创建标签或发布 Release。

按贡献流程尝试建立合入 main 的 Pull Request，GitHub 连接器返回 403
Resource not accessible by integration；网页端未登录，未能创建 PR。
代码已在 GitHub 修复分支，main 仍为 2.1.0。对比入口：
<https://github.com/Soulboy1234/TMD_Stduio/compare/main...codex/physics-audit-3.1.0>。
本次只同步提交并补记日志，沿用下节 450 项通过的实测，不重复计算或改动用户数据。

## 2026-12-10 · 3.1.0 物理计算审查与缺陷修复

分支 `codex/physics-audit-3.1.0`，基线 `08be1be`。开始时工作区干净；macOS、
Python 3.11.18，所在卷约 1 TiB 可用。源码、Git、测试和构建均以 app/ 为根；
未读取或改写用户数据库、缓存、原始观测、旧科学制品或 appVersion。

文件计划：核查 models/ 与 drivers/ 的单位/时标/质量，orbit/ 的状态转换、受力、
时间系统和传播边界，以及 orbit_analysis.py 的逐圈均值/下降定义；针对复现的问题
先写回归，再修改 elements.py、events.py、propagation.py、schemas.py。验收为
既有离线物理参考保持原容差、新缺陷用例由失败转通过、全量非原生及质量检查通过，
包/锁文件/三个 CLI 的版本与 3.1.0 一致，并生成可核验的 sdist/wheel。

### 科学逻辑核对

- 中心引力、ITRS 计算再转回 GCRS 的 J2、共转/非共转相对速度、
  `aD=−ρ(Cd A/m)|u|u/2` 的方向与 SI 单位未发现主公式错配。
- 比功使用惯性速度 `vI·aD`，半长轴阻力贡献为其乘 `2a²/μ`。
  新增共转开/关两例验证能量变化、总半长轴变化与求解器累计量一致；容差分别
  为 1e-4 J/kg、1e-4 m。既有 Kepler、J2 长期进动、Orekit 独立软件参考通过。
- 现有 UTC/TAI、闰秒窗口拒绝、ERFA/Astropy 位置/速度、WGS84 高度、
  NRLMSIS 前一日通量/中心均值/20 档 ap、JB2008 太阳时滞与 dTc 取样的
  离线参考和合成路径继续通过。日 Ap 与 3 h ap 分开，AE/SYM-H 只作观测对照。
- 逐圈均值按完整保存样本时间积分，下降量为相邻完整圈均高差；缺测/部分圈不补差。
  这是采样近似，驱动跳变及稀疏输出的影响已有告警；本次没有改动旧结果或统计口径。

### 缺陷与修复

1. 原倾角 `acos(hz/|h|)` 在近赤道丢失有效数字：1e-6° 被算为
   1.478779333e-6°，初值往返约差 0.031 m；更小倾角会归零。改用
   `atan2(|h_xy|,hz)`，顺行/逆行四例的往返位置绝对误差门槛为 1e-7 m。
2. 稠密输出同时触及上下界时按代码顺序先返回下界，即便先穿过上界。
   现在分别定位并按时间选择首个事件；球面快速界限同时包含两端点。
   合成三次多项式先出上界再出下界，独立多项式根与定位的差小于 0.1 ms。
3. 最终端点未采用输入左极限，且浮点阶段转 datetime 时可能提前舍入到端点，
   使端点参数阶跃进入前段积分。合成终点面积阶跃原会在 59.999999 s 以
   Required step size 报错。修复覆盖所有区间右端及舍入情况；结束前保持纯二体，
   三个阻力累计量严格为零，保存的终点参数/瞬时加速度仍为右值。
4. 输出间隔仅检查正值，允许小于微秒或不能用整数微秒表示的间隔，可能保存重复
   UTC 标签。现在拒绝 1e-7 s、2.6e-6 s 等输入，保留合法 1/2 微秒的唯一时间轴。

先运行新增用例，八项缺陷回归按预期失败；四项功/状态及合法时间轴验证通过。
修复后的状态/传播专项共 40 项通过。新增十二项均为解析或合成数值用例，
没有将模拟数据标为观测；未移除测试、跳过失败或放宽既有验收标准。

### 本次实测

| 命令/检查 | 结果 |
| --- | --- |
| 基线 `.venv/bin/python -m pytest -q -m 'not native_model'` | 438 通过、0 失败、27 取消选择，93.71 s |
| 修复后同命令 | **450 通过、0 失败、27 取消选择，96.12 s** |
| `.venv/bin/python -m pytest -q tests/orbit/test_state.py tests/orbit/test_propagation.py` | 40 通过、0 失败 |
| `.venv/bin/ruff check .` / `ruff format --check .` / `mypy src/thermodensity scripts` | 全通过；221 个 Python 文件格式、140 个源/脚本文件类型检查 |
| `PATH` 加入当前 `.venv/bin` 后执行 `pre-commit run --all-files` | Ruff lint、format、mypy 三个钩子通过 |
| `.venv/bin/uv lock --check --offline` | 通过，75 包，依赖版本未变 |
| `node tests/js/orbit-earth.cjs` / `node tests/js/orbit-plots.cjs` | 10 / 12 组通过；保留 Three.js 上游弃用提示 |
| `python -m build --no-isolation --outdir <临时目录>` | sdist 与从 sdist 构建的 wheel 成功，METADATA 为 3.1.0、MIT |
| `thermodensity --version` / `thermodensity-data --version` / `thermodensity-grid --version` | 均为 3.1.0；全套 HTTP 测试同时核对 bootstrap 版本 |
| 修改 Markdown 的相对链接/标题锚点与 `git diff --check` | 通过 |

### 版本与交付范围

按用户要求将本地开发基线记为 3.1.0，同步 pyproject.toml、uv.lock、README、
安全策略和 CHANGELOG；运行时从安装元数据读取。锁文件只有项目版本变化，
锁定的 75 包及模型版本不变。同步后恢复本机原有的 uv/pip/editables 工具版本。
构建位于临时目录，sdist 与 wheel 版本、MIT 元数据均已核对。

复核 OPEN_ISSUES：本次不关闭原生 V06/V07、真实 EOP/轨道精度、Windows、
长期原生性能和第三方发布权利；27 项 native_model 未在本轮执行，不能计为通过。
因此仅记录 3.1.0 本地基线，不创建正式标签或推送。下一阶段应按轨道验证矩阵
补齐获许可的原生沿轨和真实源证据。

## 2026-11-20 · Phase 0 项目初始化

- 环境检查确认 macOS 27.0 arm64、Python 3.11.18、Apple Git 2.54.0，项目所在卷约有 1.2 TiB 可用空间。验收期间在独立临时工具环境使用 uv 0.13.9。
- 初始化 Git 与 `src` 布局。使用 uv 锁定运行与开发依赖，配置 pytest、Ruff、mypy 及本地 pre-commit 检查。
- 桌面入口提供 `--version` 和 PySide6 最小窗口。校验数据路径及日志级别，四类日志使用 UTC 时间、模块和任务 ID。
- 数据库脚本创建本地 DuckDB 的空 `thermodensity` schema。两次运行、重开数据库、保留已有表和错误文件均已验证。
- 阶段分支为 `feature/phase-0-bootstrap`，提交 `6803eeb` 使用 `chore(project): bootstrap Phase 0 engineering foundation`。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| `uv sync --locked --python 3.11`、`uv lock --check` | 全新虚拟环境安装成功，锁文件一致 |
| `uv run --locked pytest -q` | 13 通过、0 失败、0 跳过 |
| `uv run --locked pytest --cov=thermodensity --cov-report=term-missing` | 13 通过、0 失败，当前应用包语句覆盖率 100% |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 通过 |
| `uv run --locked mypy src/thermodensity scripts` | 28 个源文件通过 |
| `uv run --locked pre-commit run --all-files` | Ruff lint、格式检查、mypy 三个钩子通过 |
| `uv run --locked python -m build` | sdist 与 wheel 构建成功，在独立目录安装 wheel 后通过版本查询和数据库初始化 |
| `uv run --locked thermodensity --version`、`uv run --locked python scripts/init_database.py` | 版本为 `0.1.0.dev0`，数据库脚本重复执行成功 |
| macOS 原生 Qt 和离屏 GUI | Cocoa 窗口在全新环境打开并关闭，离屏测试核对版本与本地路径 |

### 待核查与 Phase 1

平台实测覆盖 macOS Apple Silicon。Windows、Linux 和项目许可证仍待确认。Phase 1 从 DuckDB 业务表、迁移与 Repository 开始，随后核对 OMNI 小时产品元数据并落地离线 fixture。其他来源和模型许可见 [待核查事项](OPEN_ISSUES.md)。

## 2026-11-20 · Phase 1 空间环境数据中心

- 在 `6803eeb` 上复查 Phase 0。macOS Apple Silicon、Python 3.11.18，项目所在卷剩余约 1.2 TiB。基线 13 项测试通过，Git 工作区干净。工具、测试和小窗口样本均在项目目录内使用独立数据根。
- 添加 DuckDB schema v1、受控事务、原始响应 SHA-256 归档、观测修订、下载任务和覆盖区间。NASA OMNI、GFZ 和 Kyoto 产品通过离线 mock 及真实 HTTPS 验收，SET 交付受控快照接口。
- 同步支持离线、在线补齐和指定产品/区间手动更新。UTC 和采样时间规范化保留原时间；填充值、无效值和字段缺失持续显示为缺口。DataService 支持 Pandas、Xarray 和修订追溯。
- 联调确认 NASA 小时 HAPI 的参数顺序和整点请求边界，以及 GFZ `Apstatus`。更正后复测，NASA 小时在线同步仅重取当时缺失的一小时。
- 阶段分支为 `codex/phase-1-data-center`，提交 `8059c7e` 的标题为 `feat(data): build Phase 1 space weather data center`。

### 自动化验收

| 命令或检查 | 结果 |
| --- | --- |
| `uv run --locked pytest -q` | 42 通过、0 失败、0 跳过 |
| `uv run --locked pytest --cov=thermodensity --cov-report=term-missing` | 42 通过，语句覆盖率 92% |
| `ruff check .`、`ruff format --check .` | 通过 |
| `mypy src/thermodensity scripts` | 45 个源文件通过 |
| `pre-commit run --all-files` | 3 个钩子通过 |
| `uv lock --check`、隔离构建 sdist 和 wheel | 通过 |
| 新虚拟环境使用锁定运行时依赖和 wheel | 通过版本查询、产品目录及数据库迁移初始化 |

### 真实 HTTPS 小窗口验收

各在线产品选 3 个原生采样点。大部分窗口位于 2024-05-10 至 2024-05-13 UTC，Kyoto 小时 AE 采用 1986-01-01 00:00–03:00 UTC。所有 13 个产品重开数据库后离线覆盖完整，Pandas 及 Xarray 行数一致。

| 来源 | 产品 | 当前观测数 |
| --- | --- | --- |
| NASA | `OMNI2_H0_MRG1HR`、`OMNI_HRO_1MIN`、`OMNI_HRO_5MIN` | 各 45，包含每产品 3 条按共用 X 轴标记的 GSM Bx 派生值 |
| NASA | `omni2_daily` | 3 |
| GFZ | `Kp`、`ap`、`Ap`、`Fobs`、`Fadj` | 各 3，共 15。前三者样本为 definitive |
| Kyoto | `hour_dst`、`hour_ae`、`min_ae`、`min_asysym` | 各 3，共 12。小时 AE 为 definitive，另外三组为 provisional |
| SET | `SOLFSMY.TXT`、`DTCFILE.TXT` | 各请求首 4096 字节，HTTP 206。解析验证 24 条太阳指数和 3 条 dTc，样本未入同步数据库 |

在线产品合计 165 条变量观测。SET 太阳文件样本首日为 1997-01-01，发行版为 `8_1_0`。全量历史以及模型计算不在本次验收中。

### Phase 2

先定义模型接口、注册表和驱动窗口，并通过 Phase 1 服务显式读取 GFZ Ap 与所选来源的 F10.7，检查 81 天中心窗口和质量。核验 NRLMSIS 2.1 许可及独立参考值后建立回归。JB2008 接入前先补齐 SET 数据许可、缺测、完整覆盖、专用驱动及风暴修正规则的证据。详见 [待核查事项](OPEN_ISSUES.md)。

## 2026-11-21 · Phase 2 任务 1

- 基于 Phase 1 提交 `8059c7e` 创建 `feature/phase2-model-engine`。工作区起始干净，Apple Silicon、项目环境 Python 3.11.18，磁盘剩余约 1.2 TiB。
- AGENTS.md 修订至 v1.1。核对现有数据库、Repository、同步、数据源及 SET 快照、字段单位和日志。本任务建立计划与运行追溯设计。
- `.venv/bin/pytest -q` 42 通过、0 失败、0 跳过。审查规范及文档差异后独立提交。下一任务定义统一接口和离线验收用例。

### 任务 2 · 模型契约与运行持久化

- 增加广播请求、统一 DensityField、模型注册、驱动模式隔离和显式输入验证。DuckDB 迁移 v2 在事务中保留已有运行和输入行。首次迁移测试发现 DuckDB 的外键 DDL 限制，调整后验证从 Phase 0、Phase 1 迁移与重复初始化。
- `pytest -q` 57 通过、0 失败、0 跳过。Ruff 与 mypy 通过。下一任务接入 NRLMSIS 2.1 及独立参考数据。

### 任务 3 · NRLMSIS 2.1

- 固定 pymsis 0.13.0，显式调用 NRLMSIS 2.1。实现原生 Automatic、基于 GFZ 的 Database、显式 Manual 及 2.1 SI 输出。离线测试覆盖原生下载、复用缓存、网络异常、禁止异常通量替换、缺测补齐、DuckDB 记录和批量分块。
- 3 个 NRL Fortran 日 Ap 基准验证通过。自动和数据库的风暴驱动逻辑通过离线样本验证，独立风暴基准留在核查清单。NRL 学术非商业许可已记录。下一任务接入 JB2008 并比对独立参考。

### 任务 4 · JB2008

- 锁定 pyatmos 1.2.7，核对 SET 官方 Fortran、公开数据格式和 SpaceWx 使用条款。Automatic 将成对的已验证报文交给已有归档接口，Database 读取显式保存的 SET 行，Manual 校验 9 个实际驱动。
- 区分 Orekit 精确驱动回归与 SET 网格受整 sfu 头字段舍入影响的敏感性对照。离线测试验证时滞、跨日 dTc、缓存复用、HTTP 失败保留旧快照及独立数据库数据流。下一任务评估 DTM 变体。

### 任务 5 · DTM 评估

- 核对 CCMC 的 DTM2013 及 SWAMI/MCM 固定版本的 DTM2020 源码签名、系数、两套驱动和作者基准。注册表对三种候选分别显示不可用或待许可状态，并在读取驱动前拒绝计算。
- [DTM 评估](RELEASE_RIGHTS.md#dtm-版本评估) 记录转换、构建选项、权益和验证缺口。下一任务用两种已实现模型执行同批采样比较。

### 任务 6 · 同点比较

- 采用用户示例时空条件，以 GFZ 实时补齐的 DuckDB 驱动运行 NRLMSIS 2.1，以 SET 实时快照运行 JB2008。两个来源均在隔离数据根完成。密度差为 −1.37623×10⁻¹² kg/m³，相对 JB2008 为 −17.85%。
- 增加批量对齐的离线对比测试和手动 smoke 脚本。2048 点暖运行中位数约为 0.14 s 和 0.15 s。下一任务运行全量检查、梳理发布限制及生成验收报告。

### 任务 7 · 最终验收

- 在隔离 GNU Fortran 16.2.0 环境编译未修改的 NRL 原版源码并生成独立 storm-time 参考。NRL 真实 GFZ 输入、Native/Database 离线合成驱动均通过数值核验。CelesTrak 全量 HTTPS 响应在当前网络截断，真实 1995 年 CSV 子集经原生读取通过。
- 试跑作者 DTM2020 两个变体，报告原版编译及运行障碍。修复模型服务日志分流，单独记录 run_id。支持显式日 Ap／风暴模式选择。构建工序把 Git 修订写入 sdist 和 wheel。
- 完整锁定环境回归 78 通过、0 失败、0 跳过，覆盖率 94%，Ruff、mypy、pre-commit、锁检查、构建及新环境安装通过。pyatmos 的 pkg_resources 弃用告警有一条。模型与发布边界见 [Phase 2 验收](ACCEPTANCE.md#phase-2-模型与驱动)。

## Phase 3 · 全球计算与 NetCDF

- 复核 Phase 2 基线 78 项通过。实现 5°、2°、1° 的 WGS84 全球规则网格，每个分块复用固定 UTC 的已校验驱动。
- NRLMSIS 2.1 的 16,380 点实际内核结果通过独立点计算及四维 NetCDF 回读。JB2008 通过两种分块和外逸层温度核验。
- `uv run --locked pytest -q` 共 81 项通过。Ruff 与严格 mypy 通过。

## Phase 3 · 后台任务、缓存与历史

- 增加纯 Python 后台任务接口、协作取消和单模型逻辑运行记录。DuckDB v3 保留旧请求，新增任务链接、缓存来源以及文件校验和。
- 驱动值、时间标签和网格使用可逆紧凑表示。缓存先校验驱动和原始运行，再验证内容和文件校验和。同键并发共享已完成结果。
- `uv run --locked pytest -q` 共 91 项通过，包含 Phase 2 迁移、取消、内核错误和缓存恢复。

## Phase 3 · 模型比较、地图与导出

- 新增坐标核对、三类差值及逐公式掩码。实现可在后台运行的 Agg PNG、共用色标、Cartopy 本地海岸线和等经纬网降级。
- 按文件写入 NetCDF、CSV、Parquet、PNG 和 JSON，完成整套文件后发布目录并以事务登记各文件 SHA-256。提供 `thermodensity-grid`。
- `uv run --locked pytest -q` 共 99 项通过，包括科学格式回读、比较掩码、300 dpi 解码、无网络地图和导出失败回滚。Ruff、严格 mypy 均通过。

## Phase 3 · 真实驱动与交接

- 在独立数据根复用真实 GFZ 和 SET 快照。2025-01-01 12:00 UTC、400 km 实际计算 NRLMSIS 2.1 与 JB2008，各 91 × 180。七点对照和不同分块一致，全部 14 个导出文件完成回读或清单核对。
- Apple M5 Max 上双模型完整计算 2.478 秒，已解析同输入的缓存重跑 0.226 秒。数值、文件、来源及阶段内存数据见 [Phase 3 验收报告](ACCEPTANCE.md#phase-3-全球网格与导出)。
- 锁定环境 99 通过、0 失败、0 跳过，覆盖率 94%。Ruff、mypy、三个 pre-commit 钩子、构建和独立 wheel 实际 CLI 运行全部通过。真实驱动、缓存、导出与构建产物保存在 Git 忽略目录。

## 2026-11-21 · Phase 4 模拟与历史增量

- 从 `ca0052f` 建立桌面分支。锁定基线 99 项通过。
- 接入 Qt 工作线程、三种独立驱动模式、共享地图色标、格点查值、双模型差值、后台制品导出和结果历史。历史重开校验缓存文件与数值哈希，重跑复用原请求并记录父运行。新增追溯字段保存在原请求 JSON。
- offscreen 流程用明确标为合成的适配器验证混合驱动模式、计算期间 Qt 定时器、地图坐标反算、部分结果、取消、保存后重开和缓存重跑。另校验 2° 边界格点和已损坏缓存。

## 2026-11-21 · Phase 4 数据中心增量

- 总览区分已有记录范围和最近覆盖检查。数据浏览按源、产品、分辨率和参数筛选，按原始间隔标出缺口。导出原始查询行。
- 同步管理将缺口规划、下载尝试、入库和覆盖复查转成 Qt 进度。支持关闭指定来源的历史下载、手动更新和失败任务重试。JB2008 的 SET 准备时间由模型时间规则计算。
- offscreen 测试用 GFZ HTTP fixture 验证慢下载期间 Qt 仍响应、失败保留缺口、重试成功、禁用源阻止请求、取消后已存观测仍可导出。

## 2026-11-21 · Phase 4 桌面验收

- macOS Cocoa 使用独立 Phase 3 驱动副本和空结果缓存。2025-01-01 12:00 UTC、400 km、2° 下，两模型都得到 91×180 场，数值 SHA-256 完全匹配 Phase 3。验证双模型地图、点击查值、14 份导出制品、历史重跑的缓存命中和进程重启后的离线重开。
- 独立空库验证缺驱动、受控 HTTP 连接失败、原区间重试与取消。首次目录选择及下载恢复由 offscreen 测试覆盖。Cocoa 截图、运行 ID 与 SHA-256 见 [Phase 4 验收](ACCEPTANCE.md#phase-4-原生桌面已退役)。
- 锁定环境 113 项测试通过，0 失败、0 跳过，语句覆盖率 91%。锁文件、Ruff、mypy、pre-commit、sdist 与 wheel 构建、独立 wheel 环境的入口检查通过。
- Phase 5 优先验证数据库备份与恢复、缓存档案、长时间运行及跨平台安装测试。模型许可事项继续追踪。

## 2026-11-21 · 修复桌面默认计算日期

- 桌面之前默认使用启动瞬间，CelesTrak 的 F10.7 81 天中心均值包含预报值时会被拒。默认改为 42 天前 12:00 UTC。继续验证实际驱动，预报拒绝提示补充原因和可选操作。
- 从现有 macOS 桌面快捷方式重新打开应用。使用真实本地 SW-All.csv 和 NRLMSIS Automatic，在 2026-10-10 12:00 UTC、400 km、2° 下成功生成 91×180 网格。运行 ID 为 `e7b289d6-f801-48d4-9b07-fa579d153a8c`。缺本地底图时显示离线经纬网。
- 两项新增回归覆盖默认时刻和预报拒绝文案。全量 115 项通过、0 失败、0 跳过。Ruff、mypy 与三个 pre-commit 钩子通过。

## 2026-11-22 · 双模型地图与海岸线

- 确认双模型任务已有两个成功结果。模拟页以前默认单选第一个模型，现默认并排使用统一色标，历史重开亦采用相同布局。保留单模型切换和各模型统计。
- 全球密度、差异图和 PNG 使用 jet。PNG 与 JSON 摘要记录色图。本机 Cartopy 标准目录安装已核验的 Natural Earth 1:110m 海岸线 4.1.0，保持离线绘图。
- macOS Cocoa 用 Phase 3 真实驱动复算两个 91×180 全球场，数值 SHA-256 与归档一致。双图均有海岸线，6 张 PNG 均记录 jet，缓存重跑与历史重开通过。截图为 v0 包内成员 `./data/jet-maps.jFqO8k/evidence/density-plate-carree.png`。 [提取命令](ACCEPTANCE.md#历史证据)
- 增强 Qt 与 PNG 导出回归。全量 115 项通过、0 失败、0 跳过。Ruff、mypy 与三个 pre-commit 钩子通过。

## 2026-11-22 · Phase 5 稳定性、文档和发布准备

- 从 `1e9c9ba` 在独立 worktree 建立 `codex/phase5-stability-release`，基线 115 项通过。保持主工作区的 `appData/` 与本机 `.app` 原位。合成污染先复现旧 sdist 问题，再验证三个制品及其构建修订。
- DuckDB v4 保留既有状态和观测修订，补充用户取消与进程中断状态。验证断网、超时、退避、短响应、限流、永久格式失败及 provisional 更新。真实子进程核对同键、重叠同步、备份期间竞争与缓存和导出发布窗口。
- 新增备份、核验和恢复 CLI。真实 Phase 4 副本包含 25 个备份文件。隔离原数据根和网络后读回 102 条观测及修订、两个原运行、实际驱动和 14 份导出。另覆盖 WAL、中断、ENOSPC、损坏、旧 schema 和外部 Manual 文件缺失。
- 独立固定点 10 项通过。两场 2° 密度数值 SHA-256 与 Phase 3/4 完全一致。Cocoa 复验 compute、reopen、empty、比较、非对称格点、导出及取消。24 轮重复流程处理 120 个终态运行和 336 份导出，观测线程、句柄、RSS 与日志轮转。单独完成 CelesTrak 本地 CSV 和联网冷缓存路径验证。
- 全量 134 通过、0 失败、0 跳过，语句覆盖率 90%。锁、Ruff、严格 mypy、3 个 pre-commit 钩子通过。使用 `139aafb` 构建 `0.1.0.dev5`，源码树外分别验证直接 wheel 与 sdist。正式发布仍受两种模型的 experimental 状态、许可和目标平台验证约束。[Phase 5 验收](ACCEPTANCE.md#phase-5-稳定性和原-mvp-审计)

## 2026-11-22 · MVP 验收清单复核

- 从 `18ebed6` 在 `codex/mvp-acceptance-audit` 复核旧 AGENTS.md v1.1 §10.2 的全部 46 项。勾选 44 项，保留 2 项未通过。仓库内 `appData/` 的部分科学数据未被 Git 忽略。两种实验模型已实测同网格比较，正式可用状态与许可仍待落实。
- 全新 Python 3.11.18 锁定安装、锁文件核对、sdist 和 wheel 构建、独立 wheel 的三个入口通过。真实 HTTPS 小窗口核验 9 个产品，153 条变量观测可在离线重开后查询。两个真实 2° 全球场的数值哈希与此前一致，Cocoa 地图、历史重开、导出和离线失败后取消通过。
- `pytest -q --cov=thermodensity --cov-report=term-missing` 为 134 通过、0 失败、0 跳过，语句覆盖率 90%。独立模型回归 10 项通过。Ruff lint 和格式、严格 mypy、三个 pre-commit 钩子通过。[MVP 清单复核](ACCEPTANCE.md#phase-5-稳定性和原-mvp-审计)

## 2026-11-22 · v1.0.0 本地开发基线

起点为 `codex/mvp-acceptance-audit` 的 `659cbd24a708896b1ba0085e057f8748026ebc7c`，比 `main` 多一笔 MVP 审计。Git 检查发现 0 个已跟踪修改、49 个未跟踪文件、118,341 个已忽略文件。旧 Phase 5 worktree 登记在仓库外，从原分支和工作树取快照。现场为 macOS 27.0 arm64、Python 3.11.18（系统 3.9.6）、uv 0.13.9、Apple Git 2.54.0，约 1.2 TiB 可用。使用仓库外已有的 uv 安装。预检、临时副本、构建和验收输出均在仓库外。

应用、数据下载、模型任务和 Git 写入检查未发现活跃占用或 DuckDB WAL。使用 macOS bsdtar/PAX 在仓库外生成并完整解包。归档前后源清单及恢复清单共 136,133 项一致，包含 118,647 个普通文件、17,339 个目录（114 个为空）和 147 个链接。复核旧 HEAD、启动脚本 `0755`、两处 macOS 扩展属性和两份主 DuckDB。默认库为可读的 Phase 0 空 schema，`appData/` 数据库可读出 17 条运行及 2,192 条指数。历史 NPZ 同时匹配源文件和历史记录。旧测试目录中的损坏或不可读库按源字节保留，清单有列举。

v0 位于本机 `appVersion/v0/`，包含压缩包、清单、校验文件和中文恢复说明。压缩包 5,088,546,107 字节，SHA-256 为 `2cd95b12997cdfb62be66475a6ca918782a320d2b1cea36d29228cf9f9ef8b3f`。四个文件落位后从最终位置完成校验，随后创建 `codex/v1-baseline`。

### 实际文件去向

大小按整理前根目录的磁盘用量记录。

| 整理前位置 | 大小 | 用途与活动区去向 |
| --- | ---: | --- |
| `.git/` | 25 MiB | 原位保留 Git 历史和其他 worktree 登记 |
| `.venv/` | 2.0 GiB | 原位保留锁定 Python 环境，同步项目包版本 |
| `ThermoDensity Studio.app/`、`.DS_Store` | 各 8 KiB | 原位保留本机启动器和 Finder 属性文件 |
| `data/`、`appData/` | 11 GiB、54 MiB | 原位保留两处数据根、历史证据与结果引用 |
| `appVersion/` | 0 B | 原为空，用于放置经验证的 v0。快照排除该目录自身 |
| `src/`、`tests/` | 1.4 MiB、968 KiB | 源码、测试及 fixtures 原位保留，现有发行包测试补充归档用例 |
| `pyproject.toml`、`uv.lock`、`hatch_build.py`、`.python-version`、`.gitignore`、`.pre-commit-config.yaml` | 锁文件 156 KiB，其余各 4 KiB | 原位保留依赖锁和构建校验，调整项目版本和根目录忽略规则 |
| `scripts/` | 56 KiB | 环境检查、数据库初始化、模型 smoke 原位保留。四个 `verify_phase*.py` 移至 `scripts/acceptance/`，保留 Phase 5 stability 对 Phase 3 的导入 |
| `AGENTS.md`、`README.md`、`CHANGELOG.md` | 52 KiB、16 KiB、4 KiB | 原位保留规范 v1.1、安装入口与变更记录，更新 A.5 和活动文档链接 |
| `docs/` | 172 KiB | 指南、架构、数据字典、模型验证、发布权利、决策、未决和构建日志原位保留。模型驱动并入 `MODEL_VALIDATION.md`，运行追溯并入 `DATA_DICTIONARY.md`。DTM 评估并入 `RELEASE_RIGHTS.md`，缺口由 `OPEN_ISSUES.md` 跟踪 |
| 历史实施计划及 Phase 2–5 计划与报告 | 包含在上述 `docs/` | 原文留存于 v0 和原 Git 提交。现行结论、阻塞项、历史路径及复现入口集中到 `ACCEPTANCE.md` |
| `dist/`、`.coverage` | 各 76 KiB | v0 保留旧 0.1.0.dev0 制品和旧覆盖率文件。活动区验收输出使用临时路径 |
| `.mypy_cache/`、`.pytest_cache/`、`.ruff_cache/`、根 `__pycache__/` | 39 MiB、32 KiB、108 KiB、4 KiB | v0 保存整理前缓存，已按具体路径从活动区清理 |

本轮源码、模型和 schema 无计算变更。134 项全量通过、0 失败、0 跳过，覆盖率 90%。模型回归 10 项通过，Ruff、mypy、3 个 pre-commit 钩子和隔离构建通过。保留的七个辅助入口均已实测。核对真实历史驱动的两套 2° 密度场、科学格式、已有历史结果及 Cocoa 运行。按职责提交版本/发行包测试、脚本整理和文档，最终隔离构建的 Git 修订取交付 HEAD。正式可用模型、权利和平台缺口仍按发布门槛跟踪。 [验收记录](ACCEPTANCE.md) · [待核查事项](OPEN_ISSUES.md)

## 2026-11-22 · `data/` 历史开发与验收文件清理

从干净的 `codex/v1-baseline`、`cce15c425984c17e7a7ef56726562a0f432a6c27` 开始。环境为 macOS 27.0 arm64、Python 3.11.18 和 uv 0.13.9。当前 shell 和 macOS 登录会话均未设置 `THERMODENSITY_DATA_ROOT`。桌面指向 `appData/`，在仓库根启动 CLI 的默认数据根为 `data/`。

先用 `shasum -a 256 -c SHA256SUMS` 核验 v0 压缩包、清单和恢复说明，再将候选目录与清单和 tar 成员表比对。归档覆盖候选内 111,148 项，当前相对路径、普通文件 SHA-256、符号链接和权限一致，归档有而现场缺少的条目为 0。另有 16 个归档后新增的 `.DS_Store`，与对应候选目录一同清理。查询使用只读 DuckDB、项目的备份文件引用枚举和路径搬迁映射。活动数据库、SET 快照、符号链接、启动配置及保留脚本均未依赖候选目录。删除前再次检查占用，并逐目录复核文件状态后按精确路径删除。

| `data/` 下的目录 | 删除前 KiB | 原用途 | 归档比对 | 活动引用 | 处置 |
| --- | ---: | --- | --- | ---: | --- |
| `jet-maps.jFqO8k/` | 50,260 | 双模型海岸线地图、Cocoa 截图与导出 | 一致 | 0 | 删除 |
| `mvp-audit.5SUW2n/` | 4,258,516 | MVP 审计、真实数据复验、临时环境与制品 | 一致，另有 5 个 Finder 文件 | 0 | 删除 |
| `phase1/` | 3,255,620 | 数据中心测试、同步检查、临时环境与制品 | 一致 | 0 | 删除 |
| `phase3-acceptance/` | 2,095,012 | 全球网格、科学导出、底图与构建验收 | 一致，另有 1 个 Finder 文件 | 0 | 删除 |
| `phase4-accepted-empty.H4YTWl/` | 5,412 | 桌面空库正式验收与截图 | 一致，另有 1 个 Finder 文件 | 0 | 删除 |
| `phase4-accepted.Xs0VFe/` | 49,552 | 桌面正式验收数据库、截图与导出 | 一致 | 0 | 删除 |
| `phase4-checks/` | 2,007,256 | 桌面构建制品和 wheel 验收环境 | 一致，另有 3 个 Finder 文件 | 0 | 删除 |
| `phase4-cli-final.l1G0UK/` | 45,644 | 桌面阶段最终 CLI 复验 | 一致，另有 1 个 Finder 文件 | 0 | 删除 |
| `phase4-empty-final.AqqHpB/` | 5,412 | 最终桌面空库复验与截图 | 一致，另有 1 个 Finder 文件 | 0 | 删除 |
| `phase4-empty.amQqGT/` | 4,272 | 早期桌面空库验收与截图 | 一致 | 0 | 删除 |
| `phase4-entry.Txm3CR/` | 1,056 | 桌面入口启动检查 | 一致，另有 1 个 Finder 文件 | 0 | 删除 |
| `phase4-native-final.cqkV1N/` | 49,552 | 最终 Cocoa 工作流、导出和截图 | 一致，另有 1 个 Finder 文件 | 0 | 删除 |
| `phase4-native.712ijZ/` | 28,460 | Cocoa 运行与进程采样 | 一致 | 0 | 删除 |
| `phase4-native.944Yji/` | 49,268 | Cocoa 工作流复验、导出和截图 | 一致，另有 1 个 Finder 文件 | 0 | 删除 |
| `phase4-wheel-accepted.18rMXn/` | 1,056 | 安装后 wheel 入口检查 | 一致，另有 1 个 Finder 文件 | 0 | 删除 |

`data/` 只剩常规目录 `cache/`、`db/`、`exports/`、`logs/`、`processed/`、`raw/`，以及根目录的 Finder 文件 `.DS_Store`。常规目录删除前后占用相同，`db/` 为 268 KiB、`logs/` 为 4 KiB、其余四个为空。Finder 文件占 12 KiB。无候选保留例外。15 个目录清理前合计占用 11,906,348 KiB（11.35 GiB）。在同一 APFS 卷紧邻删除前后测得可用空间增加 2,548,674,560 字节（2.37 GiB），该读数受共享块及后台同步影响。

清理前后两份主数据库均可只读查询，数据库文件哈希相同。默认空库运行记录为 0。`appData/` 有 17 条运行，数据库枚举 86 条文件引用，另有 2 条 SET 快照引用，按路径、角色与哈希去重共 47 条，均可读取且文件哈希在清理前后一致。只读打开 JB2008 历史运行 `c53dd0d1-3931-404a-9b89-ac2366a8bc13` 的 181 × 360 NPZ，SHA-256 为 `c06a0f514a881f09cb6c5f54ebb6a217e03fef636b7cac729ffb1710c57d89c7`，与库中登记相同。常规数据目录与桌面数据根可访问。

按 v0 成员路径将已删除目录中的双模型截图提取至仓库外，PNG 解码和清单 SHA-256 核验通过。保留脚本已有显式数据根参数，本轮沿用这些入口。 [归档查阅命令](ACCEPTANCE.md#历史证据)

离线测试进程使用 macOS 沙箱断网，数据根、pytest 临时目录、缓存和覆盖率文件位于仓库外。通过 `UV_NO_SYNC=1` 使用现有锁定环境。

| 复验命令 | 结果 |
| --- | --- |
| `uv run --locked pytest -q --basetemp "$TEST_TMP" -o cache_dir="$TEST_CACHE"` | 134 通过、0 失败、0 跳过 |
| `uv run --locked pytest -q --cov=thermodensity --cov-report=term-missing --basetemp "$COVERAGE_TMP" -o cache_dir="$COVERAGE_CACHE"` | 134 通过、0 失败、0 跳过，语句覆盖率 90% |
| `uv run --locked pytest -q tests/model_regression --basetemp "$MODEL_TMP" -o cache_dir="$MODEL_CACHE"` | 10 通过、0 失败、0 跳过 |
| `uv lock --check`、`uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 通过 |
| `uv run --locked mypy src/thermodensity scripts`、`uv run --locked pre-commit run --all-files` | 通过，99 个源文件、3 个钩子 |
| `uv run --locked python -m build --installer uv --outdir "$DIST"` | 独立目录成功生成 sdist 与 wheel |
| `uv run --locked thermodensity --version` | 1.0.0 |

pytest 仍报告 pyatmos 的 `pkg_resources` 弃用告警。正式发布的模型状态、授权与平台问题继续追踪。 [未决事项](OPEN_ISSUES.md)

## 2026-11-22 · 代理指引与技术文档重构

以干净的 `codex/v1-baseline`、`a3f8dc28f45e53da9a9e68fa24c74249b2df7f10` 为旧规范快照。在独立分支及仓库外逐节建立迁移对照。新 [代理指引](../AGENTS.md) 按任务导向相关小节，唯一新增的文档为 [产品需求](REQUIREMENTS.md)。技术约束并入已有文档，旧 §12、§15 的施工指令通过 [历史证据](ACCEPTANCE.md#历史证据) 查阅。继续沿用 v1.0.0 的 45/46 项累计证据和 D.7 未通过结论。

### 文档核对

用 `wc -lc` 实测根文件由 1,439 行、52,138 字节精简至 79 行、6,903 字节。核对旧 §0–15、46 项编号及原勾选、12 项发布检查及标签条件，走查 JB2008 驱动、DuckDB 字段、百分比差值图和正式标签四条入口。核验 203 处本地链接（含 120 处标题锚点）、12 条 Git 历史文档路径、9 个历史提交及 31 个 v0 成员。v0 核验为只读，文件成员哈希与清单一致。`git diff --check` 通过。总览缺少近期任务警告的现状已登记。 [未决问题](OPEN_ISSUES.md)

### 离线软件回归

macOS 27 arm64，项目 Python 3.11.18、uv 0.13.9。锁定环境以禁止同步的方式使用，测试数据、缓存和构建产物位于仓库外，pytest 在断网沙箱运行。

| 命令 | 结果 |
| --- | --- |
| `uv run --locked pytest -q` | 134 通过、0 失败、0 跳过 |
| `uv run --locked pytest -q --cov=thermodensity --cov-report=term-missing` | 134 通过、0 失败、0 跳过，语句覆盖率 90% |
| `uv run --locked pytest -q tests/model_regression` | 10 通过、0 失败、0 跳过 |
| `uv lock --check`、`uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 通过，81 个锁定包、146 个文件格式正确 |
| `uv run --locked mypy src/thermodensity scripts`、`uv run --locked pre-commit run --all-files` | 99 个源文件、3 个钩子通过 |
| `uv run --locked python -m build --installer uv --outdir "$DIST"` 和三个 CLI 的 `--version` | 使用临时 uv 缓存，离线隔离构建 sdist 及由 sdist 生成的 wheel，三个 CLI 均报告 1.0.0 |

回归保留 pyatmos 的 `pkg_resources` 弃用告警。真实 HTTPS、真实驱动全球场、Cocoa 和恢复流程沿用 [既有实测证据](ACCEPTANCE.md#实测证据)。

## v1.1.0 版本复核

2026-11-22，在 macOS arm64 和 Python 3.11.18 上复核文档重构提交 `b71c407`。将 pyproject 和 uv 锁文件中的项目版本更新为 1.1.0，保留原有第三方依赖版本。以本地提交及 `appVersion/v1.1.0/` 记录本次开发基线；本机运行数据与 v0 全量归档继续使用原路径。

- 重构前 1,439 行、52,138 字节，现为 79 行、6,903 字节。与 `a3f8dc2` 逐条对照全部 46 项 MVP 验收条款、勾选与说明，以及全部 12 项发布检查。走查 JB2008、DuckDB、百分比差值和正式标签四条文档导航。
- `uv sync --locked --offline`、`uv lock --check` 通过。三个活动环境入口 `thermodensity`、`thermodensity-data`、`thermodensity-grid` 的 `--version` 均报告 1.1.0。
- 临时数据根及断网沙箱中运行 `pytest -q --cov=thermodensity`：134 通过、0 失败、0 跳过，语句覆盖率 90%。独立运行 `pytest -q tests/model_regression`：10 通过、0 失败、0 跳过。两次观察到同一条 pyatmos 弃用告警。
- `pre-commit run --all-files` 三个钩子均通过（Ruff lint、Ruff 格式、mypy）。`python -m build --installer uv` 在隔离环境中构建 sdist 并由其构建 wheel。
- 累计验收 45/46；D.7、发布权利及跨平台验证继续开放。操作限制和已知工程问题见 [未决问题](OPEN_ISSUES.md)。下一步可优先验证总览对近期警告的展示。

## 2026-11-22 · 桌面总览近期任务警告

从 v1.1.0 本地基线 `771abe8` 开发。总览的后台查询一次读取最近 30 条运行及各自已保存的校验警告。模型状态和错误保留在同一条记录，下载失败沿用原有展示。旧记录缺少警告字段时返回空列表。新点运行与全球网格按参数汇总来源标记的临时、快报、插值和预报条件；模型算法规定的线性采样与缺测填补分别处理。成功校验后若计算失败，仍保存已取得的警告。

- 新行为先用旧库迁移、离线 CelesTrak CSV 和双模型 Qt 总览三种用例复现（3 项失败）。完成实现后，针对模型记录、NRLMSIS 驱动和总览的检查 8 项通过。
- 隔离数据根、断网沙箱运行 `pytest -q --cov=thermodensity`。首轮 137 项通过、1 项失败：测试期间修订类型标注，两次计算的代码哈希不同，未命中缓存。固定源码后全量重跑，138 项通过、0 失败、0 跳过，语句覆盖率 91%。另跑 `pytest -q tests/model_regression`，10 项通过，仍有 pyatmos 弃用告警。
- `uv lock --check`、`pre-commit run --all-files`（Ruff、格式、mypy）、隔离 sdist 和 wheel 构建通过。现行文档链接和清单复核通过。MVP 累计 45/46；下一项可核验长请求期间的取消等待。 [未决事项](OPEN_ISSUES.md)

## 2026-11-24 · D.7 本机研究核查

从干净的 `df3087a` 建立 `codex/model-d7-acceptance`。在 macOS 27.0 arm64、Python 3.11.18、uv 0.13.9 核对锁定 wheel 与实际安装。为 Phase 3 增加 `--d7`，使用真实 ModelRegistry、核对具体安装文件和研究使用依据。两个后端仍为 `experimental`，MVP 为 45/46。模型管理页展示本次许可结论，网格运行和导出摘要沿用模型元数据，新点运行保存当时的模型状态。 [验收状态](ACCEPTANCE.md#2026-11-24--d7-本机研究核查) · [权利核查](RELEASE_RIGHTS.md)

本次测试在隔离数据根执行，macOS 沙箱禁止网络及读取、写入现有数据根与归档。自动化用例共收集 143 项。运行范围包含软件、数据、合成 GUI 与导出测试。调用待核查后端的 22 项未执行，其中独立 Adapter 回归 10 项、其他集成用例 12 项。

> 后续缺陷修复核对：上述范围说明遗漏了
> `test_workspace_processes.py` 的 5 个参数化子进程实例；当时这些实例仍通过
> NRLMSIS 包装入口，实际应为 27 项未隔离用例。修复后，这 5 项改用确定性合成
> Adapter，并在子进程内为 NRLMSIS 与 JB2008 原生入口设置零调用哨兵。其余 22 项
> 统一标记为 `native_model`，普通离线作业用 `-m "not native_model"` 选择。

| 实际核验 | 本次结果 |
| --- | --- |
| `sandbox-exec` 下 `uv run --locked --no-sync python scripts/acceptance/verify_phase3.py --d7 --data-root "$ISOLATED_ROOT"` | 真实注册表拒绝，退出码 2。两个后端的安装文件校验一致，分别报告 `experimental` 和缺少本机研究使用依据 |
| `uv run --locked --no-sync pytest --collect-only -q` 与下方断网 pytest 命令 | 121 通过、0 失败、0 跳过，含全部 5 项 D.7 测试。成功用例以合成后端执行实际比较代码和 NetCDF 回读 |
| GNU Fortran 16.2.0 编译 NRL 原版 `-O3 -cpp -DDBLE`，断网运行官方日 Ap 程序和项目风暴参考程序 | 日 Ap 200 行与官方参考逐字节相同。风暴参考的密度、温度、He 数密度一致。9 个原版 Fortran 文件及参数文件的编译前后哈希一致。 [数值记录](MODEL_VALIDATION.md#nrlmsis-21) |
| `uv lock --check`、`ruff check .`、`ruff format --check .`、`mypy src/thermodensity scripts` | 通过，81 个锁定包、148 个格式检查文件、99 个类型检查源文件 |
| `pre-commit run --all-files`、`git diff --check`、相对链接及标题锚点核验 | 通过 |
| `python -m build --installer uv --outdir "$DIST"`，另用 `--wheel` 直接构建 | 离线通过，生成 sdist、从 sdist 构建的 wheel 和直接 wheel，版本 1.1.0 |

定向测试涵盖候选后端都为实验状态、仅一个为正式状态、实现不符、依据缺失以及合成成功比较。测试先于实现运行并因入口尚不存在而失败。合成成功用例初次以 2:1 的密度比比较两个等价的对数公式，两种计算相差一个浮点末位，随后选用 1:10 的合成密度比并精确检查负差方向。

```bash
uv run --locked --no-sync pytest -q --basetemp "$TEST_ROOT" tests/unit tests/gui tests/integration \
  --ignore=tests/integration/test_jb2008_modes.py \
  --ignore=tests/integration/test_model_comparison.py \
  --ignore=tests/integration/test_grid_exports.py \
  --deselect=tests/integration/test_global_grid.py::test_nrlmsis_grid_to_netcdf \
  --deselect=tests/integration/test_global_grid.py::test_jb2008_grid_blocks_match_point_and_preserve_temperature \
  --deselect=tests/integration/test_backup.py::test_restore_reopens_history_with_external_manual_file_missing \
  --deselect=tests/integration/test_nrlmsis_drivers.py::test_automatic_calls_native_download_then_uses_cache \
  --deselect=tests/integration/test_nrlmsis_drivers.py::test_overview_reports_only_flagged_native_drivers \
  --deselect=tests/integration/test_nrlmsis_drivers.py::test_database_fills_exact_windows_and_offline_reuses_rows \
  --deselect=tests/integration/test_nrlmsis_drivers.py::test_explicit_model_option_selects_daily_ap
```

真实 Phase 3/4 双模型、原生窗口与独立 Adapter 回归为历史证据。本次未启动真实双模型计算，也没有运行 ID 或新的结果哈希。下一步向上游或权利人补齐当前后端的使用依据，再在独立历史数据副本上完成实测。 [历史基线](ACCEPTANCE.md#v100-本地开发基线) · [未决事项](OPEN_ISSUES.md)

## 2026-11-24 · 审计缺陷修复

从审计基线 `e3cd45e` 建立 `codex/fix-audited-bugs`，先以 `3e94ab1` 原样保全
`docs/audit/` 四份未提交交付物。按计划分批提交：A `49dfe77` 隔离原生模型并
修复微小密度容差；B `c826860` 修复 Manual 快照、ap 历史、过期刷新和不可变
缓存制品；C `2beecf8` 修复逐参数来源、预测质量、UTC 精度和 Manual dTc；
D `e1ab018` 修复底图降级、多工作区日志、SET CLI 重试和历史选择。每项先加入
正式回归断言，再做最小生产修复。原 `probe_audit.py` 未修改，BUG-001 至 014 的
旧行为探针均已确认不再成立。

关键故障注入只使用合成 DuckDB 和临时数据根。缓存迁移同时覆盖旧 NPZ 尚在和
已经丢失：前者保留旧运行、owner、路径和 SHA，新结果使用独立路径；后者如实
标记不可恢复，新结果仍可备份、异路径恢复及重开。在线刷新失败的来源证据包含
错误、UTC 窗口和最近成功时刻，默认策略在模型调用前拒绝过期值。

最终在 macOS arm64、Python 3.11.18 的临时目录运行；`sandbox-exec` 禁止网络，
Qt 使用 offscreen。普通离线全量和覆盖率各为 146 通过、0 失败、22 取消选择，
覆盖率 87%（5,492 条中 703 条未覆盖）。22 项 `native_model` 用例因真实后端依据
仍待核实而未运行。Ruff lint、153 文件格式检查、mypy 100 个源文件均通过；
`python -m build --no-isolation` 成功生成 1.1.0 sdist 和 wheel。D.7 入口按门槛
预期退出 2，继续保留两个后端的 `experimental` 状态。

本机没有 `uv`，`uv lock --check --offline` 未执行。pre-commit 启动后，Ruff、
格式和 mypy 三个钩子均在调用实际检查器前报告 `Executable uv not found`；同等
检查已直接从现有 `.venv` 执行并通过，未安装或升级依赖。运行旧 BUG-013 审计
探针时，其未 mock 的 SET 路径曾发起一次真实请求；该探针只使用 pytest 临时根，
没有写入用户数据。随后的正式回归和最终全量均在断网沙箱完成。 [验收记录](ACCEPTANCE.md#2026-11-24--审计缺陷修复离线复验)

## 2026-11-24 · 定点密度时间序列

从已完成审计修复的 `e7849aa` 建立 `codex/feature-density-time-series`。模拟页新增「全球经纬度图」与「定点密度时间序列」输出切换。定点请求显式包含 WGS84 地理经纬度、几何高度、UTC 起止时间和小时步长；起止端点都采样，时间差必须整除步长，单次上限 10,000 点。

`TimeSeriesService` 在后台任务中将完整一维时轴交给现有 `ModelService`，沿用 Automatic、Database 或 Manual 的实际驱动解析、质量拒绝和运行追溯。绘图只接受时间和空间位置对齐的结果，默认对数纵轴，可切换线性纵轴，密度单位为 kg/m³。取消在当前模型返回后确认，已完成字段保留并记录。自动化全部使用合成 Adapter、Manual 驱动和临时 DuckDB，未读写用户数据或请求实时源。

- 定向领域、Service 和 Qt 流程：16 通过、0 失败。
- macOS `sandbox-exec` 禁止远端出站，`.venv/bin/pytest -q -m 'not native_model' --cov=thermodensity`：156 通过、0 失败、22 取消选择，5,801 条语句覆盖率 87%。取消选择的用例仍是现有待核实原生模型路径。
- `.venv/bin/ruff check .`、159 个文件格式检查、`.venv/bin/mypy src/thermodensity scripts`（104 个源文件）和 `git diff --check` 通过。`.venv/bin/python -m build --no-isolation` 生成 1.1.0 sdist 及 wheel，wheel 已核对包含四个时间序列模块。本机继续没有 `uv`，未执行锁文件检查。

## 2026-11-24 · 迁移后 Git 基线恢复与全量复验

迁移副本原先缺少 `.git`、`.gitignore`、`.pre-commit-config.yaml` 与 `.python-version`。
项目负责人提供 `前项目隐藏文件/` 备份后，先只读核验 HEAD、分支、提交历史与
index：HEAD 为 `6bc4bc6`（`codex/feature-density-time-series`），保留 Phase 0–5
及时间序列全部分支；以备份 `.git` 加当前根目录运行时，173 个受跟踪文件与产物
零差异，仅三个隐藏配置文件因搬迁显示为删除。据此确认是权威来源并原样恢复到
根目录，未重新初始化仓库，未覆盖源码或业务数据。

备份目录、`.handover-*` 隔离目录和 `.workbuddy/` 通过 `.git/info/exclude` 本地
排除，不进入版本库；`appData/`、`data/` 仍由既有 `.gitignore` 覆盖，`git ls-files`
确认无业务数据被跟踪。`_build_revision.txt` 由构建钩子从 HEAD 生成，无需手工恢复。

在 macOS arm64、CPython 3.11.18、`uv` 锁定环境复验：

- 全量 `pytest -q` **178 通过、0 失败、1 条弃用告警**，51.69 s，含 22 项 `native_model` 用例。
- `uv lock --check`、Ruff lint、161 文件格式检查、mypy strict（104 个源文件）通过。
- `python -m build` 生成 1.1.0 sdist 与 wheel；两者均包含 `_build_revision.txt`，
  内容为 `6bc4bc629a40715f04c52437bdceb6fc86abd507`，与 HEAD 一致。

首次全量曾出现 100 项 setup `EEXIST`：宿主注入的 `sitecustomize.py` 劫持
`Path.mkdir`，对已存在目录且 `exist_ok=True` 仍抛错，属工具环境问题而非产品缺陷。
清空 `PYTHONPATH` 使该 shim 不加载后即全绿，与接管报告对同类失败的判断一致。

D.7 与两个模型的 `experimental` 状态未因本次工程复验而改变。
当时的接管报告与下一阶段计划已于 2026-12-08 清理，原文可从 Git 历史查阅。

## 2026-11-24 · 基线整理、启动器路径修复与残留清理

迁移后的副本完成一次全量体检：测试、质量检查、构建、三个 CLI 入口和离屏桌面
启动均实际复跑，并逐项核查 `前项目隐藏文件/` 的可迁移性与 `.handover-*` 残留。

发现并处理：

- **桌面启动器硬编码旧路径（缺陷）**：`ThermoDensity Studio.app/Contents/MacOS/launch-thermodensity`
  固定指向迁移前的项目目录，迁移后双击只会弹出
  “无法启动”告警，而 README 声称该入口可用。改为由 `.app` 包自身位置推导项目根
  （`${0:A:h}` 上溯三级），保留 `THERMODENSITY_PROJECT` 显式覆盖，告警文案带出实际
  查找路径。以 `--version` 经该启动器调用返回 `ThermoDensity Studio 1.1.0`。该 `.app`
  受 `.gitignore` 覆盖，属本机启动器，不入库。
- **环境注入导致的大批 `EEXIST`（工具环境，非产品缺陷）**：宿主通过 `PYTHONPATH`
  注入 `sitecustomize`，替换 `pathlib.Path.mkdir`，对已存在目录且 `exist_ok=True`
  仍抛 `FileExistsError`，pytest 因此无法建立 `pytest-of-<user>` 基准临时目录，
  全量出现 100 项 setup 错误；`uv run --locked pytest` 同样受影响。已在
  `scripts/check_environment.py` 增加 `PYTHONPATH` 与 `Path.mkdir` 来源报告，
  README 常见故障补充判别与 `env -u PYTHONPATH` 复核方式。未在产品代码中为
  该注入做兜底，也未降低任何测试要求。
- **数据字典字段名（文档缺陷）**：`DATA_DICTIONARY.md` 将来源对象哈希写作
  `source_hash`，代码为 `file_hash`（`core/schemas.py`）。已按 R-15 修正为
  `file_hash`（文件 SHA-256），代码与运行 JSON 未变。
- **临时目录残留**：根目录 7 个 `.handover-*` 隔离目录共 426 MiB，内容为上次
  验收产生的 pytest 临时数据根、mypy 缓存、wheel/sdist 与演示数据根，均非用户
  数据。已全部删除；`appData/` 与 `data/` 两个真实数据根未改动。

迁移判定（`前项目隐藏文件/`，共 21,640 个文件、约 2.1 GiB）：

- `.git`：53 个提交、26 条分支与 turn-diff 引用集与当前仓库完全一致，当前仓库
  54 个提交是其超集；无 stash、无 notes，暂存区为空。`git diff 6bc4bc6 HEAD`
  确认迁移提交只新增 5 份文档，173 个受跟踪文件零改动。无需迁移。
- `.gitignore`、`.pre-commit-config.yaml`、`.python-version`：与当前副本逐字节一致。
  无需迁移。
- `.venv`（2.0 GiB）：`pyvenv.cfg` 与当前环境一致，`site-packages` 各 80 个
  发行包集合完全相同，可由 `uv sync --locked` 复现。无需迁移。
- 缓存（`.pytest_cache`、`.ruff_cache`、`.mypy_cache`、`.coverage`）与 `.DS_Store`：
  可再生，无保留价值。

复验（macOS arm64、CPython 3.11.18、清空注入 `PYTHONPATH`）：

- `uv lock --check` 通过（81 个包）；`pytest -q` **178 通过、0 失败、1 条
  `pkg_resources` 弃用告警**，49.48 s；含 `native_model` 标记用例。
- `pytest --cov=thermodensity`：5,801 条语句、512 条未覆盖，**91%**，178 通过。
- `ruff check .`、161 文件格式检查、`mypy src/thermodensity scripts`（104 个源文件）
  全部通过；文档 24 个 Markdown 的相对链接与锚点 0 处失效。
- `python -m build` 生成 1.1.0 sdist 与 wheel，wheel 内 `_build_revision.txt`
  为 `02f0f3a91399e0fd79aab660c00b239404390508`，与 HEAD 一致，构建后工作区无
  新增改动。
- `thermodensity`、`thermodensity-data`、`thermodensity-grid` 均报告 1.1.0；
  `QT_QPA_PLATFORM=offscreen` 下 `MainWindow` 可在临时数据根构建成功。

经项目负责人确认：`appVersion/v0`、`appVersion/v1.1.0` 两份旧版本快照未随本次
迁移保留，也不需要恢复，README 已改为如实说明该目录不受当前基线依赖。D.7 与
S6.1 的模型使用依据核查按负责人决定暂时搁置，两个后端继续保持 `experimental`，
D.7 不勾选；本次工程复验不改变其状态。

## 2026-11-24 · Windows 迁移与浏览器控制台

需求：现有启动方式依赖 macOS 的 `ThermoDensity Studio.app`，项目要迁到 Windows，
界面不再由原生 App 呈现，改为启动后自动打开网页，并保持原有功能与体验。

移除与新增：

- 删除 `ThermoDensity Studio.app/`（`Contents/MacOS/launch-thermodensity` 与
  `Info.plist`）、`src/thermodensity/gui/`（13 个文件）、`workers/qt_worker.py`、
  `tests/gui/`（5 个文件）和 `scripts/acceptance/verify_phase4.py`。`.app` 在删除前
  打包备份到 `.workbuddy/backup/legacy-macos-launcher/`（受 Git 忽略）。
- `pyproject.toml` 去掉 `PySide6>=6.8,<7`，版本升到 1.2.0，sdist/wheel 白名单加入
  `src/thermodensity/web/static/*`，因此静态页面随包分发。
- 新增 `src/thermodensity/web/`：`state.py`（`StudioState`，参数校验、任务编排与响应
  整形）、`jobs.py`（`Job`：线程、阶段、进度、日志环形缓冲、取消）、`render.py`
  （Agg 渲染 PNG data URL、`GeoAxes` 像素包围盒）、`server.py`（路由、Host/Origin
  校验、8 MiB 体上限、静态资源防穿越）、`preferences.py`（JSON 偏好）、
  `static/{index.html,app.css,app.js}`。
- 新增 `services/manual_preview.py`，把 Manual 预览从原 GUI 模块抽成框架无关函数，
  供接口与测试共用。
- 新增 `launcher/ThermoDensity Studio.cmd`（纯 ASCII，优先 `pythonw.exe -m thermodensity`，
  缺 venv 时提示 `uv sync --locked --python 3.11`）与 `scripts/create_windows_shortcut.py`
  （PowerShell `WScript.Shell` 写桌面/开始菜单 `.lnk`，工作目录指向仓库根，窗口样式最小化，
  非 Windows 直接中文报错，`--dry-run` 只打印规格）。
- `app/main.py` 重写为启动器：`--version/--host/--port/--no-browser/--data-root`，
  端口 8765 占用时回退随机端口，打印地址后用 `webbrowser.open` 打开，Windows 下致命
  错误经 `MessageBoxW` 呈现（`pythonw` 没有控制台）。

过程问题与处理：

- `Job._finish` 在持有 `RLock` 时调用内部再加锁的 `_append`，导致 HTTP 请求挂起；改为
  在锁外写日志。
- `/api/sample` 漏注册路由，补 `POST /api/sample`。
- 合成 Provider 直接以显式模式解析驱动会触发 `Explicit drivers require manual mode`；
  改为先按 MANUAL 解析再 `replace(mode=...)`。Manual 时间标签须覆盖整个请求时轴，
  否则报 `flux time tags disagree with the model time window`。
- 配置加载失败原先打印完整 Traceback；改为只输出一行中文信息，并按平台决定是否弹窗。

复验（macOS arm64、CPython 3.11.18、清空注入 `PYTHONPATH`）：

- `pytest -q -m "not native_model"` **169 通过、0 失败、22 取消选择**，60.86 s；
  其中 `tests/web` 24 项（HTTP 级控制台流程、偏好、启停生命周期、快捷方式与静态资源一致性）。
- 冒烟时发现一次性 `--data-root` 会把临时根写进用户偏好；改为仅在未显式指定时
  记录默认根，并补 `test_explicit_data_root_does_not_replace_the_saved_default`。
- `scripts/acceptance/verify_web_console.py` 10 项检查全部通过：文档与静态资源、
  恶意 Host 与路径穿越、bootstrap、双模型网格与并列图、点选采样、三种差值图、
  时间序列、导出、历史打开与重跑、偏好落盘、跨实例重开、`/api/shutdown` 停服；
  追加 `--data-root` 时另核对真实注册表五个模型与只读页面。
- `ruff check .` 与 154 文件格式检查通过；`mypy src/thermodensity scripts` 98 个
  源文件通过；`pre-commit run --all-files` 三个钩子通过。
- `python -m build --no-isolation` 生成 1.2.0 sdist 与 wheel；wheel 元数据不含
  PySide6，含 `web/static/{index.html,app.css,app.js}` 与三个命令入口。

文档同步：README、需求、架构、用户指南、验收、决策、发布权利、交接报告已按浏览器
控制台与 Windows 入口改写；原“Phase 4 原生桌面”证据标注为已退役并由新的
[Phase 4 浏览器控制台](ACCEPTANCE.md#phase-4-浏览器控制台) 取代。

### 一键启停脚本（同日补充）

需求：在仓库根添加 macOS 与 Windows 各自可用的一键启动与关闭快捷方式。

- 新增 `src/thermodensity/web/runtime.py`：运行状态记录 `runtime.json`（pid、url、port、
  data_root、started_at），`THERMODENSITY_RUNTIME` 可覆盖；提供 `probe`（探
  `/api/bootstrap`）、`request_shutdown`、`process_alive`（Windows 走
  `OpenProcess`/`WaitForSingleObject`）、`terminate`（先 SIGTERM，再 SIGKILL 或 `taskkill /T /F`）、
  `wait_until_ready` 与 `wait_until_stopped`。
- 新增 `src/thermodensity/app/lifecycle.py`：`start` 在已有健康实例时只开浏览器而不重复起
  进程；否则用 `start_new_session`（Windows 用 `DETACHED_PROCESS`)拉起
  `pythonw.exe -m thermodensity --no-browser`，把输出追加到 `<数据根>/logs/console.out`，
  轮询状态记录直到就绪；失败时回读日志末尾几行给出原因。`stop` 先请求 `/api/shutdown`，
  超时后按 pid 终止；`status` 输出 JSON，未运行时退出码为 1。
- `main.py` 增加互斥的 `--start/--stop/--status`，前台运行时在绑定端口后写状态记录，退出
  时只在记录仍指向本进程时才删除，避免误删后启动实例的记录。
- 根目录新增 `start-macos.command`、`stop-macos.command`（zsh，`chmod +x`，缺 `.venv` 与
  失败时停住等回车）与 `start-windows.cmd`、`stop-windows.cmd`（纯 ASCII、CRLF，失败
  `pause`）。`launcher/ThermoDensity Studio.cmd` 改为调用 `--start`，与根脚本共用一套逻辑。
- 过程中修掉两处：zsh 里 `status` 是只读变量，脚本改用 `code`；`ctypes.windll` 在非
  Windows 上会被 ruff 的 B009 与 mypy 同时盯上，改用带注释的 `getattr` 并在比较处加
  `bool()`。
- 复验：`pytest -q -m "not native_model"` **169 通过、0 失败**；`--start` 后 `--status`
  显示 pid 与真实端口，二次 `--start` 复用同一 pid，`--stop` 后记录清除、`--status` 退出 1；
  无实例时 `--stop` 提示“未在运行”并退出 0；过期记录（pid 不存在、端口不可达）会被
  `--start` 清理后重新拉起。ruff、format（156 文件）、mypy（100 源文件）与 pre-commit 通过。

## 2026-11-24 · NRLMSIS 射电暴通量替换误判修复

现象：控制台提交 2023-10-13T12:00Z → 2024-10-14T12:00Z、1 h 步长的双模型定点时序，
`nrlmsis21` 在驱动解析阶段失败，日志为
`NRLMSIS automatic drivers unavailable: Rejected native F10.7 substitution on 2024-07-30`。
失败请求含 8,809 个时刻，`jb2008` 尚未开始，任务整体失败、没有部分曲线。

定位：

- 触发条件是请求时轴包含 **2024-07-31**。pymsis 对每个 UTC 日使用前一日 F10.7，该样本取
  2024-07-30 的观测值 400.7 sfu。
- CelesTrak 该行 `F10.7_DATA_TYPE=OBS`；pymsis 0.13.0 的 `_load_f107_ap_data` 把
  `>400` 的射电暴污染值替换为同日已发布的 `F10.7_OBS_CENTER81`（221.6），并在内存把类型
  改写为 `INT`、发出插值/预报告警。这是上游有文档的替换，不是缺测或静默前值填充。
- 旧校验 `if not 0 < raw <= 400: raise` 把“>400 的实测射电暴”和“≤0 的缺测”合并为同一硬错误，
  在质量策略之前终止整段时序；错误信息只给出前一日日期，没有观测值、替换值或放行方式。

修复（`models/drivers/nrlmsis_automatic.py`）：

- `≤0` 或非有限的观测仍立即拒绝，并注明 `no observed flux`；不以替换值放行。
- `>400` 时先核对 pymsis 返回值是否等于该日已发布的 `F10.7_OBS_CENTER81`（容差 1e-10），
  不一致则报 `Native F10.7 substitution disagrees with the cache`；一致则把实际送入模型的
  替换值记入 `F10.7` 样本，并把来源标为 `interpolation_status=filled`。
- 替换默认仍按质量策略拒绝，错误信息给出日期、观测值、替换值和放行方式；显式
  `allow_interpolated=True`（界面“接受标为插值的驱动”）后继续计算，运行告警为
  `F10.7 驱动：插值`。`native_flagged` 与 CSV 标记的一致性校验把已核对的替换视为合法来源，
  避免二次误报。
- 未改动时序推进、事件顺序与状态更新：时轴仍在 `PointTimeSeriesRequest` 构造时一次生成且
  含终点，逐模型解析驱动、完成后累加 `completed` 并保存字段；失败时记录完整请求、保留
  已成功字段，任务阶段置 `failed`。两模型合成探针确认：首个模型失败时 `0/8`、0 字段；
  第二个失败时 `4/8`、保留 1 个已完成字段，均标记失败模型。

复验（macOS arm64、CPython 3.11.18）：

- `pytest -q` **193 通过、0 失败**（新增 2 项：替换日系列逐时刻取值、缺失通量在允许插值下
  仍拒绝；并扩展替换失败用例，核对允许插值后的实际值与来源）。
- 真实 CelesTrak 缓存端到端：2024-07-30T00Z → 2024-08-01T00Z、12 h 步长、53°N/123°E/400 km。
  默认策略仍拒绝并给出 `400.7->221.6 sfu`；允许插值后 5 个样本全部有限，密度
  5.93e-12–7.27e-12 kg/m³，来源为 `filled`，告警含 `F10.7 驱动：插值`。
- `ruff check .`、`ruff format --check .`（407 文件）、`mypy src/thermodensity scripts`
  （100 源文件）通过。

未决：GFZ Database 路径仍对 `(0, 400]` 之外的 Fobs 直接报错，若上游出现同类射电暴值需另行
按数据源质量规则评估；该问题不在本次 Automatic 报错路径内。

## 2026-11-25 · NRLMSIS 射电暴替换与上游插值校验分离

现象：控制台按 2024-01-01T12:00Z → 2024-12-31T12:00Z 提交时序，默认质量策略下 `nrlmsis21`
在驱动解析阶段失败：
`NRLMSIS automatic drivers unavailable: Rejected native F10.7 substitution on 2024-07-30 (400.7->221.6 sfu)`。
上一版修复（a0fa9d4）已核对替换值，但仍把它记为插值来源，导致整段时序被
`allow_interpolated=False` 拒绝。

定位：

- pymsis 0.13.0 `_load_f107_ap_data` 对 `f107 <= 0` 或 `> 400` 的行执行
  `arr["f107"] = arr["f107a"]`，即用**该观测日**已发布的 `F10.7_OBS_CENTER81` 替换，并在
  内存把类型改写为 `INT`；每个请求日使用前一日的该列。2024-07-30 观测 400.7 sfu，
  `CENTER81=221.6`，因此 2024-07-31 的 `F10.7` 驱动为 221.6。
- 2024-07-30 在 CSV 中仍为 `F10.7_DATA_TYPE=OBS`，替换只发生在 pymsis 内存，属于上游有文档
  的观测值质量控制，不是缺测填补，也不是相邻日插值。
- 旧实现把该来源记为 `interpolation_status=filled`；`SourceRecord.quality_conditions()`
  将其映射为 `interpolated`，`DriverResolver` 在 `allow_interpolated=False` 时拒绝。分类错误
  使“已发布替换值”与“上游插补/预报”共用一个开关；且该检查位于来源构造之前，掩盖了同一
  请求内的其它质量条件。

修复：

- `models/drivers/nrlmsis_automatic.py`：保留 `raw <= 0` 或非有限即拒绝，保留替换值必须与
  该日已发布 `F10.7_OBS_CENTER81` 完全一致（atol 1e-10）的核对；仅当 CSV 自身未标 `INT`
  时，把 `F10.7` 来源记为 `interpolation_status=substituted` 并附加 `substituted` 质量标识，
  不再要求 `allow_interpolated`。若 CSV 自身标 `INT`，状态仍为 `filled`，继续按质量策略拒绝。
  移除 `allow_interpolated` 拦截与 `_substitution_days` 辅助函数；`F10.7` 计算方法说明改写为
  “已发布 `F10.7_OBS_CENTER81` 替换、记为 substituted”。
- `models/base.py`：质量摘要新增 `substituted → 射电暴替换`，运行告警为
  `F10.7 驱动：射电暴替换`，替换不会静默。
- `models/drivers/resolver.py`：插值拒绝信息补充“来源标记为插值”与放行方式；判定条件与
  其它分支（missing/fill_value/suspect、unknown、provisional/quicklook）未变。
- 未改动：驱动值域 `[1, 400]`、ap 历史范围、`native_flagged` 与 CSV 一致性、predicted/stale/
  unknown 策略、时序推进与失败记录。

复验（macOS arm64、CPython 3.11.18，离线 fixture 加真实 CelesTrak 缓存）：

- `pytest -q` **197 通过、0 失败**。新增/调整 5 项：默认策略接受已发布替换并核对来源与告警；
  pymsis 返回值与已发布值不一致时仍拒绝；CSV 标 `INT` 的驱动日默认仍被策略拒绝；
  `substituted` 不产生 `interpolated` 条件且告警为 `射电暴替换`；缺失通量在允许插值下仍拒绝。
- 真实缓存、53.5°N/122.3°E/400 km、默认策略、日步长：不再报射电暴替换，改为报告
  2024-08-26（`F10.7_DATA_TYPE=INT`，227.0 sfu）为来源标记的插值，并提示放行方式。
- 同一区间显式 `allow_interpolated=True`、1 h 步长：8,761 点全部有限，密度
  1.445e-12–1.606e-11 kg/m³，状态 success；告警为
  `F10.7 驱动：插值、射电暴替换` 与 `F10.7_81d 驱动：插值`。逐点核对：
  2024-07-31T12Z 的 `F10.7=221.6`（标签 2024-07-30），2024-08-27T12Z 的 `F10.7=227.0`
  （标签 2024-08-26）。
- 普通区间（2024-01-10 → 2024-01-20）默认策略直接通过，无质量告警。
- `ruff check .`、`ruff format --check .`、`mypy src/thermodensity` 通过。

说明：2024 年真实数据中 2024-08-26 是上游标记的 `INT` 日，任何 81 日均值窗口覆盖该日的
请求仍需显式允许插值；该条件属于既有质量策略，本次未放宽。包含 2024-07-31 的请求其 81 日
窗口必然覆盖 2024-08-26，因此 2024 全年在默认策略下仍会停止，但原因不再是射电暴替换。

## 2026-12-03 · 同步页统一下载时间段

- 背景：`feat/sync-page-redesign` 分支的同步页同时提供“全量下载时间段”和“补全下载时间段”两个
  子面板，四组状态、校验和提交路径各自读取一方。同一批数据实际只有一个下载意图，双份输入
  容易让两个区间不一致，也让“补全”误用旧区间。
- 页面：`index.html` 合并为单个 `下载时间段（UTC，左闭右开）` 面板（`sync-window-start` /
  `sync-window-end`），说明文字写明全量、补全与覆盖检查共用同一区间及各自语义；四个操作卡片
  的说明改为“按下载时间段”“在下载时间段内”，覆盖区间填充按钮改为填充这一个区间。
- 脚本：`syncWindow()` 不再接受元素 id，固定读取该面板；`startBatchSync` 在 `full`、`missing`、
  `check` 三种方式和 `source`、`all` 两种范围下都只提交这一个区间，空值校验也只提示一次；
  `updateSyncScopes` 的四个卡片摘要、`fillSyncWindowsFromCoverage`、`prepareSetWindows`
  与输入监听统一到同一对元素。
- 样式：`.sync-config` 由两列自适应网格改为单块，说明文字限宽 78ch，避免单面板被拉通整行。
- 未改：后端 `/api/sync/batch` 只接收一个 `start`/`end`，`TimeWindow` 的左闭右开语义、
  `SyncMode` 分支和停用数据源校验均未变；`prepareSetWindows` 仍按 JB2008 SET 产品合并区间。
- 测试：`test_sync_page_exposes_two_windows_and_four_actions` 改为
  `test_sync_page_exposes_one_window_and_four_actions`，断言单一图例、四个操作卡片，且旧 id
  不再出现；新增 `test_sync_script_reads_the_shared_window_for_every_mode`，断言脚本无旧 id、
  批量提交函数内只调用一次 `syncWindow()`。
- 复验（macOS arm64、CPython 3.13.12 工具环境，离线）：`env -u PYTHONPATH uv run --locked
  pytest -q -m "not native_model"` **176 通过、25 放弃、0 失败**；`tests/web` 单跑 28 通过。
  `ruff check .`、`ruff format --check .`、`git diff --check` 通过；`node --check app.js` 通过。
- 页面核对：隔离数据根 `appData/preview-root` 启动控制台（端口 8791），headless Chrome
  截图确认只有一个“下载时间段（UTC，左闭右开）”面板，四个操作卡片显示同一区间
  `2025-12-02T00:00:00Z → 2025-12-03T00:00:00Z`，输入框无错位或截断。临时数据根、截图与
  浏览器配置随后删除，`thermodensity --stop` 清理了失效的运行时记录。
- 说明：`src/thermodensity/web/static/__sync-check.html` 是早期用于自动切页截图的静态副本，
  已按新页面重新生成，未纳入版本控制，可随时删除。

## 2026-12-03 · 数据覆盖图改为按日贡献网格

- 现象：同步页“数据覆盖图”经常不显示。复现（隔离数据根 + 真实 274 天 jb2008 库，Playwright）：
  页面加载后只有占位文字“同步或检查完成后显示所选产品的覆盖区间”；执行“仅检查覆盖”并等任务
  完成后 `<img>` 才出现（`hidden=false`，data URL 42,150 字符）。刷新页面又回到占位文字。
- 原因：覆盖图没有独立数据来源，只存在于同步任务结果里。`coverage_stack_view` 把
  `SyncResult.after` 画成 42 KB 的 PNG data URL，仅在批量/单产品任务返回时下发；因此
  1) 打开或刷新页面永远没有图；2) 全部产品被跳过时 `items` 为空，不下发图；3) 报告没有参数时
  `coverage_stack_view` 抛 `ValueError`，整批任务被判失败；4) 图只描述该次任务的窗口，任务
  结束前后不再刷新，页面可能长期显示旧结果；5) `afterJob` 对 `failed`/`cancelled` 提前返回，
  部分写入的数据不会反映到图上。
- 后端：`ObservationRepository.daily_coverage()` 按 `(source, product_id, UTC 日)` 统计
  `count(DISTINCT time_utc)`；`DesktopDataService.coverage_calendar()` 聚合为
  `CoverageCalendar`/`CalendarDay`/`CalendarProduct`，密度 = 当日已存采样点 / 已有记录产品的
  应有采样点（`86400 / cadence` 之和），0–4 五档；本地没有记录的产品不进入分母，但仍出现在
  `products` 里供页面报告“已覆盖 1/2 个产品”，避免只下载一个产品时整图永远最浅。
  `GET /api/sync/coverage?source=` 经 `StudioState.sync_coverage()` 校验数据源后返回；未知
  数据源返回 400。
- 前端：删除 `<img id="sync-image">` 与对应 PNG 分支，改为 `#sync-coverage-weeks` 网格：
  周一为行、按周排列、月份标签按含当月 1 日的那一周定位、每格 `title` 给出日期/采样点/百分比/
  产品数、五档配色与图例。`loadSyncCoverage()` 带请求序号，过期响应直接丢弃；`api()` 的 GET
  统一加 `cache: "no-store"`（响应头本来就是 `no-store`）。打开同步页、切换数据源、手动刷新、
  每次同步任务结束都会重读数据库；`afterJob` 改为对 `sync` 任务不论成功、失败、取消都刷新覆盖
  图和任务列表，部分写入不会丢。
- 状态处理：无记录时隐藏网格并提示“本地还没有观测记录”；读取失败（例如库被占用）显示
  “读取覆盖失败：… 可稍后点击刷新覆盖图重试”，不清空成假数据；成功返回后自动恢复。
- 移除：`render.coverage_view`、`render.coverage_stack_view` 及 `CoverageReport`/`SyncResult`
  导入，同步任务载荷不再携带 base64 PNG。
- 测试：新增 `test_sync_coverage_calendar_tracks_daily_density`（空库、gfz 全量下载后
  5 个采样点 / 5 个产品 / expected 19 / level 2、全部数据源、未知数据源 400）与
  `test_sync_script_refreshes_coverage_after_every_job`（脚本只用统一接口、GET 带 no-store、
  `renderSync` 同时刷新概览和覆盖图、`afterJob` 对失败/取消也刷新）；页面测试改查
  `sync-coverage-*` 并断言 `sync-image` 已移除；两处旧的同步 PNG 断言改为 `"image" not in result`。
- 复验（macOS arm64、CPython 3.13.12 工具环境，离线）：`env -u PYTHONPATH uv run --locked
  pytest -q -m "not native_model"` **178 通过、25 放弃、0 失败**；`ruff check`、
  `ruff format --check`、`mypy src/thermodensity`（92 个文件）通过；`node --check app.js` 通过。
- 页面实测（Playwright + 真实 274 天库）：jb2008 网格 280 格、其中 274 格 level-4、6 格边界外，
  月份标签 `2025年/2月…10月` 与列对齐，无控制台错误；切到无记录的 gfz 显示空态；每次任务只
  触发一次 `/api/sync/coverage?source=…`，重复执行不叠加列；用路由中断模拟读取失败后显示错误
  与重试提示，恢复网络后刷新自动还原；汇总行为“已覆盖 1/2 个产品 · 274 天有记录 · 274 个
  采样点 · 2025-01-01 → 2025-10-01”。
- 文档：架构文档补充“按 UTC 日的覆盖日历”；CHANGELOG 未发布段补充本次修复。

## 2026-12-03 · 停止脚本关不掉残留控制台实例

- 现象：双击 `stop-macos.command` 无法关闭正在运行的面板，窗口只打印“ThermoDensity Studio
  未在运行。”后退出；实际有两个控制台仍在服务（`127.0.0.1:8765`、`127.0.0.1:51439`），
  `/api/bootstrap` 均返回 200，而 `thermodensity --status` 报 `{"running": false}`。
- 根因：`--stop` 只认 `runtime.json` 这一条记录。记录会被下一次 `--start` 覆盖，也会在
  `healthy()` 探测超时（`PROBE_TIMEOUT = 2.0`，控制台忙于网格计算时可能超时）后被
  `lifecycle.start()` 当作过期记录 `runtime.clear()` 清掉，随后又在新端口起一个子进程；
  原进程继续服务，却已没有任何指向它的记录，于是 `--stop` 无从关闭，`--start` 每次都可能再
  叠一个实例。
- 修复（`src/thermodensity/web/runtime.py`）：新增 `instances/<pid>.json` 登记，`publish()`
  同时写当前记录与该进程的登记，`retire()` 在进程退出时删除自己的登记并只在记录指向自己时
  清记录，`instances()` 枚举存活登记并顺手清理已退出进程的残留文件。记录改为经
  `atomic_output` 原子写入，避免部分写入读成“没有实例”。
- 修复（`src/thermodensity/app/lifecycle.py`）：`--stop` 以“当前记录 + 全部登记”为目标逐个
  关闭并报告数量，全部关闭才返回 0；`--start` 先复用健康实例并补写丢失的记录，再关闭多余的
  或端口无响应的旧实例，最后才拉起子进程；`--status` 增加 `instances` 计数。
  `_close()` 以 `/api/bootstrap` 是否仍应答判断是否关闭：已退出但未被父进程回收的进程仍会让
  `os.kill(pid, 0)` 成功，按 pid 判断会误报“无法停止”（新增测试首次运行即踩到这一点）。
- 修复（`src/thermodensity/app/main.py`）：绑定端口后调用 `runtime.publish()`，退出时调用
  `runtime.retire(os.getpid())`，前台运行与后台运行同一路径。
- 测试：`tests/web/test_launcher.py` 新增 3 项——删除 `runtime.json` 后 `--stop` 仍关闭实例并
  清空登记；两个实例并存时 `--stop` 输出“2 个控制台实例”并全部关闭；记录丢失后 `--status`
  仍报该实例、`--start` 接管它（记录 pid 恢复为原进程、登记仍为 1 条）。新增共享
  `launcher_environment()` 辅助函数。
- 复验（macOS arm64、本机）：`env -u PYTHONPATH .venv/bin/python -m pytest tests/web -q`
  **33 通过、0 失败**（其中启动器 14 项）；`ruff check`、`ruff format --check`、
  `mypy src/thermodensity`（92 个文件）通过。实测把本机两个孤儿实例经 `/api/shutdown` 关闭后
  `lsof` 已无监听进程，`--status` 返回 `{"running": false, "instances": 0}`，
  `stop-macos.command` 打印“未在运行。”并退出 0。
- 文档：README、用户指南、架构文档的生命周期段落改为“记录 + 实例登记”口径，决策文档补记
  本次替换的原因与判定依据，验收手测行补充记录丢失与多实例两种情形，CHANGELOG 未发布段
  补充本次修复。

## 2026-12-03 · 环境数据预览页重做

- 背景：原「环境数据浏览」把参数放在 `select multiple` 里，展开时浮层遮住页面；起止时间、
  来源、产品、采样率与三个按钮高度不一（26–28 px），工具栏换行后基线不齐；图表按单位分组，
  同一单位下多个参数挤在一张子图，标题与图例可读性差；无结果时仍返回一张 9.2×4.6 英寸的
  空白 PNG。
- 界面（`src/thermodensity/web/static/index.html`、`app.css`）：页面改为 348 px 筛选栏加
  图表面板的两栏布局，观测记录表置底占满整行，窄屏（≤1180 px）折叠为单列。时间区间、
  快捷区间（24 小时/7 天/30 天）、
  来源、产品、原始采样、参数与操作按钮统一为 34 px 高、7 px 圆角、10 px 水平内边距；下拉框
  改为自绘 chevron，焦点统一为 3 px 强调色外环。参数区改为复选框列表，带搜索框、全选/清空、
  已选计数 chip 与无匹配提示；结果区拆成「时间序列」和「观测记录」两张面板，空态给出图标与
  操作说明。另加全局 `[hidden] { display: none !important; }`，修掉 `figure-frame img`
  覆盖 hidden 导致空态显示破图的问题。
- 参数多选（`app.js`）：`readBrowseParameters()` 从勾选项收集参数并保持参数名顺序；勾选行
  高亮、计数在「全部 28 个参数」与「已选 n / 28」之间切换；搜索按参数名与单位过滤，全选/
  清空只作用于当前可见项；查询期间按钮文案变成「正在查询…」，导出状态写入独立行，不再覆盖
  结果摘要。
- 图表（`src/thermodensity/web/render.py`、`services/desktop_data.py`、`web/state.py`）：
  `Series` 增加 `parameter` 与 `label` 字段，`browse()` 按请求参数顺序排序；新增
  `browse_figure()`，每个参数一行子图（`sharex`），标题左对齐加粗，纵轴写单位，图例放在
  坐标区上方右侧避免压住曲线，只在最底行显示 UTC 刻度标签，行高 1.55 英寸、超过 8 行时压缩
  到不低于 0.95 英寸；无 series 时 `browse_view()` 返回 `image: null`。结果摘要改为
  「共 N 条 · k 个参数按行绘图 …」。
- 测试：新增 `tests/unit/test_browse_render.py`（逐行子图、标题/单位/图例、行数增长、空结果
  无图）与 `tests/web/test_console.py` 的两项静态断言（复选框容器、无 `selectedOptions`、
  查询载荷调用 `readBrowseParameters()`）。`env -u PYTHONPATH .venv/bin/python -m pytest -q
  tests/web tests/unit` **119 通过、0 失败**；`ruff check .`、`ruff format --check .`（157
  文件）、`mypy src/thermodensity scripts`（100 文件）通过。
- 浏览器实测（Chrome headless，本机真实库）：2024-12-01 → 2024-12-04 查询 AE、Dst、Kp、
  SYM-H、proton_density、sw_speed，返回 12,552 条，图为 836×1199 PNG（7.6×10.9 英寸，110 dpi），六行依次排列，每行
  标题、单位与图例可见，底部仅一行 UTC 标签；空区间（1990-01-01 起）返回 `image: null` 并
  显示空态。交互探针核对 28 个参数：全选后「已选 28 / 28」、搜索 `dst` 只剩 Dst、`zzz`
  显示无匹配、清空后回到「全部 28 个参数」、勾选两项后计数与导出按钮状态正确、快捷区间
  24 小时起止差为 24:00。
- 文档：需求、架构、用户指南与验收的界面条款同步为「环境数据预览」与逐参数子图口径；
  CHANGELOG 未发布段补充本次重做。

## 2026-12-03 · 环境数据预览时间轴被截断

- 现象：把区间设为 2024-12-01 → 2025-02-01、勾选 AE/SYM-H/Dst/Kp/sw_speed 后，五行的
  曲线都只画到 12 月中旬，横轴止于 `Dec 13` 附近；不同参数的数据长度不同时，子图末端还会
  各自停在不同时刻，刻度无法对齐。
- 根因一：`DesktopDataService.browse()` 对整次查询做 `frame.head(100_000)` 后再分组，
  473,888 条的窗口只保留前 21%，图表随之中断，靠后的参数甚至可能没有数据。该上限只限制
  绘图，并不减少查询与内存（`query_dataframe` 已经返回全量），因此并不能起到保护作用。
- 根因二：`browse_figure()` 没有接收查询窗口，matplotlib 按每个子图的数据末端自动缩放，
  并保留 1% x 边距，于是各行 x 范围不同、末端还有额外留白。
- 修复（`src/thermodensity/services/desktop_data.py`）：去掉全局 `head()`，按完整结果分组
  生成 series，`plotted` 记录实际绘制行数；表格仍只取前 1,000 行，CSV 导出不变。
- 修复（`src/thermodensity/web/render.py`、`web/state.py`）：`browse_figure(result, window)`
  以 `mdates.date2num(window.start/end)` 固定共享 x 范围，移除 `margins(x=…)`；所有子图
  `sharex` 并共用同一个 `AutoDateLocator` 与 `ConciseDateFormatter`，只有最底行显示刻度
  标签。`browse_view()` 与 `_browse_payload()` 接收 `TimeWindow`。摘要改为
  「共 N 条 · k 个参数按行绘图」，不再声称只画前 100,000 条。
- 测试：`tests/unit/test_browse_render.py` 新增窗口覆盖与共享刻度断言
  （xlim 等于起止时刻、各子图 `get_xticks()` 相同）；`tests/integration/test_data_service.py`
  新增 100,010 行输入不截断、末条时间保留的用例。全量
  `env -u PYTHONPATH .venv/bin/python -m pytest -q` **213 通过、0 失败**；`ruff check`、
  `ruff format --check`、`mypy src/thermodensity`（92 文件）通过。
- 实测（本机真实库）：2024-12-01 → 2025-02-01、五个参数返回 473,888 条，绘图覆盖
  12-01 至 02-01，横轴 `Dec 08 15 22 / Jan 08 15 22 / Feb` 五行完全对齐，耗时 6.7 s，
  PNG 836×1028；同区间不选参数（28 个参数、1,654,156 条）耗时 36.3 s，PNG 836×3102，
  各行同样覆盖完整区间。查询仍为左闭右开，要包含 1 月 31 日全天应把结束设为
  `2025-02-01T00:00:00Z`。
- 文档：用户指南改为「绘制本次查询全部记录、横轴固定覆盖起止时刻」，架构与验收同步；
  CHANGELOG 未发布段补充本次修复。

## 2026-12-03 · 环境数据预览参数拖动排序

- 需求：参数列表支持逐项拖动排序，放下后立即保存新顺序；查询时按该顺序生成子图：
  拖动过程要有清晰反馈，且不影响勾选、搜索与绘图数据。
- 持久化（`src/thermodensity/web/preferences.py`、`web/state.py`）：`Preferences` 新增
  `parameter_order` 与 `set_parameter_order()`，写入用户级 `preferences.json`；
  `bootstrap` 同时返回顶层 `parameter_order` 与 `preferences.parameter_order`。
  `POST /api/settings` 接受 `parameter_order`：必须是字符串数组、无重复且都是 `FIELDS`
  中已知参数，否则返回 400；合法时保存并回传最新 bootstrap。读取端容忍旧文件缺少该字段
  或含已移除的参数。
- 列表结构（`static/app.js`、`app.css`）：每行改为 `div.param-item`，内部由
  `label.param-choice`（复选框、参数名、单位）与右侧 `span.param-grip`（六点手柄）组成。
  手柄在 label 之外，拖动不会触发勾选；勾选区域与原来一致。顺序由
  `sortedBrowseFields()` 按偏好排列，未列出的参数按原字母序追加。
- 拖动（Pointer Events）：手柄 `pointerdown` 后克隆一个 `param-ghost` 跟随指针，原行加
  `.dragging` 淡化；插入位置用绝对定位的 `param-drop-line` 表示（不参与布局，避免抖动），
  依指针相对各可见行中点计算；靠近列表上下边缘时按帧自动滚动；移动不足 4 px 视为点击，
  不写入顺序；Esc 取消。另支持聚焦手柄后用 ↑/↓ 移动。
- 保存：放下后读取完整 DOM 顺序，立即 `POST /api/settings`。保存用 Promise 链串行化，
  避免快速连续拖动时旧请求覆盖新顺序；成功后同步 `S.bootstrap.parameter_order`，
  失败弹出「参数顺序未保存」并保留界面顺序。下一次查询的 `parameters` 按勾选项的 DOM
  顺序发送，后端 `browse()` 依据该顺序排序 series，子图行序随之变化。
- 测试：`tests/web/test_preferences.py` 增加顺序落盘与重载断言；
  `tests/web/test_console.py` 覆盖合法保存、重复/未知参数被拒、脚本含手柄与
  `parameter_order`；`tests/integration/test_data_service.py` 新增“按请求参数顺序排列
  series”用例。全量 `env -u PYTHONPATH .venv/bin/python -m pytest -q` **214 通过、
  0 失败**；`ruff check`、`ruff format --check`（157 文件）、`mypy src/thermodensity
  scripts`（100 文件）通过。
- 浏览器探针（Chrome headless + 真实服务）：初始顺序 AE/Ap/Dst/F10.7；把 Dst 拖到 AE
  之前时 `param-ghost`、`.dragging`、插入线均出现，放下后顺序变为 Dst/AE/Ap/F10.7，
  复选框勾选状态保持；等待保存后 `/api/bootstrap.parameter_order` 与 DOM 完全一致。
  再对 Kp 手柄按 ↓，Kp 后移一位且服务端顺序同步。以 Kp、Dst 两项查询，子图第一行为 Kp、
  第二行为 Dst。测试结束后已把偏好恢复为默认字母序。
- 顺带修复：`.browse-page` 的 `display: flex` 与 `.page { display: none }` 同权重且
  书写在后，非活动时预览页仍会堆在其他页面下方；改为 `.browse-page.active`，各页面
  恢复互斥显示（截图核对模拟页不再带出预览面板）。
- 文档：需求、架构、用户指南与验收补充拖动排序、偏好持久化与行序规则；CHANGELOG
  未发布段新增本次功能。

## 2026-12-03 · 环境数据预览横轴与悬停读数

- 现象：两个月窗口的横轴刻度为 12-01、12-08、12-15、12-22、01-01、01-08…，
  `AutoDateLocator` 在月末跳过 12-29，形成 10 天空档；用户把刻度读成数据点，误以为
  12-22 到 01-01 之间没有数据。底部只有裸「UTC」，在中文界面里含义不够明确。
- 刻度（`src/thermodensity/web/render.py`）：用 `_UniformTimeLocator` 取代
  `AutoDateLocator`。按窗口跨度从 5 分钟到 1 年的整步长表中取第一个使刻度不超过 9 个的
  步长；日及以上锚定到整日，日内锚定到步长网格；刻度位置严格等间隔，不受月份长度和年份
  影响。62 天窗口得到 12-01、12-08、12-15、12-22、12-29、01-05、01-12、01-19、01-26。
- 标签：`_TwoLineDateFormatter` 输出两行「月份 / 日期」；首个刻度与跨年刻度带年份
  （如 `2024年12月`、`2025年1月`），其余只写月份；日内窗口第一行日期、第二行时刻。
  服务器无中文字体时自动退回 `Dec / 08` 形式，字体从 PingFang SC、Microsoft YaHei、
  Noto Sans CJK SC、Heiti SC 等候选里选取。
- 时区：核对从 DuckDB（连接 `TimeZone=UTC`）到 `Series.times`（UTC aware）再到
  `date2num` 与 `xlim` 的路径，帧内均为 UTC；底部标签改为「时间（UTC）」，浮窗时间也
  明确附 `UTC`，与表格的 `+00:00` 一致。未改为本地时间。
- 悬停（`web/render.py`、`web/state.py`、`web/server.py`）：`browse_view()` 在保存 PNG
  后读取每个 `Axes.get_position()`，换算成 PNG 像素包围盒（左上原点）并返回
  `axes`；browse 载荷附带 `window`。新增 `GET /api/browse/probe?parameter=&time=`：
  在内存 `BrowseResult.series` 上二分查找最近样本，跳过 NaN 断线标记，距离超过
  1.5 倍采样间隔返回空样本；响应含参数、单位、最近时刻与各来源的 label/time/value。
- 前端（`static/index.html`、`app.css`、`app.js`）：图片外包一层
  `.chart-layer`，叠加 `#browse-crosshair` 与 `#browse-tooltip`；按
  `naturalWidth/clientWidth` 把鼠标位置换算回图像像素，用 `axes` 包围盒定位子图、
  用 `window` 换算 UTC 时刻，40 ms 防抖请求探针；浮窗显示参数/单位、UTC 日期时间与
  各来源数值，来源时刻不同时在数值后标出（跨日带月-日）；靠近右/下边界时自动翻转到
  左侧/上方，移出绘图区即隐藏。参考线吸附到最近样本时刻。
- 测试：`tests/unit/test_browse_render.py` 新增等间隔刻度（含 12-29）、两行标签、
  非裸 UTC 标题、绘图区包围盒、就近取值与远距离返回空；`tests/web/test_console.py`
  校验 `window`/`axes` 载荷、探针取值与未知参数 400、未查询 400、前端含探针与悬停绑定。
  全量 `env -u PYTHONPATH .venv/bin/python -m pytest -q` **219 通过、0 失败**；
  `ruff check`、`ruff format --check`（157 文件）、`mypy src/thermodensity scripts`
  （100 文件）通过。
- 实测：2024-12-01 → 2025-02-01、5 个参数 473,888 条，PNG 836×1072，耗时 5.4 s；
  悬停 AE 行得到 `2024-12-26 23:48 UTC`，四个来源的值分别为 66 / 44（12-27 00:00）/
  63（23:50）/ 66；悬停 Dst 行得到 `2024-12-31 23:00 UTC` 与 -22/-22；在 97% 宽度处
  浮窗翻到参考线左侧；移出绘图区后参考线与浮窗均隐藏。
- 文档：需求、架构、用户指南与验收补充等间隔两行刻度、UTC 说明与悬停读数；CHANGELOG
  未发布段新增本次改动。

## 2026-12-03 · 密度模拟输入面板分组

- 需求：保持现有功能、视觉与提交逻辑不变，把模拟输入按层级重组。时间与空间各自成组；
  模型先勾选再展开驱动模式与内部选项；原「数据质量策略」折叠区与「允许 Database 自动
  补齐」合并为常驻展开、不可折叠的「驱动参数策略」子面板。
- 结构（`src/thermodensity/web/static/index.html`）：模拟输出下方新增三个
  `fieldset.form-group`。「时间」组含 `#time`、`#series-end`、`#series-step`；「空间」
  组含 `#altitude`、`#resolution` 与带「可选」标记的 `#latitude`、`#longitude`；「模型
  与驱动模式」组含 `#model-rows`、说明文字和 `#manual-box`。`section.strategy` 收拢
  `#sync`、`#q-provisional`、`#q-unknown`、`#q-interpolated`、`#q-predicted`，删除
  `details#quality-box`，子面板内不再出现 `details`/`summary`。所有既有 id 保留，
  `#manual-box` 随 Manual 模式留在模型组内。
- 交互（`static/app.js`）：`renderModelRows()` 改为「勾选头 + 配置体」，未勾选的模型只
  显示名称、状态与高度，勾选后展开驱动模式与内部选项；收起时保留 `mode` 与 `options`。
  新增 `setFieldActive()`，`updateOutputVisibility()` 不再隐藏 `.grid-only`/`.series-only`，
  而是切换 `inactive` 类并禁用其中控件，同时更新时间/空间提示与按钮文案。模型重绘时补回
  各 `data-option` 的已选值，修复切换模型启用状态后地磁活动被重置为「模型默认」的问题。
  `simulationPayload()`、默认值回填、Manual 预览与校验未改。
- 样式（`static/app.css`）：沿用既有变量与字号。新增两列 `field-grid`（`label.wide` 跨
  两列）、分组图例加粗、`可选` 标签、置灰控件（`--surface-2` 背景与 `--muted` 文字）、
  模型配置区虚线分隔、`surface-2` 底的策略子面板与分隔线，以及左右分布的底部操作行。
- 测试：`tests/web/test_console.py` 新增两项——面板分组与策略子面板不可折叠（按
  `<legend>`、`<section class="strategy">` 切分核对 id，断言无 `details`/`summary`），
  以及输出切换使用 `setFieldActive` 且 `simulationPayload()` 仍含原字段。
- 质量：`env -u PYTHONPATH .venv/bin/python -m pytest -q` **221 通过、0 失败**
  （原 219 + 新增 2），`ruff check`、`ruff format --check`（157 文件）、
  `mypy src/thermodensity scripts`（100 文件）与 `git diff --check` 通过。
- 实测：隔离数据根启动控制台，以 1440×1200 与 1000×900 截图核对。网格模式下
  `#series-end`、`#series-step`、`#latitude`、`#longitude` 置灰，定点模式下仅
  `#resolution` 置灰，两种模式提示文案与「开始计算/计算时间序列」同步切换；取消勾选
  NRLMSIS 后模型行收起、JB2008 勾选后展开，Manual 模式显示驱动 JSON 区，策略子面板
  始终完整可见。同一页面读取 `simulationPayload()`：网格载荷无 `series`，定点载荷含
  `end/step_hours/latitude/longitude`，字段名与改造前一致。
- 文档：`docs/USER_GUIDE.md` 按新分组重写密度模拟与定点时序步骤，补充置灰字段、勾选后
  展开与常驻策略说明；CHANGELOG 未发布段新增本次改动。面板因此变高，1200 px 高窗口下
  需滚动约 60 px 才能看到提交按钮，未改变页面滚动与主区布局。

## 2026-12-03 · 解除模拟模型数量上限

- 背景：模拟输入要求「一次最多两个模型」，但可用模型恰好只有 NRLMSIS 2.1 与 JB2008，
  上限并非业务约束；接管报告 R-11 也记录了直接 API 可产生超出界面/地图/导出能力的运行。
  本次把数量契约统一为「至少一个、上不封顶」，双模型的并列、差值与比较能力保持不变。
- 后端（`src/thermodensity/web/state.py`）：`_selected_models()` 去掉
  `1 <= len(selected) <= 2`，只保留非空与同模型去重；空选择与 Manual 过滤后为空分别提示
  「请选择至少一个模型」「请选择使用 Manual 的模型」。模型顺序仍按载荷顺序，逐模型校验
  高度、模式与选项的逻辑未动。
- 前端（`static/app.js`、`static/index.html`）：`startSimulation()` 的本地校验改为
  「请选择至少一个模型」；模型组说明由「一次最多两个模型」改为「可同时勾选多个模型」。
  勾选展开、Manual JSON、驱动参数策略与提交载荷字段均未改。
- 导出（`src/thermodensity/services/export_service.py`）：允许一个或多个不同模型的网格
  结果，逐模型写出 NetCDF、CSV、Parquet、PNG；仍只在恰好两个模型时生成 `comparison.nc`、
  并列图与差值图，三个及以上模型不生成成对比较制品，避免出现可选却无法导出的运行。
- 下游边界：`_views()` 与 `map_view()` 本就按模型索引生成单模型视图，`draw_time_series`
  按字段循环绘制并自动分配颜色，无需改动；并列地图、差值图、比较页与历史打开/重跑仍是
  双模型语义，属独立功能，本次不放宽。
- 测试（`tests/web/conftest.py`、`tests/web/test_console.py`）：夹具改为接受任意数量的
  `ExampleAdapter`，按模型序号提供 10/20/30 sfu 的合成驱动，默认两模型行为不变。新增
  `test_simulation_accepts_more_than_two_models`：三模型全球模拟按序得到 first/second/
  third，视图为 `0/1/2` 且无 `both`，`view=2` 只画 third；导出 12 个逐模型文件加
  `summary.json`，无 `comparison.nc`；三模型时间序列可绘制；空选择返回 400 与「至少一个
  模型」。面板结构测试补充：「可同时勾选多个模型」存在、「最多两个模型」与
  「一至两个模型」不再出现在模拟面板/脚本中。
- 质量：`env -u PYTHONPATH .venv/bin/python -m pytest -q` **222 通过、0 失败**；
  `ruff check`、`ruff format --check`（157 文件）、`mypy src/thermodensity scripts`
  （100 文件）与 `git diff --check` 通过。未执行真实模型 smoke test，行为验证全部使用
  离线合成适配器。
- 文档：`docs/USER_GUIDE.md` 把「一个或两个」「一至两个」改为「一个或多个」，并说明
  三个及以上模型只有逐模型视图与逐模型文件；`docs/ARCHITECTURE.md` 的时间序列对齐约束
  改为「一个或多个」；CHANGELOG 未发布段新增本次改动。

## 2026-12-03 · 移除模拟页的 SET 快捷入口

- 需求：删除模拟输入面板底部的「准备 JB2008 的 SET 历史数据」按钮；SET 数据准备改由
  「数据源与同步」页按数据源执行，模拟页不再提供跳转与区间预填。
- 前端（`static/index.html`、`static/app.js`、`static/app.css`）：删除 `#set-link` 按钮与
  `prepareSetWindows()` 跳转函数及其事件绑定，面板底部只保留「开始计算」；
  `.form-actions` 由左右分布改为右对齐，移除 `.form-actions .link` 规则。模型勾选、
  参数校验、驱动参数策略与提交载荷未变。
- 后端：`POST /api/sync/windows` 与 `StudioState.set_windows()` 保留，仍返回各产品按
  模型驱动规则计算的 UTC 区间；当前页面不再调用，脚本或其他调用方可继续使用。
- 测试：模拟面板结构测试断言 `id="set-link"` 不存在，脚本测试断言
  `prepareSetWindows` 已移除；其余 222 项离线测试通过。
- 质量：`env -u PYTHONPATH .venv/bin/python -m pytest -q` **222 通过、0 失败**；
  `node --check static/app.js`、`ruff check`、`ruff format --check`（157 文件）、
  `mypy src/thermodensity scripts`（100 文件）通过。
- 实测：隔离数据根启动控制台并滚动到面板底部，只显示右对齐的「开始计算」，无残留空缺
  或错位；提交按钮仍在首屏滚动一屏内可见。
- 文档：`docs/USER_GUIDE.md` 的 JB2008 SET 段落改为在「数据源与同步」页选择 JB2008、
  设置 UTC 时间段后执行全量下载或补全；CHANGELOG 未发布段新增本次改动。

## 2026-12-03 · 模型与驱动模式的选择说明

- 需求：在「模型与驱动模式」中，每次选择驱动模式或模型内部选项后，紧邻控件用较小字号
  说明它是什么、适用场景、对计算结果的影响及与同组选项的区别，不能只显示名称。
- 后端（`src/thermodensity/web/state.py`）：新增 `MODE_HELP`（Automatic/Database/Manual
  的来源、是否读本地库、补齐条件与失败边界）和 `MODEL_OPTION_HELP`（NRLMSIS 的
  `geomagnetic_activity`：默认 storm、`default_text`、daily 与 storm 两条说明）。
  `/api/bootstrap` 增加 `mode_help`，`_model_payload()` 只在模型确有对应选项时附带
  `option_help`，其他模型与选项不受影响。
- 说明内容：daily 为“只用当天日 Ap（pymsis +1），适合常规时段或长序列，无法体现 3 小时
  尺度扰动”；storm 为“用当前及之前约 60 小时的 20 个连续 3 小时 ap（pymsis −1），适合
  磁暴与扰动期，缺 20 个 bin 会失败”；默认说明补充“Automatic/Database 默认 storm，
  Manual 未提供 ap_history 时按 daily 计算”，避免把默认值误解为所有模式一致。
- 前端（`static/app.js`、`static/app.css`）：驱动模式下拉与每个模型选项下拉后各加一个
  `.field-help` 段落；`syncModeHelp()`/`syncOptionHelp()` 在 change 时重写文本，空值优先用
  `default_text`，无说明时隐藏。选项的已选值回填移入构建循环，重绘后说明与选中值同步。
  样式为 11 px、1.5 行高、`--muted`，紧贴在控件下方，不改动下拉框与分组布局。
- 测试：`test_index_bootstrap_and_static_assets` 校验 `mode_help` 覆盖三种模式且非空；
  新增 `test_model_option_help_explains_daily_and_storm`（默认值、两个取值及“日 Ap/3 小时/
  daily/60 小时”等语义）与 `test_simulation_script_renders_model_help_next_to_controls`
  （脚本含 `mode_help`/`option_help`/`field-help`/两个同步函数）。
- 质量：`env -u PYTHONPATH .venv/bin/python -m pytest -q` **224 通过、0 失败**；
  `node --check static/app.js`、`ruff check`、`ruff format --check`（157 文件）、
  `mypy src/thermodensity scripts`（100 文件）通过。
- 实测：隔离数据根启动控制台截图核对默认、daily、Database 三种状态。默认显示
  “Automatic 与 Database 默认使用 storm…Manual 未提供 ap_history 时按 daily 计算”，
  选择 daily 后立即换成日 Ap 说明，驱动模式切到 Database 后换成“只读本工作区 DuckDB…
  未补齐时缺测会使该模型失败”；两模型展开时说明各自独立更新。面板高度随之增加约
  120–140 px，仍可正常滚动与提交。
- 文档：`docs/USER_GUIDE.md` 在驱动模式表后补充“控件下方小字说明”的行为与 daily/storm
  示例；CHANGELOG 未发布段新增本次改动。

## 2026-12-03 · 拆分共用模式说明与模型操作说明

- 需求：Automatic 的说明改为各模型共用的基础文案，不再混写 NRLMSIS/JB2008 的具体
  操作；各模型分别补充自己的操作方式，保持术语一致、层级清晰且不丢原信息。
- 后端（`src/thermodensity/web/state.py`）：`MODE_HELP[Automatic]` 去掉模型名与来源
  括号，只保留“由模型的驱动提供方获取并缓存、不读本地 DuckDB、快速运行、上游失败、
  结果取决于版本与缓存”；Database 与 Manual 维持共用说明。新增 `MODEL_MODE_NOTES`，
  按模型 × 模式给出操作：NRLMSIS 为 pymsis/CelesTrak CSV、GFZ Fobs 与 81 日中心均值、
  JSON 需 F10.7/F10.7_81d/Ap 及 `ap_history` 的 storm/daily 分支；JB2008 为 SET 快照
  校验更新、SOLFSMY.TXT/DTCFILE.TXT、Manual 的 9 个驱动与整数 dTc。`_model_payload()`
  输出 `mode_notes`，前端无需按模型硬编码。
- 前端（`static/app.js`、`static/app.css`）：驱动模式 select 下先显示共用说明，再显示
  `.field-help.model-note`（左侧 2 px 竖线、前缀“本模型：”）；`syncModeHelp()` 在切换
  模式时同时更新两段，缺失说明时隐藏。内部选项说明与默认值文案不变。
- 测试：新增 `test_mode_help_is_shared_and_model_notes_are_specific`，断言 Automatic
  不含模型名，且两个模型各有 automatic/database/manual 三条并包含 pymsis/CelesTrak/
  GFZ/F10.7_81d 与 SET/SOLFSMY/DTCFILE/dTc；脚本测试补充 `mode_notes`、
  `data-model-note`、`model-note`。
- 质量：`env -u PYTHONPATH .venv/bin/python -m pytest -q` **225 通过、0 失败**；
  `node --check static/app.js`、`ruff check`、`ruff format --check`（157 文件）、
  `mypy src/thermodensity scripts`（100 文件）通过。
- 实测：隔离数据根截图核对 Automatic、Database、Manual 与仅勾选 JB2008 四种状态。共用
  说明与“本模型”补充分层清楚，切换模式即时更新；NRLMSIS 与 JB2008 各自显示对应操作。
  面板默认高度约 1364 px（Manual 展开 1517 px），仍在可滚动提交范围内。
-   文档：`docs/USER_GUIDE.md` 说明“共用基础说明 + 本模型补充”的阅读顺序；CHANGELOG
  未发布段新增本次改动。

## 2026-12-04 · 二维模拟结果的球面（正射）展示

- 需求：把已有单高度全球密度结果以球面呈现，复用现有地图的色标、海岸线、经纬网与
  导出管线，不新增数据源。正射球面只显示近半球，作为后续交互式三维视图的第一步。
- 后端（`src/thermodensity/visualization/density_map.py`）：`Projection` 增加
  `orthographic`，以 `ccrs.Orthographic(0°E, 0°N)` 渲染，中心经度/纬度提为
  `GLOBE_CENTRAL_LONGITUDE`、`GLOBE_CENTRAL_LATITUDE` 常量；单个球的画布改为
  5.6×5.2 英寸（多球按 5.6×n），避免方形球在 7.6 宽画布里两侧留白。`simulation_cli.py`
  的 `--projection` 增加同名选项。
- 前端（`static/index.html`）：密度模拟与多模型比较的投影下拉框各增加「球面（正射）」。
  拾取逻辑不变：`render.py` 仅在 `plate_carree` 返回 `pick=true`，正射球面点击时沿用
  既有提示「当前投影不支持点击采样，请使用经纬度输入」。
- 测试：新增 `tests/unit/test_map_projection.py` 三项，断言正射图使用
  `ccrs.Orthographic` 且中心为 0°E、画布四角留白而球面有着色，与 Plate Carrée 共用
  同一色标范围，未知投影仍被拒绝。
- 质量：`env -u PYTHONPATH .venv/bin/python -m pytest -m "not native_model" -q`
  **203 通过、25 跳过**；`ruff check`、`ruff format --check`（131 文件）、
  `mypy src/thermodensity`（92 文件）通过。
- 实测：用 2° 合成场渲染单球与双模型球（`.workbuddy/tmp/globe-render/`，未入库）。
  单球 5.6×5.2 英寸、球面撑满画布，海岸线与 60° 间隔经纬网清晰；双球共用一条色标，
  标题各自对齐；无 Cartopy 下载告警。
- 文档：`REQUIREMENTS.md` 投影段增加正射球面与「不支持格点拾取」的要求，
  `USER_GUIDE.md` 说明中心与查值方式，`ARCHITECTURE.md` 补充 `pick=false` 的原因，
  CHANGELOG 未发布段新增本条。

## 2026-12-04 · 可交互三维球面视图

- 需求：把二维全球模拟结果以可交互球面展示；鼠标与触控拖动可水平、垂直旋转，拖动
  响应流畅，旋转时球面内容与立体感稳定，桌面与移动端自适应。承接同日已完成的
  「球面（正射）」静态投影，仍不新增数据源。
- 后端（新增 `src/thermodensity/visualization/globe.py`）：把单个 `DensityField` 烘成
  2048×1024 的 2:1 等经纬纹理。网格先按纹理尺寸双线性重采样（经度 ±180° 环绕），再在
  `set_global()` 的 Plate Carrée 轴上一次 `imshow`；色标、Natural Earth 海岸线与 30°
  经纬网复用 `density_map` 的 `MAP_COLORMAP`、`_coastline` 与 `validate_color_limits`，
  球面与 PNG 因此不会各自漂移。改用单次 `imshow` 的原因是 1° 网格的 `pcolormesh` 会
  产生上千条单元边线，在纹理尺寸下显现为条纹。
- 接口（`web/render.py`、`web/state.py`、`web/server.py`）：`GET /api/globe` 返回 data
  URL 纹理、色标刻度与 11 个色标颜色、标签、模型、UTC、高度与 `substituted`；
  `globe_payload` 复用地图的 `scale` 与手动上下限，按 `(run_id, scale, limits)` 缓存至多
  6 份。并列图、差值图没有单一标量场，取第一个模型并置 `substituted`。无结果时返回
  400「运行全球模拟或从历史打开结果，暂无球面视图」。
- 前端（新增 `static/globe3d.js`，随包分发 `static/vendor/three.min.js` 与
  `three.LICENSE`）：three.js r155 全局构建，MIT 许可，文件头保留 `@license`。片元着色
  器按球面法线反算经纬度取色而非 UV，光照在视图空间用 `normalMatrix` 计算，旋转时地理
  内容与高光都不漂移，另加亚 LSB 抖动消除 8 位输出的明暗分带。Pointer Events 与
  `setPointerCapture` 统一鼠标和触控；垂直角限制 ±78°，惯性衰减用
  `pow(0.93, delta/16.7)` 保证帧率无关；`ResizeObserver` 按容器短边重算相机距离。
  `app.js` 在首次打开浮层时才注入 three.js 与控制器，`dispose()` 释放渲染循环、几何、
  材质与纹理；`Esc`、点击浮层外与「关闭」均可退出。
- 测试：新增 `tests/unit/test_globe_texture.py` 5 项（2:1 与签名、非 2:1 拒绝、手动上下
  限原样写入、经度接缝连续 <0.02、base64 往返）与 `tests/web/test_globe.py` 5 项（单模
  型载荷与 2048×1024、按运行 ID 缓存、`both` 与 `diff:absolute` 置 `substituted`、手动
  色标刻度、无结果 400、静态资源与页面元素到位）。
- 质量：`pytest -m "not native_model" -q` **213 通过、25 跳过**；`ruff check`、
  `ruff format --check src tests scripts`（142 文件）、`mypy src/thermodensity`
  （93 文件）、`node --check` 检查 `app.js` 与 `globe3d.js` 均通过。另核对 wheel 内已含
  `static/globe3d.js` 与 `vendor/three.min.js`（644,798 字节），SHA-256 与上游
  `three@0.155.0` 一致。
- 实测（`.workbuddy/tmp/e2e/`，未入库）：本地回环服务加无头 Chrome 158，隔离数据根。
  桌面 1280×860 与移动 390×844 两种视口打开浮层，`errors: []`；three.js 在打开前未加
  载、打开后加载，确认为按需注入。鼠标拖动把旋转从 `{yaw:-1.5708, pitch:0.12}` 变为
  `{yaw:-0.0908, pitch:0.3667}`，触屏拖动为 `{yaw:-0.2888, pitch:0.2909}`，两者都同时
  改变了水平与垂直角；「复位」精确回到初始视角；`Esc` 关闭浮层。移动端画布 390×687，
  球体完整未被裁切。
- 文档：`ARCHITECTURE.md` 增加纹理烘制与着色器两条模块契约，`USER_GUIDE.md` 新增
  「三维球面视图」小节，`ACCEPTANCE.md` 界面测试增加球面浮层的交互与自适应条目，
  `RELEASE_RIGHTS.md` 增加 three.js r155 的 MIT 条目与随包许可说明，CHANGELOG 未发布段
  新增本条。

## 2026-12-04 · 球面改为主显示区内嵌视图，撤掉正射投影

- 需求：取消「3D 球面」按钮的弹窗交互；投影选择器选「球面」后直接在主显示区显示可拖动
  旋转的球面并在该区域内交互；移除「球面（正射）」选项及其逻辑，其余投影行为不变。
- 后端：`Projection` 回到 `plate_carree`、`robinson` 两种，删除 `GLOBE_CENTRAL_*` 常量、
  正射分支与 5.6×5.2 画布特例，画布尺寸恢复 7.6×4.9；`simulation_cli --projection`
  同步收窄。`/api/map` 与 `/api/export` 对 `globe` 及其他未知值返回 400 并说明只接受平面
  投影，避免落到 500 或静默换投影。
- 前端：投影选择器以「球面」替换「球面（正射）」，选中即切换主显示区（色标与手动上下限
  仍由「应用地图设置」提交）；`.figure-frame` 内新增 `#globe-view`（舞台、画布、复位、
  色标、注记），删除 `#globe-open`、`#globe-overlay` 与整套浮层样式。`loadMap` 按投影
  分流到 `loadGlobe`，两者共用一个 `mapToken` 丢弃迟到响应：首屏 `/api/map` 晚于球面返回
  时曾把诊断行与 PNG 盖回球面，现已修复。导出在球面视图下提示切回平面投影。
- 样式：球面舞台高度 `clamp(320px, 52vh, 560px)`，画布绝对定位，避免 canvas 的 `width`
  属性把面板撑宽；≤720 px 侧栏改顶部横条、隐藏顶栏路径、工具条换行、状态栏分行，主显示
  区因此获得整宽。
- 测试：`tests/unit/test_map_projection.py` 改为断言两种平面投影的 CRS 与共用色标，并断言
  `globe` 不是 matplotlib 投影；`tests/web/test_globe.py` 改为断言主显示区元素、页面不含
  浮层与 `orthographic`，并新增 `/api/map`、`/api/export` 拒绝球面投影的 400。全量
  `pytest -m "not native_model"` **215 通过、25 跳过**；`ruff check`、`ruff format --check`
  （142 文件）、`mypy src/thermodensity`（93 文件）通过。
- 实测（`.workbuddy/tmp/e2e/verify_inline.js`，未入库）：无头 Chrome 158 加隔离数据根。
  投影选项为 `plate_carree, robinson, globe`，页面已无 `#globe-overlay` 与 `#globe-open`；
  three.js 在切到球面前未加载、之后加载。桌面 1280×900 画布 646×466，鼠标拖动由
  `{yaw:-1.5708, pitch:0.12}` 变为 `{yaw:-0.0908, pitch:0.3667}`；复位精确回位；切回
  Plate Carrée 后 `#map-image` 恢复 data URL 且球面隐藏；点导出弹出「球面视图不支持
  导出…」。移动端 390×844 画布 320×488、面板 370 宽无横向溢出，触屏拖动为
  `{yaw:-0.2888, pitch:0.2909}`，指针事件计数 down/move/up = 1/14/1，`errors: []`。
- 文档：REQUIREMENTS 地图段改为内嵌球面与导出限制，USER_GUIDE 重写「三维球面视图」并更新
  投影步骤，ARCHITECTURE 增加主显示区分流与画布定位契约、去掉正射描述，ACCEPTANCE 界面
  测试改为内嵌断言，DECISIONS 记录撤掉正射的理由与代价，CHANGELOG 合并两条未发布条目。

## 2026-12-04 · 二维时变剖面（纬度–时间 / 经度–时间）

- 需求：在既有密度模拟输出上新增两种二维时变视图。固定经度时横轴为时间、纵轴为纬度；
  固定纬度时横轴为时间、纵轴为经度；颜色表示密度；固定坐标与剖面格点可设置；标题、轴标签
  与色标须清晰，格式与既有输出一致。
- 领域层：新增 `core/section.py`。`SectionTimeSeriesRequest` 持有模型、固定经度或纬度、
  几何高度、剖面格点分辨率与显式 UTC 轴，校验方向、分辨率（1/2/5，拒绝 `bool`）、固定
  坐标范围、时间轴整除与 10,000 上限、总点数 200,000 上限，再以 `(time, axis)` 广播出
  `SimulationRequest`。时间轴校验从 `PointTimeSeriesRequest` 抽成
  `core/time_series.inclusive_time_axis`，两者共用同一套规则与报错文案。
- 服务层：`services/section_service.py` 提供 `SectionService.create_task`/`run`；
  `time_series_service` 抽出 `SeriesRequest` 协议与共享 `create_series_task`，定点序列与
  剖面走同一任务构造路径。`DesktopWorkspace` 增加 `section`，`manual_preview` 的采样分支
  同时接受两种序列请求。
- 绘图：`visualization/density_section.py` 每模型一栏，`pcolormesh` 以半步长构造的时间
  边界与 ±90°/±180° 端点作坐标边界，避免时间点落在格心造成半格错位；`suptitle` 为
  「起 → 止 UTC | 固定经度/纬度, 高度」，面板标题、`UTC`/`Geographic latitude [°]` 或
  `Geographic longitude [°]`、横向色标 `log₁₀(ρ / kg m⁻³)` 或 `Mass density [kg m⁻³]`
  与 `draw_map` 保持同一版式，沿用 `MAP_COLORMAP` 与 `validate_color_limits`。单栏时
  标题分两行（日期时间一行、固定坐标与高度一行），因为 7.6 in 宽的画布放不下整行，实测
  会被左右裁掉；两栏及以上仍为一行。
- 控制台：`web/render.section_view` 生成 PNG data URL 与诊断；`web/state.py` 新增
  `SectionOutcome`、`_section_requests`、`_section_operation`、`section_payload`，`kind`
  为 `section`，历史记 `last_output="section"`；`GET /api/section` 只接受 `log10` 与
  `linear`。模拟输出下拉新增两个选项，「空间」组新增固定经度、固定纬度与剖面格点，
  按模式置灰无关字段，工具栏提供 log₁₀/线性切换。
- 测试：新增 `tests/unit/test_section.py`（广播形状、参数化拒绝、绘图标题/轴标签/共用
  色标/线性标签/单栏标题折行、错位与错误轴拒绝）、`tests/integration/test_section_tasks.py`
  （`(4, 37)` 广播、进度总数、历史坐标与固定经度、驱动值广播）与
  `tests/web/test_console.py::test_section_views_run_and_render`（两种剖面跑通、形状、
  PNG 与诊断、非法色标 400、`/api/results?page=section`、缺参与固定经度越界）。
  面板与脚本测试改为断言六个选择器与 `payload.section`。
- 结果：相关三文件 45 项通过；`pytest -q -m "not native_model"` **234 通过、0 失败、
  25 取消选择**（43.07 s）；`ruff check .`、`ruff format --check .`（166 文件）、
  `mypy src/thermodensity scripts`（104 文件）通过。
- 环境注意：本机运行 Python 时被注入 `PYTHONPATH=…/sandbox-center-runtime-kit/shim`，
  该 shim 让 `Path.mkdir(exist_ok=True)` 对已存在的目录抛 `FileExistsError`，于是
  `test_backup_uses_filesystem_spelling_for_ap_paths` 报 `EEXIST`，本次渲染脚本的
  `mkdir(exist_ok=True)` 也复现了同一现象。用 `env -u PYTHONPATH` 复跑该文件 6 项全过、
  全量 234 项全过，说明与代码无关，只是本地执行环境的干扰。
- 目视核查（`.workbuddy/tmp/section_preview*.py`，未入库）：用合成场渲染纬度/经度两种
  方向、log₁₀/线性两种色标、单栏 24 小时与三模型并列共 6 张图，逐张核对标题、轴标签、
  色标方向与刻度。除单栏标题溢出（已改为两行）外，多栏共用色标、经度纵轴 ±180° 端点、
  时间边界与 15.2/22.8 in 版式均正常。
- 文档：REQUIREMENTS 增补两种剖面与上限、ARCHITECTURE 记录请求对象/服务/绘图/路由、
  DATA_DICTIONARY 说明剖面运行按普通广播请求保存且不进入网格缓存、USER_GUIDE 新增
  「二维时变剖面」操作步骤、ACCEPTANCE 补单元/集成/界面测试项、DECISIONS 记录复用广播
  请求与不导出的取舍、CHANGELOG「未发布」新增条目；NEXT_PHASE_PLAN 的候选改为「垂直高度
  剖面与时高立方体」，PROJECT_HANDOVER 的能力评估补上经纬向剖面。
- 未做：浏览器内的人工交互复核（切换输出模式、切色标、窄屏布局）未在本次执行，`tests/web`
  已覆盖 HTTP 与静态资源断言；剖面仍无导出格式，需要长期保存时按同一请求重跑或改用全球
  网格导出。

## 2026-12-04 · 驱动时间插值开关

起因是用户拿自己的 MSIS 剖面结果问「为什么有明显的阶层断点」。先按运行记录里的驱动原样
复算，min/max/mean 与界面完全一致（3.970928e-12 / 1.111478e-11 / 6.879221e-12），排除
取数与渲染问题；再逐列比对实际 ap 数组与 `utils.get_f107_ap(..., interpolate=False)`，
最大绝对差为 0。断点因此是模型对 3 小时分档 ap 与日值的瞬时响应：档边界跳变中位
0.0084 dex、p95 0.0493、最大 0.0739（约 18.6%），档内中位 0.0019，最大几次跳变与 ap
变化一一对应（如 01-01 15:00 ap 111→207 对应 18.6%）。同样影响定点时间序列。

- 核心：`core/schemas.py` 新增 `DriverInterpolation`（`step` 默认、`linear`）并作为
  `SimulationRequest` 字段；`GridRequest`、`PointTimeSeriesRequest`、
  `SectionTimeSeriesRequest` 透传。`models/base.py` 的 `ModelMetadata` 新增
  `driver_interpolations`，`nrlmsis21` 声明两种，`resolver.py` 在分派前拦截未声明能力
  的模型，`drivers/manual.py` 拒绝线性（驱动已按模型时标给出）。
- 插值：新增 `models/drivers/interpolation.py`，只放 `day_fraction`、`bin_fraction`、
  `blend`、`blend_each` 与 `BIN`/`DAY`。语义统一为「在相邻两个已发布样本之间按请求时刻
  的进度求值」：`ap_history` 的第 2–4 列等于同一连续函数在 `t−3h`、`t−6h`、`t−9h` 的
  取值，第 5–6 列因均值是线性运算而等价于先混合再平均，一条规则覆盖六列。
- Automatic：线性时额外调用 `utils.get_f107_ap(dates, interpolate=True)`，再用本地 CSV
  行独立复算三个日值与六个历史列逐项核对。新增 `effective_flux`（含 >400 sfu 射电暴
  替换）、`ap_value`、`next_ap_value`。`interpolation_status` 记 `time_linear`，
  `method` 前缀 `linear time interpolation between the two bracketing samples;`，并为
  F10.7/Ap 补基础说明，使线性路径始终有文案。
- Database：线性时多读次日 F10.7/Ap 与下一个 3 h bin，用 `blend(..., day_fraction(time))`
  与 `blend(..., bin_fraction(time))` 求值；`methods` 补对应文案。
- 接入：`ModelService.calculate`、`history_service.request_from_run`（旧记录缺字段按
  `step` 读）、`repositories/model_runs.parameters`、`web/state.py` 的三个请求构造器与
  能力校验、`app/simulation_cli.py` 的 `--driver-interpolation {step,linear}`、
  `web/static/index.html` 的下拉与说明、`app.js` 的载荷字段。缓存键仅在非默认时纳入该
  字段，避免为既有缓存制造无意义的新条目。
- 排障：真实数据端到端首跑在 `linear` 路径抛
  `Native linear ap history disagrees with the cache at 2025-01-01T12:12:00+00:00`。
  逐列比对发现差异恰为 1e-9 量级、语义无误：pymsis 用「自文件起点累计小时数」取模算
  插值比例，该数已达 6×10⁵ 量级，float64 分辨率使其与精确 UTC 算术相差至多约 2×10⁻⁹。
  实测 2024-12 与 2026-12 两段各 961 个时刻，最大偏差为 2.1e-10（日值）与 1.8e-9
  （ap 历史列），原 `atol=1e-9` 正好卡在边界。改为常量 `BLEND_TOLERANCE = 1e-6`：高于
  算术噪声三个数量级，低于任何取错样本、错列或错模式的 O(1) 偏差六个数量级。
- 测试：新增 `tests/unit/test_driver_interpolation.py`（11 项：进度与混合、请求默认值与
  非法值、三种请求对象透传、解析器拒绝未声明能力、仅 NRLMSIS 声明线性、Manual 拒绝、
  Database Provider 的两种取值）；`tests/integration/test_nrlmsis_drivers.py` 新增
  `varying_ap_csv` 与 `varying_bin_csv` 两个 fixture，前者核对日值与 3 h 档混合，后者
  断言线性下每 6 分钟恒定推进 1 ap、03:00 边界无台阶、边界样本与阶梯模式完全一致。
  控制台测试补载荷键、面板下拉与两个拒绝路径。
- 结果：`pytest -q -m "not native_model"` **247 通过、0 失败、27 取消选择**（48.66 s）；
  `pytest -q -m native_model` **27 通过**；`ruff check .`、`ruff format --check .`
  （168 文件）、`mypy src/thermodensity scripts`（105 文件）通过。
- 真实数据证据（400 km、120°E、2024-12-30 12:00 UTC 起 6 min 步长 × 91 个纬度，
  961×91，32/960 个相邻样本跨 3 h 边界）：`step` 边界 log₁₀ 变化中位 0.0084、p95
  0.0493、最大 0.0739，档内中位 0.0019，比值 4.36；`linear` 边界中位 0.0018、p95
  0.0051、最大 0.0070，档内 0.0019，比值 0.93，竖直缝消失。两模式密度差异中位 0.0062、
  最大 0.0728 dex，集中在边界附近的过渡区间。
- 文档：REQUIREMENTS 增补开关语义与限制、ARCHITECTURE 记录能力声明/取数/核对/缓存键、
  MODEL_VALIDATION 新增「驱动时间插值」小节（含公式、容差依据与实测影响）、
  DATA_DICTIONARY 说明请求字段与缓存键、USER_GUIDE 新增操作表、ACCEPTANCE 补测试项与
  实测证据、DECISIONS 记录五条取舍、CHANGELOG「未发布」新增条目。
- 未做：未改动 JB2008 与 DTM 的驱动处理（前者未声明该能力，后者尚未接入）；浏览器内的
  人工交互复核未在本次执行，`tests/web` 已覆盖 HTTP 与静态资源断言。

## 2026-12-04 · 把驱动时间插值并入 NRLMSIS 的地磁活动选项

上一版把插值做成共用「驱动参数策略」面板里的独立下拉，但只有 NRLMSIS 声明该能力，JB2008
选了必然报错。按反馈改为 NRLMSIS「地磁活动」下拉的第三个取值 `storm_interp`：磁活动输入与
`storm` 相同，驱动改为在相邻两个已发布样本之间过渡。

- 模型层：`nrlmsis21` 新增 `STORM_ACTIVITY = {"storm", "storm_interp"}`，`use_storm_history`
  与 `validate_inputs` 改用该集合，`model_options` 增加第三个取值。`validate_inputs` 追加
  一致性校验：`storm_interp` 必须搭配 `linear`，否则报
  `NRLMSIS storm_interp requires linear driver time interpolation`，不静默改写。
- 控制台：`StudioState._interpolation(options)` 改为按模型选项推导（`storm_interp` → `linear`，
  其余 `step`），`_selected_models` 的返回值增加该字段，三个请求构造器各自使用自己的取值，
  不再从载荷读全局 `driver_interpolation`。Manual 拒绝文案改为
  「Manual 模式不使用 storm_interp，请直接提供插值后的驱动值」。
- 前端：删掉「驱动参数策略」里的下拉与说明段落，`simulationPayload()` 去掉
  `driver_interpolation` 键。下拉选项由 `/api/bootstrap` 的 `options` 自动渲染，
  `MODEL_OPTION_HELP` 补 `storm_interp` 条目，并给 `storm` 补一句「驱动仍按发布分档」。
- 命令行：`--driver-interpolation` 默认改为 `None`，缺省时按该模型的
  `geomagnetic_activity=storm_interp` 推导，显式传入仍可覆盖（用于 daily + 线性等组合），
  避免用户选了选项却还要另加一个 flag。
- 测试：`ExampleAdapter` 新增 `options` 参数；控制台两个用例改为 `storm_interp` 推导与
  拒绝路径；面板测试改为断言策略面板里不再有插值控件；新增
  `test_storm_interp_is_a_storm_option_that_requires_linear`。插值单元测试 12 项、控制台
  51 项通过。
- 真实数据复验（400 km、120°E、961×91、6 min）：`storm` 仍为用户原始运行的
  3.970928e-12 / 1.111478e-11 / 6.879221e-12；`storm_interp` 为 3.630213e-12 /
  1.114849e-11 / 6.813098e-12，与 `driver_interpolation=linear` 的结果**逐元素相同**，
  来源状态为 `time_linear`。
- 结果：`pytest -q -m "not native_model"` **248 通过、0 失败、27 取消**（47.38 s）；
  `-m native_model` 27 通过；ruff（168 文件）、mypy（105 文件）通过。
- 文档：REQUIREMENTS 把开关改写为 `storm_interp` 语义、ARCHITECTURE 记录推导位置、
  MODEL_VALIDATION 补入口与一致性校验、USER_GUIDE 换成三选一表格、ACCEPTANCE 更新证据与
  测试项、DECISIONS 新增「并入地磁活动选项」的取舍、CHANGELOG 条目重写。

## 2026-12-04 · 扰动值展示面板

密度模拟页的三种时变结果（定点时间序列、固定经度剖面、固定纬度剖面）下方新增「扰动值」
面板，回答「这段时间里密度有多少来自空间环境扰动」。扰动值定义为当前结果减去平静参考；
平静参考不复制也不插值当前驱动，而是保留同一 `SimulationRequest` 的 UTC 轴、高度与经纬度，
只把驱动换成用户给定的常数，按 Manual 模式让同一模型内核重算，因此差异只来自驱动，且参考
运行作为独立 Manual 记录可复查。

- 模型层：`core/schemas.py` 新增 `DriverTrace`（模型、参数、单位、时间轴、原始宽度值），
  `models/base.py` 新增 `driver_traces()` 把广播驱动压成沿 UTC 的曲线并保留向量驱动尾轴
  （`ap_history` → `(samples, 6)`）。`ModelService.run()` 行为不变，新增
  `run_with_drivers()` 返回 `(DensityField, ResolvedDrivers)`，`_run()` 一并返回解析结果。
  `SimulationTask` 增加线程安全的 `add_driver_traces()`，定点序列与剖面在计算后把曲线挂到
  同一任务上，页面无需再算一次驱动。
- 参考运行：新增 `services/perturbation_service.py`。`reference_inputs()` 只取当前运行实际
  用过的参数（来自 `field.driver_metadata`），默认取曲线中位数并夹到模型声明范围，`dTc` 取 0；
  `resolve_inputs()` 校验提交值并回写实际取值，`manual_values()` 按 `expected_tags` 在模型
  自己的时标上铺常量；`quiet_request()` 保留全部坐标，只改驱动模式、插值与同步，并把
  `storm_interp` 还原为 `storm`（常量驱动下混合没有意义，不应声称插过值）。`run_reference()`
  经 `run_with_drivers()` 重算，`perturbation_delta()` 先核对形状、UTC 轴、空间坐标与模型
  再相减。常量来源记为 `data_source=user`、`product_id=quiet-reference`、`quality_flags`
  为 `synthetic`、`not_predicted`、`not_interpolated`，既说明它不是观测，也避免被缺测/
  预测策略拦截。
- 控制台：`web/perturbation.py` 把曲线压成载荷，阶梯驱动只保留每个平台的首尾端点（否则
  3 小时档的常量序列会有上千个重复点），超过 1500 点按等步长抽稀并置 `truncated`。
  `StudioState` 新增 `PerturbationRecord` 与 `self.perturbations`，`perturbation_inputs()`
  返回窗口、每模型曲线与参考值默认值，`start_perturbation()` 在提交线程先校验再交给 `Job`，
  `_perturbation_payload()` 合并已算模型、PNG 与统计表。网格、序列、剖面、历史打开与重跑、
  切换数据根都清空已算扰动值，避免旧结果配到新结果上。新增
  `GET /api/perturbation/inputs`、`POST /api/perturbation`（202）。
- 绘图：`visualization/perturbation.py` 的 `draw_perturbation()` 一维画 Δρ 曲线并加 0 基准线，
  二维按模型各画一栏 `pcolormesh`，共用对称 `RdBu_r` 色标；`web/render.py` 未改动，仍用
  `png_data_url()` 编码。
- 前端：`index.html` 在 `#empty-figure` 与 `#sample-area` 之间插入 `#perturbation` 区；
  `app.js` 新增 `loadPerturbation()`、`renderPerturbation()`、`renderPerturbForms()`、
  `computePerturbation()`、`renderPerturbResult()` 与 Canvas 2D 手绘的
  `drawPerturbChart()`，图表按参数分行（行首标注参数名与单位），同一行内每个模型一种颜色、
  图例按模型给出色块；悬停用 `nearestIndex()` 找最近采样并以浮窗显示时刻、模型、参数与
  数值，`ResizeObserver` 负责重绘；`updateBusy()` 在后台任务期间禁用面板按钮。
- 测试：新增 `tests/unit/test_perturbation.py`（20 项）与
  `tests/web/test_perturbation_console.py`（7 项，因 `tests` 无 `__init__.py` 且 pytest 用
  `prepend` 导入，控制台侧文件名加 `_console` 后缀避免与单元测试同名冲突）。覆盖驱动曲线
  折叠、参考值默认值、`quiet_request`、`resolve_inputs`/`manual_values` 的合法与非法输入、
  Δρ 与统计、`run_reference` 的 Manual 常量重算、曲线压缩与抽稀、一维/二维绘图、接口往返、
  多模型各一行、剖面结果、结果变更后清空。
- 结果：`pytest -q -m "not native_model"` **275 通过、0 失败、27 取消选择**（46.64 s）；
  `-m native_model` **27 通过**（8.06 s）；`ruff check .`、`ruff format --check .`
  （173 文件）、`mypy src/thermodensity scripts`（108 文件）通过；
  `scripts/acceptance/verify_web_console.py --clean` **11 项通过**（新增 `perturbation`
  检查：参考值越界返回 400，默认常量返回 Δρ 图与参考运行 ID）。
- 界面复核：用临时合成模型起本地服务，无头 Chrome 截图确认面板位置、窗口标签
  （`2026-12-02 16:00 UTC → 2026-12-04 04:00 UTC · 37 个 UTC 采样点`）、按参数分行的
  驱动图、图例与卡片布局，以及悬停浮窗（时刻、模型、参数名、数值）；把 F10.7 参考值由
  默认中位数 145.341 改为 140 后点「计算」，统计表均值由 7.094709e-14 变为 5.044740e-14，
  诊断行同步显示新常量与参考运行 ID，浏览器控制台无报错。合成模型只验界面链路，不代表
  任何模型的科学结果。
- 文档：REQUIREMENTS 增补扰动值要求与合成输入标注、ARCHITECTURE 记录服务/压缩/状态清理、
  DATA_DICTIONARY 新增「平静参考运行」小节、USER_GUIDE 新增操作步骤、ACCEPTANCE 补界面
  测试项与实测证据、CHANGELOG「未发布」新增条目。
- 未做：真实数据下的 Δρ 未核对（本次只有合成模型与离线 fixture）；Δρ 与统计不落库、不
  进缓存，也不提供导出；参考值不随历史结果保存，重新打开历史需重新计算。

## 2026-12-04 · 扰动图纵轴刻度与 MSIS ap 七列核对

- 问题一：扰动值面板的驱动图把「数据范围上下各留 8% 余量」的边界直接当刻度标签。
  实测 `Ap` 数据 11.0–29.0 时标签为 `-0.52` 与 `21.52`，`F10.7` 为 `127.9` 与 `187.1`，
  既不是数据值，ap 还出现负值，读数无法与曲线对应。根因在 `app.js` 的 `perturbDomain()`：
  它返回带余量的绘图范围，绘图循环却把这个范围的两端当成刻度文字。
- 修复：拆成 `perturbRange()`（只取真实最小/最大值）与 `perturbTicks()`（按 1/2/5×10ⁿ
  取整，最多 4 个刻度），绘图范围改取首末刻度，每个刻度各画一条网格线并在同一 y 位置
  标注数值；`perturbY()` 与标签共用同一 domain，显示值与线位置严格对应。实测 F10.7 数据
  125.0–182.9 得到 `120 / 160 / 200`，Ap 11.0–29.0 得到 `10 / 20 / 30`。
- 问题二：MSIS 的 `aps` 应为 7 列（日 Ap；当前、前 3/6/9 小时各 1 个 3 h ap；
  12–33 h 与 36–57 h 各 8 个 bin 的均值）。核对结论是**代码没有简化成单值**：
  `history_columns()` 产出 6 个历史分量，`Nrlmsis21.calculate()` 用
  `ap = repeat(Ap, 7)` 后写入第 1–6 列，`geomagnetic_activity` 只在有无历史时取 1/−1。
  用真实 GFZ ap 复算 2024-05-10 12:00 UTC：20 个 bin 前 8 个为
  `[22, 7, 9, 12, 12, 7, 9, 4]`，6 个历史分量为 `[22, 7, 9, 12, 6.125, 5.125]`，
  截获 pymsis 入参为 `[[12, 22, 7, 9, 12, 6.125, 5.125]]`，7 列、6 个不同值。
  daily 模式按 pymsis 要求把日 Ap 复制到 7 列；平静参考把用户常数填入 6 个历史分量，
  日 Ap 由独立输入提供，三者语义都正确。
- 显示澄清：`ap_history` 行标题加「6 个分量」，参考值卡片注明常数填入全部分量，
  NRLMSIS 另注明「共收到 7 个 ap 输入」；此时面板只画第 1 个分量，下一节改为逐分量绘制。
- 测试：`tests/unit/test_model_contract.py` 新增
  `test_daily_mode_repeats_daily_ap_across_all_seven_columns`（daily 模式 7 列均为日 Ap），
  与既有 `test_storm_history_preserves_explicit_components`（6 个分量原样进入 `aps`）互补。
- 结果：`pytest -q -m "not native_model"` **276 通过、0 失败、27 取消**（48.40 s）；
  `-m native_model` **27 通过**（8.94 s）；`ruff check .`、`ruff format --check .`
  （173 文件）、`mypy src/thermodensity scripts`（108 文件）通过；无头 Chrome 复核刻度与
  说明文案，控制台无报错。
- 文档：USER_GUIDE 说明取整刻度与 7 个 ap 输入、ACCEPTANCE 新增本节证据、CHANGELOG 增补修复条目。

## 2026-12-04 · 扰动图按分量绘制

上一版只画向量驱动的第 1 个分量：`web/perturbation.py` 的 `curve_payload()` 取了
`values[:, 0]`，前端每个模型也只生成一条 series，所以 6 个 ap 历史分量在图上仍是一条线。

- 后端：`curve_payload()` 改为保留全部分量，新增 `component_values`（6 × 点数），
  `values` 仍为第 1 个分量以兼容既有调用；阶梯压缩与抽稀改为先算索引再切片，
  保证各分量共用同一时间轴。`_compress_indices()` 在**任一**分量变化时保留该点，
  避免只按第 1 个分量压缩而丢掉其他分量的台阶。
- 前端：每个分量生成一条 series，颜色区分模型、线型区分分量（实线、`7 4`、`2 3`、
  `9 3 2 3`、`14 4`、`9 3 2 3 2 3`）；图例在模型色块后增加「分量 1–6」线型样例
  （内联 SVG，按 `currentColor` 着色）；浮窗按模型分组，列出 `#1 … #6` 六个数值；
  向量行高按 `62 + 10 × (分量数 − 1)`（上限 124）增高，标量行仍为 62。
- 验证：无头 Chrome + 两个合成模型（各 6 个分量）确认 `ap_history` 行绘制 12 条线
  （2 × 6），6 种线型齐全，图例列出模型与分量，浮窗显示每个分量的不同数值，
  控制台无报错；刻度仍为 0/20/40 一类的整值。
- 测试：`tests/unit/test_perturbation.py` 新增
  `test_curve_payload_keeps_a_change_in_a_later_component`（第 2 个分量出现尖峰时不得被压缩掉），
  并把向量载荷断言扩展到 `component_values` 的三行数值。
- 结果：`pytest -q -m "not native_model"` **277 通过、0 失败、27 取消**（46.45 s）；
  `ruff check .`、`ruff format --check .`（173 文件）、`mypy src/thermodensity scripts`
  （108 文件）通过。
- 文档：REQUIREMENTS 补分量绘制要求、ARCHITECTURE 记录载荷与压缩索引、USER_GUIDE 改写
  分量说明、ACCEPTANCE 更新实测证据、CHANGELOG 增补条目。

## 2026-12-04 · 平静参考的 ap 历史改为随日 Ap 推导

- 需求：计算 MSIS 平静参考时不再输入 ap 历史。理由是该参考表达稳定的平均活动水平，
  六个 3 h 分量没有独立信息，逐个填写既无观测依据也容易误填成某段暴时过程。
- 声明：`DriverRequirement` 新增 `quiet_reference_from`。NRLMSIS 的 `ap_history`
  声明 `quiet_reference_from="Ap"`，派生关系留在模型元数据里，服务与前端都不写死模型名。
- 服务：`reference_inputs()` 先算各驱动默认值，再把派生分量复制成源驱动的默认值
  （两轮计算，与驱动在 provenance 中的顺序无关）；源驱动不在本次运行中时退回独立输入。
  `resolve_inputs()` 不再要求派生分量提交，旧客户端提交同值仍接受、提交不同值报
  「ap_history 由 Ap 推导，不接受单独指定的参考值」，不静默忽略。`manual_values()`
  把派生分量的来源版本记为 `manual constant from Ap`，其余质量标识不变。
- 界面：参考值卡片只渲染独立输入（MSIS 为 F10.7、F10.7_81d、Ap），派生分量只留
  一行说明「ap_history 含 6 个分量，不再单独输入，全部取 Ap 常数」，标题计数改为
  「3 个输入 · 1 项随源驱动」；诊断行写成 `ap_history=11（随 Ap）`。
- 核对：真实 MSIS 元数据 + 合成驱动下，只提交三个值即可解析，`ap_history` 形状 (3, 6)
  且全等于 Ap；monkeypatch 捕获 pymsis 入参为 7 列同值 `[11]*7`，`geomagnetic_activity=-1`，
  即日 Ap 与六个历史分量同值，storm 开关与列序未变。
- 结果：`pytest -q -m "not native_model"` **281 通过、0 失败、27 取消**（48.29 s），
  其中 `tests/unit/test_perturbation.py` 24 通过、`tests/unit/test_model_contract.py` 31 通过；
  `scripts/acceptance/verify_web_console.py --clean` 11 项通过；
  `ruff check .`、`ruff format --check .`（154 文件）、`mypy src/thermodensity scripts`
  （108 文件）通过。
- 文档：REQUIREMENTS 补派生分量要求、ARCHITECTURE 记录两轮默认值与提交校验、
  DATA_DICTIONARY 补常量来源两类与 `manual constant from Ap`、MODEL_VALIDATION 说明
  这是合成参考假设而非观测简化、USER_GUIDE 改写卡片与 ap 输入说明、ACCEPTANCE 新增
  实测证据并标注旧结论被取代、DECISIONS 记录取舍、CHANGELOG 增补条目。
- 未做：真实数据下的 Δρ 未在本次重算；参考运行仍不保存到可重放的 UI 状态，重开历史需重算。

## 2026-12-04 · 合并扰动值面板并标记 v1.3.0 本地开发基线

- 需求：把 `feat/perturbation-panel` 合入 main，并把当前状态标记为 1.3 版本。
- 合并：`9cc9bc6`（merge(perturbation): bring the quiet-reference perturbation panel
  into main），5 个提交、27 个文件 +2465/−7；新增 `services/perturbation_service.py`、
  `visualization/perturbation.py`、`web/perturbation.py` 与三项测试，无冲突。
- 版本：`pyproject.toml` 1.2.0 → 1.3.0，`uv.lock` 同步（仅项目版本一行）；
  README、PROJECT_HANDOVER 与 `tests/web/test_console.py` 的版本断言更新；
  CHANGELOG 的「未发布」段转为「2026-12-04 · v1.3.0 本地开发基线」，并说明它不是正式发布。
- 验证：`pytest -q -m "not native_model"` **281 通过、0 失败、27 取消选择**（47.40 s）；
  `pytest -q tests/model_regression` **10 通过**；
  `scripts/acceptance/verify_web_console.py --clean` **status: passed**、`failures` 为空；
  `ruff check .`、`ruff format --check .`（173 文件）、`mypy src/thermodensity scripts`
  （108 文件）通过；`python -m build` 产出 `thermodensity_studio-1.3.0.tar.gz` 与
  `-py3-none-any.whl`，wheel 元数据 `Version: 1.3.0`；`import thermodensity` 读取到
  `1.3.0`。
- 门槛：正式发布门槛未全部满足——MVP 仍为 45/46（D.7 因 NRLMSIS 2.1 与 JB2008 的注册状态
  均为 `experimental`、许可待确认而未勾选），干净环境安装、完整全球网格、多模型对比、
  NetCDF 元数据核对、目标平台实测与最终验收报告未在本轮执行。`v1.3.0` 标签因此只表示
  本地开发基线，不得当作正式发布。
- 标签：`v1.3.0`（annotated，指向本节所在提交）。

## 2026-12-04 · 导航结构调整

- 需求：一级导航固定为「密度模拟」「多模型比较」「环境参数预览」「模型管理」「数据源管理」
  「Studio设置」六项并按此顺序排列；「数据源与同步」改称「数据源管理」，环境预览页改称
  「环境参数预览」；「总览」与「运行历史」并入 Studio设置作为页内分区，不再独立占一级入口。
- 实现：`static/index.html` 重排 `#nav` 的六个 `data-page` 按钮与文案，把原 `page-history`、
  `page-overview` 合并为 `page-settings` 的两个 `role="tabpanel"` 分区；`app.js` 的
  `showPage()` 新增 `settings` 分支，并新增 `showSettingsTab()` 负责分区切换、数据加载、
  `aria-selected`/`tabIndex` 与左右方向键切换；`app.css` 增加 `.settings-head`、`.settings-tabs`、
  `.settings-tab` 与 `.settings-pane`。原 `history-*`、`overview-*` 元素 id 与接口调用未改动。
- 测试：新增 `test_navigation_has_six_entries_and_nests_overview_in_settings`，断言导航项顺序与
  文案、旧入口已移除、页面分区与导航项一一对应、设置页分区顺序与脚本分支；
  `test_browse_page_uses_a_checkbox_parameter_group` 的旧文案断言改为「环境参数预览」。
  `TMPDIR=$PWD/.workbuddy/tmp pytest -q -m "not native_model"` 为 **281 通过、1 失败、
  27 取消选择**（53.15 s）；失败项 `tests/integration/test_backup.py::
  test_backup_uses_filesystem_spelling_for_ap_paths` 报 `FileExistsError`（沙箱文件系统垫片对
  `mkdir(exist_ok=True)` 的处理），单独复跑同样报错，与本次改动无关；`tests/web/test_console.py`
  30 项全部通过；`ruff check .`、`ruff format --check .`（173 文件）与 `node --check
  static/app.js` 通过。
- 文档：REQUIREMENTS 按新导航顺序重排页面小节并新增 Studio设置 分组，USER_GUIDE 更新页面名称
  与入口路径，ACCEPTANCE 更新环境参数预览条款与人工复核的导航清单，CHANGELOG 增补条目。
- 界面实测：以临时数据根启动控制台，用无头 Chrome 打开页面并读取 DOM——`#nav` 依次为
  密度模拟/多模型比较/环境参数预览/模型管理/数据源管理/Studio设置；点击 Studio设置 后
  `page-settings` 为活动页，默认「总览」分区 `aria-selected=true` 且显示总览面板；点击
  「运行历史」后焦点与选中样式转移、`settings-pane-history` 显示运行历史表格。截图仅作
  本地核对，未提交。
- 未做：未运行 `scripts/acceptance/verify_web_console.py`；该脚本不检查导航结构。

## 2026-12-04 · 球面经纬网标注与保留结果组比较

- 需求：① 球面视图缺少坐标信息，需补经纬度网格标注并在已标注经度上同步显示地方时；②
  「并排显示两个球面视图」选项无效；③ 多模型比较需支持球面、时序需支持结果比较，比较
  对象不能只默认最新一组，每类结果至少保留 5 组可比较的历史结果。
- 实现（后端）：新增 `web/library.py`（按类保留最近 8 组，`ResultLibrary.select()` 按序解析
  ID，`describe()` 生成标签与比较所需摘要）与 `GET /api/library?kind=`；`StudioState` 在每次
  产生新结果时 `_remember()`，切换数据根时 `clear()`；`_comparison_selection()` 解析
  「结果组 ID:模型 ID」，校验类型与网格，缺省才退回最新组；`_comparison_titles()` 为跨组比较
  提供分面标题（各自 UTC 与高度），差值在 `require_aligned` 不成立时明确报错；
  `render.py` 新增 `local_mean_solar_time()`（UTC + 经度 × 4 分钟，含 `day_offset`）、
  `_globe_annotations()`、`globe_compare_view()`（两个纹理共用色标）与
  `globe_difference_view()`（差值纹理）；`density_time_series.py` 新增
  `draw_series_comparison()`（颜色按模型、线型按组），`density_map.py` / `density_section.py`
  支持逐面板标题；`/api/series` 与 `/api/section` 支持 `results=id,id` 多组比较。
- 实现（前端）：球面面板改为 `data-globe-*` 钩子的双舞台结构，`app.js` 按 `textures[]` 长度
  显示一个或两个 `Globe3D` 实例、多余的实例 `dispose()`；`globe3d.js` 新增 `setAnnotations()`
  ——半径 1.002 的经纬网 `Line` 组（赤道与本初子午线加亮，靠深度缓冲遮挡背面），以及按球面
  法线逐帧投影、以 `1/d` 地平线阈值淡入淡出的 DOM 标注，经线标注带地方时、跨日界标注
  `±1d`，纬线标注放在左侧避让；比较页新增结果类型选择、A/B 分组下拉框、时序与剖面多选
  列表、球面投影与相应图框。
- 测试：新增 `tests/web/test_library.py` 7 项（保留 ≥5 组、手动 A/B、跨组只并列、网格不一致
  拒绝、时序叠加 2 组、剖面并列与方向校验、切换数据根清空、双球面与差值球面）；改写
  `tests/web/test_globe.py` 中旧的 `substituted` 断言为 `textures[]`/`kind` 契约，新增经纬网
  标注/地方时/跨日界/默认视图 3 项；`test_static_assets_reference_existing_elements` 增加球面
  `data-*` 钩子与标记的一致性校验。
  `pytest -q -m "not native_model"`（`--basetemp` 指向工作区）为 **290 通过、1 失败、
  27 取消选择**（61.60 s）；失败项 `tests/integration/test_backup.py::
  test_backup_uses_filesystem_spelling_for_ap_paths` 报 `FileExistsError`（沙箱文件系统垫片对
  大小写变体路径 `mkdir(exist_ok=True)` 的处理），单独复跑同样报错、与本次改动无关；
  `pytest -q tests/model_regression` **10 通过**；`ruff check .`、`ruff format --check .`
  （175 文件）、`mypy src/thermodensity scripts`（109 文件）、`node --check static/app.js`、
  `node --check static/globe3d.js` 通过。
- 标注几何实测：本沙箱内 Chrome 无法启动（`--headless` 直接以崩溃退出，无截图产出），改用
  Node 加载随包的 three.js r155，配最小 DOM/渲染器桩执行 `globe3d.js`：默认视角下 11 条经线与
  4 条纬线生成 15 个标注，其中 8 个可见（`60°W/30°W/0°/30°E/60°E` 带 `12:00` 与
  `30°S/30°N/60°N`），赤道标注按设计不与经线标注同排；拖动 150 px（约 47°）后可见经线集合
  变为 `90°W…0°`，即转到背面的标注被隐藏。另用真实 three.js 矩阵验算：520×420 舞台上
  0°E 锚点投影落在 x=260（正中），±30° 关于中心对称，纬线标注随视角俯仰在左右侧翼移动而
  不越出球面。
- 文档：需求补充球面经纬网/地方时/双球面条款与结果组比较条款；用户指南重写「三维球面视图」
  并新增比较页操作步骤；架构补充结果库、比较解析、标注投影与双舞台四条契约并删除旧的
  `substituted` 说明；决策记录保留策略、引用格式、跨组不差值、平太阳时与 DOM 标注的理由；
  CHANGELOG 增补条目。
- 未做与风险：未运行 `scripts/acceptance/verify_web_console.py`（该脚本不含球面与比较页选择
  检查）；球面标注在极区高俯仰角时纬线标注会因接近地平线而淡出，属预期行为；结果库只在
  内存中，进程退出后需从运行历史重新打开。

## 2026-12-07 · 时序与剖面的差值视图、控制台溯源摘要

- 需求：① 多模型比较中为定点时序与时变剖面新增相对差、绝对差、对数差三种视图并可正常切换；
  ② 修复从模型比较切回密度模拟点击「计算扰动值」导致界面卡死的故障，且不影响既有功能。
- 卡死根因（实测，不是扰动计算）：`/api/results?page=simulation` 把 `model_run_inputs` 的逐点
  驱动数组与 `request` 的坐标数组整包下发，193 采样 × 2° 剖面单条记录 **41.79 MB** JSON
  （`inputs` 27.2 MB、`request` 1.7 MB）；页面 `JSON.stringify(…, null, 2)` 生成 68,440,783
  字符的文本节点，赋值 240 ms、布局 1371 ms，其间标签页无响应，点击看起来像卡死。后端
  `.workbuddy/tmp/repro_hang.py` 与 `stress_figures.py` 连续 6 轮扰动计算均 0.17–0.21 s 完成，
  说明计算路径本身正常。
- 实现（摘要）：新增 `web/provenance.py`。标量原样保留；`request.time_utc` 与
  `inputs.driver_time_tags` 只留 `count`/`first`/`last`；`altitude_km`/`latitude_deg`/
  `longitude_deg` 与 `actual_driver_values` 只留 `count`（元素总数，含空值）/`valid`（有限值
  个数）/`min`/`max`/`median`，另给嵌套 `shape`（最多 3 维，标量驱动为 `[]`）；`source_records`
  最多 8 条并在超出时记 `{"omitted": n}`；记录带 `per_point_arrays: "summarized"` 与中文说明。
  `_grid_payload`/`_series_payload`/`_section_payload`/`_comparison_payload` 与比较页的 `records`
  统一走该投影，单条真实记录由 384 ms 降到 6.6 kB（原先 `ap_history` 180 个分量使
  `component_ranges` 单项 87.6 kB，故只给 `shape`）。前端 `setCodeText()` 加 `MAX_CODE_CHARS`
  上限并说明截断，避免任何来源再把巨型文本塞进 DOM。
- 实现（差值视图）：`render.py` 新增 `_difference_pairs()`（逐模型 `compare_fields()`，与网格差值
  图同掩膜）、`_difference_diagnostics()`、`series_difference_view()`、`section_difference_view()`；
  `density_time_series.draw_series_difference()` 用线性纵轴 + 零基准线；`density_section.
  draw_section_difference()` 每模型一栏、对称 `Normalize(−limit, limit)`、`RdBu_r`（与扰动图共用
  `DIVERGING_COLORMAP`）。`StudioState.series_payload()`/`section_payload()` 接受 `view`，返回
  `view` 与 `views`；`_pair_problem()`/`_series_pair()`/`_section_pair()` 决定可用性：恰好两组、
  模型集合与顺序一致、`require_aligned` 逐模型通过，剖面另需同方向、同固定坐标、同分辨率。
  不满足时 `views` 只列叠加/分面，直接请求 `diff:*` 返回中文 `ApiError`。前端两个 `view` 下拉框
  与 `loadSeriesOrSectionImage()` 共用一条加载路径，请求带 `view`、按 `data.views` 重填下拉框，
  视图失效时回退 `overlay`/`panels` 重试一次。
- 实现（图内文字）：默认字体 DejaVu Sans 无中文字形，原先进图的标题会被渲染成方框。跨结果组
  分面标题（`_comparison_titles()`）、剖面分面标题与差值纵轴说明改为 ASCII；新增
  `ResultEntry.figure_label` 专供图内使用，中文 `short_label` 保留给结果选择器；诊断行仍用中文。
- 测试：`tests/unit/test_provenance.py`（7 项，含 `> 2 MB → < 20 kB` 体积上界与标量驱动）；
  `tests/web/test_console.py` 新增时序/剖面差值视图切换与 `views` 清单、单组报错、未知键报错、
  未对齐与不同剖面线报错、视图回退，以及前端下拉框与 `MAX_CODE_CHARS` 静态检查（3 项）；
  `tests/unit/test_section.py`、`tests/unit/test_time_series.py` 补差值图契约（对称范围、
  零基线、无中文字形）3 项；`test_section_comparison_uses_one_panel_per_group` 改为校验 ASCII
  分面标题。`tests/web/test_console.py::test_time_series_runs_and_renders` 的断言改为摘要形态。
- 验证：`env -u PYTHONPATH .venv/bin/python -m pytest tests -q --basetemp=…` 全量 348 通过、0 失败
  （64.27 s）；`scripts/acceptance/verify_web_console.py --clean` 为 `status=passed`，
  `series_workflow.difference_views` 返回三种差值视图；`ruff check`、`ruff format --check`
  （150 文件）、`mypy src`（102 源文件）通过。浏览器端用 Chrome + CDP 驱动真实控制台复验：
  四种视图逐一可切换并更新图片与诊断；只留一组而当前仍是差值视图时下拉框自动退为叠加且图片
  照常显示；从比较页回到密度模拟点「计算」后 Δρ 图与统计表 403–405 ms 出现，点击后立即执行的
  一次强制布局为 0 ms，`provenance-text` 3,619 字符、DOM 1,085 节点、JS 堆 2 MB。
- 文档：需求补充三种差值视图、可用性判定、图内文字与溯源摘要三条；架构补三条契约（差值渲染、
  图内字符集、溯源投影）；数据字典新增「控制台溯源摘要」；用户指南补充视图下拉框与回退说明；
  CHANGELOG 增补。
- 未做与风险：差值视图仍只在两组之间成立，三组及以上只给叠加/分面；剖面差值要求同分辨率，
  2° 与 1° 混选会被拒绝而不是重采样；溯源摘要不含逐点数组，逐点核对必须打开运行历史或导出文件；
  直接跑 `pytest` 时宿主的 `Path.mkdir` 垫片不透传 `exist_ok`，会让
  `test_backup_uses_filesystem_spelling_for_ap_paths` 在大小写不敏感路径上报 `EEXIST`，
  按既有约定用 `env -u PYTHONPATH` 运行即通过（已在 HEAD 同一代码上复现同一差异）。

## 2026-12-07 · 多模型比较的偏差统计

- 需求：恢复多模型比较分析能力，在保留并列展示与三种差值视图的前提下，为每个模型结果补充
  相对偏差、绝对偏差等统计；明确参照对象，正确处理空值、零值与异常数据，不影响原有展示与
  交互。
- 实现（内核）：`compute/comparison.py` 新增 `DeviationMetrics`、`DeviationSummary`、
  `deviation_summary(reference, candidate)` 与 `single_deviation(reference, candidate)`。
  参照固定为差值公式中的 B：绝对偏差 `candidate − B`，相对偏差以 B 为分母。差值图与统计共用
  `_pair_masks()`，非有限值、负密度、零分母与百分比溢出的掩膜完全一致；零分母只剔除相对族，
  绝对差仍保留。均值、RMS 与中位数先按最大绝对值缩放再聚合，避免接近 float64 上限时溢出；
  有效点为零时五项指标为 `None`，不以零填充。原有 `compare_density()` 行为未变。
- 实现（Web）：`StudioState._comparison_analysis()` 为 `/api/results?page=comparison` 增加
  `analysis`，含参照 B 的角色/模型/运行 ID、公式、单位、A/B 两行统计、有效点/总点、屏蔽原因
  与说明；跨结果组置 `aligned=false`，不返回统计行。`/api/sample` 接受 `page=comparison`，
  在密度与驱动之间追加绝对/相对偏差两列，未对齐或仅选 A 时填 `—`；模拟页不带该字段，仍为
  三列。`app.js` 新增 `renderComparisonAnalysis()` 与固定小数格式，在并列图下方渲染分组表，
  并在切换 A/B、结果组或出错时同步隐藏/刷新；`index.html`、`app.css` 增加统计块与比较表列。
- 测试：`tests/unit/test_grid_comparison.py` 由 6 项增至 20 项（参照分母方向、零分母、负值/
  非有限/空数组、百分比溢出、大数缩放、形状不一致、与差值图掩膜/方向一致、单点 8 组）；
  `tests/web/test_library.py` 新增两模型偏差统计与静态列检查，并在跨组样例断言无统计行、
  点查询偏差为 `—`；`tests/web/test_console.py` 断言模拟页点查询仍为三列；验收脚本增加
  `analysis` 与比较点查询断言。`pytest -q -m "not native_model"` 为 **307 通过、27 取消选择**
  （58.74 s，`env -u PYTHONPATH` 绕开宿主注入的 `Path.mkdir` 垫片）；`scripts/acceptance/
  verify_web_console.py --clean` 为 `status=passed`，网格检查含 `deviation_rows=2`；
  `ruff check .`、`ruff format --check .`（175 文件）、`mypy src/thermodensity scripts`
  （109 源文件）与 `node --check static/app.js` 通过。
- 文档：需求补充偏差统计定义、参照 B、掩膜与空值规则；用户指南说明统计表、参照随交换更新与
  点查询新增列；架构补充内核与 Web 两条契约；验收新增界面条款与本轮证据；CHANGELOG 增补。
- 未做与风险：统计只在同一结果组且 `require_aligned` 成立时计算，跨结果组仍只并列；时变剖面
  与定点时间序列的曲线比较不做偏差统计，因为各自 UTC 采样可能不同且明确禁止插值对齐；统计
  不写入比较 NetCDF 与 JSON 摘要，导出格式未变。

## 2026-12-07 · 扰动值持久化与时序比较的 A/B 选择

- 需求：① 同一组模拟下为不同模型补相对差、绝对差等差异指标，并支持以「A 模型 − B 模型」组合
  出差分图，且该能力覆盖多模型比较的全部绘图场景；② 时序图扰动值在计算完成后持久化保存，并作为
  可选比较量；③ 时序比较界面增加 A 模型、B 模型选择与交换按钮。
- 分支沿革：网格偏差统计在 `baf792d`，时序与剖面差值视图在 `92bfd86`（均已提交）。本轮补上剩余
  部分——Δρ 落盘、时序显式 A/B（含交换）、扰动值作为比较量，以及整条链路的文档与验收。
- 实现（持久化）：新增 `services/perturbation_store.py`，在活动数据根下写
  `perturbations/<key>.json` + `<key>.npy`，`key = sha256(source_run_id, model_id, kind)[:32]`。
  清单记录 source/reference 运行 ID、`kind`、创建时刻、形状、剖面轴/固定坐标/分辨率、实际常量驱动与
  统计量，另带 `version`、`key`、`fingerprint`、`array`、`array_sha256`、`array_dtype`；数组与清单
  都先写 `.tmp` 再 `os.replace`，`OSError` 时清理临时文件。`load()` 逐项校验版本、键、`kind`、指纹、
  路径、哈希、dtype 与形状，任何一项不符都返回 `LoadOutcome.problem` 而不是静默忽略。指纹由模型、
  `kind` 与 `request` 的 `time_utc`（ISO 文本）/`altitude_km`/`latitude_deg`/`longitude_deg`
  （float64 字节）算出，换结果、换网格或换时间轴都不会套用旧 Δρ。
- 实现（状态层）：`StudioState.perturbation_store` 随数据根重建；`perturbations` 退化为按源运行 ID
  的内存缓存，`_perturbation_records()`/`_perturbation_record_for()` 先查内存再查磁盘并汇总问题；
  `start_perturbation()` 算完即存，写盘失败只记日志并在诊断行注明「未保存到数据根」，本次结果仍可用；
  `_perturbation_payload()` 改用 `draw_perturbation_deltas()` 直接画已保存的 Δρ，并标注「已保存」或
  「仅本次会话」；`perturbation_inputs()` 在内存或磁盘存在时都给出 `result`；`set_root()` 清空缓存并
  指向新根的 `perturbations/`。
- 实现（时序 A/B）：`series_payload()` 接受 `a`、`b`、`quantity`，`_series_refs()` 解析
  「结果组 ID:模型 ID」引用；未指定时 `_default_series_pair()` 优先取跨结果组的同一模型，其次同组的两个
  模型。`diff:*` 走 `series_difference_view(..., single_pair=True)`，曲线标签为「A 模型 − B 模型」，
  不再要求两组模型集合一致，跨结果组同样可比；`_series_analysis()` 用 `deviation_summary(B, A)` 给出
  A/B 两行统计，参照固定为 B。`quantity=perturbation` 走 `series_perturbation_view()`，只给叠加曲线，
  诊断行列出参考运行、实际常量驱动与缺少 Δρ 的模型；此时请求 `diff:*` 明确拒绝。`_series_views()` 与
  `_series_quantities()` 决定下拉框可用项（无 Δρ 时扰动值不可选）。
- 实现（绘图）：`visualization/perturbation.py` 拆出 `draw_perturbation_deltas(fields, deltas)`，先校验
  每个 Δρ 与当前结果形状一致再画，`draw_perturbation()` 仍按参考场求差后转调它；`render.py` 新增
  `series_perturbation_view()`（线性纵轴、零基线、纵轴 `Δρ = ρ − ρ_ref`、诊断含逐模型最小/最大/均值）；
  `draw_series_comparison()` 增加 `zero_line` 与可换纵轴标签。
- 实现（界面）：时序比较面板新增 A/B 两个模型下拉框与「交换」按钮（`comparison-series-swap`），工具条
  新增「比较量」下拉（密度 ρ / 扰动值 Δρ）。`app.js` 新增 `updateSeriesNote()`、
  `onSeriesSelectionChange()`、`syncSeriesPairSelects()`、`fillQuantitySelect()`，并用统一的
  `fillModelSelect()` 按结果组分组填充；图片请求带 `a`/`b`/`quantity`，响应回填选择并渲染 A/B 偏差表
  （`renderDeviationAnalysis("comparison-series", …)`，与网格共用）。只选定一个模型时点「交换」提示
  「交换需要同时选定 A、B 两个模型」，不静默改选。
- 测试：`tests/unit/test_perturbation.py` 新增 5 项（时序与剖面记录往返、篡改数组被拒、缺少运行 ID 与
  形状不符被拒、`draw_perturbation_deltas` 形状校验后照常出图）；`tests/web/test_console.py` 新增 2 项
  （显式 A/B 与偏差统计：默认选择、跨组指定、交换后参照与均值反号、A/B 引用校验、仅选 B 的提示、
  单模型结果的配对提示、跨组单对差分；扰动值作为比较量：计算前 400、逐模型缺失名单、一个模型算完 1 条
  曲线、两个模型算完 2 条、`analysis is None`、只给叠加）并补元素 ID 与前端参数的静态检查；
  `tests/web/test_perturbation_console.py`
  新增 1 项（`perturbations/*.json`+`*.npy` 落盘、清单字段、清空内存后仍能恢复、诊断显示「已保存」）。
- 验证：`env -u PYTHONPATH .venv/bin/python -m pytest tests -q` 全量 **356 通过、0 失败**（68.53 s，
  基线 348）；`scripts/acceptance/verify_web_console.py --clean` 为 `status=passed`（11 项检查，
  3.08 s），`series_workflow` 返回 `selection.a/b` 与三种差值视图、`perturbation.series_perturbation_curves = 1`；
  `ruff check`、`ruff format --check`（159 文件）、`mypy src/thermodensity scripts`（111 源文件）、
  `node --check static/app.js` 通过。
- 文档：需求补 Δρ 持久化、A/B 选择与交换、扰动值作为比较量与时序偏差统计；架构补两条契约（时序 A/B
  单对差值、`PerturbationStore` 的指纹与哈希校验）；数据字典新增「扰动值记录」字段表；用户指南补
  持久化说明与比较步骤；验收补界面条款与本轮证据；CHANGELOG 增补。
- 未做与风险：`perturbations/` 没有自动回收，换结果后旧 Δρ 仍留在磁盘，保留与清理策略见
  [未决问题](OPEN_ISSUES.md)；时序偏差统计只在 A/B 同一 UTC 轴、同一位置与高度时给出，采样不同仍只
  叠加、不插值；扰动值比较只提供叠加曲线，不派生相对差（分母为参考密度，语义与密度差不同）；结果库
  仍只存在内存中，进程退出后需从运行历史重新打开才能继续比较。

## 2026-12-07 · 时变剖面的 A/B 选择与相对差

- 需求：为时变剖面补上与定点时间序列一致的「相对差（相对误差）」能力，在配置入口、参数含义、误差
  计算、结果展示与边界处理五个方面与时序保持一致，且不改动已有功能。
- 现状：剖面的三种差值视图早已存在，但只能按「恰好两组、模型集合与顺序一致」逐模型配对。两组各含
  一个不同模型（每次运行只选一个模型的常见用法）时，`_pair_problem()` 直接拒绝，下拉框只剩并列分面，
  相对差无法使用；剖面也没有 A/B 选择与偏差统计。
- 实现（后端）：`section_payload()` 接受 `a`、`b`，与 `series_payload()` 共用 `_result_refs()`（引用
  解析、`请先选择 A 模型，再选择 B 模型`、`不在已选择的结果组中` 与默认配对都同一份代码）；新增
  `_section_pair_problem()`，先用结果组元数据判定同方向、同固定坐标、同分辨率，再 `require_aligned()`
  逐点核对 UTC 轴、剖面线与高度，报错能指出是哪一项。差值走 `section_difference_view(..., single_pair=True)`，
  只画 A 相对 B 的一栏，标题为 `模型 A − 模型 B · difference … section`，图内仍只用拉丁字符。
  响应的 `selection` 由 ID 列表改为与时序同构的 `{results, a, b}`，`views` 依据 A/B 判定，新增
  `analysis`。
- 实现（统计）：把时序的 `_series_analysis()` 主体抽成 `_pair_analysis(entries, a, b, *, noun, fallback)`，
  时序与剖面只传入不同的计数名词（采样点 / 剖面格点）与未对齐措辞（叠加曲线 / 并列分面）；参照固定为 B，
  公式、掩膜、空值规则与网格完全一致。`draw_section_difference()` 增加 `titles` 参数，面板标题可为单对
  差值命名，且校验标题数量与面板数量一致。
- 实现（界面）：剖面面板补上 A 模型、B 模型下拉框与「交换 A / B」，逻辑与时序同构：
  `loadComparisonSection()` 剔除失效引用、按结果组分组填充、`onSectionSelectionChange()` 重新填充并刷新，
  `loadComparisonSectionImage()` 提交 `a`/`b` 并在 `onData` 里回填选择、渲染 `comparison-section-analysis`
  统计表（与网格、时序共用 `renderDeviationAnalysis()`）。只选一侧时点交换提示
  「交换需要同时选定 A、B 两个模型」。
- 测试：`tests/web/test_console.py` 新增
  `test_section_comparison_pairs_explicit_models_and_reports_deviations`（跨模型相对差、统计两行、
  `total_points == 4 × 37`、交换反号、三类边界报错），并把静态检查扩到剖面控件与 `params`/`sync`；
  `tests/unit/test_section.py` 新增单对标题与标题数量校验；`tests/web/test_library.py` 的 `selection`
  断言改为新结构。
- 验证：全量 **358 通过、0 失败**（66.64 s，基线 356）；`verify_web_console.py --clean` 为
  `status=passed`（12 项、3.31 s，新增 `section_workflow`）；`ruff check`、`ruff format --check`
  （159 文件）、`mypy src/thermodensity scripts`（111 源文件）、`node --check static/app.js` 通过。
- 文档：需求补充剖面 A/B 与相对差、统计口径；架构改写差值契约（共用 A/B 解析与 `_pair_analysis`）；
  用户指南补充剖面 A/B 与统计步骤；验收更新界面条款并新增本轮证据；CHANGELOG 增补。
- 未做与风险：剖面分面视图仍按所选结果组逐组出图，A/B 只影响差值图与统计；同模型、同窗口的两组剖面
  在标签上无法区分（几何一致时 `figure_label` 相同），只能靠运行 ID 追溯；剖面差值仍要求同一分辨率，
  5° 与 1° 混选被拒绝而不重采样。

## 2026-12-07 · 剖面比较量的扰动值选项

- 需求：修复时变剖面多模型比较中无法选择扰动值的问题，要求能从界面选择、切换并应用扰动值，比较结果随所选值更新，且不影响其他比较功能。
- 现状与根因：剖面面板只有「视图」「色标」两个下拉，没有比较量控件；`section_payload()` 也不解析 `quantity`，因此无论前端还是后端都不存在剖面 Δρ 通路（时序在上一轮已有）。另外 `_perturbation_record_for(field, "section")` 调 `PerturbationStore.load()` 时没有传 `axis`/`fixed`/`resolution_deg`，而剖面指纹包含这三项，存储会用空几何重算指纹，把已保存的剖面 Δρ 一律判成「与当前结果的时间轴或坐标不一致」，即使补上控件也会显示为不可用。两处合起来导致「无法选择扰动值」。
- 实现（后端）：`section_payload()` 解析 `quantity`（密度 / 扰动值），响应新增 `quantities` 与 `selection.quantity`，扰动模式下 `analysis` 为 `null`；新增 `_section_quantities()`（只在所选模型至少一个已有 Δρ 时把选项标为可用）与 `_section_perturbation_payload()`（按 A/B 取记录、核对形状为二维剖面、点名缺失模型、诊断行给参考运行与常量驱动）。`_perturbation_record_for()` 增加 `axis`/`fixed`/`resolution_deg` 透传，`_section_meta()` 从结果组取这三项。`_section_pair_problem()` 增加 `label` 参数，扰动模式复用同一判定但提示主语改为「扰动值比较」；`_section_views()` 在扰动模式下只返回并列分面。`SERIES_DENSITY`/`SERIES_PERTURBATION` 更名为 `DENSITY_QUANTITY`/`PERTURBATION_QUANTITY`，因为两类结果现在共用。
- 实现（渲染）：`render.section_perturbation_view()` 复用 `draw_perturbation_deltas()`，每个模型一个分面、共用对称发散色标、零值居中；诊断行给出分面数、每模型 Δρ 的最小/最大/均值，并说明不派生比值。
- 实现（界面）：剖面工具条新增 `comparison-section-quantity`；`S.compare.sectionQuantity` 参与 `params`，`onData` 用 `fillQuantitySelect()` 根据 `quantities` 启用或禁用「扰动值 Δρ」并回填选择；`updateSectionNote()` 在扰动模式下说明「只并列已保存的扰动剖面，不计算差值」。切到扰动值时若当前停在差值视图，共用加载器按既有逻辑退回并列分面重试一次。
- 测试：`tests/web/test_console.py` 新增 `test_section_comparison_offers_saved_perturbation_values`（计算前选项不可用且 400、算完 synthetic-b 后 1 个分面并点名 first、清空 `state.perturbations` 后仍从数据根恢复、`diff:relative` 报「只提供并列分面」、换回密度后三种差值视图与统计表恢复），静态检查补 `comparison-section-quantity` 与 `quantity: S.compare.sectionQuantity`。
- 验证：全量 **359 通过、0 失败**（71.31 s，基线 358）；`verify_web_console.py --clean` 为 `status=passed`（12 项），`section_workflow` 增加 `perturbation_panels = 1` 并断言 `selection.quantity`、`analysis is None`、扰动选项可用；`ruff check`、`ruff format --check`（159 文件）、`mypy src`（103 源文件）、`node --check static/app.js` 通过。
- 文档：需求把比较量写成时序与剖面共用、补充剖面扰动约束；用户指南第 7 步补剖面「量」下拉；决策新增「扰动值不派生比值、剖面需共用色标」一条；验收补界面条款与本轮证据；CHANGELOG 增补。
- 未做与风险：剖面扰动仍是逐模型并列，不做 A/B 的 Δρ 差值（分母无意义）；`perturbations/` 的回收策略仍未实现；扰动面板本身仍只画当前显示结果，比较页读的是已保存记录，两者互不影响。

## 2026-12-07 · 扰动值的差值视图与偏差统计

- 需求：在「多模型比较」的扰动值选项下补齐与密度一致的视图（绝对值、相对值等），要求可选、可切换、图表与数值随模式更新，且密度现有行为不变。
- 现状：扰动值只有叠加曲线（时序）与并列分面（剖面），`views` 在扰动模式下只返回一项，`analysis` 固定为 `null`；差值视图与统计都被写死为密度。
- 实现（内核）：`compute/comparison.py` 新增 `compare_perturbations()` 与 `perturbation_summary()`。前者对 Δρ 求三种差值：绝对差 `Δρ_A − Δρ_B`、相对差 `100 × (Δρ_A − Δρ_B) / |Δρ_B|`、对数比 `log10(|Δρ_A| / |Δρ_B|)`；掩膜只剔非有限值、零分母与零分子，负扰动照常保留。后者与 `deviation_summary()` 同结构同指标，负值计入绝对族，相对族以 `|Δρ_B|` 为分母，`excluded` 的键改为 `nonfinite_value` / `zero_reference` / `nonfinite_relative`。
- 实现（渲染）：`series_perturbation_difference_view()` 画一条 A−B 的 Δρ 差值曲线（线性纵轴 + 零基准线）；`section_perturbation_difference_view()` 画一栏对称色标的 Δρ 差值剖面。两者共用 `_perturbation_difference_diagnostics()`，诊断行写明公式、单位、「差值对象是已保存的 Δρ」与屏蔽原因的中文标签。叠加/分面载荷补 `view` 字段。
- 实现（状态）：`_perturbation_items()` 抽出两类结果共用的记录装载（按 kind 附带剖面几何、核对形状、收集缺失与参考运行说明）；`_perturbation_pair()` 取 A/B 两侧数组；`_perturbation_pair_problem()` 说明缺哪一侧；`_series_difference_problem()` / `_section_difference_problem()` 把几何校验与记录校验串起来，供 `views` 列表与实际取图共用。`_pair_analysis()` 增加 `quantity` 与 `perturbations` 参数，扰动时改用 `perturbation_summary()` 并切换公式文案；`_deviation_notes()` 增加 `quantity`，扰动时用「非有限扰动值」与「Δρ_B = 0」。扰动模式下 `analysis` 不再恒为 `None`：两侧都有记录且对齐时返回作用于 Δρ 的两行表。
- 实现（界面）：无需新增控件——视图下拉框由响应的 `views` 驱动，统计表由 `analysis` 驱动；只更新 `updateSeriesNote()` / `updateSectionNote()` 的说明文字，并在统计表标题后追加「比较量 Δρ」。
- 公式取舍：相对差取 `|Δρ_B|` 而不是 `Δρ_B`，避免 B 为负时百分比符号反转；密度恒正，故 `|B| = B`，同一式子在密度上逐点等于原公式，不需要两套代码。对数比取幅度比，因为带符号扰动没有对数。
- 测试：`tests/unit/test_grid_comparison.py` 新增 2 项（有符号公式/掩膜计数；负扰动计入统计、零参照只影响相对族）；`tests/web/test_console.py` 改写时序与剖面的扰动用例并新增 `test_section_perturbation_difference_views_use_saved_deltas`（同组两模型的三种 Δρ 差值、统计 4×37 点、诊断行）。
- 验证：全量 **362 通过、0 失败**（68.85 s，基线 359）；`verify_web_console.py --clean` 为 `status=passed`（12 项），`section_workflow` 新增同组双模型剖面的 Δρ 三视图与 `formula` 断言，返回 `perturbation_difference_views`；`ruff check`、`ruff format --check`（159 文件）、`mypy src`（103 源文件）、`node --check static/app.js` 通过。
- 文档：需求改写比较量段落（三种 Δρ 视图与统计）；用户指南第 6–9 步更新；架构补 `compare_perturbations()`/`perturbation_summary()` 与两条渲染路径；决策条目从「不派生比值」改为「有符号公式与 |B| 分母」；验收更新界面条款并新增本轮证据；CHANGELOG 增补。
- 未做与风险：Δρ 的差值只比较两侧已保存记录，任一模型没算过扰动就没有差值视图（不补零、不重算）；相对差在 `Δρ_B = 0` 处仍然无定义并被屏蔽；剖面的 Δρ 差值仍要求同方向、同固定坐标、同分辨率与同一 UTC 轴，跨分辨率不重采样。

## 2026-12-07 · 合并扰动值比较分支并标记 v2.0.0 本地开发基线

- 需求：把当前工作分支 `feat/comparison-deviation-metrics` 合并到 `main`，将项目版本固定为 2.0.0 并同步所有版本相关文件，确认无冲突、测试通过后推送到 GitHub 远程仓库的 `main` 分支。
- 合并：`main`（`910793b`，v1.3.0 基线）是 `feat/comparison-deviation-metrics`（`24fe2cd`）的祖先，落后 10 个提交且前向无提交；`git merge-tree --write-tree` 预检无冲突，随后 `git merge --ff-only` 快进到 `24fe2cd`，工作区保持干净。本轮不产生合并提交，历史为线性。
- 版本：`pyproject.toml` 1.3.0 → 2.0.0，`uv.lock` 同步（仅项目版本一行，`uv lock --check` 一致）；README 的「当前版本」、`docs/PROJECT_HANDOVER.md` 的「现行版本」与 `tests/web/test_console.py` 的 `/api/bootstrap` 断言随之改为 2.0.0；CHANGELOG 新增 v2.0.0 汇总段。
- 基线性质：2.0.0 仍是本地开发基线，不是正式发布。[MVP 清单](ACCEPTANCE.md#mvp-验收清单) 仍为 45/46（D.7 因两个模型均为 `experimental`、权利待确认而未勾选），[正式发布门槛](ACCEPTANCE.md#正式发布门槛) 的干净环境安装、完整全球网格、多模型对比、NetCDF 元数据、目标平台实测与最终验收报告未在本轮执行，因此不新建版本标签。
- 远端：`origin` 指向 `https://github.com/Soulboy1234/TMD_Stduio.git`。远端 `main` 只有一条「导入 v1.2.0 源码」的提交（`a2210b1`），与本地历史无共同祖先（`git merge-base` 无输出，文件树相差 39 个），普通推送会被拒绝；经用户明确授权，改用强制推送覆盖远端 `main`。
- 未做与风险：强制推送会移除远端那条 import 提交及其引入的 `LICENSE`（本地没有该文件，[发布权利](RELEASE_RIGHTS.md#权利与分发要求) 仍记「当前仓库没有独立的项目 LICENSE」）；`perturbations/` 的回收策略、正式发布门槛各项仍未执行。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| `git merge-tree --write-tree main feat/comparison-deviation-metrics`、`git merge --ff-only` | 无冲突，快进 10 个提交至 `24fe2cd` |
| `uv lock --check` | 通过，锁文件与 `pyproject.toml` 一致 |
| `env -u PYTHONPATH uv sync --locked` | 重新安装可编辑包，`thermodensity-studio` 1.3.0 → 2.0.0 |
| `env -u PYTHONPATH .venv/bin/python -c "import thermodensity; print(thermodensity.__version__)"` | `2.0.0` |
| `env -u PYTHONPATH .venv/bin/python -m pytest tests -q` | 362 通过、0 失败（70.92 s），与合并前基线一致 |
| `ruff check src tests scripts`、`ruff format --check src tests scripts` | 通过，159 个文件格式正确 |
| `mypy src` | 通过，103 个源文件 |
| `node --check src/thermodensity/web/static/app.js` | 通过 |
| `scripts/acceptance/verify_web_console.py --clean` | 见本轮证据小节，`status=passed`（12 项） |
| `git status`、`git log --oneline -1` | 工作区干净，`main` 位于 `24fe2cd` 之后的本轮版本提交 |

### 推送结果

| 检查 | 结果 |
| --- | --- |
| `git push --force-with-lease=main:a2210b1 origin main` | `+ a2210b1...44496d3 main -> main (forced update)`，版本提交 `44496d3` 成为远端 `main` |
| `git fetch origin`、`git rev-parse HEAD origin/main` | 推送后两侧同为 `44496d3`，`git status -sb` 无领先/落后 |
| GitHub `pyproject.toml`（`refs/heads/main`） | `version = "2.0.0"`（blob `a125e04`），版本改动已落到远端 |

## 2026-12-07 · 仓库基础文件补全与敏感信息自查

- 需求：检查仓库结构、依赖、脚本、配置与元数据，补全适用的基础与说明文件；扫描工作区代码、配置、文档、示例与测试中的凭据与个人数据，就地脱敏并补防再次提交的规则；本地提交后在具备权限时同步远端，不使用强制推送。
- 起点：工作区干净，`main` 位于 `a90665d`（v2.0.0 本地开发基线），`origin` 为 `https://github.com/Soulboy1234/TMD_Stduio.git`，远端 `main` 与本地一致。
- 缺口：仓库根只有 `README.md`、`CHANGELOG.md`、`AGENTS.md`、`.gitignore`、`.pre-commit-config.yaml`、`.python-version` 与四份启停脚本；缺 `LICENSE`、`CONTRIBUTING.md`、`SECURITY.md`、`.env.example`、`.editorconfig`、`.gitattributes`，也没有 `.github/` 模板。`pyproject.toml` 无许可字段与项目 URL。
- 忽略规则：`.publish/`、`.workbuddy/` 只写在本地 `.git/info/exclude`，新克隆拿不到这层保护；`.gitignore` 未覆盖私钥、凭据文件名、`*.sqlite`、`*.npz`、编辑器目录。以上全部并入 `.gitignore`，并加 `!.env.example` 放行示例配置；`git ls-files -ci --exclude-standard` 为空，新规则未误伤已跟踪文件。
- 许可：`LICENSE` 写成占位声明（`LicenseRef-TBD`），明确不授予任何权利，不采用任何未确认的开源许可。远端历史提交 `a2210b1` 曾含 MIT 文本，本地 `.publish/` 克隆保留该文件，但 v2.0.0 推送已移除该提交，[发布权利](RELEASE_RIGHTS.md#权利与分发要求) 与 [待核查事项](OPEN_ISSUES.md) 均记为待所有者确认。`pyproject.toml` 未加许可字段，`uv lock --check` 因此不受影响。
- 敏感信息：对受跟踪文件与未忽略文件按密钥关键词、令牌前缀、私钥块、邮箱、手机号、内网地址与 macOS/Windows 个人目录特征扫描，均无命中；`git log --diff-filter=A` 的文件名中也没有 `.env`、凭据、私钥、数据库与日志文件。`.venv/`、`.pytest_cache/`、`.mypy_cache/`、`.ruff_cache/`、`__pycache__/`、`vendor/*.min.js` 与 `uv.lock` 按依赖与构建产物排除，未纳入模式匹配。真实值未出现在任何文件中，本轮只做规则加固，未删除用户数据，也未改动两个真实数据根。
- 文档同步：[README](../README.md#仓库贡献与许可) 增「仓库、贡献与许可」；[发布权利](RELEASE_RIGHTS.md#权利与分发要求) 的本项目行改写为「占位声明 + 历史 MIT 待确认」；[待核查事项](OPEN_ISSUES.md) 增许可、仓库卫生、文档三条。新增文件中的相对链接与锚点已用脚本核对，全部可解析。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| `env -u PYTHONPATH uv lock --check` | `Resolved 75 packages`，锁文件与 `pyproject.toml` 一致（新增的 `[project.urls]` 不影响锁文件） |
| `env -u PYTHONPATH uv run --locked pytest -q` | 362 通过、0 失败（70.63 s），与 v2.0.0 基线一致；仅 `pyatmos` 的 `pkg_resources` 弃用告警 |
| `uv run --locked ruff check .` | `All checks passed!` |
| `uv run --locked ruff format --check .` | 182 文件格式正确 |
| `uv run --locked mypy src/thermodensity scripts` | 111 源文件，无问题 |
| `git diff --check` | 通过，无空白字符问题 |
| `python -m build`（输出到临时目录） | sdist 与 wheel 构建成功；sdist 含 `LICENSE` 与 `three.LICENSE`，wheel 含 `dist-info/licenses/LICENSE`；`METADATA` 有 `Repository`、`Issues`、`Changelog` 三条 `Project-URL` 与 `License-File: LICENSE` |
| 链接与锚点脚本（新增 6 份文档） | `ALL LINKS OK`，无失效相对路径或标题锚点 |
| `git ls-files -ci --exclude-standard` | 空，忽略规则未覆盖任何已跟踪文件 |

- 未做与风险：Git 历史未做全量对象扫描（只查了新增文件名与当前工作区内容）；安全联系邮箱与响应时限仍是占位符；`.publish/` 是本地独立克隆，其 MIT 许可文件与当前 `LICENSE` 冲突，需所有者决定沿用哪种许可；`data/`、`appData/` 的历史清理与 `perturbations/` 回收策略不在本轮范围。

### 分支、提交与同步结果

| 检查 | 结果 |
| --- | --- |
| 分支 | 任务分支 `chore/repo-metadata-hygiene`，`git switch -c` 自 `main`（`a90665d`）创建；`git merge --ff-only` 快进并入 `main`，无合并提交 |
| 提交 | `c5383e6`，`chore(repo): add missing metadata files and harden ignore rules`，16 个文件、+518/-2 |
| `git push origin main` | `a90665d..c5383e6  main -> main`，普通快进推送，未使用 `--force` 或 `--force-with-lease` |
| `git rev-parse HEAD origin/main`、`git status -sb` | 两侧同为 `c5383e6`，`## main` 无领先或落后 |
| `git ls-tree origin/main` | 远端根目录已含 `LICENSE`、`CONTRIBUTING.md`、`SECURITY.md`、`.env.example`、`.editorconfig`、`.gitattributes` 与 `.github/` |

## 2026-12-07 · 许可定为 MIT、占位符落定与残留目录清理

- 需求：处置上一轮遗留的四项待确认事项——项目许可、安全联系邮箱、维护人姓名、CI 与残留目录。
- 许可：项目所有者确认 **MIT**。`LICENSE` 由 `LicenseRef-TBD` 占位声明换成 MIT 全文（`Copyright (c) 2026 Wenbo`）；`pyproject.toml` 增 `license = "MIT"`、`license-files = ["LICENSE"]` 与 `authors = [{ name = "Wenbo" }]`；README 的许可行、[发布权利](RELEASE_RIGHTS.md#权利与分发要求) 的本项目行同步改写。MIT 只覆盖本仓库自写代码与文档，NRLMSIS 2.1、JB2008 与各数据供应方的非商业与引用要求不受影响。理由与迁移成本记于[决策](DECISIONS.md#仓库治理与元数据)。
- 联系人与维护人：`SECURITY.md` 的备用邮箱由 `CHANGE_ME@example.invalid` 改为 `liwb@cma.gov.cn`，并在同处写明该地址随公开仓库可见、只用于发送漏洞信息；响应条款改为“不承诺固定时限”，删除时限 TODO。`CONTRIBUTING.md` 的维护人由 TODO 改为 Wenbo（`liwb@cma.gov.cn`），并补一行许可指向 `LICENSE`。
- CI：按所有者决定暂不添加工作流，质量门仍由本地 pre-commit 与 README 命令承担；未实测的远端运行器不在本轮引入。理由与启用前提记于[决策](DECISIONS.md#仓库治理与元数据)。
- 残留目录：`src/thermodensity/gui/` 只余 12 个 `__pycache__/*.pyc` 与一个 `.DS_Store`，`tests/gui/` 为空目录，二者无受跟踪文件且 `git grep` 无 import 引用，已整体删除。只涉及被忽略的缓存与空目录，未触碰任何源码、数据根或历史文档；`CHANGELOG`、本日志与 `docs/audit/` 中关于 v1.2.0 删除 Qt 界面的原文保留。
- 文档同步：[待核查事项](OPEN_ISSUES.md) 删除“许可”“文档”两行，改为三条已关闭记录，并把“正式发布”行改为“项目许可已定为 MIT、第三方条件仍待确认”；[决策](DECISIONS.md#仓库治理与元数据) 新增仓库治理小节。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| `env -u PYTHONPATH uv lock --check` | `Resolved 75 packages`，新增许可与作者字段未破坏锁文件一致性 |
| `env -u PYTHONPATH uv run --locked pytest -q` | 362 通过、0 失败（73.33 s），与基线一致 |
| `uv run --locked ruff check .`、`ruff format --check .` | 通过，182 文件格式正确 |
| `uv run --locked mypy src/thermodensity scripts` | 111 源文件，无问题 |
| `python -m build` | 成功；wheel 的 `METADATA` 含 `License-Expression: MIT`、`License-File: LICENSE`、`Author: Wenbo` 与三条 `Project-URL`，`dist-info/licenses/LICENSE` 为 MIT 全文 |
| 链接与锚点脚本（9 份文档） | `ALL LINKS OK`；首轮曾发现 `OPEN_ISSUES` 指向本日志的锚点写成“元数据补全”，实际标题为“基础文件补全”，已改正后重跑通过 |
| `git diff --check` | 通过 |
| `ls src/thermodensity`、`find src tests -type d -empty` | 已无 `gui` 目录，除 `__pycache__` 外无空目录残留 |

- 未做与风险：`liwb@cma.gov.cn` 会随公开仓库进入网页与克隆历史，若日后不希望长期公开，需改用 GitHub 私有报告渠道并重写相关提交；Git 历史仍未做全量对象扫描；`.publish/` 本地克隆保持忽略状态，其内容未改动。

### 分支、提交与同步结果

| 检查 | 结果 |
| --- | --- |
| 分支 | `chore/license-and-contacts`，自 `main`（`2b32fcc`）创建，`git merge --ff-only` 快进并入，无合并提交；合入后已删除该分支 |
| 提交 | `504ed1e`，`chore(repo): adopt MIT licence and fill in maintainer contacts`，10 个文件修改 |
| `git push origin main` | `2b32fcc..504ed1e  main -> main`，普通快进推送，未使用 `--force` 或 `--force-with-lease` |
| `git rev-parse HEAD refs/remotes/origin/main` | 两侧同为 `504ed1e` |
| `git ls-tree origin/main LICENSE SECURITY.md CONTRIBUTING.md` | 三个文件均存在于远端 `main` 根目录 |

## 2026-12-08 · 工作区迁移到根目录的 app 子目录

- 需求：把根目录下的 `app/` 作为后续唯一当前版本，排查并修复从迁移前目录复制后产生的开发路径问题；`appVersion/` 只保留为历史归档入口。
- 起点：Git 仓库位于 `app/.git`，`main` 为 `f1637bb`；源码、测试、文档与数据根都在 `app/`。根目录新增本地 `AGENTS.md` 路由说明，确保后续任务先进入 `app/` 并继续读取项目自己的代理指引。
- 环境修复：复制来的 `.venv` 有 43 个命令入口、4 类激活脚本、可编辑安装 `.pth` 与 `direct_url.json` 仍指向迁移前目录，导致新目录的 Python 实际导入旧源码。修复后 `thermodensity.__file__` 已解析到相对的 `app/src/thermodensity/__init__.py`；随后启动脚本进一步改为始终从当前 `src/` 加载并在环境失效时重建。用户偏好的默认数据根改存相对的 `data`；旧目录及其数据未删除。
- 后台隔离：迁移时仍有旧目录的控制台进程在运行，原 `--start` 会跨仓库副本静默复用它。运行记录现保存不可逆的 `installation_id`，不再写入源码绝对路径；只有同一副本启动的健康实例才能复用。新增回归测试覆盖跨副本拒绝复用。
- 工作区状态：复制过程留下的三份 Windows `.cmd` 只存在 Git 换行规范化差异，文本语义未变；本轮未覆盖任何用户数据、数据库、缓存、导出或历史归档。当前 shell 没有可用的 `uv` 命令，因此验证使用已修复的 `.venv/bin/python -m ...` 等价入口。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest tests/web/test_launcher.py -q` | 15 通过、0 失败 |
| `.venv/bin/python -m pytest tests -q` | 363 通过、0 失败；仅保留 pyatmos 的 `pkg_resources` 上游弃用告警 |
| `.venv/bin/python -m ruff check .`、`ruff format --check .` | 通过，182 个文件格式正确 |
| `.venv/bin/python -m mypy src/thermodensity scripts` | 111 个源文件通过 |
| 隔离数据根执行 `thermodensity --start --no-browser --port 0`、`--status`、`--stop` | 启停成功；运行记录使用不可逆安装副本标识，不含源码路径 |
| `compileall`、`git diff --check`、受跟踪文件绝对路径扫描 | 通过；活动源码和本地入口均无迁移前路径 |

## 2026-12-08 · 项目路径相对化与复制启动

- 需求：消除当前项目对开发机绝对目录的依赖，使源码目录整体复制到其他位置后无需改代码或配置即可启动。
- 路径契约：新增 `portable_path()` / `resolve_portable_path()`。数据根、导出目录与偏好位于启动目录内时持久化为 POSIX 相对路径，读取时以启动目录解析；用户明确选择的项目外目录仍保留绝对值，避免破坏外部数据、科学来源与备份证据。当前用户偏好的数据根由机器路径改为 `data`。
- 运行记录：`installation_root` 改为不可逆的 `installation_id`（包目录 SHA-256），项目内 `data_root` 写成相对路径。副本隔离能力保持不变，`runtime.json` 不再暴露或固化源码目录。
- 启动器：macOS 与 Windows 的启停脚本、Windows launcher 都从自身位置进入项目根并把当前 `src/` 放在 `PYTHONPATH` 首位；复制来的 `.venv` 可用时复用，缺失、跨平台或依赖自检失败时调用 PATH 中的 `uv sync --locked --python 3.11` 重建。`.venv` 继续作为可删除、不可跨平台保证的本机产物，不纳入源码可移植性契约。
- 界面与示例：数据根、模拟导出目录和观测 CSV 路径均接受相对当前项目的输入；`.env.example`、README 与用户指南的项目路径示例全部改为相对写法。新增受跟踪文本扫描，阻止个人工作站目录重新进入仓库。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| 临时复制 `src/` 与启动脚本，并复用原位置 `.venv` 启停 | 新副本从其自身 `src/thermodensity` 导入；启动、状态和停止成功 |
| 临时副本 `runtime.json` | `data_root` 为 `data`，只含 64 位十六进制安装标识，不含临时副本绝对目录 |
| `.venv/bin/python -m pytest tests -q` | 365 通过、0 失败；仅保留 pyatmos 的 `pkg_resources` 上游弃用告警 |
| `ruff check .`、`ruff format --check .`、`mypy src/thermodensity scripts` | 通过；182 个文件格式正确，111 个源文件类型检查通过 |
| `zsh -n`、`node --check`、`git diff --check` | macOS 脚本、前端脚本与差异检查通过 |

## 2026-12-08 · 全面项目审查与历史残留清理

- 审查范围：受跟踪的生产源码、测试、文档、开发脚本与启动入口，以及项目根被忽略的本地自动化目录、发布副本、检查器缓存和系统元数据。`data/`、`.venv/`、`.git/` 与仓库外 `appVersion/` 明确排除，不读取或删除业务数据。
- 本地残留：`.workbuddy/` 为 8.73 GiB 的 pytest 临时数据根、浏览器配置、克隆对象与自动化截图；`.publish/` 为 3.9 MiB 的干净旧发布克隆。两者均被 `.gitignore` 覆盖、不是当前运行入口，已删除。工具缓存与元数据在最终验证后清理。
- 版本化残留：删除 2026-11-24 的一次性接管报告、下一阶段计划、三份审计报告及审计探针；这些文件描述旧 PySide6/v1.1.0 快照，结论已由现行专题文档、正式回归测试和 Git 历史承接。
- 验收 harness：删除依赖不再存在的 Phase 4/5 历史归档、两个固定运行 ID 和 macOS 进程采样的恢复/稳定性脚本；保留仍用于 D.7 门槛的 `verify_phase3.py` 与当前 HTTP 控制台的 `verify_web_console.py`。
- 启动入口：删除与根目录 `start-windows.cmd` 重复的 `launcher/ThermoDensity Studio.cmd` 及其重复结构测试；快捷方式生成器的提示改为指向根目录入口。macOS/Windows 四个根启动/停止脚本及其测试保留。
- 生产代码结论：全量覆盖率复跑收集并执行所有生产模块，8,628 条语句覆盖 91%，各模块均有动态执行；结合导入/入口引用、Ruff 与严格 mypy 检查，没有找到能够证明无用且可安全删除的生产模块。兼容旧缓存、旧数据库和备份迁移的 `legacy` 分支属于数据兼容契约，予以保留。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest tests --cov=thermodensity --cov-report=term-missing -q` | 清理前基线 365 通过、0 失败；8,628 条语句覆盖率 91%，仅 pyatmos 的 `pkg_resources` 上游弃用告警 |
| `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -q -p no:cacheprovider` | 清理后 364 通过、0 失败；减少的一项仅为已删除重复 launcher 的结构测试，同一根目录 Windows 入口继续由保留测试覆盖 |
| `ruff check --no-cache .`、`ruff format --check --no-cache .` | 通过，174 个文件格式正确 |
| `mypy --cache-dir <临时目录> src/thermodensity scripts` | 109 个源文件通过，临时缓存随后删除 |
| `node --check`、`zsh -n`、`git diff --check`、Markdown 本地链接检查、个人绝对路径扫描 | 全部通过 |
| 受跟踪文件引用与入口核对 | 被删除的一次性文档、Phase 5 harness 与重复 launcher 均无现行生产调用；D.7、Web 验收及全部生产模块保留 |
| 本地目录盘点 | 删除 `.workbuddy/` 8.73 GiB、`.publish/` 3.9 MiB；`data/`、`.venv/`、`.git/` 未改动 |

## 2026-12-08 · v2.1.0 本地开发基线与 GitHub 同步

- 需求：把当前工作区标记为 2.1.0 并同步到 GitHub。当前工作区包括路径相对化、安装副本隔离、跨副本启停修复和历史开发残留清理，全部保留并纳入本次基线。
- 版本：`pyproject.toml` 与 `uv.lock` 从 2.0.0 提升到 2.1.0；README 与 CHANGELOG 标记 2.1.0 本地开发基线；本地可编辑安装、构建产物和 `/api/bootstrap` 均读取 2.1.0。
- 测试修正：首次全量测试发现 `tests/web/test_console.py` 仍把 bootstrap 版本写死为 2.0.0，实际接口已正确返回 2.1.0；断言改为读取 `thermodensity.__version__` 后全量复跑通过。
- 发布边界：D.7、第三方使用与再分发权利、完整真实模型流程和目标平台验收仍未满足正式发布门槛，因此本轮不创建 `v2.1.0` 正式 Git 标签，不声称已经正式验收。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| `.venv/bin/uv lock --check` | 通过，解析 75 个包 |
| `env -u PYTHONPATH .venv/bin/python -c "import thermodensity; print(thermodensity.__version__)"` | `2.1.0` |
| `env -u PYTHONPATH .venv/bin/python -m pytest tests -q` | 364 通过、0 失败（69.09 s）；仅 pyatmos 的 `pkg_resources` 上游弃用警告 |
| `.venv/bin/python -m ruff check .`、`ruff format --check .` | 通过，174 个文件格式正确 |
| `.venv/bin/python -m mypy src/thermodensity scripts` | 109 个源文件通过 |
| `node --check src/thermodensity/web/static/app.js`、`zsh -n start-macos.command stop-macos.command`、`git diff --check` | 全部通过 |
| `.venv/bin/python -m build --no-isolation` | 成功生成 `thermodensity_studio-2.1.0.tar.gz` 与 `thermodensity_studio-2.1.0-py3-none-any.whl`，wheel 元数据为 `Version: 2.1.0` |
| `.venv/bin/python scripts/acceptance/verify_web_console.py --clean` | `status=passed`，12 项检查全部通过，bootstrap 为 2.1.0 |

- 未做与风险：没有执行正式发布门槛要求的全部真实模型、完整全球网格、NetCDF、断网与多平台实测；两个模型继续保持 `experimental`。本轮只同步本地开发基线，不打正式标签。

### 提交与同步结果

| 检查 | 结果 |
| --- | --- |
| 发布提交 | `189b9f2`，`chore(release): mark 2.1.0 development baseline`，38 个文件、+397/-1694 |
| `git push origin main` | `f1637bb..189b9f2  main -> main`，普通快进推送，未使用强制推送 |
| `git rev-parse HEAD origin/main` | 推送后两侧同为 `189b9f2c543ddbe79640d478d4b596a507b8b3e1` |
| `git ls-remote --tags origin refs/tags/v2.1.0` | 空；按发布门槛不创建正式标签 |

## 2026-12-08 · Studio 工作区设置归位

- 需求：把标题栏里的数据根和日志选项移到「Studio设置」。
- 实现：标题栏仅保留品牌、版本与退出；Studio 设置页在总览/运行历史分区上方新增工作区配置区，集中显示数据根、切换入口和日志目录。原 bootstrap 填充、任务运行期间禁用切换、`THERMODENSITY_DATA_ROOT` 锁定及底部日志查看器行为均保持不变。
- 测试：新增静态 DOM 契约，断言 `data-root`、`change-root`、`log-dir` 不在标题栏且位于 Studio 设置页，并继续由通用元素引用测试保证脚本钩子完整。

### 验收记录

| 命令或检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest tests/web/test_console.py -q` | 39 通过、0 失败 |
| `.venv/bin/python -m pytest tests -q` | 365 通过、0 失败；仅保留 pyatmos 的 `pkg_resources` 上游弃用告警 |
| `node --check src/thermodensity/web/static/app.js` | 通过 |
| `.venv/bin/python -m ruff check tests/web/test_console.py`、`ruff format --check tests/web/test_console.py` | 通过，测试文件格式正确 |
| `git diff --check` | 通过 |

## 2026-12-08 · v3 轨道模拟开发规划

- 基于 `24ade19` 编写 [v3 开发计划](DEVELOPMENT_PLAN/V3.md)，并在 README 添加入口。规划只在模型管理前新增「轨道模拟」，所有相关操作留在页内。本次未实现页面、改动软件版本或更改已有模型状态。
- 对照现有导航检查目标顺序，核对计划相对链接及标题锚点、JSON 示例和 Markdown 围栏。独立复算合成算例得到初始半长轴变化率约 −790.4 m/day。文档差异检查通过，未运行应用测试或构建。
- 复核未决问题，已有模型许可事项保持开放。新增设计待核实项列入计划 P0，后续按实施证据更新。

## 2026-12-08 · v3 轨道开发增量

- 工作目录为当前 `app/`，起始工作区干净；新建 `codex/v3-orbit-implementation`，基线 `a46e3a9`。macOS arm64、Python 3.11.18，卷可用空间约 1 TiB；未读取或并入归档，未修改真实数据根。
- 按计划落地离线内核、通用冻结 Manual 耦合、后台 Job、schema v6 索引、分块/校验科学文件、导出和唯一轨道页面。支持三种初值、时变参数、J2/共转阻力、DOP853、接受步进度、阶段域保护、稠密输出事件、圈统计、同轨密度及独立 RTN 比较。
- ERFA 公开数值、Astropy/IERS_B 完整状态及 Orekit 12.2.1/Hipparchus 3.1 三类 24 h 参考均为离线数值证据，不是卫星观测。独立工具只在临时环境使用，未打包 JVM/jar。
- 专项测试最初 39 通过；加入 BOM 原字节哈希及 RTN 解析轴检查后 41 通过、0 失败（18.41 s）。首次全离线回归 377 通过、27 取消选择（88.78 s），该批发生在最后两项测试和来源输出补充前；最终复核将单列。原生后端及 `tests/model_regression` 未运行，不计为通过。
- 锁文件、Ruff、格式、mypy（132 个源文件）、app.js/orbit.js 语法及 diff 空白检查通过。构建及最终复核单列于后续记录。
- 浏览器人工检查使用隔离工作区：七项导航、预检、两小时合成传播、保存结果、输入方式转换、三维 WebGL 和分析切换可用，前端 error 日志为空；观察到窄屏单列。没有借此宣称完整 V13。
- 事件强化前的合成性能：一圈约 0.21 s，1/7/30/90 天约 2.71/18.69/80.54/240.97 s；90 天 129,601 点、2,073,664 次模型协议调用、峰值 RSS 290,537,472 bytes、NetCDF 66,754,060 bytes。无原生密度内核，且为开发工作站墙钟，不能作为原生模型性能。包含稠密输出事件极值检查的最终版本另行复测。
- 当前退出状态为开发增量，完整 v3 未验收。NRLMSIS 亚秒、双原生 V06、Automatic/Database 冻结、partial 自动恢复、高级交互及 Windows 等门槛见 [轨道验证](ORBIT_VALIDATION.md)。应用仍为 2.1.0，两个模型保持 experimental，未推送、打标签或发布。

### d54ecb7 · 最终离线验收与性能复测

实现提交 `d54ecb74a1582325be304e014c51c7b5715504cd`，分支 `codex/v3-orbit-implementation`。

| 命令 | 本轮结果 |
| --- | --- |
| `uv run --locked pytest -q -m "not native_model"` | **379 通过、0 失败、27 取消选择，88.40 s** |
| `pytest -q tests/orbit tests/web/test_orbit.py` | 41 通过、0 失败，18.41 s |
| `uv lock --check` | 通过，75 个锁定包 |
| `uv run --locked pre-commit run --all-files` | Ruff lint、格式与 mypy 全部通过，132 个源文件 |
| `node --check` app.js 与 orbit.js | 均通过 |
| `uv run --locked python -m build --outdir <独立临时目录>` | sdist 和由其构建的 wheel 均成功，版本 2.1.0 |
| `git diff --check`、文档相对文件链接核对 | 通过，13 份文档未发现缺失文件链接 |

27 项原生用例仍未执行；没有声称全量原生/模型回归通过。现有完整离线套件同时覆盖原六页、旧库迁移、模型 mock 和分发资源。新增数值参考的最大/末端位置速度差及 RTN 指标见 [原始证据](evidence/orbit-reference-20261208.json)。

下表针对显式合成恒密度 4e-12 kg/m³、J2/共转阻力开启、60 s 输出、默认积分设置；没有原生密度调用。每个案例独立进程、隔离临时工作区，均正常完成。耗时是传播加分块 I/O，不含启动/工作区准备与最终清单发布，亦非空载专机测量。硬件、版本、文件大小和精确数字见 [性能 JSON](evidence/orbit-performance-20261208.json)。

| 时段 | 原始点数 | 传播与块写出 (s) | 进程峰值 RSS (MiB) | NetCDF (MiB) |
| --- | ---: | ---: | ---: | ---: |
| 约一圈 (5553.5328 s) | 94 | 0.25 | 260.19 | 0.23 |
| 1 天 | 1,441 | 3.02 | 262.64 | 0.90 |
| 7 天 | 10,081 | 20.52 | 264.17 | 5.19 |
| 30 天 | 43,201 | 87.25 | 270.19 | 21.40 |
| 90 天 | 129,601 | 259.57 | 273.56 | 63.66 |

90 天产生 2,073,664 次合成环境协议调用，文件按块写出，未因输出时长线性保留全部轨迹在内存。该证据不能外推为 pymsis/JB2008 性能或真实预报精度，也不能替代 Windows 实测。

最终浏览器复核还包括 1440×1000 宽屏二体预览、GCRS 切换和地面轨迹，error 日志为空；之后已恢复默认视口并关闭隔离本地服务。未修改用户真实数据、原有配置或归档；未推送或发布。下一阶段优先解决 NRLMSIS 亚秒与完整驱动冻结，再补双原生模型 V06 和剩余 V12/V13/V14。

## 2026-12-08 · MSIS 沿轨不可用诊断与修改方案

- 从干净基线 `a087aa8` 建立 `codex/msis-orbit-diagnosis`，仅记录诊断和方案，
  不改计算、模型能力声明或用户数据。环境为 macOS，项目 Python 3.11 虚拟环境；
  shell 中 `uv` 不可用，未更新依赖。
- 确认能力开关、亚秒输入校验与 DOP853 内部阶段调用链；纯 Python 输入装配
  复现 pymsis 0.13.0 把 12:00:00.5 截为 43200 秒。显式提供完整驱动并封禁自动
  取数，没有调用原生密度内核。
- 初始方案 `6e55321` 定义同一阶段位置和实际驱动下的整秒端点
  插值、日序边界误差验证、原生亚秒备选路径、文件计划及验收。Automatic/Database
  的原始驱动冻结列作独立增量；未改变实验模型状态或既有许可结论。
- 本次 `.venv/bin/python -m pytest -q tests/unit/test_model_contract.py tests/orbit/test_services.py tests/web/test_orbit.py -m 'not native_model'`
  为 **40 通过、0 失败**，5.79 s；`git diff --check` 与新增/修改文档的相对文件链接、
  新增引用锚点核对通过。没有新增原生数值精度证据。

## 2026-12-08 · MSIS 沿轨采用当前整秒时间近似

- 用户确认亚秒模型时间可以用邻近整秒替代。在干净诊断基线 `6e55321` 上建立
  `codex/msis-orbit-whole-second`；macOS、项目 Python 3.11.18，使用已有虚拟环境，
  未更新依赖、应用版本或用户数据。
- MSIS 增加显式 `time_sampling=previous_second`，只把内核 UTC 向下取整，偏移
  小于 1 s；当前位置、高度、驱动和标签使用真实阶段，按位置重新求值，不缓存
  整秒密度。原点/网格路径默认 `strict`，仍拒绝微秒。
- 沿轨默认选项与说明由 ModelMetadata 声明，通用环境服务合并、校验和冻结，
  传播器没有模型特例。MSIS 开放冻结 Manual 路径并保留 experimental；
  Automatic/Database 的完整驱动快照继续单独登记，未宣称完成原生双模型 V06。
- 页面、预检与运行清单显示整秒近似，新增时间取样中文说明。环境快照保存有效
  模型选项，轨迹 `drivers_json._model_evaluation` 与导出保存实际模型 UTC。
  初始插值方案已按用户确认修订，相关规范和未决问题同步更新。

| 本次命令/核对 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m 'not native_model'` | **392 通过、0 失败、27 取消选择**，87.25 s |
| `.venv/bin/python -m pytest -q tests/orbit/test_msis_time_sampling.py tests/unit/test_model_contract.py tests/web/test_orbit.py` | **46 通过、0 失败**，2.72 s；含新增 13 个案例 |
| `.venv/bin/python -m pytest -q tests/web/test_console.py -k 'model_option or storm_interp'` | 3 通过、36 取消选择；核对后续界面帮助变更 |
| `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .` | 均通过，209 个格式文件 |
| `.venv/bin/mypy src/thermodensity scripts` | 132 个源文件通过 |
| `node --check` app.js、orbit.js | 均通过 |
| `git diff --check`、修改文档的相对链接/新增锚点核对 | 通过，日志追加前 8 份文档 104 个相对文件链接有效 |

新增案例以合成内核覆盖 daily/storm、跨年/日界、3 h 边界、亚秒驱动跳变左右值、
真实位置/高度、缺项/范围/严格模式拒绝、传播、保存/打开、冻结重跑请求与 ZIP/CSV
导出。初测曾将严格模式错误预期为 ValueError，已按既有 ModelService 契约改为
ModelError，未改变产品异常或验收标准，最终完整回归通过。

未调用尚存权利缺口的原生密度后端；上述数字为离线接口/耦合证据，不是新的原生
亚秒精度或真实轨道精度验证。[选择依据](DECISIONS.md#2026-12-08--msis-沿轨使用当前整秒模型时间)与[后续验证](ORBIT_VALIDATION.md#msis-沿轨时间验证)分别记录。
未推送或发布。

## 2026-12-08 · 轨道地球海岸线与经纬度刻度

- 从干净基线 `5896961` 建立 `codex/orbit-earth-geography`。macOS、Python 3.11.18；
  使用现有依赖，未修改轨道计算、驱动、用户数据库或既有结果。
- 原轨道三维地球仅有单色椭球与三角线框。本次新增 `orbit-earth.js`：按 WGS84
  大地经纬度生成 ITRS 地理轮廓及真实经纬网，以地球组子对象统一切换 ITRS/GCRS。
  每 30° 给出 E/W、N/S 刻度和赤道标签，赤道、本初子午线加亮；DOM 标签随视角
  投影，背面/近轮廓边缘/重叠/越界标签隐藏。窄屏根据宽高比适配相机。
- 从本机已有 Natural Earth 1:110m **4.1.0** shapefile 派生随包离线矢量，共 134 段、
  106,668 字节；`scripts/build_orbit_coastlines.py` 保留原 .shp/.shx/.dbf 哈希、版本、
  数据和公有领域许可入口。输出资产 SHA-256 为
  `b96fe5a2ae18adfc835da97838073f00ed29958975d461b37f15d58789098ca3`。
  未联网下载海岸数据；轮廓仅用于显示，不作为轨道科学输入。
- 海岸资源失败时告警、保留经纬网，可重试；切换视图释放场景几何、材质和 DOM 标签。
  HTTP 显式返回 `application/geo+json`，避免不同系统缺少 GeoJSON MIME 映射。
  已更新现行契约、用户指南、验收和权利说明，复核未决问题：其余高级显示、
  原生模型及正式 v3 门槛不因本项完成而关闭。

| 本次验证 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m 'not native_model'` | **393 通过、0 失败、27 取消选择**，87.63 s |
| `.venv/bin/python -m pytest -q tests/web/test_orbit.py tests/web/test_globe.py` | **11 通过、0 失败**，3.79 s |
| `node tests/js/orbit-earth.cjs` | 7 组检查通过：ITRS/WGS84 轴、离线资产、海岸线段高于椭球、正背面标签、惯性旋转、响应/释放/降级、共享加载/失败重试 |
| `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .` | 通过，210 个格式文件 |
| `.venv/bin/mypy src/thermodensity scripts` | 133 个源文件通过 |
| `node --check` orbit.js、orbit-earth.js | 均通过 |
| `.venv/bin/python -m build --no-isolation --outdir <独立临时目录>` | sdist 和由其构建的 wheel 成功；两种发行件包含海岸线和新脚本，最终 wheel 两资源与工作区逐字节一致 |
| `git diff --check`、受影响文档相对链接 | 通过，日志追加前 7 份文档 96 个相对文件链接有效 |

浏览器在隔离临时数据根启动本地服务，以一圈合成二体预览实测：默认 524 px 窄屏
和 1440×1000 双栏布局均显示轮廓和刻度；拖动后从欧亚非洲转至美洲，E/W 标注
与地理位置一致，背面标注隐藏；切 GCRS 并移到一圈末尾后，地理参照随保存的
地球定向更新，浏览器 error 日志为空。恢复默认视口、关闭验证页并通过其独立
端口停止服务；没有操作用户真实工作区或原有服务。现有 three.js r155 弃用提示
仍保留，见发布权利中的既有记录。未推送或发布。

## 2026-12-09 · 轨道地球离线自然色贴图

- 从干净基线 `e14f443` 建立 `codex/orbit-earth-natural-color`。macOS、项目
  Python 3.11.18，沿用现有依赖、应用版本和模型路径，不改用户数据或科学计算。
- 按用户确认采用 2K 离线自然色底图。2026-12-09 核对 NASA Blue Marble 2002
  官方来源/署名及 NASA 媒体使用指南后，下载 `land_ocean_ice_2048.jpg` 原始字节，
  保存为 `web/static/earth-natural-color-2048.jpg`，未重采样、改色或生成合成地理。
  尺寸 **2048×1024**，文件 **266,599 字节**（约 260.35 KiB），SHA-256 为
  `d4dc80a6ef571939d0abe04a9bed3d3d1e6cd63e59514be1c5e43a6b069e6f1e`。
  NASA/GSFC、Reto Stöckli、Robert Simmon 的来源与署名、观测期、使用依据、
  URL、访问日期和哈希保存在 `earth-natural-color.source.json`，随图一起打包。
  来源及条款定义集中在 [发布权利](RELEASE_RIGHTS.md#权利与分发要求)。
- `OrbitEarth.createSurface()` 用显式地理经纬 UV 构建 WGS84 椭球，避免默认
  y 轴向上球体产生贴图旋转/镜像；海岸线、经纬网及刻度沿用同一 ITRS 地球组，
  GCRS 时间变化时共同转动。贴图采用 sRGB、mipmap 和最多 4× 各向异性过滤。
  GPU 纹理开销按 RGBA8+mipmap 估算约 **10.67 MiB**，不是本次显存实测。
- 图片异步载入，失败时明确告警并保留单色地球、海岸线和经纬度；场景退出释放
  纹理，迟到的加载/失败回调不再写回。页面注明 NASA/GSFC 历史静态合成底图，
  不将它作为当前模拟 UTC 的地表/天气或模型驱动。复核未决问题，没有新增阻塞；
  原生模型、真实轨道精度和正式 v3 的原有缺口继续保留。

| 本次验证 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m 'not native_model'` | **394 通过、0 失败、27 取消选择**，91.58 s |
| `.venv/bin/python -m pytest -q tests/web/test_orbit.py tests/web/test_globe.py` | **12 通过、0 失败**，3.89 s |
| `node tests/js/orbit-earth.cjs` | **10 组检查通过**，新增 UV/正面绕序、sRGB/过滤、纹理失败/释放/迟到回调；保留既有地理参照检查 |
| `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .` | 通过，210 个格式文件 |
| `.venv/bin/mypy src/thermodensity scripts` | 133 个源文件通过 |
| `node --check` orbit.js、orbit-earth.js | 均通过 |
| `.venv/bin/python -m build --no-isolation --outdir <独立临时目录>` | sdist 与其构建的 wheel 成功；图片、来源 JSON 和绘制模块均随包，wheel 内容与工作区逐字节一致 |
| `git diff --check`、相对链接核对 | 通过，日志追加前 5 份修改文档 60 个相对文件链接有效 |

新增 HTTP 测试从回环服务获取 JPEG，核对 MIME、哈希、尺寸、来源记录和代表性
太平洋/撒哈拉像素，不访问外部资源。浏览器在独立临时数据根、1280×720 视口
运行合成一圈预览：欧亚非洲与美洲自然色、海岸线和刻度对齐；拖动、切换 GCRS
到末时刻，以及切到地面轨迹后重新打开三维地球均正常，error 日志为空。
验证页已关闭，独立服务已停止，未操作原有工作区/服务。未推送或发布。

## 2026-12-09 · 地面背景、多分析量与 MSIS 包装层优化

在干净基线 `d54027e` 建立 `codex/orbit-map-analysis-performance`，macOS、Python
3.11.18。范围仅为用户请求的三项轨道改进，未修改真实工作区、已保存结果或积分
容差；代码与测试均在 `app/`，未读取或合并历史归档。

### 地面轨迹背景

原 `ground()` 只有网格、轨迹和点，未创建地图背景。新增 `orbit-plots.js`，
在地面视图以正确的 Plate Carrée 范围复用已有离线 NASA 自然色图片，增加经纬
刻度、日界线分段和易辨认的轨迹/当前点。背景失败时告警并保留网格与轨迹。
同一结果播放时只移动当前点，避免每帧重新创建背景资源。

### MSIS 模拟耗时

先用合成原生内核做 2000 阶段 cProfile：包装层累计约 1.377 s，其中每阶段
`get_metadata()` 的 2000 次调用累计 0.724 s，版本查询累计 0.716 s，超过本次
被剖析耗时的一半。另有驱动构造、重复验证和来源组装开销；这些数字不能解释为
真实 Fortran 内核耗时，也不是对用户某个具体运行的全链路计时。

NRLMSIS 固定元数据改为适配器实例缓存。环境服务预建固定 requirement/source，
仅对**值和完整模型时间标签都精确相同**的一组驱动复用上次只读解析结果，
任一值、日界或 3 h 标签变化立即重新解析；不舍入线性值，不跨运行共享。
当前位置/高度校验和模型规则继续逐阶段执行，密度仍每次调用模型计算，未增加
密度时间桶、空间缓存或插值。补测缺字段、空分量、范围、严格时间、3 h/跨年
及极小线性值变化，保持原失败语义。

相同离线 fixture、2000 次调用各取 3 次中位数：优化前 **0.577572 s**，优化后
**0.144994 s**，包装层约 **3.98×**。全部原始计时及适用范围见
[性能证据](evidence/msis-wrapper-performance-20261209.json)，复现入口为
`scripts/acceptance/benchmark_msis_wrapper.py`。固定驱动场景的包装层收益不能
直接当作整段原生模拟提速倍数；完整原生/长时性能仍是既有未决项。

### 可勾选的多个轨道分析量

单选下拉改为 10 个分析量复选框，默认展示密度、高度、阻力加速度，各有独立
单位/纵轴并共用实际 UTC/elapsed_s。修正旧图按点序号均匀布置横轴的行为，
不等间隔节点按真实时间显示；点击任一图选择最近保存样本，其他图和轨道游标
同步。缺测断线、常量水平显示、未计算项明确提示，支持取消部分或全部选择。
数据/选择变更时重建曲线，播放时只更新竖向游标及当前值，避免重复生成全部路径。

### 本次验证

| 命令/检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m 'not native_model'` | **397 通过、0 失败、27 取消选择**，88.77 s |
| `.venv/bin/python -m pytest -q tests/orbit/test_msis_time_sampling.py` | **16 通过**，含驱动复用、失效与空分量拒绝 |
| `.venv/bin/python -m pytest -q tests/web/test_orbit.py` | **4 通过**，新增绘图模块的 HTTP/加载顺序检查 |
| `node tests/js/orbit-earth.cjs`、`node tests/js/orbit-plots.cjs` | 10 + 6 组检查通过；覆盖地图/刻度/日界线、多选、真实时间间距、缺测/常量、游标联动 |
| Ruff lint/format、mypy | 通过，211 个格式文件、134 个源文件 |
| `node --check` orbit.js、orbit-plots.js | 通过 |
| 隔离 sdist/wheel 构建 | 成功，最终 wheel 的绘图模块、底图和两份优化后 Python 文件与工作区逐字节一致 |
| `git diff --check`、相对文件链接 | 通过，日志追加前 8 份修改文档 132 个链接有效 |

浏览器以隔离临时根运行 20 分钟合成恒密度轨道，21 个输出点。地面背景与当前点
显示正常；勾选半长轴、取消密度后同时显示高度/半长轴/阻力三图，点击阻力图后
全部游标与样本定位到 00:10 UTC，error 日志为空。该合成场景不是原生 MSIS 或
真实卫星观测。验证页和独立服务均已关闭，原工作区/服务未受影响。
现行架构、契约、用户指南、验收、未决问题和更新日志已同步；未推送或发布。

## 2026-12-09 · 参考系说明、结果生命周期与初值设置

工作分支 `codex/orbit-workspace-results`，从 `941d18e` 干净基线开始。
仅修改当前 `app/`，未使用历史归档；所有计算/数据库试验均使用隔离临时根和
合成适配器，没有运行待核验许可的原生大气内核。

### 1. 展示参考系说明

ITRS/GCRS 下方随选择解释原点、轴向、地球自转与适用场景。ITRS 用于地面覆盖，
GCRS 用于轨道平面和空间运动；保存样本与数值结果不随显示选择改变。

### 2. 图片与数据下载

各结果图旁提供 PNG / 完整数据按钮，覆盖密度网格、时序、剖面、扰动、比较、
环境预览、轨道三维/地面/多分析量；二体预览和轨道比较另提供明确语义的 JSON。
SVG 嵌入已有离线底图，WebGL 同步重绘并合成可见刻度，密度球面包含色标/单位
及分行地方时标签，纹理未就绪时拒绝下载空白。

`ResultArchiveService` 在 Job 内打包 CSV/NPZ/JSON，保存原数组维度、全部 UTC
及坐标、可用温度/物种、运行记录、完整实际驱动、已存扰动及显式 A/B 比较值。
对齐检查沿用原比较内核，不对齐仅保存原数组和原因，不插值生成差值。环境包
保存全查询 CSV，不受 1000 行显示限制。取消检查、partial 清理、UUID 下载 ID
验证均已覆盖；原标准科学导出继续可用。轨道完整下载沿用既有 NetCDF ZIP。

### 3. 逐组选择删除

密度/比较面板顶部、轨道历史和 Studio运行历史均可勾选后删除。schema v7 的
`result_trash` 只记录类型、运行 ID、UTC；事务中先检查全部 ID，禁止半批删除。
回收站可恢复，保全原文件、哈希及运行关联；索引恢复不会复活仍删除的轨道。
本会话有界保留的完整密度组可恢复到比较库；重启后保留长期历史，原有历史
打开能力边界未扩张。切换工作区清空活动组与删除组，删除不承担磁盘清理。
当前结果被删除时优先显示尚保留的其他结果。

### 4. 左右独立滚动

轨道与密度模拟限制为可用工作区高度，两列分别 overflow/overscroll，右列不再
sticky 追随父滚动；窄屏分为两个独立滚动区。浏览器实测右列从 0 滚到 275 px，
左列保持 1348.5 px；两列可视高度均为 743 px。

### 5. 三种 400 km 模板

低倾角近圆 i=28.5°、近极轨 i=89°、太阳同步 i≈97.0300°，均为 e=0 合成初值。
切换只更新初始轨道，保留其余配置；自动名称随模板/高度更新，自定义名称保留。
不声称这些初值对应真实星历或指定地方时。

### 6. 平均参考高度

显式定义 `h=(hp+ha)/2=a−6378.137 km`，设置后更新 a，保留偏心率及可定义的角。
可从笛卡尔/地理初值转换；拒绝非法高度与穿参考地表的近地点组合。
太阳同步选项按 J2 一阶平均节点进动率 +360/365.2422 °/day 重算倾角，显示近远
地点/二体周期和近似限制。400→500 km 的倾角由 97.0300° 变为 97.4018°。
完整定义集中在 [初值契约](ORBIT_DYNAMICS.md#初值模板与平均参考高度)。

### 本次验证

- 最终完整离线回归：**406 通过、0 失败、27 native_model 取消选择**，95.73 s；
  首轮为 405 通过、27 取消选择，后续新增环境 HTTP 与显示回退用例后重验。
- 最终受影响 HTTP/结果库/偏好/轨道/数据库回归：28 通过，12.52 s；新增用例共
  9 项（包含参数化），覆盖原数组回读、差值、扰动、环境下载、删除恢复及高度。
- Node 地球 10 组、绘图 6 组检查通过；app/orbit/globe3d/result-controls 语法通过。
- Ruff lint / format 通过（215 文件），mypy 通过（137 源文件）。
- `.venv/bin/uv build --offline --out-dir <隔离输出目录>` 成功生成 sdist/wheel；
  wheel 中全部 Python/JS/CSS/HTML 与工作区逐字节一致。初次裸 `uv` 不在当前 PATH，
  已使用锁定虚拟环境中的 uv 完成构建，未修改宿主 PATH 或依赖。
- 浏览器实际下载地图/分析/球面 PNG、完整轨道 ZIP 与密度 ZIP，删除恢复后可重开
  轨道；控制台 error 为空。复核 PNG 色标、单位与刻度文字；验证页、临时服务已关闭。
- 文档文件相对链接、`git diff --check` 通过。未决科学/许可/完整 v3 验收项无变化。
  原用户服务与数据未改动；不推送、不发布、不创建正式标签。

## 2026-12-09 · 轨道研究情景、环境分析与积分说明

起始基线 `d072bd9`，工作区干净；创建 `codex/orbit-environment-guidance`。
本轮在 macOS、Python 3.11.18 实施，测试使用独立临时数据根及显式合成 fixture。

### 研究情景

- `index.html` / `orbit.js` 为假设、历史、预报逐项添加小字用途及输入说明，显示当前驱动摘要；恒密度禁用不适用情景，预报增加签发 UTC / 有效期表单。
- 新增场景测试发现原预报路径对自定义构造的 SimulationRequest 使用 dataclasses.replace，传入 time_utc 后报 TypeError；改为构造请求时显式传入仅在 forecast 开放预测值的 QualityPolicy。
- 后端拒绝直接用于历史/预报的界面合成默认驱动；三种情景均经合成内核走过传播、冻结记录和实际驱动追溯。缺签发时间、签发晚于有效期、覆盖不足均拒绝。

### 环境分析量

- 新增 `services/orbit_context.py`，OrbitService 固定保存结果的起始到实际结束时段，经 DataService 查询本地 AE、SYM-H、F10.7；HTTP 使用可取消 Job，不访问网络，不修改原始运行。
- 前端多选三个量，各来源/产品/分辨率独立展示，原始 UTC 共用轨道时间范围；缺测/可疑值断线，抽稀保留端点/极值与跨隐藏缺口的断线，孤立日值可见。跨日横轴显示 UTC 日期。
- 完整下载独立查询全量观测 JSON，保留版本、质量、修订 ID、原始 UTC 标签、来源 URL / 标记及文件哈希，与冻结模型驱动明确区分。

### 动力学与积分

- J2、阻力、共转、相对容差、停止椭球高逐项添加小字说明。最大步长以 60 s 为建议起点，快速变化/低高度可用 10–30 s，并以步长减半核对收敛；保留自适应求解和 600 s 上限，不承诺通用最优步长。
- 预检提示大于 60 s 的最大步长和每圈不足 30 点的输出采样；说明积分步长与输出间隔分别作用。

### 本次验证

| 命令 / 检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m "not native_model"` | 415 通过，0 失败，27 取消选择；不计为原生模型验收 |
| 最终专项 `pytest -q tests/orbit tests/web/test_orbit.py -m "not native_model"` | 68 通过，0 失败；含增强后的三情景传播与原始来源字段检查 |
| `pre-commit run --all-files` / `git diff --check` | Ruff lint、格式、mypy 三个钩子及差异检查均通过 |
| `node tests/js/orbit-plots.cjs` / `orbit-earth.cjs` | 8 / 10 项通过 |
| Ruff lint / format、mypy | 通过，217 Python 文件格式检查、138 源文件类型检查 |
| `uv lock --check` | 75 包解析一致，无锁文件更改 |
| `uv run --locked python -m build`（临时输出目录） | sdist 与 wheel 成功 |
| 真实浏览器隔离数据根 | 三情景说明、预报字段、积分说明、三个环境量多选/缺口/跨日刻度可见；完整下载 3 组各 110 点合成 fixture JSON，控制台无错误 |
| 实际工作区只读 smoke | 重启空闲本地服务后打开原 5 天历史结果，12 组本地产品分别显示，约 0.56 s 完成查询；无联网下载，无脚本错误 |
| 原始模拟制品保全 | 重启前后核对同一运行的 7 份科学文件 SHA-256，全部一致；原 Safari 页面保留，新界面另开页面 |

复核 `OPEN_ISSUES.md`：Automatic/Database 沿轨冻结、原生双模型 V06 和许可未决项仍未关闭；本轮未提升任何模型状态。环境对照是当前本地库查询，不作为运行冻结快照或直接驱动。建议后续按既定 v3 门槛单独实现沿轨历史驱动冻结。

## 2026-12-09 · 轨道时变环境驱动、序列输入与分析分组

分支 `codex/orbit-density-drivers`，基线 `df41457`。开始时工作区干净；macOS、
仓库 Python 环境 3.11，终端默认 Python 3.14，所有验证使用仓库 `.venv`。
仅修改当前 `app/`，实验均用临时数据根，未修改用户数据库、原始数据或既有模拟制品。

### 密度驱动修复

定位到旧轨道页选择模型时会生成恒定合成驱动，历史情景不读取历史 Provider；
AE/SYM-H/F10.7 图是对照，故选择磁暴日期本身不会让环境变化进入模型。

文件计划与验收：`orbit/schemas.py` 承载冻结配置，模型元数据声明取样能力，
`services/orbit_environment_service.py` 复用已有解析器，`orbit_inputs.py` / OrbitService
提供序列模板和导入，`web/orbit.py` 只编排服务/Job，前端修改 density/model/input
层级和分行图。验收要求是固定几何下密度随真实传入的合成扰动变化、跨日/3 h
标签与太阳滞后正确、缺测/质量失败闭合、冻结 JSON 重建无 Provider 调用，以及
CSV 字段/单位/UTC/宽度/范围/哈希校验。数值值均为合成测试，不称为真实观测。

- 新增恒定密度 / 模型模拟密度。模型下选对应时段环境（本地 Database 或已有
  Automatic Provider/缓存），或上传 Manual 输入序列。模型选择不再填合成常数。
- 运行前冻结原生节点上模型实际输入及来源、修订、文件哈希、质量、Provider 和原
  追溯完整性。分段阶段只使用内存；保存后的 request.json 可完全离线重建，不因
  后续源变更而改变冻结重跑。模型状态、许可和来源未知项保持原值。
- NRLMSIS 的 storm/daily/storm_interp、完整 ap 历史和太阳均值沿用既有 Provider；
  JB2008 保留太阳滞后、相邻小时 dTc 线性取样及整数 K 舍入。末端原生节点和依赖
  的覆盖要求明确记录，不填缺测或外推。实际输入写入原 drivers_json。
- CSV 模板从模型字段、单位及向量宽度生成；daily 不含 ap_history。模板为不可
  直接运行的占位值。上传严格校验并保留原字节 SHA-256，支持阶梯或线性；
  JB2008 Manual dTc 限整数阶梯。已有完整 JSON/常数配置仍可用。

### 动力学与风场核查

未改动力学方程。共转是大气随地球自转，地固系风速为零，相对速度为
`R v + Rdot r`；关闭时大气惯性系静止，使用 `R v`。当前没有 HWM 或磁暴风场。
页面和规范已明确。新增独立刚体自转估算测试，核对赤道顺行 400 km 初始相对
速度以及速度平方导致的阻力比，不以同一实现重复计算参考。

### 环境与实际驱动分析

左侧竖列勾选物理量，右侧每量一行。AE/SYM-H/F10.7 的不同产品/分辨率在同图
用独立曲线、颜色、图例区分，各自保留原始 UTC、缺测与抽稀断线，不合并样本。
新增实际模型驱动展示，ap 历史六分量同一行，数据来自运行 drivers_json。
保留多图 UTC 游标联动、图像和完整数据下载；PNG 增加来源图例。

### 本次验证

| 命令 / 检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m "not native_model"` | 427 通过，0 失败，27 取消选择；不计为原生模型验证 |
| 轨道专项 `pytest -q tests/orbit tests/web/test_orbit.py -m "not native_model"` | 80 通过，0 失败 |
| `node tests/js/orbit-plots.cjs` / `orbit-earth.cjs` | 9 / 10 组检查通过；Three.js 既有弃用提示保留 |
| `pre-commit run --all-files` | Ruff lint / format、mypy 全通过（218 Python 文件、138 源/脚本文件） |
| `uv lock --check` | 75 包一致，锁文件未变 |
| `uv run --locked python -m build`，临时输出目录 | sdist 与 wheel 构建成功 |
| JS 语法检查 / `git diff --check` | 通过 |
| 隔离浏览器 | 模型默认对应时段 Database + storm；模板下载包含单位和 6 个 ap 分量；填合成值后走原生文件选择器上传、覆盖预检及 5 分钟模拟完成，无脚本错误 |
| 环境图分组 / 桌面布局 | 同一 AE 行显示两条 60/120 s 合成源曲线，保留各自缺口；1440 px 下左列 x=596/宽158、图列 x=779/宽628，实际 Ap 与沿轨密度可同时显示；已恢复视口覆盖 |

浏览器仅使用临时服务器及标明 synthetic 的源与内核，完成后关闭测试页和服务器。
本轮没有执行真实环境历史回算、HWM 集成或原生双模型 V06，不提升 experimental
状态。已更新 OPEN_ISSUES：冻结工程路径完成，真实源/原生沿轨与长期性能仍需补证。
已有错误情景结果不被改写，需按新的对应时段模式重新计算以得到新结果。

## 2026-12-09 · 简化轨道环境用途与来源备注

分支 `codex/orbit-input-metadata`，基线 `ab0b487`，开始时工作区干净。
核查发现 scenario 主要标记数据用途，并控制预报质量、签发时间和覆盖校验；source
是追溯备注，不参与模型数值，也不会切换上游版本。主设置的名称和位置容易误导。

文件计划为 `web/static/index.html` 和 `orbit.js`：恒定密度、对应时段环境隐藏这两个
输入；上传序列时放入默认折叠的“输入文件说明（可选）”，更名“上传数据用途”和
“来源备注”。备注为空保留已有来源标识；实际 Provider、文件哈希及版本追溯仍保存。
验收要求是三种输入路径的显隐正确、预报必要字段仍可编辑、旧配置和计算契约兼容。
同步更新轨道契约、用户指南及 CHANGELOG；复核 OPEN_ISSUES，无新增科学未决项。

本次 `.venv/bin/python -m pytest -q tests/orbit tests/web/test_orbit.py -m "not native_model"`
为 **80 通过、0 失败**；JS 语法、pre-commit（Ruff lint / format、mypy）与
`git diff --check` 通过，sdist/wheel 构建成功。未为文案/显隐新增重复实现的测试。
隔离浏览器核对恒定密度/对应时段隐藏、上传说明默认折叠、展开后用途/备注说明、
外部预报的签发/有效期显现；备注清空后配置仍有原来源标识，控制台无脚本错误。
只使用临时根与合成内核/数据，未修改用户配置、数据库或旧结果；测试页与服务器已关闭。

## 2026-12-09 · 逐圈平均高度密度与极区地面轨迹修复

分支 `codex/orbit-averages-ground-track`，基线 `ddf349e`。开始时工作区干净，
macOS、仓库 Python 3.11.18。源码、Git 和验证均在当前 app/，未读取或修改 appVersion。

### 逐圈平均分析

文件计划为 `services/orbit_analysis.py`、OrbitService/Job/API、轨道前端及导出：
沿用原 diagnostics 的升交点/惯性相位圈界，读取完整 trajectory.nc 保存样本，
按梯形时间积分除以圈时长求平均椭球高度及质量密度。平均高度变化以首个有效
完整圈为基准，图横轴取圈中点 UTC；首尾部分圈只保留在 JSON，不混入趋势。

不使用分析显示抽稀点，不重新调用模型，不修改原制品；旧结果直接支持分析。
未计算/缺测密度保持 null，少于约 30 个区间的完整圈提示输出过稀。方法明确是
保存结果的数值积分近似，精度受原输出间隔及输入跳变影响，不冒充求解器内累计量。
新增三张可选图、圈区间提示、游标联动、可取消 Job、独立 JSON 下载和 ZIP 中的
orbit_averages.json，包含单位、完整标志、基准圈、源轨迹 SHA-256。

验收要求是非均匀时间样本按时间加权、圈界仅在原相邻值间求积分边界值、缺测不
补值、输出抽稀不改均值、部分圈不进入趋势、原制品哈希不变、下载/导出一致。

### 极区地面轨迹

确认旧图复用全局密度/高度极值抽稀点，并且只在经差 >180° 时断线；因此极区
相邻点经差小于 180° 的快速经度跳变也可能被接成大斜线。
`orbit/ground_track.py` 从完整原始经纬度单独生成投影路径；先按日期变更线、
纬度 >=80° 且经差 >30°、无效坐标或时间间隔 >初始周期/30 分段，再做最大 0.1°
经纬投影误差的形状简化，只保留原始节点，不插入轨道位置。浏览器与 Cartopy 导出
使用同一路径，当前卫星游标仍来自科学输出。原采样过稀时明确断线，不能靠显示
重建未保存的绕行。

验收包含 <180° 极区跳变、日期变更线、无效值和时间缺口、非单调纬度极值保留、
逐原始点到简化折线误差的独立距离核对。合成几何基准：7200 点约 0.039 s，
300001 点约 1.573 s；仅是投影几何时间，不代表原生模型或整个 HTTP 加载性能。

### 本次验证

| 检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q -m "not native_model"` | 433 通过，0 失败，27 取消选择；不计为原生模型验证 |
| 最终 `pytest -q tests/orbit tests/web/test_orbit.py -m "not native_model"` | 86 通过，0 失败 |
| `node tests/js/orbit-plots.cjs` / `orbit-earth.cjs` | 11 / 10 组检查通过，Three.js 既有弃用提示保留 |
| pre-commit | Ruff lint、format、mypy 通过；221 Python 文件、140 源/脚本文件 |
| `uv lock --check` / `git diff --check` / JS 语法 | 通过，75 包锁定不变 |
| 临时目录 sdist / wheel 构建 | 成功 |
| 隔离浏览器 | 5 h、89° 合成近极轨、601 原始点；三张均值图各 2 个完整圈点，首尾 2 个部分圈排除；圈区间、均值及下载 JSON 一致，控制台无错误 |
| 地面图 | 目视曲线分段，DOM 中 16 个路径段，北极区未发现跨越 >30° 经度的大斜线；游标和底图保留 |
| 科学文件保全 | 新增离线测试在分析后重新校验原 manifest 的全部科学文件 SHA-256，全部一致 |

复核 OPEN_ISSUES：本轮仅新增保存结果分析及显示修复，真实原生 V06/V07、完整
EOP 及完整 v3 门槛仍未关闭。未修改用户数据库/原始结果，测试均用临时数据根、
合成环境/内核；验证后关闭测试浏览器页和服务器。应用版本与模型状态保持原值。

## 2026-12-09 · 逐圈均高下降值改为相邻圈差

分支 `codex/orbit-per-revolution-drop`，基线 `091fb07`，开始时工作区干净；
macOS、仓库 Python 3.11.18。用户澄清要每圈下降量，替换上一阶段相对首圈的累计变化。

文件计划与验收：`services/orbit_analysis.py` 计算上一相邻完整圈均高减当前圈均高，
前端改名“逐圈平均高度下降值”；JSON/ZIP 与页面使用同一结果。下降为正，上升为负，
高度不变为零；首圈、部分圈、均高缺测、圈号跳跃和时间断档后的首圈都留空，禁止跨圈
补差。增加手算序列及断档回归，再核对既有分析/导出和前端曲线。

实现新增 `altitude_drops`，不修改均高/均密度、圈界或轨迹。统计 JSON 使用
schema_version=2，字段明确改为 mean_altitude_drop_m，逐条记录 previous_orbit；
移除 mean_altitude_change_m 和 reference_orbit，避免新旧口径在同名字段下混用。
既有下载文件不改写；同一旧轨迹刷新逐圈平均即可得到新口径，无需重新传播。
同步更新动力学契约、字段字典、需求、用户指南及 CHANGELOG。复核 OPEN_ISSUES，
本轮不新增模型或原生验证结论，已有科学/许可未决项保持原状态。

验证：`pytest -q tests/orbit/test_analysis.py tests/web/test_orbit.py` **17 通过、0 失败**。
手算均高序列 400000、399990、399975、399980、399980 m 对应下降值
null、10、15、−5、0 m；额外四类断档分别验证不跨圈补差，随后有效相邻圈恢复比较。
`node tests/js/orbit-plots.cjs` **12 组通过**，含首个完整圈无伪造零下降值及新名称/字段。
pre-commit（Ruff lint / format、mypy）、JS 语法及 `git diff --check` 通过；
sdist/wheel 在临时目录构建成功。仅用合成 fixture 和隔离根，原制品哈希保全测试通过。
本次未重跑全量或原生模型套件，未改变传播器、模型调用和地面路径逻辑。

## 2026-12-11 · 全部地图与三维轨迹的缩放和平移

分支 `feat/view-zoom-pan`，基线 `8177658`，开始时工作区干净；macOS，
Python 3.11.18，磁盘可用约 1.1 TiB。仅在当前 `app/` 源码开发，未读取或合并历史归档。

文件计划与验收：增加共享 `web/static/view-gestures.js`，接入密度模拟/比较的
Plate Carrée、Robinson、独立及并列球面，以及单轨、模拟间比较、参考评估的地面和
三维轨迹；补充离线手势测试与页面资源检查，同步需求、使用指南和变更日志。
验收包含滚轮、触控板/触屏双指缩放、拖拽平移、原有旋转、复位、手势取消、缩放后
取样坐标与资源释放；轨道 UTC 游标/显示窗口变化保留手动视野。

实现统一管理多指捕获、缩放边界、右键/中键/Shift 平移、Safari GestureEvent 与
Chromium ctrl+wheel、双击复位。二维图围绕指针/手势中心缩放并限制全球视野范围；
三维平移仅改变相机投影，不平移地球或轨道科学坐标。比较快照保留缩放和平移。
密度平面图增加「全球视图」按钮，既有球面/比较复位同步清空缩放和平移。
拖动/捏合抑制点击取样，普通点击仍保留；浏览器实测发现并修复图片外层捕获导致
点击目标改变的问题，最终直接在原图片元素捕获指针。地面卫星游标随手势缩放保持
可读大小，未修改计算、原始样本、缺测分段、统计或完整数据导出。

本次验证（均用离线合成 fixture、临时工作区）：

| 检查 | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q tests/web/test_globe.py tests/web/test_console.py tests/web/test_orbit.py` | 55 通过、0 失败 |
| `.venv/bin/python -m pytest -q -m "not native_model"` | 482 通过、0 失败，27 项原生模型测试取消选择；不计为模型验证 |
| `node tests/js/view-gestures.cjs` | 12 组通过，含指针锚点/边界、双指中心、双指转单指、取消、拖拽与点击、Safari 事件、图片采样坐标、释放和相机平移 |
| 既有 `orbit-earth` / `orbit-plots` / `orbit-comparison` / `orbit-comparison-3d` / `orbit-ui` JS 脚本 | 全部通过；增加游标大小、相机手势、坐标不变及隐藏/恢复状态回归，Three.js 既有弃用提示保留 |
| Ruff lint / format、mypy | 通过；228 个 Python 文件格式、144 个源/脚本文件类型检查 |
| JS 语法、`git diff --check` | 通过 |
| `.venv/bin/python -m build --no-isolation --outdir <临时目录>` | sdist / wheel 成功 |
| Chrome 无头浏览器、1440×1050 / 430×930、真实鼠标事件与 CDP 双指触屏事件 | 9 组通过：密度图片/Robinson/并列球面、多模型比较平面/球面、单轨三维/地面、模拟间三维/地面、单参考评估三维/地面、窄屏与页面缩放抑制；无页面异常或失败 HTTP 响应 |

浏览器另核对放大后经纬度取样、拖拽不发采样请求、独立球面不串动、UTC 更新不重置
地面视野及复位；截图目视检查球面、三维近景和窄屏画布。Safari 仅有离线事件回归，
没有物理触控板或 Safari 实机验收。本机 PATH 无 `uv`，使用现有 `.venv/bin` 直接运行
本地 pre-commit 配置中列出的同等 Ruff/mypy 检查；未运行 `uv lock --check`，依赖和
锁文件均未修改。复核 OPEN_ISSUES，既有原生模型、真实轨道、平台与分发未决项不变，
本轮无新增科学/许可结论。测试服务与浏览器验证结束后关闭，用户工作区数据未改动。
